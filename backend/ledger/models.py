"""Double-entry, append-only ledger.

Convention: every account's balance = sum(credits) - sum(debits).
- User-side accounts (collection, savings, in_transit) hold the user's money.
- `external` accounts accumulate what was paid out to a beneficiary; `fees` what was paid in fees.
- The single system `clearing` account is the counterpart of money entering from outside,
  so it goes negative by exactly the total pay-ins received.
Because every journal has debits == credits, the sum of ALL account balances is always 0.
"""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from core.models import BaseModel


class AppendOnlyError(Exception):
    pass


class AppendOnlyQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise AppendOnlyError("Ledger rows cannot be updated.")

    def delete(self):
        raise AppendOnlyError("Ledger rows cannot be deleted.")


class AppendOnlyModel(models.Model):
    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise AppendOnlyError("Ledger rows cannot be updated.")
        kwargs["force_insert"] = True
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AppendOnlyError("Ledger rows cannot be deleted.")


class AccountKind(models.TextChoices):
    COLLECTION = "collection", "Collection (unallocated)"
    SAVINGS = "savings", "Savings wallet"
    IN_TRANSIT = "in_transit", "Transfers in transit"
    FEES = "fees", "Fees"
    EXTERNAL = "external", "External beneficiary"
    CLEARING = "clearing", "Clearing (external inflows)"


USER_SINGLETON_KINDS = [AccountKind.COLLECTION, AccountKind.IN_TRANSIT, AccountKind.FEES]
USER_HELD_KINDS = [AccountKind.COLLECTION, AccountKind.SAVINGS, AccountKind.IN_TRANSIT]


class LedgerAccount(BaseModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="ledger_accounts"
    )
    kind = models.CharField(max_length=12, choices=AccountKind.choices)
    wallet = models.ForeignKey(
        "wallets.SavingsWallet", null=True, blank=True, on_delete=models.PROTECT, related_name="ledger_accounts"
    )
    beneficiary = models.ForeignKey(
        "beneficiaries.Beneficiary", null=True, blank=True, on_delete=models.PROTECT, related_name="ledger_accounts"
    )
    name = models.CharField(max_length=150)
    currency = models.CharField(max_length=3, default="NGN")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "kind"], condition=Q(kind__in=USER_SINGLETON_KINDS), name="ledger_one_singleton_per_user"
            ),
            models.UniqueConstraint(fields=["kind"], condition=Q(user__isnull=True), name="ledger_one_system_per_kind"),
            models.UniqueConstraint(fields=["wallet"], condition=Q(wallet__isnull=False), name="ledger_one_per_wallet"),
            models.UniqueConstraint(
                fields=["beneficiary"], condition=Q(beneficiary__isnull=False), name="ledger_one_per_beneficiary"
            ),
            models.CheckConstraint(
                condition=Q(kind="savings", wallet__isnull=False) | (~Q(kind="savings") & Q(wallet__isnull=True)),
                name="ledger_savings_has_wallet",
            ),
            models.CheckConstraint(
                condition=Q(kind="external", beneficiary__isnull=False)
                | (~Q(kind="external") & Q(beneficiary__isnull=True)),
                name="ledger_external_has_beneficiary",
            ),
            models.CheckConstraint(
                condition=Q(kind="clearing", user__isnull=True) | (~Q(kind="clearing") & Q(user__isnull=False)),
                name="ledger_only_clearing_is_system",
            ),
        ]

    def __str__(self):
        return f"{self.kind}:{self.name}"


class LedgerTransaction(AppendOnlyModel):
    """A journal: a group of entries that must balance (debits == credits)."""

    class Kind(models.TextChoices):
        PAY_IN = "pay_in", "Pay-in"
        ALLOCATION = "allocation", "Split allocation"
        TRANSFER = "transfer", "Transfer settled"
        FEE = "fee", "Fee"
        REVERSAL = "reversal", "Reversal"
        CORRECTION = "correction", "Correction"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="ledger_transactions"
    )
    kind = models.CharField(max_length=12, choices=Kind.choices)
    reference = models.CharField(max_length=150, unique=True)
    description = models.CharField(max_length=255, blank=True)
    pay_in = models.ForeignKey(
        "splits.PayIn", null=True, blank=True, on_delete=models.PROTECT, related_name="ledger_transactions"
    )
    allocation = models.ForeignKey(
        "splits.Allocation", null=True, blank=True, on_delete=models.PROTECT, related_name="ledger_transactions"
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.reference


class LedgerEntry(AppendOnlyModel):
    class Direction(models.TextChoices):
        DEBIT = "debit", "Debit"
        CREDIT = "credit", "Credit"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    transaction = models.ForeignKey(LedgerTransaction, on_delete=models.PROTECT, related_name="entries")
    account = models.ForeignKey(LedgerAccount, on_delete=models.PROTECT, related_name="entries")
    direction = models.CharField(max_length=6, choices=Direction.choices)
    amount = models.BigIntegerField()  # kobo, always > 0
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [models.Index(fields=["account", "created_at"])]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=0), name="ledger_entry_amount_positive"),
            models.CheckConstraint(condition=Q(direction__in=["debit", "credit"]), name="ledger_entry_direction_valid"),
        ]

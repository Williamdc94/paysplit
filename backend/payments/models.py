from django.conf import settings
from django.db import models

from core.models import BaseModel


class WebhookEvent(BaseModel):
    """Every provider webhook we accept, stored before processing. event_id is unique: dedupe."""

    class Status(models.TextChoices):
        RECEIVED = "received", "Received"
        PROCESSED = "processed", "Processed"
        FAILED = "failed", "Failed"
        IGNORED = "ignored", "Ignored"

    provider = models.CharField(max_length=20, default="hepaid")
    event_id = models.CharField(max_length=120, unique=True)  # HePaid-Event-Id header
    event_type = models.CharField(max_length=60)
    payload = models.JSONField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RECEIVED)
    processing_attempts = models.PositiveIntegerField(default=0)
    processed_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "created_at"])]

    def __str__(self):
        return f"{self.event_type} {self.event_id}"


class CollectionAccount(BaseModel):
    """The user's HePaid wallet: where salary is paid in and transfers are funded from."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="collection_account")
    reference = models.CharField(max_length=100, unique=True)  # our wallet reference at HePaid
    hepaid_wallet_id = models.CharField(max_length=64, blank=True)
    status = models.CharField(max_length=20)  # HePaid: Pending | Active | Failed | Closed
    currency = models.CharField(max_length=3, default="NGN")
    bank_name = models.CharField(max_length=100, blank=True)
    bank_code = models.CharField(max_length=20, blank=True)
    account_number = models.CharField(max_length=20, blank=True)
    account_name = models.CharField(max_length=200, blank=True)
    other_accounts = models.JSONField(default=list, blank=True)  # any further funding accounts
    last_polled_at = models.DateTimeField(null=True, blank=True)  # pay-in polling fallback

    def __str__(self):
        return f"{self.reference} ({self.status})"


class Reconciliation(BaseModel):
    """Daily comparison of what our ledger says the user's wallet holds vs what HePaid says."""

    class Status(models.TextChoices):
        MATCHED = "matched", "Matched"
        MISMATCH = "mismatch", "Mismatch"
        ERROR = "error", "Could not check"

    collection_account = models.ForeignKey(CollectionAccount, on_delete=models.PROTECT,
                                           related_name="reconciliations")
    date = models.DateField()
    ledger_total = models.BigIntegerField(null=True)
    provider_available = models.BigIntegerField(null=True)
    provider_in_transit = models.BigIntegerField(null=True)
    difference = models.BigIntegerField(null=True)  # provider - ledger
    status = models.CharField(max_length=10, choices=Status.choices)
    detail = models.TextField(blank=True)

    class Meta:
        ordering = ["-date"]
        constraints = [
            models.UniqueConstraint(fields=["collection_account", "date"], name="one_reconciliation_per_day"),
        ]

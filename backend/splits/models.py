from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import F, Q

from core.models import BaseModel


class TriggerSource(models.TextChoices):
    PAY_IN = "pay_in", "Pay-in received"
    SCHEDULE = "schedule", "Scheduled run"
    MANUAL = "manual", "Manual"


class PayCycle(BaseModel):
    """One pay period (calendar month, Lagos time). At most one split per (user, cycle_key)."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        COMPLETED = "completed", "Completed"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="pay_cycles")
    cycle_key = models.CharField(max_length=7, validators=[RegexValidator(r"^\d{4}-(0[1-9]|1[0-2])$")])
    # Sum of pay-ins received in this cycle BEFORE the split ran. Later pay-ins stay unallocated.
    pay_in_amount = models.BigIntegerField(default=0)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    trigger_source = models.CharField(max_length=10, choices=TriggerSource.choices, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    total_allocated = models.BigIntegerField(default=0)
    leftover = models.BigIntegerField(default=0)

    class Meta:
        ordering = ["-cycle_key"]
        constraints = [
            models.UniqueConstraint(fields=["user", "cycle_key"], name="one_cycle_per_user_per_key"),
            models.CheckConstraint(condition=Q(pay_in_amount__gte=0), name="cycle_pay_in_non_negative"),
            models.CheckConstraint(
                condition=Q(status="pending")
                | Q(pay_in_amount=F("total_allocated") + F("leftover"), total_allocated__gte=0, leftover__gte=0),
                name="cycle_completed_adds_up",
            ),
        ]

    def __str__(self):
        return f"{self.user_id} {self.cycle_key} ({self.status})"


class PayIn(BaseModel):
    """A credit into the user's collection account. reference is unique: never recorded twice."""

    class Source(models.TextChoices):
        HEPAID = "hepaid", "HePaid"
        TEST = "test", "Test credit"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="pay_ins")
    cycle = models.ForeignKey(PayCycle, on_delete=models.PROTECT, related_name="pay_ins")
    reference = models.CharField(max_length=120, unique=True)
    amount = models.BigIntegerField()
    source = models.CharField(max_length=10, choices=Source.choices, default=Source.HEPAID)
    received_at = models.DateTimeField()
    counted_in_cycle = models.BooleanField()  # False if it arrived after the cycle's split had run
    narration = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-received_at"]
        constraints = [models.CheckConstraint(condition=Q(amount__gt=0), name="pay_in_amount_positive")]


class Allocation(BaseModel):
    """The result of one rule in one cycle. Destination details are snapshotted at run time."""

    class Status(models.TextChoices):
        SETTLED = "settled", "Settled"  # savings: moved in the ledger immediately
        PENDING_TRANSFER = "pending_transfer", "Pending transfer"  # beneficiary: money reserved
        SKIPPED_INSUFFICIENT_FUNDS = "skipped_insufficient_funds", "Skipped (insufficient funds)"
        SKIPPED_ZERO_AMOUNT = "skipped_zero_amount", "Skipped (amount rounds to zero)"

    SKIPPED_STATUSES = (Status.SKIPPED_INSUFFICIENT_FUNDS, Status.SKIPPED_ZERO_AMOUNT)

    cycle = models.ForeignKey(PayCycle, on_delete=models.PROTECT, related_name="allocations")
    rule = models.ForeignKey(
        "rules.SplitRule", null=True, blank=True, on_delete=models.SET_NULL, related_name="allocations"
    )
    position = models.PositiveSmallIntegerField()
    # Snapshot of the rule and destination at run time.
    destination_type = models.CharField(max_length=12)
    destination_name = models.CharField(max_length=150)
    wallet = models.ForeignKey(
        "wallets.SavingsWallet", null=True, blank=True, on_delete=models.PROTECT, related_name="allocations"
    )
    beneficiary = models.ForeignKey(
        "beneficiaries.Beneficiary", null=True, blank=True, on_delete=models.PROTECT, related_name="allocations"
    )
    rule_type = models.CharField(max_length=10)
    rule_value = models.BigIntegerField()
    requested_amount = models.BigIntegerField()
    amount = models.BigIntegerField()  # actually allocated; 0 when skipped
    status = models.CharField(max_length=32, choices=Status.choices)
    # Deterministic: used as HePaid transfer reference AND Idempotency-Key in Phase 2.
    reference = models.CharField(max_length=64, unique=True)

    class Meta:
        ordering = ["cycle", "position"]
        constraints = [
            models.UniqueConstraint(fields=["cycle", "position"], name="allocation_unique_position"),
            models.CheckConstraint(
                condition=(Q(status__startswith="skipped", amount=0)
                           | (~Q(status__startswith="skipped") & Q(amount__gt=0))),
                name="allocation_amount_matches_status",
            ),
            models.CheckConstraint(
                condition=(Q(wallet__isnull=False, beneficiary__isnull=True)
                           | Q(wallet__isnull=True, beneficiary__isnull=False)),
                name="allocation_exactly_one_destination",
            ),
        ]

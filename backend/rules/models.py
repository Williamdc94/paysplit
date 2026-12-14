from django.conf import settings
from django.db import models
from django.db.models import Q

from core.models import BaseModel
from core.money import BPS_DENOMINATOR


class SplitRule(BaseModel):
    """One line of the user's split plan.

    value is KOBO for rule_type=fixed and BASIS POINTS (1000 = 10.00%) for rule_type=percent.
    Exactly one destination (wallet OR beneficiary) is set; enforced in the database.
    """

    class RuleType(models.TextChoices):
        FIXED = "fixed", "Fixed amount"
        PERCENT = "percent", "Percentage"

    class DestinationType(models.TextChoices):
        WALLET = "wallet", "Savings wallet"
        BENEFICIARY = "beneficiary", "Beneficiary"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="split_rules")
    wallet = models.ForeignKey(
        "wallets.SavingsWallet", null=True, blank=True, on_delete=models.PROTECT, related_name="rules"
    )
    beneficiary = models.ForeignKey(
        "beneficiaries.Beneficiary", null=True, blank=True, on_delete=models.PROTECT, related_name="rules"
    )
    name = models.CharField(max_length=80, blank=True)  # optional label, e.g. "Mum's allowance"
    rule_type = models.CharField(max_length=10, choices=RuleType.choices)
    value = models.BigIntegerField()
    priority = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["priority", "created_at", "id"]
        constraints = [
            models.CheckConstraint(
                condition=(Q(wallet__isnull=False, beneficiary__isnull=True)
                           | Q(wallet__isnull=True, beneficiary__isnull=False)),
                name="rule_exactly_one_destination",
            ),
            models.CheckConstraint(condition=Q(rule_type__in=["fixed", "percent"]), name="rule_type_valid"),
            models.CheckConstraint(condition=Q(value__gt=0), name="rule_value_positive"),
            models.CheckConstraint(
                condition=Q(rule_type="fixed") | Q(value__lte=BPS_DENOMINATOR),
                name="rule_percent_at_most_100",
            ),
        ]

    @property
    def destination_type(self) -> str:
        return self.DestinationType.WALLET if self.wallet_id else self.DestinationType.BENEFICIARY

    @property
    def destination(self):
        return self.wallet if self.wallet_id else self.beneficiary

    @property
    def destination_name(self) -> str:
        dest = self.destination
        return dest.name if dest else ""

    def __str__(self):
        return f"{self.rule_type}:{self.value} -> {self.destination_name}"

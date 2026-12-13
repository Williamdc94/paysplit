from django.conf import settings
from django.db import models
from django.db.models import Q

from core.models import BaseModel


class Beneficiary(BaseModel):
    """A bank account the user pays out to. Bank details are immutable after creation."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="beneficiaries")
    name = models.CharField(max_length=100)  # the user's label, e.g. "Mum"
    bank_code = models.CharField(max_length=20)
    bank_name = models.CharField(max_length=100)
    account_number = models.CharField(max_length=10)
    resolved_account_name = models.CharField(max_length=150, blank=True)  # from name enquiry (Phase 2)
    verified = models.BooleanField(default=False)
    verified_at = models.DateTimeField(null=True, blank=True)
    is_archived = models.BooleanField(default=False)
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name_plural = "beneficiaries"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "bank_code", "account_number"],
                condition=Q(is_archived=False),
                name="beneficiary_unique_active_account_per_user",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.bank_name})"

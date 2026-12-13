from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from core.models import BaseModel


class SavingsWallet(BaseModel):
    """An internal savings pot. Its balance lives in the ledger, never on this row."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="wallets")
    name = models.CharField(max_length=60)
    category = models.CharField(max_length=40, blank=True)
    target_amount = models.BigIntegerField(null=True, blank=True)  # kobo
    is_archived = models.BooleanField(default=False)
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(target_amount__isnull=True) | Q(target_amount__gt=0),
                name="wallet_target_positive",
            ),
            models.UniqueConstraint(
                Lower("name"), "user", condition=Q(is_archived=False), name="wallet_unique_active_name_per_user"
            ),
        ]

    def __str__(self):
        return self.name

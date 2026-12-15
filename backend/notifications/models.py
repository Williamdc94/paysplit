from django.conf import settings
from django.db import models

from core.models import BaseModel


class Notification(BaseModel):
    class Type(models.TextChoices):
        PAY_IN_RECEIVED = "pay_in_received", "Pay-in received"
        SPLIT_COMPLETED = "split_completed", "Split completed"
        TRANSFER_FAILED = "transfer_failed", "Transfer failed"
        KYC_RESULT = "kyc_result", "KYC result"
        GENERAL = "general", "General"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    type = models.CharField(max_length=20, choices=Type.choices)
    title = models.CharField(max_length=120)
    body = models.TextField(blank=True)
    data = models.JSONField(default=dict, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    # Email delivery (sent after commit; cron retries failures). Never holds secrets.
    emailed_at = models.DateTimeField(null=True, blank=True)
    email_attempts = models.PositiveSmallIntegerField(default=0)
    last_email_attempt_at = models.DateTimeField(null=True, blank=True)
    email_error = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "read_at"])]

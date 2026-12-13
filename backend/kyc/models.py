from django.conf import settings
from django.db import models
from django.db.models import Q

from core.models import BaseModel


class KycVerification(BaseModel):
    """KYC progress for one user. The raw BVN/NIN and the selfie are NEVER stored: only a masked
    number, a keyed hash (to stop one identity verifying several accounts) and the results."""

    class Step(models.TextChoices):
        PROFILE = "profile", "Profile basics"
        IDENTITY = "identity", "Identity verification"
        BIOMETRICS = "biometrics", "Biometrics & liveness"
        DONE = "done", "Done"

    class Status(models.TextChoices):
        IN_PROGRESS = "in_progress", "In progress"
        VERIFIED = "verified", "Verified"
        FAILED = "failed", "Failed"

    class IdType(models.TextChoices):
        BVN = "bvn", "BVN"
        NIN = "nin", "NIN"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="kyc")
    step = models.CharField(max_length=12, choices=Step.choices, default=Step.PROFILE)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.IN_PROGRESS)
    date_of_birth = models.DateField(null=True, blank=True)

    id_type = models.CharField(max_length=3, choices=IdType.choices, blank=True)
    id_number_masked = models.CharField(max_length=20, blank=True)
    id_number_hash = models.CharField(max_length=64, blank=True, db_index=True)
    name_match = models.BooleanField(null=True)
    identity_verified_at = models.DateTimeField(null=True, blank=True)

    liveness_passed = models.BooleanField(null=True)
    liveness_probability = models.FloatField(null=True, blank=True)
    selfie_match = models.BooleanField(null=True)
    selfie_confidence = models.FloatField(null=True, blank=True)
    biometric_attempts = models.PositiveSmallIntegerField(default=0)

    provider = models.CharField(max_length=20, default="dojah")
    provider_reference = models.CharField(max_length=100, blank=True)
    failure_reason = models.CharField(max_length=255, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["id_number_hash"], condition=Q(status="verified"), name="kyc_identity_verifies_one_account"
            ),
        ]

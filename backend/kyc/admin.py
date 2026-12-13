from django.contrib import admin

from .models import KycVerification


@admin.register(KycVerification)
class KycVerificationAdmin(admin.ModelAdmin):
    list_display = ["user", "step", "status", "id_type", "id_number_masked", "biometric_attempts", "verified_at"]
    list_filter = ["status", "step", "id_type"]
    readonly_fields = [f.name for f in KycVerification._meta.fields]
    exclude = []

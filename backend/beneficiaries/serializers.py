from rest_framework import serializers

from .models import Beneficiary
from .services import resolve_account

IMMUTABLE_FIELDS = ("bank_code", "bank_name", "account_number")


class BeneficiarySerializer(serializers.ModelSerializer):
    account_number = serializers.RegexField(
        r"^\d{10}$", error_messages={"invalid": "Account number must be exactly 10 digits."}
    )
    bank_code = serializers.RegexField(r"^[0-9A-Za-z]{2,20}$", error_messages={"invalid": "Invalid bank code."})
    bank_name = serializers.CharField(max_length=100, required=False, allow_blank=True)

    class Meta:
        model = Beneficiary
        fields = [
            "id",
            "name",
            "bank_code",
            "bank_name",
            "account_number",
            "resolved_account_name",
            "verified",
            "created_at",
        ]
        read_only_fields = ["id", "resolved_account_name", "verified", "created_at"]

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Name is required.")
        return value

    def validate(self, attrs):
        if self.instance is not None:
            changed = [f for f in IMMUTABLE_FIELDS if f in attrs and attrs[f] != getattr(self.instance, f)]
            if changed:
                raise serializers.ValidationError(
                    {f: "Bank details cannot be changed. Add a new beneficiary instead." for f in changed}
                )
            return attrs
        user = self.context["request"].user
        if Beneficiary.objects.filter(
            user=user, is_archived=False, bank_code=attrs["bank_code"], account_number=attrs["account_number"]
        ).exists():
            raise serializers.ValidationError({"account_number": "You already saved this bank account."})
        # Name enquiry: only bank accounts that really exist are saved, with the bank's account name.
        resolved = resolve_account(attrs["bank_code"], attrs["account_number"])
        provider_bank_name = resolved.pop("bank_name_from_provider")
        attrs["bank_name"] = provider_bank_name or attrs.get("bank_name") or ""
        if not attrs["bank_name"]:
            raise serializers.ValidationError({"bank_name": "Bank name is required."})
        attrs.update(resolved)
        return attrs

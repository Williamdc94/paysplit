from rest_framework import serializers

from .models import Beneficiary

IMMUTABLE_FIELDS = ("bank_code", "bank_name", "account_number")


class BeneficiarySerializer(serializers.ModelSerializer):
    account_number = serializers.RegexField(
        r"^\d{10}$", error_messages={"invalid": "Account number must be exactly 10 digits."}
    )
    bank_code = serializers.RegexField(r"^[0-9A-Za-z]{2,20}$", error_messages={"invalid": "Invalid bank code."})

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
        return attrs

from django.db.models import Sum
from rest_framework import serializers

from beneficiaries.models import Beneficiary
from core.money import BPS_DENOMINATOR, MAX_AMOUNT_KOBO, MIN_TRANSFER_KOBO
from wallets.models import SavingsWallet

from .models import SplitRule


class SplitRuleSerializer(serializers.ModelSerializer):
    wallet = serializers.PrimaryKeyRelatedField(queryset=SavingsWallet.objects.none(), required=False, allow_null=True)
    beneficiary = serializers.PrimaryKeyRelatedField(
        queryset=Beneficiary.objects.none(), required=False, allow_null=True
    )
    value = serializers.IntegerField(
        min_value=1, max_value=MAX_AMOUNT_KOBO,
        help_text="Kobo for fixed rules; basis points (1000 = 10%) for percent rules.",
    )
    priority = serializers.IntegerField(min_value=0, max_value=100_000, required=False)
    destination_type = serializers.CharField(read_only=True)
    destination_name = serializers.CharField(read_only=True)

    class Meta:
        model = SplitRule
        fields = [
            "id",
            "name",
            "wallet",
            "beneficiary",
            "destination_type",
            "destination_name",
            "rule_type",
            "value",
            "priority",
            "is_active",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request is not None and request.user.is_authenticated:
            # Only the caller's own, non-archived destinations are accepted.
            self.fields["wallet"].queryset = SavingsWallet.objects.filter(user=request.user, is_archived=False)
            self.fields["beneficiary"].queryset = Beneficiary.objects.filter(user=request.user, is_archived=False)

    def validate(self, attrs):
        instance = self.instance
        wallet = attrs.get("wallet", instance.wallet if instance else None)
        beneficiary = attrs.get("beneficiary", instance.beneficiary if instance else None)
        # Choosing one destination on update clears the other.
        if attrs.get("wallet") and "beneficiary" not in attrs:
            beneficiary = None
        if attrs.get("beneficiary") and "wallet" not in attrs:
            wallet = None
        if bool(wallet) == bool(beneficiary):
            raise serializers.ValidationError("Choose exactly one destination: a wallet or a beneficiary.")
        if (wallet or beneficiary).is_archived:
            raise serializers.ValidationError("This destination was deleted. Choose another destination.")
        attrs["wallet"], attrs["beneficiary"] = wallet, beneficiary

        rule_type = attrs.get("rule_type", instance.rule_type if instance else None)
        value = attrs.get("value", instance.value if instance else None)
        is_active = attrs.get("is_active", instance.is_active if instance else True)
        if rule_type == SplitRule.RuleType.PERCENT:
            if value > BPS_DENOMINATOR:
                raise serializers.ValidationError({"value": "A percentage cannot exceed 100% (10000 basis points)."})
            if is_active:
                others = SplitRule.objects.filter(
                    user=self.context["request"].user, is_active=True, rule_type=SplitRule.RuleType.PERCENT
                )
                if instance is not None:
                    others = others.exclude(pk=instance.pk)
                used = others.aggregate(total=Sum("value"))["total"] or 0
                if used + value > BPS_DENOMINATOR:
                    raise serializers.ValidationError(
                        {"value": f"Active percentage rules would total more than 100% ({used + value} bps)."}
                    )
        elif rule_type == SplitRule.RuleType.FIXED and value < MIN_TRANSFER_KOBO:
            raise serializers.ValidationError({"value": "A fixed amount must be at least 100 kobo (NGN 1)."})
        return attrs

    def create(self, validated_data):
        if "priority" not in validated_data:
            last = SplitRule.objects.filter(user=validated_data["user"]).order_by("-priority").first()
            validated_data["priority"] = (last.priority + 1) if last else 1
        return super().create(validated_data)


class PreviewSerializer(serializers.Serializer):
    amount = serializers.IntegerField(min_value=1, max_value=MAX_AMOUNT_KOBO, help_text="Pay-in amount in kobo.")


class ReorderSerializer(serializers.Serializer):
    rule_ids = serializers.ListField(child=serializers.UUIDField(), allow_empty=False, max_length=500)

    def validate_rule_ids(self, value):
        if len(set(value)) != len(value):
            raise serializers.ValidationError("Duplicate rule ids.")
        owned = set(SplitRule.objects.filter(user=self.context["request"].user).values_list("id", flat=True))
        if set(value) != owned:
            raise serializers.ValidationError("Send every one of your rule ids exactly once.")
        return value

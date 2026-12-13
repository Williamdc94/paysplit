from rest_framework import serializers

from core.money import MAX_AMOUNT_KOBO

from .models import SavingsWallet


class SavingsWalletSerializer(serializers.ModelSerializer):
    target_amount = serializers.IntegerField(
        required=False, allow_null=True, min_value=100, max_value=MAX_AMOUNT_KOBO,
        help_text="Target in kobo (optional).",
    )
    balance = serializers.SerializerMethodField(help_text="Balance in kobo, from the ledger.")

    class Meta:
        model = SavingsWallet
        fields = ["id", "name", "category", "target_amount", "balance", "is_archived", "created_at"]
        read_only_fields = ["id", "is_archived", "created_at"]

    def get_balance(self, obj) -> int:
        return self.context.get("balances", {}).get(obj.id, 0)

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Name is required.")
        user = self.context["request"].user
        clash = SavingsWallet.objects.filter(user=user, is_archived=False, name__iexact=value)
        if self.instance is not None:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError("You already have a wallet with this name.")
        return value

    def validate_category(self, value):
        return value.strip()

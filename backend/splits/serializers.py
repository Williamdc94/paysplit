from rest_framework import serializers

from .models import Allocation, PayCycle, PayIn


class AllocationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Allocation
        fields = [
            "id",
            "position",
            "rule",
            "destination_type",
            "destination_name",
            "wallet",
            "beneficiary",
            "rule_type",
            "rule_value",
            "requested_amount",
            "amount",
            "status",
            "reference",
            "fee",
            "failure_reason",
            "completed_at",
            "created_at",
        ]
        read_only_fields = fields


class PayInSerializer(serializers.ModelSerializer):
    class Meta:
        model = PayIn
        fields = ["id", "reference", "amount", "fee", "source", "received_at", "counted_in_cycle", "narration"]
        read_only_fields = fields


class PayCycleSerializer(serializers.ModelSerializer):
    class Meta:
        model = PayCycle
        fields = [
            "id",
            "cycle_key",
            "pay_in_amount",
            "status",
            "trigger_source",
            "completed_at",
            "total_allocated",
            "leftover",
            "created_at",
        ]
        read_only_fields = fields


class PayCycleDetailSerializer(PayCycleSerializer):
    allocations = AllocationSerializer(many=True, read_only=True)
    pay_ins = PayInSerializer(many=True, read_only=True)

    class Meta(PayCycleSerializer.Meta):
        fields = PayCycleSerializer.Meta.fields + ["allocations", "pay_ins"]
        read_only_fields = fields

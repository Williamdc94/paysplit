from django.db import transaction
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from core.mixins import OwnedQuerysetMixin
from splits.engine import RuleSpec, compute_split
from splits.services import active_rules_for_split

from .models import SplitRule
from .serializers import PreviewSerializer, ReorderSerializer, SplitRuleSerializer


class SplitRuleViewSet(OwnedQuerysetMixin, viewsets.ModelViewSet):
    queryset = SplitRule.objects.select_related("wallet", "beneficiary")
    serializer_class = SplitRuleSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    @action(detail=False, methods=["post"])
    def preview(self, request):
        """Run the split engine on an amount with the user's active rules. Saves nothing."""
        serializer = PreviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        amount = serializer.validated_data["amount"]
        rules = active_rules_for_split(request.user)
        by_id = {r.id: r for r in rules}
        result = compute_split(
            amount, [RuleSpec(rule_id=r.id, rule_type=r.rule_type, value=r.value, priority=r.priority) for r in rules]
        )
        return Response(
            {
                "pay_in_amount": result.pay_in_amount,
                "total_allocated": result.total_allocated,
                "leftover": result.leftover,
                "allocations": [
                    {
                        "position": line.position,
                        "rule_id": line.rule.rule_id,
                        "destination_type": by_id[line.rule.rule_id].destination_type,
                        "destination_name": by_id[line.rule.rule_id].destination_name,
                        "rule_type": line.rule.rule_type,
                        "value": line.rule.value,
                        "requested_amount": line.requested_amount,
                        "amount": line.amount,
                        "status": str(line.outcome),
                    }
                    for line in result.lines
                ],
            }
        )

    @action(detail=False, methods=["post"])
    def reorder(self, request):
        """Set priorities from an ordered list of ALL the user's rule ids (first = runs first)."""
        serializer = ReorderSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            for priority, rule_id in enumerate(serializer.validated_data["rule_ids"], start=1):
                SplitRule.objects.filter(user=request.user, pk=rule_id).update(priority=priority)
        rules = self.get_queryset()
        return Response(SplitRuleSerializer(rules, many=True, context=self.get_serializer_context()).data)

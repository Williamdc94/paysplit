from rest_framework import status, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.mixins import OwnedQuerysetMixin
from core.permissions import IsKycVerified

from .models import PayCycle
from .serializers import PayCycleDetailSerializer, PayCycleSerializer
from .services import SplitOutcome, cycle_key_for

OUTCOME_MESSAGES = {
    SplitOutcome.ALREADY_COMPLETED: "This month's split has already run.",
    SplitOutcome.NO_PAY_IN: "No salary has been received this month yet, so there is nothing to split.",
    SplitOutcome.NO_ACTIVE_RULES: "You have no active split rules. Add or resume a rule first.",
}


class PayCycleViewSet(OwnedQuerysetMixin, viewsets.ReadOnlyModelViewSet):
    queryset = PayCycle.objects.all()

    def get_queryset(self):
        qs = super().get_queryset()
        if self.action == "retrieve":
            qs = qs.prefetch_related("allocations", "pay_ins")
        return qs

    def get_serializer_class(self):
        return PayCycleDetailSerializer if self.action == "retrieve" else PayCycleSerializer


class SplitNowView(APIView):
    """Manual trigger: same locked service as the webhook and the schedule."""

    permission_classes = [IsAuthenticated, IsKycVerified]

    def post(self, request):
        from payments.orchestration import run_split_and_disburse

        result = run_split_and_disburse(user=request.user, cycle_key=cycle_key_for(), trigger_source="manual")
        if result.outcome != SplitOutcome.COMPLETED:
            return Response({"detail": OUTCOME_MESSAGES[result.outcome], "code": str(result.outcome)},
                            status=status.HTTP_409_CONFLICT)
        cycle = PayCycle.objects.prefetch_related("allocations", "pay_ins").get(pk=result.cycle.pk)
        return Response(PayCycleDetailSerializer(cycle).data)

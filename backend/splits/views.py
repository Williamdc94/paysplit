from django.http import HttpResponse
from rest_framework import status, viewsets
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.mixins import OwnedQuerysetMixin
from core.permissions import IsKycVerified

from . import activity, documents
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


class TransactionPagination:
    MAX_PAGE_SIZE = 100

    @staticmethod
    def page_args(request):
        try:
            page = max(int(request.query_params.get("page", 1)), 1)
            size = min(max(int(request.query_params.get("page_size", 20)), 1), TransactionPagination.MAX_PAGE_SIZE)
        except ValueError:
            page, size = 1, 20
        return page, size


class TransactionListView(APIView):
    """Unified activity feed: pay-ins and allocations (wallet moves and beneficiary transfers)."""

    def get(self, request):
        q = request.query_params
        try:
            date_from = _parse_date(q.get("date_from"))
            date_to = _parse_date(q.get("date_to"))
            rows, total = activity.activity_feed(
                request.user, kind=q.get("kind"), status=q.get("status"), wallet=_parse_uuid(q.get("wallet")),
                beneficiary=_parse_uuid(q.get("beneficiary")), search=(q.get("search") or "").strip()[:100] or None,
                date_from=date_from, date_to=date_to,
            )
        except (activity.FeedFilterError, ValueError) as exc:
            return Response({"detail": str(exc), "code": "invalid_filter"}, status=status.HTTP_400_BAD_REQUEST)
        page, size = TransactionPagination.page_args(request)
        start = (page - 1) * size
        return Response({
            "count": total,
            "page": page,
            "page_size": size,
            "results": [activity.feed_item(r) for r in rows[start:start + size]],
        })


class TransactionDetailView(APIView):
    def get(self, request, item_id):
        detail = activity.transaction_detail(request.user, item_id)
        if detail is None:
            return Response({"detail": "Transaction not found.", "code": "not_found"}, status=status.HTTP_404_NOT_FOUND)
        return Response(detail)


class AnalyticsSummaryView(APIView):
    def get(self, request):
        try:
            months = min(max(int(request.query_params.get("months", 6)), 1), 24)
        except ValueError:
            months = 6
        return Response(activity.analytics_summary(request.user, months))


def _parse_date(text):
    if not text:
        return None
    from datetime import date

    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ValueError("Dates must look like 2026-12-31.") from None


def _parse_uuid(text):
    if not text:
        return None
    import uuid

    try:
        return uuid.UUID(text)
    except ValueError:
        raise ValueError("Invalid id.") from None


def _pdf(content: bytes, filename: str) -> HttpResponse:
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Cache-Control"] = "no-store"  # personal financial data
    return response


class ReceiptPdfView(APIView):
    throttle_scope = "documents"

    def get(self, request, item_id):
        detail = activity.transaction_detail(request.user, item_id)
        if detail is None:
            return Response({"detail": "Transaction not found.", "code": "not_found"}, status=status.HTTP_404_NOT_FOUND)
        return _pdf(documents.receipt_pdf(request.user, detail), f"paysplit-receipt-{detail['reference']}.pdf")


class StatementPdfView(APIView):
    """GET /api/statements/?date_from=YYYY-MM-DD&date_to=YYYY-MM-DD -> PDF statement."""

    throttle_scope = "documents"

    def get(self, request):
        try:
            date_from = _parse_date(request.query_params.get("date_from"))
            date_to = _parse_date(request.query_params.get("date_to"))
            documents.validate_period(date_from, date_to)
        except (documents.StatementError, ValueError) as exc:
            return Response({"detail": str(exc), "code": "invalid_period"}, status=status.HTTP_400_BAD_REQUEST)
        content = documents.statement_pdf(request.user, date_from, date_to)
        return _pdf(content, f"paysplit-statement-{date_from}-to-{date_to}.pdf")

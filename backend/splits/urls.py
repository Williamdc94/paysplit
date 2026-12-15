from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import (
    AnalyticsSummaryView,
    PayCycleViewSet,
    ReceiptPdfView,
    SplitNowView,
    StatementPdfView,
    TransactionDetailView,
    TransactionListView,
)

router = DefaultRouter(trailing_slash=True)
router.include_root_view = False
router.register("cycles", PayCycleViewSet, basename="cycle")

urlpatterns = [
    path("splits/run/", SplitNowView.as_view(), name="split-now"),
    path("transactions/", TransactionListView.as_view(), name="transactions"),
    path("transactions/<str:item_id>/receipt.pdf", ReceiptPdfView.as_view(), name="transaction-receipt-pdf"),
    path("transactions/<str:item_id>/", TransactionDetailView.as_view(), name="transaction-detail"),
    path("statements/", StatementPdfView.as_view(), name="statement-pdf"),
    path("analytics/summary/", AnalyticsSummaryView.as_view(), name="analytics-summary"),
    *router.urls,
]

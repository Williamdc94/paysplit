from rest_framework import status, viewsets
from rest_framework.response import Response

from core.mixins import OwnedQuerysetMixin
from ledger.services import wallet_balances

from .models import SavingsWallet
from .serializers import SavingsWalletSerializer
from .services import archive_wallet


class SavingsWalletViewSet(OwnedQuerysetMixin, viewsets.ModelViewSet):
    queryset = SavingsWallet.objects.all()
    serializer_class = SavingsWalletSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        qs = super().get_queryset()
        if self.action == "list" and self.request.query_params.get("include_archived") != "true":
            qs = qs.filter(is_archived=False)
        if self.action in ("partial_update", "destroy"):
            qs = qs.filter(is_archived=False)
        return qs

    def get_serializer_context(self):
        context = super().get_serializer_context()
        if self.request and self.request.user.is_authenticated:
            context["balances"] = wallet_balances(self.request.user)
        return context

    def destroy(self, request, *args, **kwargs):
        archive_wallet(self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)

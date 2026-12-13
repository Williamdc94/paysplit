from django.db import transaction
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.response import Response

from core.mixins import OwnedQuerysetMixin

from .models import Beneficiary
from .serializers import BeneficiarySerializer


class BeneficiaryViewSet(OwnedQuerysetMixin, viewsets.ModelViewSet):
    queryset = Beneficiary.objects.all()
    serializer_class = BeneficiarySerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        qs = super().get_queryset()
        if self.action in ("list", "partial_update", "destroy"):
            qs = qs.filter(is_archived=False)
        return qs

    def destroy(self, request, *args, **kwargs):
        """Archive (history keeps pointing at it) and pause rules that pay this beneficiary."""
        beneficiary = self.get_object()
        with transaction.atomic():
            beneficiary.rules.update(is_active=False)
            beneficiary.is_archived = True
            beneficiary.archived_at = timezone.now()
            beneficiary.save(update_fields=["is_archived", "archived_at", "updated_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)

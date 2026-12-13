from rest_framework import viewsets

from core.mixins import OwnedQuerysetMixin

from .models import PayCycle
from .serializers import PayCycleDetailSerializer, PayCycleSerializer


class PayCycleViewSet(OwnedQuerysetMixin, viewsets.ReadOnlyModelViewSet):
    queryset = PayCycle.objects.all()

    def get_queryset(self):
        qs = super().get_queryset()
        if self.action == "retrieve":
            qs = qs.prefetch_related("allocations", "pay_ins")
        return qs

    def get_serializer_class(self):
        return PayCycleDetailSerializer if self.action == "retrieve" else PayCycleSerializer

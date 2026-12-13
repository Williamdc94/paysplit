class OwnedQuerysetMixin:
    """Scope every query of a viewset to request.user and stamp the owner on create.

    Another user's object is simply not in the queryset, so it 404s (no existence leak).
    """

    owner_field = "user"

    def get_queryset(self):
        return super().get_queryset().filter(**{self.owner_field: self.request.user})

    def perform_create(self, serializer):
        serializer.save(**{self.owner_field: self.request.user})

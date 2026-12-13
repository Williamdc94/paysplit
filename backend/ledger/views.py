from rest_framework.decorators import api_view
from rest_framework.response import Response

from .services import user_balance_summary


@api_view(["GET"])
def balances(request):
    """The signed-in user's balances in kobo, derived from ledger entries."""
    return Response(user_balance_summary(request.user))

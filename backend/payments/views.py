import hmac
import json
import logging

from django.conf import settings
from django.core.cache import cache
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from core.background import run_in_background

from . import hepaid
from .cron import run_cron
from .models import CollectionAccount, WebhookEvent
from .signature import InvalidSignature, verify_signature
from .webhooks import handle_event

logger = logging.getLogger(__name__)


@csrf_exempt
@require_POST
def hepaid_webhook(request):
    """Verify -> store -> 200 -> process in the background (cron re-drives anything unfinished)."""
    secret = settings.HEPAID_WEBHOOK_SECRET
    if not secret:
        return JsonResponse({"detail": "Webhooks are not enabled."}, status=503)
    raw = request.body
    try:
        verify_signature(secret, request.headers.get("HePaid-Signature", ""), raw)
    except InvalidSignature as exc:
        logger.warning("Rejected HePaid webhook: %s", exc)
        return JsonResponse({"detail": "Invalid signature."}, status=400)
    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError
    except ValueError:
        return JsonResponse({"detail": "Invalid JSON."}, status=400)

    event_id = request.headers.get("HePaid-Event-Id") or payload.get("id")
    if not event_id or (payload.get("id") and str(payload["id"]) != event_id):
        return JsonResponse({"detail": "Missing or inconsistent event id."}, status=400)
    event_type = str(payload.get("type") or request.headers.get("HePaid-Event-Type") or "")[:60]

    event, created = WebhookEvent.objects.get_or_create(
        event_id=event_id[:120], defaults={"event_type": event_type, "payload": payload}
    )
    if event.status in (WebhookEvent.Status.RECEIVED, WebhookEvent.Status.FAILED):
        run_in_background(handle_event, event.event_id)
    return JsonResponse({"received": True, "duplicate": not created})


class CronView(APIView):
    """POST /internal/cron/ with header X-Cron-Secret. Rejects everything if CRON_SECRET is unset."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []

    def post(self, request):
        expected = settings.CRON_SECRET
        given = request.headers.get("X-Cron-Secret", "")
        if not expected or not hmac.compare_digest(expected.encode(), given.encode()):
            return Response({"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN)
        return Response(run_cron())


class ResolveAccountView(APIView):
    """Name enquiry preview, so the user sees the account holder's name before saving a beneficiary.
    Read-only; the beneficiary serializer still re-checks on save."""

    throttle_scope = "name_enquiry"

    def get(self, request):
        from beneficiaries.services import resolve_account

        bank_code = (request.query_params.get("bank_code") or "").strip()
        account_number = (request.query_params.get("account_number") or "").strip()
        if not bank_code or len(bank_code) > 20 or not account_number.isdigit() or len(account_number) != 10:
            return Response({"account_number": ["Enter the 10-digit account number and choose a bank."]},
                            status=status.HTTP_400_BAD_REQUEST)
        result = resolve_account(bank_code, account_number)  # raises 400 / 503 with clear messages
        return Response({"account_name": result["resolved_account_name"],
                         "bank_name": result["bank_name_from_provider"]})


class BanksView(APIView):
    BANKS_CACHE_KEY = "hepaid:banks:NGN"

    def get(self, request):
        banks = cache.get(self.BANKS_CACHE_KEY)
        if banks is None:
            try:
                data = hepaid.get_client().list_banks()
            except hepaid.HePaidError:
                logger.warning("Could not load banks from HePaid")
                return Response({"detail": "Bank list is unavailable right now. Please try again."},
                                status=status.HTTP_503_SERVICE_UNAVAILABLE)
            banks = sorted(
                ({"code": b.get("code"), "name": b.get("name"), "logo_url": b.get("logoUrl")} for b in data or []),
                key=lambda b: (b["name"] or "").lower(),
            )
            cache.set(self.BANKS_CACHE_KEY, banks, 60 * 60 * 24)
        return Response(banks)


class CollectionAccountView(APIView):
    def get(self, request):
        account = CollectionAccount.objects.filter(user=request.user).first()
        if account is None:
            return Response({"detail": "No collection account yet. Complete KYC to get one."},
                            status=status.HTTP_404_NOT_FOUND)
        return Response({
            "status": account.status,
            "currency": account.currency,
            "bank_name": account.bank_name,
            "bank_code": account.bank_code,
            "account_number": account.account_number,
            "account_name": account.account_name,
            "created_at": account.created_at,
        })

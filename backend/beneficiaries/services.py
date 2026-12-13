from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.exceptions import APIException

from payments import hepaid


class NameEnquiryUnavailable(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "We couldn't verify this bank account right now. Please try again in a few minutes."
    default_code = "name_enquiry_unavailable"


def resolve_account(bank_code: str, account_number: str) -> dict:
    """Name enquiry. Returns fields to save on the beneficiary, or raises a user-facing error."""
    try:
        data = hepaid.get_client().resolve_account(bank_code, account_number)
    except hepaid.HePaidRequestError as exc:
        if exc.status in (400, 404, 422) and exc.code not in ("no_gateway_available", "secret_key_required"):
            raise serializers.ValidationError(
                {"account_number": "We couldn't find an account with this number at this bank."}
            ) from exc
        raise NameEnquiryUnavailable() from exc
    except hepaid.HePaidError as exc:
        raise NameEnquiryUnavailable() from exc
    account_name = (data or {}).get("accountName")
    if not account_name:
        raise NameEnquiryUnavailable()
    return {
        "resolved_account_name": account_name[:150],
        "bank_name_from_provider": (data.get("bankName") or "")[:100],
        "verified": True,
        "verified_at": timezone.now(),
    }

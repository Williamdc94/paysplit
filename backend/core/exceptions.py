from rest_framework import status
from rest_framework.exceptions import APIException


class Conflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "The request conflicts with the current state."
    default_code = "conflict"


def api_exception_handler(exc, context):
    """DRF's handler, plus a machine-readable `code` next to every single-message error
    (e.g. {"detail": "...", "code": "email_not_verified"}), so clients can branch on it."""
    from rest_framework.views import exception_handler

    response = exception_handler(exc, context)
    if response is not None and isinstance(response.data, dict) and "detail" in response.data \
            and "code" not in response.data:
        code = getattr(getattr(exc, "detail", None), "code", None) or getattr(exc, "default_code", None)
        if isinstance(code, str):
            response.data["code"] = code
    return response

import logging

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from payments import hepaid
from payments.accounts import CollectionAccountError

from . import dojah, services
from .serializers import BiometricsSerializer, IdentitySerializer, IdNumberSerializer, ProfileSerializer

logger = logging.getLogger(__name__)

PROVIDER_DOWN = "Identity verification is temporarily unavailable. Please try again in a few minutes."


def kyc_state(user):
    kyc = services.get_kyc(user)
    account = getattr(user, "collection_account", None)
    return {
        "kyc_status": user.kyc_status,
        "step": kyc.step,
        "status": kyc.status,
        "date_of_birth": kyc.date_of_birth,
        "id_type": kyc.id_type or None,
        "id_number_masked": kyc.id_number_masked or None,
        "biometric_attempts": kyc.biometric_attempts,
        "failure_reason": kyc.failure_reason or None,
        "verified_at": kyc.verified_at,
        "has_collection_account": account is not None,
    }


def _error(exc, http_status=status.HTTP_400_BAD_REQUEST):
    return Response({"detail": str(exc), "code": getattr(exc, "code", "kyc_failed")}, status=http_status)


class KycStatusView(APIView):
    def get(self, request):
        return Response(kyc_state(request.user))


class KycStepView(APIView):
    throttle_scope = "kyc"


class ProfileView(KycStepView):
    def post(self, request):
        s = ProfileSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            services.save_profile(request.user, **s.validated_data)
        except services.KycError as exc:
            return _error(exc)
        return Response(kyc_state(request.user))


class IdentityView(KycStepView):
    def post(self, request):
        s = IdentitySerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            services.verify_identity(request.user, **s.validated_data)
        except services.KycError as exc:
            return _error(exc)
        except dojah.DojahNotFound:
            return Response({"detail": "We couldn't find a record for that number. Check it and try again.",
                             "code": "identity_not_found"}, status=status.HTTP_400_BAD_REQUEST)
        except dojah.DojahError as exc:
            logger.warning("Dojah identity lookup failed: %s", type(exc).__name__)
            return Response({"detail": PROVIDER_DOWN, "code": "provider_unavailable"},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response(kyc_state(request.user))


class BiometricsView(KycStepView):
    def post(self, request):
        s = BiometricsSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            result = services.verify_biometrics(request.user, **s.validated_data)
        except services.KycError as exc:
            return _error(exc)
        except dojah.DojahError as exc:
            logger.warning("Dojah biometric check failed: %s", type(exc).__name__)
            return Response({"detail": PROVIDER_DOWN, "code": "provider_unavailable"},
                            status=status.HTTP_503_SERVICE_UNAVAILABLE)
        body = {**kyc_state(request.user), "detail": result.message}
        if not result.passed:
            body["code"] = result.code
            return Response(body, status=status.HTTP_400_BAD_REQUEST)
        if result.collection_account_error:
            body["collection_account_error"] = result.collection_account_error
        return Response(body)


class CollectionAccountRetryView(KycStepView):
    def post(self, request):
        s = IdNumberSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        try:
            services.retry_collection_account(request.user, **s.validated_data)
        except services.KycError as exc:
            return _error(exc)
        except (CollectionAccountError, hepaid.HePaidError):
            return Response({"detail": "We couldn't open your collection account yet. Please try again shortly.",
                             "code": "collection_account_failed"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response(kyc_state(request.user))

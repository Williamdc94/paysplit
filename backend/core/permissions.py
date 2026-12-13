from rest_framework.permissions import BasePermission


class IsKycVerified(BasePermission):
    """Money can only be disbursed by users who passed KYC."""

    message = {"detail": "Complete identity verification (KYC) before moving money.", "code": "kyc_required"}

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_kyc_verified)

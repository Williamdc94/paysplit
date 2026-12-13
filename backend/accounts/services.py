import hashlib
import hmac
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken

from .models import EmailOTP, User

logger = logging.getLogger(__name__)


class OTPCooldown(Exception):
    pass


def _hash_code(otp_id, code: str) -> str:
    message = f"{otp_id}:{code}".encode()
    return hmac.new(settings.SECRET_KEY.encode(), message, hashlib.sha256).hexdigest()


def issue_email_otp(user: User) -> bool:
    """Create a fresh verification code (invalidating older ones) and email it.

    Returns True if the email was handed to the mail server. Raises OTPCooldown if a code
    was issued too recently.
    """
    now = timezone.now()
    purpose = EmailOTP.Purpose.VERIFY_EMAIL
    with transaction.atomic():
        # Lock the user row so two concurrent resends cannot both pass the cooldown.
        User.objects.select_for_update().filter(pk=user.pk).first()
        last = user.otps.filter(purpose=purpose).order_by("-created_at").first()
        cooldown = timedelta(seconds=settings.OTP_RESEND_COOLDOWN_SECONDS)
        if last and last.created_at > now - cooldown:
            raise OTPCooldown()
        user.otps.filter(purpose=purpose, consumed_at__isnull=True).update(consumed_at=now)
        code = f"{secrets.randbelow(10**6):06d}"
        otp = EmailOTP(
            user=user,
            purpose=purpose,
            expires_at=now + timedelta(minutes=settings.OTP_TTL_MINUTES),
        )
        otp.code_hash = _hash_code(otp.id, code)
        otp.save()
    return _send_otp_email(user, code)


def _send_otp_email(user: User, code: str) -> bool:
    body = (
        f"Hi {user.first_name or 'there'},\n\n"
        f"Your PaySplit verification code is {code}.\n"
        f"It expires in {settings.OTP_TTL_MINUTES} minutes.\n\n"
        "If you did not create a PaySplit account, you can ignore this email."
    )
    try:
        send_mail("Your PaySplit verification code", body, None, [user.email], fail_silently=False)
        return True
    except Exception:  # noqa: BLE001 - never leak the code or SMTP details to logs/clients
        logger.exception("Failed to send verification email (user_id=%s)", user.pk)
        return False


def verify_email_otp(user: User, code: str) -> bool:
    """Check a code. Wrong codes count as attempts; after OTP_MAX_ATTEMPTS the code is dead."""
    now = timezone.now()
    with transaction.atomic():
        otp = (
            EmailOTP.objects.select_for_update()
            .filter(user=user, purpose=EmailOTP.Purpose.VERIFY_EMAIL, consumed_at__isnull=True)
            .order_by("-created_at")
            .first()
        )
        if otp is None or otp.expires_at <= now or otp.attempts >= settings.OTP_MAX_ATTEMPTS:
            return False
        if not hmac.compare_digest(otp.code_hash, _hash_code(otp.id, code)):
            otp.attempts += 1
            otp.save(update_fields=["attempts", "updated_at"])
            return False
        otp.consumed_at = now
        otp.save(update_fields=["consumed_at", "updated_at"])
        user.email_verified = True
        user.save(update_fields=["email_verified"])
    return True


def tokens_for(user: User) -> dict:
    refresh = RefreshToken.for_user(user)
    return {"refresh": str(refresh), "access": str(refresh.access_token)}


def revoke_all_refresh_tokens(user: User) -> None:
    for token in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=token)

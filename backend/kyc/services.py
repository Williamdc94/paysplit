"""KYC: Profile basics -> BVN/NIN check -> selfie liveness + face match -> verified + HePaid wallet.

The raw BVN/NIN is needed again at the final step (HePaid needs it to open the wallet), so the
client sends it with the selfie; we check it against the stored keyed hash and use it in memory only.
"""

import hashlib
import hmac
import logging
from dataclasses import dataclass
from datetime import date, datetime

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from notifications.models import Notification
from notifications.services import notify
from payments import hepaid
from payments.accounts import CollectionAccountError, ensure_collection_account

from . import dojah
from .models import KycVerification

logger = logging.getLogger(__name__)
Step, Status = KycVerification.Step, KycVerification.Status


class KycError(Exception):
    def __init__(self, message, code="kyc_failed"):
        super().__init__(message)
        self.code = code


def hash_identity(id_type: str, number: str) -> str:
    return hmac.new(settings.SECRET_KEY.encode(), f"{id_type}:{number}".encode(), hashlib.sha256).hexdigest()


def mask_identity(number: str) -> str:
    return f"{number[:3]}{'*' * (len(number) - 5)}{number[-2:]}"


def get_kyc(user) -> KycVerification:
    kyc, _ = KycVerification.objects.get_or_create(user=user)
    return kyc


def _age(dob: date, today: date) -> int:
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


# --- step 1 ---------------------------------------------------------------------------

DOB_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d-%b-%Y", "%d %b %Y", "%d-%B-%Y")


def parse_record_dob(value):
    """Date of birth from an identity record, or None if missing/unreadable."""
    text = str(value or "").strip().split("T")[0].split(" 00:")[0]
    for fmt in DOB_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def save_profile(user, *, first_name, last_name, date_of_birth, phone):
    kyc = get_kyc(user)
    if kyc.status == Status.VERIFIED:
        raise KycError("Your identity is already verified.", "already_verified")
    if _age(date_of_birth, timezone.localdate()) < settings.KYC_MIN_AGE_YEARS:
        raise KycError(f"You must be at least {settings.KYC_MIN_AGE_YEARS} years old.", "underage")
    with transaction.atomic():
        user.first_name, user.last_name, user.phone = first_name, last_name, phone
        if user.kyc_status != User.KycStatus.VERIFIED:
            user.kyc_status = User.KycStatus.PENDING
        user.save(update_fields=["first_name", "last_name", "phone", "kyc_status"])
        kyc.date_of_birth = date_of_birth
        if kyc.step == Step.PROFILE:
            kyc.step = Step.IDENTITY
        kyc.save()
    return kyc


# --- step 2 ---------------------------------------------------------------------------

def _names_match(user, *candidates) -> bool:
    names = {str(c).strip().upper() for c in candidates if c}
    return user.first_name.strip().upper() in names or user.last_name.strip().upper() in names


def verify_identity(user, *, id_type, id_number):
    kyc = get_kyc(user)
    if kyc.status == Status.VERIFIED:
        raise KycError("Your identity is already verified.", "already_verified")
    if kyc.status == Status.FAILED:
        raise KycError("Verification failed too many times. Please contact support.", "kyc_locked")
    if kyc.date_of_birth is None:
        raise KycError("Complete your profile basics first.", "profile_required")

    id_hash = hash_identity(id_type, id_number)
    if KycVerification.objects.filter(id_number_hash=id_hash, status=Status.VERIFIED).exclude(user=user).exists():
        raise KycError("This identity is already linked to another PaySplit account.", "identity_in_use")

    label = "BVN" if id_type == "bvn" else "NIN"
    client = dojah.get_client()
    try:
        entity = client.lookup_bvn(id_number) if id_type == "bvn" else client.lookup_nin(id_number)
    except dojah.DojahNotFound:
        raise KycError(f"Lookup failed: we couldn't find a {label} record for that number. "
                       "Check the number and try again.", "identity_not_found") from None

    # Same checks for BVN and NIN, in sandbox and live: the profile name and date of birth
    # must match the identity record. We never echo the record's details back to the user.
    name_match = _names_match(user, entity.get("first_name"), entity.get("last_name"), entity.get("middle_name"))
    record_dob = parse_record_dob(entity.get("date_of_birth"))
    dob_match = record_dob is not None and record_dob == kyc.date_of_birth

    kyc.id_type, kyc.id_number_masked, kyc.id_number_hash = id_type, mask_identity(id_number), id_hash
    kyc.name_match = name_match
    kyc.provider_reference = str(entity.get("reference_id") or entity.get("reference") or "")[:100]
    if not name_match:
        kyc.failure_reason = f"Name on profile does not match the {label} record."
        kyc.save()
        raise KycError(f"Name mismatch: the name on your profile doesn't match your {label} record. "
                       f"Go back to Profile basics and enter your name exactly as registered for your {label}.",
                       "name_mismatch")
    if not dob_match:
        if record_dob is None:
            logger.warning("KYC: %s record has no readable date of birth (user_id=%s)", label, user.pk)
        kyc.failure_reason = f"Date of birth on profile does not match the {label} record."
        kyc.save()
        raise KycError(f"Date of birth mismatch: the date of birth on your profile doesn't match your "
                       f"{label} record. Go back to Profile basics and correct it.", "dob_mismatch")
    kyc.identity_verified_at = timezone.now()
    kyc.failure_reason = ""
    kyc.step = Step.BIOMETRICS
    kyc.save()
    return kyc


# --- step 3 ---------------------------------------------------------------------------

@dataclass
class BiometricResult:
    kyc: KycVerification
    passed: bool
    message: str
    code: str = ""
    collection_account: object = None
    collection_account_error: str = ""


def verify_biometrics(user, *, id_number, selfie_image) -> BiometricResult:
    kyc = get_kyc(user)
    if kyc.status == Status.VERIFIED:
        raise KycError("Your identity is already verified.", "already_verified")
    if kyc.status == Status.FAILED:
        raise KycError("Verification failed too many times. Please contact support.", "kyc_locked")
    if kyc.step != Step.BIOMETRICS or not kyc.id_number_hash:
        raise KycError("Verify your BVN or NIN first.", "identity_required")
    if not hmac.compare_digest(kyc.id_number_hash, hash_identity(kyc.id_type, id_number)):
        raise KycError("This number doesn't match the one you verified in the previous step.", "identity_changed")

    client = dojah.get_client()
    live = client.liveness(selfie_image)
    face = live.get("face") or {}
    liveness = live.get("liveness") or {}
    probability = float(liveness.get("liveness_probability") or 0)
    live_ok = (bool(liveness.get("liveness_check")) and bool(face.get("face_detected"))
               and not face.get("multiface_detected") and probability >= settings.KYC_LIVENESS_MIN_PROBABILITY)
    kyc.liveness_passed, kyc.liveness_probability = live_ok, probability

    match, confidence = False, None
    if live_ok:
        threshold = settings.KYC_SELFIE_MATCH_THRESHOLD
        if kyc.id_type == "bvn":
            entity = client.verify_bvn_selfie(id_number, selfie_image, threshold)
        else:
            entity = client.verify_nin_selfie(id_number, selfie_image, threshold)
        selfie = entity.get("selfie_verification") or {}
        confidence = selfie.get("confidence_value")
        match = bool(selfie.get("match")) and float(confidence or 0) >= threshold
    kyc.selfie_match, kyc.selfie_confidence = (match if live_ok else None), confidence

    if not (live_ok and match):
        kyc.biometric_attempts += 1
        reason = ("Liveness check failed: we couldn't confirm a live selfie. Use good light, face the "
                  "camera, and make sure you're the only person in the frame." if not live_ok
                  else "Face match failed: your selfie doesn't match the photo on your identity record.")
        kyc.failure_reason = reason
        locked = kyc.biometric_attempts >= settings.KYC_MAX_BIOMETRIC_ATTEMPTS
        with transaction.atomic():
            if locked:
                kyc.status = Status.FAILED
                user.kyc_status = User.KycStatus.FAILED
                user.save(update_fields=["kyc_status"])
            kyc.save()
        if locked:
            notify(user, Notification.Type.KYC_RESULT, "Identity verification failed",
                   "We couldn't verify your identity. Please contact support.", {"status": "failed"})
        left = max(settings.KYC_MAX_BIOMETRIC_ATTEMPTS - kyc.biometric_attempts, 0)
        return BiometricResult(kyc, False, f"{reason} Attempts left: {left}.",
                               "kyc_locked" if locked else ("liveness_failed" if not live_ok else "face_mismatch"))

    with transaction.atomic():
        kyc.status, kyc.step, kyc.verified_at, kyc.failure_reason = Status.VERIFIED, Step.DONE, timezone.now(), ""
        kyc.save()
        user.kyc_status = User.KycStatus.VERIFIED
        user.save(update_fields=["kyc_status"])
    notify(user, Notification.Type.KYC_RESULT, "Identity verified",
           "You're verified. Your PaySplit collection account is being set up.", {"status": "verified"})

    result = BiometricResult(kyc, True, "Identity verified.")
    try:
        result.collection_account = ensure_collection_account(user, id_type=kyc.id_type, id_number=id_number)
    except (CollectionAccountError, hepaid.HePaidError) as exc:
        logger.warning("Collection account creation failed for user %s: %s", user.pk, type(exc).__name__)
        result.collection_account_error = ("Your identity is verified, but we couldn't open your collection "
                                           "account yet. Please try again shortly.")
    return result


def retry_collection_account(user, *, id_number):
    kyc = get_kyc(user)
    if kyc.status != Status.VERIFIED:
        raise KycError("Complete identity verification first.", "kyc_required")
    if not hmac.compare_digest(kyc.id_number_hash, hash_identity(kyc.id_type, id_number)):
        raise KycError("This number doesn't match your verified identity.", "identity_changed")
    return ensure_collection_account(user, id_type=kyc.id_type, id_number=id_number)

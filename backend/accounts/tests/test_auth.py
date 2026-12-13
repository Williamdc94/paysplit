import re
from datetime import timedelta

import pytest
from django.conf import settings
from django.core import mail
from django.utils import timezone

from accounts import services
from accounts.models import EmailOTP, User
from conftest import make_user

pytestmark = pytest.mark.django_db

PASSWORD = "S3cure-pass!word"
REGISTER = {"email": "New.User@Example.com", "password": PASSWORD, "first_name": "New", "last_name": "User"}


def code_from_last_email():
    return re.search(r"\b(\d{6})\b", mail.outbox[-1].body).group(1)


def test_register_creates_unverified_user_and_emails_otp(api):
    r = api.post("/api/auth/register/", REGISTER, format="json")
    assert r.status_code == 201, r.data
    user = User.objects.get(email="new.user@example.com")  # normalised
    assert not user.email_verified
    assert len(mail.outbox) == 1
    code = code_from_last_email()
    otp = EmailOTP.objects.get(user=user)
    assert code not in otp.code_hash  # only a hash is stored
    assert "password" not in r.data


def test_register_rejects_duplicate_and_weak_password(api):
    make_user(email="new.user@example.com")
    assert api.post("/api/auth/register/", REGISTER, format="json").status_code == 400
    weak = {**REGISTER, "email": "x@example.com", "password": "12345678"}
    assert api.post("/api/auth/register/", weak, format="json").status_code == 400


def test_login_blocked_until_email_verified_then_works(api):
    api.post("/api/auth/register/", REGISTER, format="json")
    creds = {"email": "new.user@example.com", "password": PASSWORD}

    r = api.post("/api/auth/login/", creds, format="json")
    assert r.status_code == 403
    assert r.data["detail"].code == "email_not_verified"
    assert "access" not in r.data

    r = api.post("/api/auth/verify-email/", {"email": "NEW.user@example.com", "code": code_from_last_email()},
                 format="json")
    assert r.status_code == 200, r.data
    assert r.data["access"] and r.data["refresh"]
    assert r.data["user"]["email_verified"] is True

    r = api.post("/api/auth/login/", creds, format="json")
    assert r.status_code == 200
    assert r.data["access"]


def test_wrong_password_is_401(api):
    make_user()
    r = api.post("/api/auth/login/", {"email": "ada@example.com", "password": "wrong-password"}, format="json")
    assert r.status_code == 401


def test_wrong_code_rejected_and_code_dies_after_max_attempts():
    user = make_user(verified=False)
    services.issue_email_otp(user)
    good = code_from_last_email()
    bad = "000000" if good != "000000" else "111111"
    for _ in range(settings.OTP_MAX_ATTEMPTS):
        assert services.verify_email_otp(user, bad) is False
    assert services.verify_email_otp(user, good) is False  # locked out even with the right code
    user.refresh_from_db()
    assert not user.email_verified


def test_expired_code_rejected():
    user = make_user(verified=False)
    services.issue_email_otp(user)
    EmailOTP.objects.filter(user=user).update(expires_at=timezone.now() - timedelta(seconds=1))
    assert services.verify_email_otp(user, code_from_last_email()) is False


def test_code_cannot_be_reused():
    user = make_user(verified=False)
    services.issue_email_otp(user)
    code = code_from_last_email()
    assert services.verify_email_otp(user, code) is True
    assert services.verify_email_otp(user, code) is False


def test_resend_invalidates_old_code_and_respects_cooldown():
    user = make_user(verified=False)
    services.issue_email_otp(user)
    old = code_from_last_email()
    with pytest.raises(services.OTPCooldown):
        services.issue_email_otp(user)
    EmailOTP.objects.filter(user=user).update(created_at=timezone.now() - timedelta(minutes=5))
    services.issue_email_otp(user)
    new = code_from_last_email()
    if old != new:
        assert services.verify_email_otp(user, old) is False
    assert services.verify_email_otp(user, new) is True


def test_resend_endpoint_does_not_reveal_whether_account_exists(api):
    make_user(email="real@example.com", verified=False)
    EmailOTP.objects.all().delete()
    a = api.post("/api/auth/resend-otp/", {"email": "real@example.com"}, format="json")
    b = api.post("/api/auth/resend-otp/", {"email": "ghost@example.com"}, format="json")
    assert a.status_code == b.status_code == 200
    assert a.data == b.data
    assert len(mail.outbox) == 1


def test_verify_endpoint_generic_error_for_unknown_email(api):
    r = api.post("/api/auth/verify-email/", {"email": "ghost@example.com", "code": "123456"}, format="json")
    assert r.status_code == 400
    assert r.data["code"] == "invalid_code"


def test_otp_endpoint_is_throttled(api):
    for _ in range(5):
        api.post("/api/auth/verify-email/", {"email": "a@example.com", "code": "123456"}, format="json")
    r = api.post("/api/auth/verify-email/", {"email": "a@example.com", "code": "123456"}, format="json")
    assert r.status_code == 429


def test_me_get_and_patch_cannot_escalate(auth_api, user):
    r = auth_api.get("/api/auth/me/")
    assert r.status_code == 200
    assert r.data["email"] == user.email
    r = auth_api.patch(
        "/api/auth/me/",
        {"first_name": "Adaeze", "pay_day": 25, "kyc_status": "verified", "email_verified": False,
         "email": "evil@example.com"},
        format="json",
    )
    assert r.status_code == 200
    user.refresh_from_db()
    assert user.first_name == "Adaeze" and user.pay_day == 25
    assert user.kyc_status == "unverified" and user.email_verified and user.email == "ada@example.com"


def test_me_rejects_invalid_pay_day(auth_api):
    assert auth_api.patch("/api/auth/me/", {"pay_day": 32}, format="json").status_code == 400


def test_me_requires_auth(api):
    assert api.get("/api/auth/me/").status_code == 401


def _login(api):
    return api.post("/api/auth/login/", {"email": "ada@example.com", "password": PASSWORD}, format="json").data


def test_refresh_rotates_and_logout_blacklists(api, user):
    tokens = _login(api)
    r = api.post("/api/auth/token/refresh/", {"refresh": tokens["refresh"]}, format="json")
    assert r.status_code == 200
    new_refresh = r.data["refresh"]
    # old refresh token is blacklisted after rotation
    assert api.post("/api/auth/token/refresh/", {"refresh": tokens["refresh"]}, format="json").status_code == 401

    api.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}")
    assert api.post("/api/auth/logout/", {"refresh": new_refresh}, format="json").status_code == 200
    assert api.post("/api/auth/token/refresh/", {"refresh": new_refresh}, format="json").status_code == 401


def test_cannot_logout_someone_elses_token(api, user, other_user, client_for):
    tokens = _login(api)
    r = client_for(other_user).post("/api/auth/logout/", {"refresh": tokens["refresh"]}, format="json")
    assert r.status_code == 400
    assert api.post("/api/auth/token/refresh/", {"refresh": tokens["refresh"]}, format="json").status_code == 200


def test_change_password_revokes_refresh_tokens(api, user, client_for):
    tokens = _login(api)
    c = client_for(user)
    r = c.post("/api/auth/change-password/", {"current_password": "wrong", "new_password": "An0ther-g00d-pass"},
               format="json")
    assert r.status_code == 400
    r = c.post("/api/auth/change-password/", {"current_password": PASSWORD, "new_password": "An0ther-g00d-pass"},
               format="json")
    assert r.status_code == 200
    assert api.post("/api/auth/token/refresh/", {"refresh": tokens["refresh"]}, format="json").status_code == 401
    user.refresh_from_db()
    assert user.check_password("An0ther-g00d-pass")

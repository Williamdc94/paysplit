from datetime import date
import base64

import pytest

from accounts.models import User
from conftest import make_user
from kyc.dojah import DojahUnavailable
from kyc.models import KycVerification
from notifications.models import Notification
from payments.hepaid import HePaidUnavailable
from payments.models import CollectionAccount

pytestmark = pytest.mark.django_db

BVN = "22222222222"
NIN = "70123456789"
SELFIE = base64.b64encode(b"\xff\xd8\xff\xe0" + b"\x00" * 3000).decode()
PROFILE = {"first_name": "Ada", "last_name": "Obi", "date_of_birth": "1995-04-12", "phone": "08012345678"}


def run_profile(c, **over):
    return c.post("/api/kyc/profile/", {**PROFILE, **over}, format="json")


def run_identity(c, id_type="bvn", number=BVN):
    return c.post("/api/kyc/identity/", {"id_type": id_type, "id_number": number}, format="json")


def run_biometrics(c, number=BVN, selfie=SELFIE):
    return c.post("/api/kyc/biometrics/", {"id_number": number, "selfie_image": selfie}, format="json")


@pytest.mark.parametrize("id_type, number", [("bvn", BVN), ("nin", NIN)])
def test_full_kyc_flow_verifies_and_opens_collection_account(auth_api, user, fake_hepaid, id_type, number):
    assert auth_api.get("/api/kyc/").data["step"] == "profile"
    assert run_profile(auth_api).status_code == 200
    r = run_identity(auth_api, id_type, number)
    assert r.status_code == 200, r.data
    assert r.data["step"] == "biometrics"
    assert r.data["id_number_masked"] == f"{number[:3]}******{number[-2:]}"

    r = run_biometrics(auth_api, number)
    assert r.status_code == 200, r.data
    assert r.data["kyc_status"] == "verified" and r.data["has_collection_account"] is True
    user.refresh_from_db()
    assert user.is_kyc_verified

    account = CollectionAccount.objects.get(user=user)
    assert account.status == "Active" and account.account_number == "7000000001"
    (_, call), = [c for c in fake_hepaid.calls if c[0] == "create_wallet"]
    assert call["identity_type"] == ("Bvn" if id_type == "bvn" else "Nin")
    assert call["identity_number"] == number  # used in memory for HePaid...

    r = auth_api.get("/api/collection-account/")
    assert r.status_code == 200 and r.data["account_number"] == "7000000001"
    assert Notification.objects.filter(user=user, type="kyc_result").exists()


def test_raw_identity_number_and_selfie_are_never_stored(auth_api, user):
    run_profile(auth_api)
    run_identity(auth_api)
    run_biometrics(auth_api)
    kyc = KycVerification.objects.get(user=user)
    for field in KycVerification._meta.fields:
        value = str(getattr(kyc, field.attname))
        assert BVN not in value, field.name
        assert SELFIE[:50] not in value, field.name
    assert kyc.id_number_masked == "222******22"


def test_steps_must_be_done_in_order(auth_api):
    assert run_identity(auth_api).data["code"] == "profile_required"
    run_profile(auth_api)
    assert run_biometrics(auth_api).data["code"] == "identity_required"


def test_biometrics_number_must_match_verified_identity(auth_api):
    run_profile(auth_api)
    run_identity(auth_api)
    r = run_biometrics(auth_api, number="22222222223")
    assert r.status_code == 400 and r.data["code"] == "identity_changed"


def test_name_mismatch_blocks_identity_step(auth_api, fake_dojah):
    fake_dojah.record_first_name, fake_dojah.record_last_name = "JOHN", "MUSA"
    run_profile(auth_api)
    r = run_identity(auth_api)
    assert r.status_code == 400 and r.data["code"] == "name_mismatch"


def test_dob_mismatch_blocks_identity_step(auth_api, fake_dojah, user):
    fake_dojah.record_dob = "1990-01-01"
    run_profile(auth_api)
    r = run_identity(auth_api)
    assert r.status_code == 400 and r.data["code"] == "dob_mismatch"
    assert r.data["detail"].startswith("Date of birth mismatch")
    assert "1990" not in r.data["detail"]  # never echo the record's details


def test_record_without_readable_dob_fails_closed(auth_api, fake_dojah):
    fake_dojah.record_dob = ""
    run_profile(auth_api)
    r = run_identity(auth_api)
    assert r.status_code == 400 and r.data["code"] == "dob_mismatch"


@pytest.mark.parametrize("id_type, number, last_name, dob", [
    ("bvn", "22222222222", "Adamu", "2000-05-01"),   # Dojah sandbox BVN record: John Doe Adamu
    ("nin", "70123456789", "Musa", "1982-01-01"),    # Dojah sandbox NIN record: John Doe Musa
])
def test_sandbox_test_identities_pass_honestly(auth_api, fake_dojah, id_type, number, last_name, dob):
    fake_dojah.record_first_name, fake_dojah.record_last_name, fake_dojah.record_dob = "JOHN", last_name.upper(), dob
    r = auth_api.post("/api/kyc/profile/", {**PROFILE, "first_name": "John", "last_name": last_name, "date_of_birth": dob}, format="json")
    assert r.status_code == 200, r.data
    r = auth_api.post("/api/kyc/identity/", {"id_type": id_type, "id_number": number}, format="json")
    assert r.status_code == 200, r.data
    assert fake_dojah.calls[-1][0] == ("lookup_bvn" if id_type == "bvn" else "lookup_nin")


def test_name_mismatch_message_names_the_failed_part(auth_api, fake_dojah):
    fake_dojah.record_first_name, fake_dojah.record_last_name = "JOHN", "MUSA"
    run_profile(auth_api)
    r = run_identity(auth_api)
    assert r.data["detail"].startswith("Name mismatch") and "MUSA" not in r.data["detail"].upper()


@pytest.mark.parametrize("value, expected", [
    ("2000-05-01", date(2000, 5, 1)), ("01-05-2000", date(2000, 5, 1)), ("01-May-2000", date(2000, 5, 1)),
    ("2000-05-01T00:00:00.000Z", date(2000, 5, 1)), ("", None), (None, None), ("not a date", None),
])
def test_parse_record_dob(value, expected):
    from kyc.services import parse_record_dob
    assert parse_record_dob(value) == expected


def test_unknown_identity_number(auth_api, fake_dojah):
    fake_dojah.not_found.add(BVN)
    run_profile(auth_api)
    r = run_identity(auth_api)
    assert r.status_code == 400 and r.data["code"] == "identity_not_found"


def test_provider_down_is_503_not_a_failure(auth_api, fake_dojah, user):
    fake_dojah.fail["lookup_bvn"] = [DojahUnavailable("timeout")]
    run_profile(auth_api)
    r = run_identity(auth_api)
    assert r.status_code == 503
    user.refresh_from_db()
    assert user.kyc_status == "pending"


@pytest.mark.parametrize("setting, value, code", [
    ("liveness_check", False, "liveness_failed"),
    ("multiface", True, "liveness_failed"),
    ("liveness_probability", 40, "liveness_failed"),
    ("selfie_match", False, "face_mismatch"),
    ("selfie_confidence", 80, "face_mismatch"),
])
def test_failed_biometrics(auth_api, fake_dojah, user, setting, value, code):
    setattr(fake_dojah, setting, value)
    run_profile(auth_api)
    run_identity(auth_api)
    r = run_biometrics(auth_api)
    assert r.status_code == 400 and r.data["code"] == code
    user.refresh_from_db()
    assert not user.is_kyc_verified
    assert not CollectionAccount.objects.exists()


def test_too_many_biometric_failures_lock_kyc(auth_api, fake_dojah, user, settings):
    from django.core.cache import cache

    fake_dojah.selfie_match = False
    run_profile(auth_api)
    run_identity(auth_api)
    for _ in range(settings.KYC_MAX_BIOMETRIC_ATTEMPTS - 1):
        cache.clear()  # step past the per-minute throttle; this test is about the attempt limit
        assert run_biometrics(auth_api).data["code"] == "face_mismatch"
    cache.clear()
    assert run_biometrics(auth_api).data["code"] == "kyc_locked"
    cache.clear()
    user.refresh_from_db()
    assert user.kyc_status == "failed"
    fake_dojah.selfie_match = True
    assert run_biometrics(auth_api).data["code"] == "kyc_locked"


def test_one_identity_cannot_verify_two_accounts(auth_api, client_for):
    run_profile(auth_api)
    run_identity(auth_api)
    run_biometrics(auth_api)
    other = client_for(make_user(email="twin@example.com"))
    run_profile(other)
    r = run_identity(other)
    assert r.status_code == 400 and r.data["code"] == "identity_in_use"


def test_underage_rejected(auth_api):
    r = run_profile(auth_api, date_of_birth="2015-01-01")
    assert r.status_code == 400 and r.data["code"] == "underage"


@pytest.mark.parametrize("selfie", ["not-base64!!", base64.b64encode(b"GIF89a" + b"0" * 3000).decode(),
                                    base64.b64encode(b"\xff\xd8\xff").decode()])
def test_bad_selfie_input_rejected(auth_api, selfie):
    run_profile(auth_api)
    run_identity(auth_api)
    assert run_biometrics(auth_api, selfie=selfie).status_code == 400


def test_data_url_prefix_is_accepted(auth_api):
    run_profile(auth_api)
    run_identity(auth_api)
    assert run_biometrics(auth_api, selfie=f"data:image/jpeg;base64,{SELFIE}").status_code == 200


def test_wallet_creation_failure_keeps_kyc_and_can_be_retried(auth_api, user, fake_hepaid):
    fake_hepaid.fail["create_wallet"] = [HePaidUnavailable("down")]
    run_profile(auth_api)
    run_identity(auth_api)
    r = run_biometrics(auth_api)
    assert r.status_code == 200 and r.data["kyc_status"] == "verified"
    assert r.data["has_collection_account"] is False and "collection_account_error" in r.data

    r = auth_api.post("/api/kyc/collection-account/", {"id_number": BVN}, format="json")
    assert r.status_code == 200 and r.data["has_collection_account"] is True
    assert CollectionAccount.objects.filter(user=user).count() == 1


def test_existing_hepaid_wallet_is_recovered_not_duplicated(auth_api, user, fake_hepaid):
    ref = f"psw-{user.id.hex}"
    fake_hepaid.wallets[ref] = {"id": "w1", "reference": ref, "status": "Active", "currency": "NGN",
                                "fundingAccount": {"accounts": [{"bankName": "Wema Bank", "bankCode": "035",
                                                                 "accountNumber": "7000000099",
                                                                 "accountName": "Ada Obi"}]}}
    run_profile(auth_api)
    run_identity(auth_api)
    run_biometrics(auth_api)
    assert CollectionAccount.objects.get(user=user).account_number == "7000000099"


def test_kyc_endpoints_are_throttled(auth_api):
    for _ in range(5):
        run_profile(auth_api)
    assert run_profile(auth_api).status_code == 429


def test_kyc_requires_auth(api):
    assert api.get("/api/kyc/").status_code == 401
    assert api.post("/api/kyc/profile/", PROFILE, format="json").status_code == 401


def test_user_kyc_status_cannot_be_set_via_profile(auth_api, user):
    auth_api.patch("/api/auth/me/", {"kyc_status": "verified"}, format="json")
    user.refresh_from_db()
    assert user.kyc_status == User.KycStatus.UNVERIFIED

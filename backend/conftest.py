import json
import time

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from accounts.models import User
from beneficiaries.models import Beneficiary
from kyc.tests.fakes import FakeDojah
from payments.models import CollectionAccount
from payments.signature import compute_signature
from payments.tests.fakes import FakeHePaid
from rules.models import SplitRule
from wallets.models import SavingsWallet

NAIRA = 100  # kobo per naira
WEBHOOK_SECRET = "whsec_test_secret"


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def fake_hepaid(monkeypatch):
    """Every test gets an in-memory HePaid: no test can ever call the real API."""
    fake = FakeHePaid()
    monkeypatch.setattr("payments.hepaid.get_client", lambda: fake)
    return fake


@pytest.fixture(autouse=True)
def fake_dojah(monkeypatch):
    fake = FakeDojah()
    monkeypatch.setattr("kyc.dojah.get_client", lambda: fake)
    return fake


@pytest.fixture
def webhook_secret(settings):
    settings.HEPAID_WEBHOOK_SECRET = WEBHOOK_SECRET
    return WEBHOOK_SECRET


@pytest.fixture
def post_webhook(api, webhook_secret):
    """POST a signed HePaid webhook exactly as HePaid would."""

    def _post(payload, *, event_id=None, secret=None, timestamp=None, signature=None):
        event_id = event_id or payload["id"]
        raw = json.dumps(payload).encode()
        t = int(time.time()) if timestamp is None else timestamp
        sig = signature or f"t={t},v1={compute_signature(secret or webhook_secret, t, raw)}"
        return api.generic("POST", "/webhooks/hepaid/", raw, content_type="application/json",
                           HTTP_HEPAID_SIGNATURE=sig, HTTP_HEPAID_EVENT_ID=event_id,
                           HTTP_HEPAID_EVENT_TYPE=payload.get("type", ""))

    return _post


@pytest.fixture
def verified_user(user, fake_hepaid):
    """A KYC-verified user with an Active HePaid wallet."""
    user.kyc_status = User.KycStatus.VERIFIED
    user.save(update_fields=["kyc_status"])
    reference = f"psw-{user.id.hex}"
    fake_hepaid.wallets[reference] = {"id": "w-1", "reference": reference, "status": "Active", "currency": "NGN"}
    CollectionAccount.objects.create(user=user, reference=reference, status="Active", bank_name="Wema Bank",
                                     bank_code="035", account_number="7000000001", account_name="Ada Obi")
    return user


def make_user(email="ada@example.com", password="S3cure-pass!word", verified=True, **extra):
    return User.objects.create_user(
        email=email, password=password, first_name="Ada", last_name="Obi", email_verified=verified, **extra
    )


@pytest.fixture
def user(db):
    return make_user()


@pytest.fixture
def other_user(db):
    return make_user(email="intruder@example.com")


@pytest.fixture
def api():
    return APIClient()


@pytest.fixture
def client_for():
    def _make(u):
        c = APIClient()
        c.force_authenticate(u)
        return c

    return _make


@pytest.fixture
def auth_api(user, client_for):
    return client_for(user)


@pytest.fixture
def make_wallet():
    def _make(owner, name="Emergency", **extra):
        return SavingsWallet.objects.create(user=owner, name=name, **extra)

    return _make


@pytest.fixture
def make_beneficiary():
    counter = {"n": 0}

    def _make(owner, name="Mum", **extra):
        counter["n"] += 1
        defaults = dict(bank_code="058", bank_name="GTBank", account_number=f"{counter['n']:010d}",
                        resolved_account_name=f"{name.upper()} TEST", verified=True)
        defaults.update(extra)
        return Beneficiary.objects.create(user=owner, name=name, **defaults)

    return _make


@pytest.fixture
def example_setup(user, make_wallet, make_beneficiary):
    """The CLAUDE.md example: 10% Emergency, 100k Mum, 50k brother, 200k savings."""
    emergency = make_wallet(user, "Emergency")
    savings = make_wallet(user, "House fund")
    mum = make_beneficiary(user, "Mum")
    brother = make_beneficiary(user, "Brother")
    rules = [
        SplitRule.objects.create(user=user, wallet=emergency, rule_type="percent", value=1000, priority=1),
        SplitRule.objects.create(user=user, beneficiary=mum, rule_type="fixed", value=100_000 * NAIRA, priority=2),
        SplitRule.objects.create(user=user, beneficiary=brother, rule_type="fixed", value=50_000 * NAIRA, priority=3),
        SplitRule.objects.create(user=user, wallet=savings, rule_type="fixed", value=200_000 * NAIRA, priority=4),
    ]
    return {"user": user, "emergency": emergency, "savings": savings, "mum": mum, "brother": brother, "rules": rules}

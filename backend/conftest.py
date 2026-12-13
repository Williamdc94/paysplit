import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from accounts.models import User
from beneficiaries.models import Beneficiary
from rules.models import SplitRule
from wallets.models import SavingsWallet

NAIRA = 100  # kobo per naira


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    cache.clear()
    yield
    cache.clear()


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
        defaults = dict(bank_code="058", bank_name="GTBank", account_number=f"{counter['n']:010d}")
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

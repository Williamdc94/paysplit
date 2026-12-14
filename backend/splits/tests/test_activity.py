"""Activity feed, receipt detail, analytics summary and the salary profile fields."""

from datetime import date

import pytest
from django.utils import timezone

from conftest import NAIRA, make_user
from payments.cron import run_cron
from splits.activity import next_split_date
from splits.models import PayCycle

pytestmark = pytest.mark.django_db


@pytest.fixture
def paid(example_setup, verified_user, fake_hepaid):
    """A ₦600,000 salary arrives and is split (the CLAUDE.md example)."""
    ref = verified_user.collection_account.reference
    fake_hepaid.add_statement_entry(ref, reference="va-dec-salary", amount=600_000 * NAIRA, fee=0,
                                    created_at=timezone.now().isoformat())
    run_cron()
    return example_setup


def test_feed_lists_pay_in_and_every_allocation_with_signed_amounts(paid, auth_api):
    r = auth_api.get("/api/transactions/")
    assert r.status_code == 200
    assert r.data["count"] == 5
    kinds = [i["kind"] for i in r.data["results"]]
    assert kinds.count("pay_in") == 1 and kinds.count("wallet") == 2 and kinds.count("beneficiary") == 2
    pay_in = next(i for i in r.data["results"] if i["kind"] == "pay_in")
    assert pay_in["signed_amount"] == 600_000 * NAIRA and pay_in["id"].startswith("payin_")
    outs = [i for i in r.data["results"] if i["direction"] == "out"]
    assert sum(i["signed_amount"] for i in outs) == -410_000 * NAIRA
    times = [i["occurred_at"] for i in r.data["results"]]
    assert times == sorted(times, reverse=True)


@pytest.mark.parametrize("query, expected", [
    ("kind=pay_in", 1), ("kind=wallet", 2), ("kind=beneficiary", 2), ("kind=out", 4),
    ("status=success", 3), ("status=pending", 2), ("status=failed", 0), ("search=mum", 1),
])
def test_feed_filters(paid, auth_api, query, expected):
    r = auth_api.get(f"/api/transactions/?{query}")
    assert r.status_code == 200 and r.data["count"] == expected == len(r.data["results"])


def test_feed_filters_by_wallet_and_paginates(paid, auth_api):
    r = auth_api.get(f"/api/transactions/?wallet={paid['emergency'].id}")
    assert r.data["count"] == 1 and r.data["results"][0]["amount"] == 60_000 * NAIRA
    page = auth_api.get("/api/transactions/?page=2&page_size=2")
    assert page.data["count"] == 5 and len(page.data["results"]) == 2


def test_feed_rejects_bad_filters(auth_api):
    assert auth_api.get("/api/transactions/?kind=nope").status_code == 400
    assert auth_api.get("/api/transactions/?date_from=31-12-2026").status_code == 400
    assert auth_api.get("/api/transactions/?wallet=not-a-uuid").status_code == 400


def test_other_users_see_nothing(paid, client_for):
    other = client_for(make_user(email="eve@example.com"))
    assert other.get("/api/transactions/").data["count"] == 0
    item = paid["user"].pay_ins.first()
    assert other.get(f"/api/transactions/payin_{item.id.hex}/").status_code == 404


def test_receipt_for_a_beneficiary_transfer_masks_the_account(paid, auth_api):
    feed = auth_api.get("/api/transactions/?kind=beneficiary&search=mum").data["results"]
    r = auth_api.get(f"/api/transactions/{feed[0]['id']}/")
    assert r.status_code == 200
    assert r.data["amount"] == 100_000 * NAIRA and r.data["rule"]["type"] == "fixed"
    assert r.data["destination"]["account_number"].startswith("******")
    assert r.data["cycle_pay_in_amount"] == 600_000 * NAIRA


def test_receipt_for_a_pay_in(paid, auth_api):
    item = paid["user"].pay_ins.first()
    r = auth_api.get(f"/api/transactions/payin_{item.id.hex}/")
    assert r.data["kind"] == "pay_in" and r.data["gross_amount"] == 600_000 * NAIRA
    assert auth_api.get("/api/transactions/garbage/").status_code == 404


def test_analytics_summary_matches_the_split(paid, auth_api):
    r = auth_api.get("/api/analytics/summary/?months=3")
    assert len(r.data["months"]) == 3
    current = r.data["months"][-1]
    assert current["pay_ins"] == 600_000 * NAIRA
    assert current["to_wallets"] == 260_000 * NAIRA
    assert current["to_beneficiaries"] == 150_000 * NAIRA
    assert r.data["current_cycle"]["leftover"] == 190_000 * NAIRA
    assert {d["destination_name"] for d in r.data["current_cycle"]["by_destination"]} >= {"Mum", "Brother"}


def test_next_split_date(user):
    assert next_split_date(user, date(2026, 12, 14)) is None
    user.pay_day = 31
    assert next_split_date(user, date(2027, 2, 10)) == date(2027, 2, 28)  # clamped to month end
    user.pay_day = 5
    assert next_split_date(user, date(2026, 12, 14)) == date(2026, 12, 14)  # due: this month not split yet
    user.save()
    PayCycle.objects.create(user=user, cycle_key="2026-12", status="completed")
    assert next_split_date(user, date(2026, 12, 14)) == date(2027, 1, 5)


def test_salary_profile_fields(auth_api):
    r = auth_api.patch("/api/auth/me/", {"employer": "  Talent Nation ", "expected_salary": 850_000 * NAIRA}, format="json")
    assert r.status_code == 200 and r.data["employer"] == "Talent Nation"
    assert auth_api.patch("/api/auth/me/", {"expected_salary": -5}, format="json").status_code == 400

"""CRUD for wallets, beneficiaries, rules + the preview endpoint."""

import pytest

from conftest import NAIRA
from ledger import services as ledger
from ledger.models import AccountKind
from rules.models import SplitRule
from splits.services import record_pay_in, run_split_for_cycle

pytestmark = pytest.mark.django_db


# --- wallets ----------------------------------------------------------------

def test_wallet_crud(auth_api):
    r = auth_api.post("/api/wallets/", {"name": " Emergency ", "category": "Safety", "target_amount": 500_000_00},
                      format="json")
    assert r.status_code == 201, r.data
    wid = r.data["id"]
    assert r.data["name"] == "Emergency" and r.data["balance"] == 0

    assert auth_api.post("/api/wallets/", {"name": "emergency"}, format="json").status_code == 400  # dup name
    assert auth_api.patch(f"/api/wallets/{wid}/", {"target_amount": 0}, format="json").status_code == 400
    assert auth_api.patch(f"/api/wallets/{wid}/", {"name": "Rainy day"}, format="json").data["name"] == "Rainy day"
    assert [w["id"] for w in auth_api.get("/api/wallets/").data["results"]] == [wid]

    assert auth_api.delete(f"/api/wallets/{wid}/").status_code == 204
    assert auth_api.get("/api/wallets/").data["results"] == []


def test_wallet_with_money_cannot_be_deleted_and_shows_balance(auth_api, user, make_wallet):
    wallet = make_wallet(user)
    SplitRule.objects.create(user=user, wallet=wallet, rule_type="percent", value=10_000)
    record_pay_in(user=user, amount=1000 * NAIRA, reference="p1")
    from splits.services import cycle_key_for
    run_split_for_cycle(user=user, cycle_key=cycle_key_for(), trigger_source="manual")

    assert auth_api.get(f"/api/wallets/{wallet.id}/").data["balance"] == 1000 * NAIRA
    assert auth_api.delete(f"/api/wallets/{wallet.id}/").status_code == 409


def test_deleting_wallet_pauses_its_rules(auth_api, user, make_wallet):
    wallet = make_wallet(user)
    rule = SplitRule.objects.create(user=user, wallet=wallet, rule_type="percent", value=1000)
    auth_api.delete(f"/api/wallets/{wallet.id}/")
    rule.refresh_from_db()
    assert not rule.is_active
    r = auth_api.patch(f"/api/rules/{rule.id}/", {"is_active": True}, format="json")
    assert r.status_code == 400  # cannot reactivate a rule pointing at a deleted wallet


# --- beneficiaries ----------------------------------------------------------------

BEN = {"name": "Mum", "bank_code": "058", "bank_name": "GTBank", "account_number": "0123456789"}


def test_beneficiary_crud_and_validation(auth_api):
    r = auth_api.post("/api/beneficiaries/", BEN, format="json")
    assert r.status_code == 201, r.data
    # name enquiry ran: verified, with the bank's account name
    assert r.data["verified"] is True
    assert r.data["resolved_account_name"] == "TEST ACCOUNT 6789"
    bid = r.data["id"]

    assert auth_api.post("/api/beneficiaries/", BEN, format="json").status_code == 400  # duplicate account
    assert auth_api.post("/api/beneficiaries/", {**BEN, "account_number": "12345"}, format="json").status_code == 400
    assert auth_api.post("/api/beneficiaries/", {**BEN, "account_number": "abcdefghij"},
                         format="json").status_code == 400

    # Label can change; bank details cannot.
    assert auth_api.patch(f"/api/beneficiaries/{bid}/", {"name": "Mummy"}, format="json").status_code == 200
    assert auth_api.patch(f"/api/beneficiaries/{bid}/", {"account_number": "9999999999"},
                          format="json").status_code == 400
    # Clients cannot change the verification result or the resolved name.
    auth_api.patch(f"/api/beneficiaries/{bid}/", {"verified": False, "resolved_account_name": "X"}, format="json")
    got = auth_api.get(f"/api/beneficiaries/{bid}/").data
    assert got["verified"] is True and got["resolved_account_name"] == "TEST ACCOUNT 6789"

    assert auth_api.delete(f"/api/beneficiaries/{bid}/").status_code == 204
    assert auth_api.get("/api/beneficiaries/").data["results"] == []


# --- rules ----------------------------------------------------------------

def test_rule_crud_and_default_priority(auth_api, user, make_wallet, make_beneficiary):
    w, b = make_wallet(user), make_beneficiary(user)
    r1 = auth_api.post("/api/rules/", {"wallet": str(w.id), "rule_type": "percent", "value": 1000}, format="json")
    assert r1.status_code == 201, r1.data
    assert r1.data["destination_type"] == "wallet" and r1.data["priority"] == 1
    r2 = auth_api.post("/api/rules/", {"beneficiary": str(b.id), "rule_type": "fixed", "value": 100_000 * NAIRA},
                       format="json")
    assert r2.status_code == 201 and r2.data["priority"] == 2

    # switch rule 1 to the beneficiary: the wallet is cleared automatically
    r = auth_api.patch(f"/api/rules/{r1.data['id']}/", {"beneficiary": str(b.id)}, format="json")
    assert r.status_code == 200 and r.data["wallet"] is None and r.data["destination_type"] == "beneficiary"

    assert auth_api.patch(f"/api/rules/{r1.data['id']}/", {"is_active": False}, format="json").data["is_active"] is False
    assert auth_api.delete(f"/api/rules/{r1.data['id']}/").status_code == 204
    assert len(auth_api.get("/api/rules/").data["results"]) == 1


@pytest.mark.parametrize(
    "payload, with_wallet",
    [
        ({"rule_type": "percent", "value": 1000}, False),  # no destination
        ({"rule_type": "percent", "value": 10_001}, True),  # > 100%
        ({"rule_type": "percent", "value": 0}, True),
        ({"rule_type": "fixed", "value": 50}, True),  # below 1 naira
        ({"rule_type": "fixed", "value": 12.5}, True),
        ({"rule_type": "bogus", "value": 100}, True),
    ],
)
def test_rule_validation(auth_api, user, make_wallet, payload, with_wallet):
    body = dict(payload)
    if with_wallet:
        body["wallet"] = str(make_wallet(user).id)
    assert auth_api.post("/api/rules/", body, format="json").status_code == 400


def test_rule_with_both_destinations_rejected(auth_api, user, make_wallet, make_beneficiary):
    body = {"wallet": str(make_wallet(user).id), "beneficiary": str(make_beneficiary(user).id),
            "rule_type": "fixed", "value": 1000}
    assert auth_api.post("/api/rules/", body, format="json").status_code == 400


def test_active_percentages_cannot_exceed_100(auth_api, user, make_wallet):
    w = make_wallet(user)
    ok = auth_api.post("/api/rules/", {"wallet": str(w.id), "rule_type": "percent", "value": 7000}, format="json")
    assert ok.status_code == 201
    too_much = {"wallet": str(w.id), "rule_type": "percent", "value": 3001}
    assert auth_api.post("/api/rules/", too_much, format="json").status_code == 400
    paused = {**too_much, "is_active": False}
    assert auth_api.post("/api/rules/", paused, format="json").status_code == 201  # paused rules don't count


def test_reorder(auth_api, example_setup):
    ids = [str(r.id) for r in reversed(example_setup["rules"])]
    r = auth_api.post("/api/rules/reorder/", {"rule_ids": ids}, format="json")
    assert r.status_code == 200
    assert [x["id"] for x in r.data] == ids
    assert auth_api.post("/api/rules/reorder/", {"rule_ids": ids[:2]}, format="json").status_code == 400


def test_preview_600k_example_saves_nothing(auth_api, example_setup):
    r = auth_api.post("/api/rules/preview/", {"amount": 600_000 * NAIRA}, format="json")
    assert r.status_code == 200, r.data
    assert [a["amount"] for a in r.data["allocations"]] == [60_000 * NAIRA, 100_000 * NAIRA, 50_000 * NAIRA,
                                                            200_000 * NAIRA]
    assert [a["destination_name"] for a in r.data["allocations"]] == ["Emergency", "Mum", "Brother", "House fund"]
    assert r.data["total_allocated"] == 410_000 * NAIRA
    assert r.data["leftover"] == 190_000 * NAIRA
    from splits.models import Allocation, PayCycle
    assert not PayCycle.objects.exists() and not Allocation.objects.exists()


@pytest.mark.parametrize("amount", [0, -100, 1.5, "abc", None])
def test_preview_rejects_bad_amount(auth_api, amount):
    assert auth_api.post("/api/rules/preview/", {"amount": amount}, format="json").status_code == 400


def test_balances_endpoint(auth_api, user):
    record_pay_in(user=user, amount=2500, reference="p1")
    r = auth_api.get("/api/balances/")
    assert r.status_code == 200
    assert r.data["collection"] == 2500 and r.data["total_held"] == 2500
    assert ledger.get_balance(ledger.get_user_account(user, AccountKind.COLLECTION)) == 2500

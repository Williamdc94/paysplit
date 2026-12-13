"""A user can never read or modify another user's wallets, beneficiaries, rules, cycles or notifications."""

import pytest

from notifications.services import notify
from rules.models import SplitRule
from splits.services import cycle_key_for, record_pay_in, run_split_for_cycle

pytestmark = pytest.mark.django_db


@pytest.fixture
def victim_objects(user, make_wallet, make_beneficiary):
    wallet = make_wallet(user)
    ben = make_beneficiary(user)
    rule = SplitRule.objects.create(user=user, wallet=wallet, rule_type="percent", value=1000)
    record_pay_in(user=user, amount=10_000, reference="victim-pay")
    run_split_for_cycle(user=user, cycle_key=cycle_key_for(), trigger_source="manual")
    cycle = user.pay_cycles.get()
    note = notify(user, "general", "secret")
    return {"wallets": wallet, "beneficiaries": ben, "rules": rule, "cycles": cycle, "notifications": note}


@pytest.mark.parametrize("resource", ["wallets", "beneficiaries", "rules", "cycles"])
def test_other_user_cannot_read(resource, victim_objects, other_user, client_for):
    c = client_for(other_user)
    obj = victim_objects[resource]
    assert c.get(f"/api/{resource}/{obj.id}/").status_code == 404
    assert c.get(f"/api/{resource}/").data["results"] == []


@pytest.mark.parametrize("resource", ["wallets", "beneficiaries", "rules"])
def test_other_user_cannot_modify_or_delete(resource, victim_objects, other_user, client_for):
    c = client_for(other_user)
    obj = victim_objects[resource]
    assert c.patch(f"/api/{resource}/{obj.id}/", {"name": "pwned", "value": 5}, format="json").status_code == 404
    assert c.delete(f"/api/{resource}/{obj.id}/").status_code == 404
    obj.refresh_from_db()
    assert getattr(obj, "name", "") != "pwned"
    assert getattr(obj, "is_archived", False) is False


def test_cycles_are_read_only(victim_objects, user, client_for):
    c = client_for(user)
    cycle = victim_objects["cycles"]
    assert c.delete(f"/api/cycles/{cycle.id}/").status_code == 405
    assert c.patch(f"/api/cycles/{cycle.id}/", {"status": "pending"}, format="json").status_code == 405


def test_cannot_point_a_rule_at_someone_elses_destination(victim_objects, other_user, client_for):
    c = client_for(other_user)
    for field, obj in (("wallet", victim_objects["wallets"]), ("beneficiary", victim_objects["beneficiaries"])):
        r = c.post("/api/rules/", {field: str(obj.id), "rule_type": "fixed", "value": 1000}, format="json")
        assert r.status_code == 400
    assert not SplitRule.objects.filter(user=other_user).exists()


def test_cannot_retarget_own_rule_to_someone_elses_wallet(victim_objects, other_user, client_for, make_wallet):
    own = SplitRule.objects.create(user=other_user, wallet=make_wallet(other_user), rule_type="fixed", value=1000)
    r = client_for(other_user).patch(f"/api/rules/{own.id}/", {"wallet": str(victim_objects["wallets"].id)},
                                     format="json")
    assert r.status_code == 400


def test_notifications_are_private(victim_objects, other_user, client_for):
    c = client_for(other_user)
    note = victim_objects["notifications"]
    assert c.get("/api/notifications/").data["results"] == []
    assert c.post(f"/api/notifications/{note.id}/read/").status_code == 404
    c.post("/api/notifications/read-all/")
    note.refresh_from_db()
    assert note.read_at is None


def test_balances_are_per_user(victim_objects, other_user, client_for):
    r = client_for(other_user).get("/api/balances/")
    assert r.data["total_held"] == 0


@pytest.mark.parametrize("path", ["/api/wallets/", "/api/beneficiaries/", "/api/rules/", "/api/cycles/",
                                  "/api/balances/", "/api/notifications/"])
def test_anonymous_gets_401(api, path):
    assert api.get(path).status_code == 401

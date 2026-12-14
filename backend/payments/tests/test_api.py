"""Banks list, beneficiary name enquiry, collection account, and the KYC gate on Split now."""

import pytest

from conftest import NAIRA
from payments.hepaid import HePaidUnavailable
from splits.models import PayCycle
from splits.services import record_pay_in

pytestmark = pytest.mark.django_db
BEN = {"name": "Mum", "bank_code": "058", "account_number": "0123456789"}


def test_banks_list_is_cached(auth_api, fake_hepaid):
    r = auth_api.get("/api/banks/")
    assert r.status_code == 200
    assert [b["name"] for b in r.data] == ["Access Bank", "GTBank"]  # sorted for the picker
    auth_api.get("/api/banks/")
    assert fake_hepaid.count("list_banks") == 1


def test_banks_unavailable_is_503(auth_api, fake_hepaid):
    fake_hepaid.fail["list_banks"] = [HePaidUnavailable("down")]
    assert auth_api.get("/api/banks/").status_code == 503


def test_beneficiary_uses_resolved_name_and_bank(auth_api, fake_hepaid):
    r = auth_api.post("/api/beneficiaries/", {**BEN, "bank_name": "whatever the client says"}, format="json")
    assert r.status_code == 201, r.data
    assert r.data["resolved_account_name"] == "TEST ACCOUNT 6789"
    assert r.data["bank_name"] == "GTBank"  # the provider's answer wins
    assert r.data["verified"] is True


def test_beneficiary_with_unknown_account_is_rejected(auth_api, fake_hepaid):
    fake_hepaid.invalid_accounts.add("0123456789")
    r = auth_api.post("/api/beneficiaries/", BEN, format="json")
    assert r.status_code == 400 and "account_number" in r.data


def test_beneficiary_when_name_enquiry_down_is_503(auth_api, fake_hepaid):
    fake_hepaid.fail["resolve_account"] = [HePaidUnavailable("down")]
    r = auth_api.post("/api/beneficiaries/", BEN, format="json")
    assert r.status_code == 503
    assert auth_api.get("/api/beneficiaries/").data["results"] == []


def test_unverified_user_can_still_add_beneficiaries(auth_api, user):
    assert user.kyc_status == "unverified"
    assert auth_api.post("/api/beneficiaries/", BEN, format="json").status_code == 201


def test_collection_account_404_before_kyc(auth_api):
    assert auth_api.get("/api/collection-account/").status_code == 404


def test_split_now_is_403_for_unverified_user(auth_api, example_setup, fake_hepaid):
    record_pay_in(user=example_setup["user"], amount=600_000 * NAIRA, reference="p1")
    r = auth_api.post("/api/splits/run/")
    assert r.status_code == 403
    assert r.data["code"] == "kyc_required"
    assert PayCycle.objects.get().status == "pending"
    assert fake_hepaid.count("create_transfer") == 0


def test_split_now_for_verified_user(example_setup, verified_user, client_for, fake_hepaid):
    c = client_for(verified_user)
    assert c.post("/api/splits/run/").data["code"] == "no_pay_in"
    record_pay_in(user=verified_user, amount=600_000 * NAIRA, reference="p1")
    r = c.post("/api/splits/run/")
    assert r.status_code == 200, r.data
    assert r.data["status"] == "completed" and r.data["trigger_source"] == "manual"
    assert len(r.data["allocations"]) == 4
    assert fake_hepaid.transfers_created == 2
    again = c.post("/api/splits/run/")
    assert again.status_code == 409 and again.data["code"] == "already_completed"
    assert fake_hepaid.transfers_created == 2


def test_resolve_account_preview(auth_api, fake_hepaid):
    r = auth_api.get("/api/banks/resolve/?bank_code=058&account_number=0123456789")
    assert r.status_code == 200 and r.data["account_name"] == "TEST ACCOUNT 6789"
    fake_hepaid.invalid_accounts.add("0000000000")
    bad = auth_api.get("/api/banks/resolve/?bank_code=058&account_number=0000000000")
    assert bad.status_code == 400 and "account_number" in bad.data
    assert auth_api.get("/api/banks/resolve/?bank_code=058&account_number=12").status_code == 400


def test_resolve_account_needs_auth(api):
    assert api.get("/api/banks/resolve/?bank_code=058&account_number=0123456789").status_code == 401

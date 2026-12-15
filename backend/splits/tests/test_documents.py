import re
from datetime import timedelta

import pytest
from django.utils import timezone

from conftest import NAIRA
from payments.payins import poll_wallet_pay_ins
from splits import documents
from splits.models import Allocation, PayIn


@pytest.fixture(autouse=True)
def readable_pdfs(monkeypatch):
    """Uncompressed PDF streams, so tests can look for text."""
    from reportlab import rl_config

    monkeypatch.setattr(rl_config, "pageCompression", 0)


@pytest.fixture
def paid(example_setup, verified_user, fake_hepaid):
    account = verified_user.collection_account
    fake_hepaid.add_statement_entry(account.reference, reference="va-dec", amount=600_000 * NAIRA)
    poll_wallet_pay_ins(account)
    return {**example_setup, "user": verified_user}


def _text(pdf: bytes) -> str:
    # reportlab writes visible strings as "(...) Tj"; join them for simple assertions.
    return " ".join(m.decode("latin-1") for m in re.findall(rb"\((.*?)\) Tj", pdf))


def _today():
    return timezone.localdate()


def test_statement_balances_and_totals_for_the_600k_example(paid):
    data = documents.statement_data(paid["user"], _today() - timedelta(days=30), _today())
    assert data["opening"] == 0
    assert data["money_in"] == 600_000 * NAIRA
    # Wallet moves (260k), transfers to beneficiaries (150k) and the two reserved transfer fees
    # (the fake charges NGN 50 each) are all money out; fees are their own lines, never netted.
    fee_lines = [e for e in data["entries"] if e["description"].startswith("Transfer fee")]
    assert [e["signed"] for e in fee_lines] == [-50 * NAIRA, -50 * NAIRA]
    assert data["money_out"] == 410_000 * NAIRA + 100 * NAIRA
    assert data["closing"] == 189_900 * NAIRA == data["opening"] + data["money_in"] - data["money_out"]
    assert data["entries"][-1]["balance"] == data["closing"]
    assert data["totals"]["received"] == 600_000 * NAIRA
    assert data["totals"]["to_wallets"] == 260_000 * NAIRA
    assert dict(data["wallets"]) == {"Emergency": 60_000 * NAIRA, "House fund": 200_000 * NAIRA}


def test_statement_pdf_endpoint(paid, client_for):
    api = client_for(paid["user"])
    start, end = _today() - timedelta(days=30), _today()
    r = api.get(f"/api/statements/?date_from={start}&date_to={end}")
    assert r.status_code == 200 and r["Content-Type"] == "application/pdf"
    assert "attachment" in r["Content-Disposition"] and r["Cache-Control"] == "no-store"
    pdf = r.content
    assert pdf.startswith(b"%PDF")
    text = _text(pdf)
    for expected in ("Account statement", "NGN 600,000.00", "NGN 189,900.00", "******0001"):
        assert expected in text, expected
    assert "7000000001" not in text  # collection account number masked
    for b in (paid["mum"], paid["brother"]):
        assert b.account_number not in text


def test_period_before_any_activity_is_empty_but_valid(paid):
    data = documents.statement_data(paid["user"], _today() - timedelta(days=400), _today() - timedelta(days=380))
    assert (data["opening"], data["closing"], data["entries"], data["items"]) == (0, 0, [], [])


@pytest.mark.parametrize("query, message", [
    ("", "Choose a start"),
    ("date_from=2026-12-10&date_to=2026-12-01", "on or before"),
    ("date_from=2025-01-01&date_to=2026-12-01", "at most one year"),
    ("date_from=2026-12-01&date_to=2099-01-01", "future"),
    ("date_from=12/01/2026&date_to=2026-12-01", "2026-12-31"),
])
def test_statement_rejects_bad_periods(auth_api, query, message):
    r = auth_api.get(f"/api/statements/?{query}")
    assert r.status_code == 400 and r.data["code"] == "invalid_period" and message in r.data["detail"]


def test_receipt_pdf_for_a_transfer_masks_the_account(paid, client_for):
    alloc = Allocation.objects.get(destination_name="Mum")
    api = client_for(paid["user"])
    r = api.get(f"/api/transactions/alloc_{alloc.id.hex}/receipt.pdf")
    assert r.status_code == 200 and r["Content-Type"] == "application/pdf"
    text = _text(r.content)
    assert "Transaction receipt" in text and "NGN 100,000.00" in text and alloc.reference in text
    assert paid["mum"].account_number not in text and paid["mum"].account_number[-4:] in text


def test_receipt_pdf_for_a_pay_in(paid, client_for):
    pay_in = PayIn.objects.get()
    r = client_for(paid["user"]).get(f"/api/transactions/payin_{pay_in.id.hex}/receipt.pdf")
    assert r.status_code == 200
    assert "NGN 600,000.00" in _text(r.content)


def test_receipt_pdf_is_owner_only(paid, other_user, client_for):
    alloc = Allocation.objects.first()
    r = client_for(other_user).get(f"/api/transactions/alloc_{alloc.id.hex}/receipt.pdf")
    assert r.status_code == 404


def test_documents_need_sign_in(api):
    assert api.get("/api/statements/?date_from=2026-12-01&date_to=2026-12-02").status_code == 401


def test_receipt_rows_for_skipped_allocation():
    rows = dict(documents.receipt_rows({
        "status": "skipped_insufficient_funds", "reference": "ps-x-004", "occurred_at": timezone.now(),
        "kind": "wallet", "cycle_key": "2026-12", "direction": "out", "title": "Savings", "amount": 0,
        "requested_amount": 200_000 * NAIRA, "fee": 0, "rule": {"type": "fixed", "value": 200_000 * NAIRA, "name": ""},
        "destination": {"type": "wallet", "name": "Savings"}, "completed_at": None,
    }))
    assert rows["Status"] == "Skipped (not enough left)"
    assert rows["Pay cycle"] == "December 2026"
    assert rows["Requested"].startswith("NGN 200,000.00")

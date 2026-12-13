import time

import pytest

from conftest import NAIRA
from ledger import services as ledger
from ledger.models import AccountKind
from notifications.models import Notification
from payments.models import WebhookEvent
from payments.tests.payloads import transfer_event, wallet_credited
from splits.models import Allocation, PayCycle, PayIn

pytestmark = pytest.mark.django_db
FEE = 5000  # FakeHePaid transfer fee (kobo)


def bal(user, kind):
    return ledger.get_balance(ledger.get_user_account(user, kind))


@pytest.fixture
def ready(example_setup, verified_user):
    """600k example rules + a verified user with an Active wallet."""
    return {**example_setup, "user": verified_user, "wallet_ref": verified_user.collection_account.reference}


# --- rejection paths ------------------------------------------------------------------

def test_webhooks_rejected_until_secret_is_set(api, settings, ready):
    settings.HEPAID_WEBHOOK_SECRET = ""
    payload = wallet_credited(ready["wallet_ref"], 600_000 * NAIRA)
    r = api.post("/webhooks/hepaid/", payload, format="json", HTTP_HEPAID_SIGNATURE="t=1,v1=00",
                 HTTP_HEPAID_EVENT_ID=payload["id"])
    assert r.status_code == 503
    assert not WebhookEvent.objects.exists()
    assert not PayIn.objects.exists()


def test_bad_signature_is_400_and_nothing_stored(post_webhook, ready):
    payload = wallet_credited(ready["wallet_ref"], 600_000 * NAIRA)
    assert post_webhook(payload, secret="whsec_not_the_real_one").status_code == 400
    assert post_webhook(payload, timestamp=int(time.time()) - 600).status_code == 400  # replayed late
    assert post_webhook(payload, signature="garbage").status_code == 400
    assert not WebhookEvent.objects.exists()
    assert not PayIn.objects.exists()


def test_event_id_header_must_match_body(post_webhook, ready):
    payload = wallet_credited(ready["wallet_ref"], 1000 * NAIRA)
    assert post_webhook(payload, event_id="some-other-id").status_code == 400
    assert not WebhookEvent.objects.exists()


def test_get_is_not_allowed(api):
    assert api.get("/webhooks/hepaid/").status_code == 405


# --- pay-in -> split -> transfers -------------------------------------------------------------

def test_pay_in_webhook_records_splits_and_sends_transfers(post_webhook, ready, fake_hepaid):
    user = ready["user"]
    r = post_webhook(wallet_credited(ready["wallet_ref"], 600_000 * NAIRA, reference="va-salary-dec"))
    assert r.status_code == 200 and r.json() == {"received": True, "duplicate": False}

    pay_in = PayIn.objects.get()
    assert pay_in.reference == "va-salary-dec" and pay_in.amount == 600_000 * NAIRA
    cycle = PayCycle.objects.get(user=user)
    assert cycle.status == "completed" and cycle.trigger_source == "pay_in"
    assert cycle.total_allocated == 410_000 * NAIRA and cycle.leftover == 190_000 * NAIRA

    # Both beneficiary transfers were sent with reference == Idempotency-Key, from the user's wallet.
    assert fake_hepaid.transfers_created == 2
    for alloc in Allocation.objects.filter(destination_type="beneficiary"):
        assert alloc.status == "processing"
        sent = fake_hepaid.transfers[alloc.reference]
        assert sent["sourceWallet"] == ready["wallet_ref"]
        assert sent["amount"] == alloc.amount
        assert sent["recipient"]["accountName"] == alloc.beneficiary.resolved_account_name
        assert alloc.fee == FEE

    # Fees are reserved in the ledger, not netted from anything.
    assert bal(user, AccountKind.COLLECTION) == 190_000 * NAIRA - 2 * FEE
    assert bal(user, AccountKind.IN_TRANSIT) == 150_000 * NAIRA + 2 * FEE
    assert ledger.user_balance_summary(user)["total_held"] == 600_000 * NAIRA
    assert WebhookEvent.objects.get().status == "processed"
    types = set(Notification.objects.filter(user=user).values_list("type", flat=True))
    assert {"pay_in_received", "split_completed"} <= types


def test_duplicate_webhook_is_processed_once(post_webhook, ready, fake_hepaid):
    payload = wallet_credited(ready["wallet_ref"], 600_000 * NAIRA)
    first = post_webhook(payload)
    second = post_webhook(payload)  # HePaid retry: same event id
    assert first.status_code == second.status_code == 200
    assert second.json()["duplicate"] is True
    assert WebhookEvent.objects.count() == 1
    assert PayIn.objects.count() == 1
    assert Allocation.objects.count() == 4
    assert fake_hepaid.transfers_created == 2
    assert fake_hepaid.count("create_transfer") == 2


def test_same_pay_in_under_a_new_event_id_is_still_recorded_once(post_webhook, ready):
    a = wallet_credited(ready["wallet_ref"], 600_000 * NAIRA, reference="va-same")
    b = wallet_credited(ready["wallet_ref"], 600_000 * NAIRA, reference="va-same")  # new event id
    post_webhook(a)
    post_webhook(b)
    assert WebhookEvent.objects.count() == 2
    assert PayIn.objects.count() == 1
    assert ledger.user_balance_summary(ready["user"])["total_held"] == 600_000 * NAIRA


def test_pay_in_fee_paid_by_recipient_is_its_own_ledger_entry(post_webhook, ready):
    post_webhook(wallet_credited(ready["wallet_ref"], 600_000 * NAIRA, fee=200 * NAIRA, fee_paid_by="Recipient"))
    pay_in = PayIn.objects.get()
    assert pay_in.amount == 599_800 * NAIRA and pay_in.fee == 200 * NAIRA
    assert bal(ready["user"], AccountKind.FEES) == 200 * NAIRA
    assert PayCycle.objects.get().pay_in_amount == 599_800 * NAIRA  # split runs on what actually arrived
    assert ledger.global_ledger_sum() == 0


def test_unknown_wallet_is_ignored(post_webhook, ready):
    post_webhook(wallet_credited("psw-not-ours", 1000 * NAIRA))
    event = WebhookEvent.objects.get()
    assert event.status == "ignored"
    assert not PayIn.objects.exists()


def test_automation_off_records_pay_in_without_splitting(post_webhook, ready):
    user = ready["user"]
    user.automation_enabled = False
    user.save()
    post_webhook(wallet_credited(ready["wallet_ref"], 600_000 * NAIRA))
    assert PayIn.objects.count() == 1
    assert PayCycle.objects.get().status == "pending"


# --- transfer outcomes ---------------------------------------------------------------------------

@pytest.fixture
def in_flight(post_webhook, ready, fake_hepaid):
    post_webhook(wallet_credited(ready["wallet_ref"], 600_000 * NAIRA))
    mum = Allocation.objects.get(destination_name="Mum")
    return {**ready, "mum": mum, "transfer": fake_hepaid.transfers[mum.reference]}


def test_transfer_succeeded_settles_to_beneficiary_and_fee(post_webhook, in_flight):
    user, mum = in_flight["user"], in_flight["mum"]
    post_webhook(transfer_event(in_flight["transfer"], "Succeeded"))
    mum.refresh_from_db()
    assert mum.status == "succeeded" and mum.completed_at
    assert ledger.get_balance(ledger.get_beneficiary_account(mum.beneficiary)) == 100_000 * NAIRA
    assert bal(user, AccountKind.FEES) == FEE
    assert bal(user, AccountKind.IN_TRANSIT) == 50_000 * NAIRA + FEE  # only the brother is still in flight
    assert ledger.global_ledger_sum() == 0


def test_transfer_failed_returns_amount_and_fee_to_collection(post_webhook, in_flight):
    user, mum = in_flight["user"], in_flight["mum"]
    before = bal(user, AccountKind.COLLECTION)
    post_webhook(transfer_event(in_flight["transfer"], "Failed", failure_reason="Transaction has expired"))
    mum.refresh_from_db()
    assert mum.status == "failed" and mum.failure_reason == "Transaction has expired" and mum.fee == 0
    assert bal(user, AccountKind.COLLECTION) == before + 100_000 * NAIRA + FEE
    assert bal(user, AccountKind.FEES) == 0
    assert Notification.objects.filter(user=user, type="transfer_failed").exists()
    assert ledger.user_balance_summary(user)["total_held"] == 600_000 * NAIRA


def test_reversal_after_success_returns_amount_but_keeps_fee(post_webhook, in_flight):
    user, mum = in_flight["user"], in_flight["mum"]
    post_webhook(transfer_event(in_flight["transfer"], "Succeeded"))
    collection_before = bal(user, AccountKind.COLLECTION)
    post_webhook(transfer_event(in_flight["transfer"], "Reversed", failure_reason="Reversed by the receiving bank."))
    mum.refresh_from_db()
    assert mum.status == "reversed"
    assert bal(user, AccountKind.COLLECTION) == collection_before + 100_000 * NAIRA
    assert ledger.get_balance(ledger.get_beneficiary_account(mum.beneficiary)) == 0
    assert bal(user, AccountKind.FEES) == FEE
    assert ledger.global_ledger_sum() == 0


def test_reversal_before_success_was_seen(post_webhook, in_flight):
    user = in_flight["user"]
    post_webhook(transfer_event(in_flight["transfer"], "Reversed"))
    post_webhook(transfer_event(in_flight["transfer"], "Succeeded"))  # late, out of order: ignored
    in_flight["mum"].refresh_from_db()
    assert in_flight["mum"].status == "reversed"
    assert bal(user, AccountKind.FEES) == FEE
    assert ledger.get_balance(ledger.get_beneficiary_account(in_flight["mum"].beneficiary)) == 0


def test_repeated_success_events_move_money_once(post_webhook, in_flight):
    post_webhook(transfer_event(in_flight["transfer"], "Succeeded"))
    post_webhook(transfer_event(in_flight["transfer"], "Succeeded"))  # different event id, same outcome
    assert ledger.get_balance(ledger.get_beneficiary_account(in_flight["mum"].beneficiary)) == 100_000 * NAIRA


def test_fee_change_reported_on_success_is_adjusted(post_webhook, in_flight):
    user = in_flight["user"]
    post_webhook(transfer_event(in_flight["transfer"], "Succeeded", fee=7500))
    assert bal(user, AccountKind.FEES) == 7500
    assert ledger.user_balance_summary(user)["total_held"] == 600_000 * NAIRA - 100_000 * NAIRA - 7500


def test_transfer_event_for_unknown_reference_is_ignored(post_webhook, ready):
    post_webhook(transfer_event({"reference": "not-ours", "amount": 100, "fee": 0}, "Succeeded"))
    assert WebhookEvent.objects.get().status == "ignored"


def test_failed_processing_is_recorded_and_retried(post_webhook, ready, monkeypatch):
    import payments.webhooks as wh

    calls = {"n": 0}
    real = wh.handle_wallet_credited

    def flaky(payload):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("database hiccup")
        return real(payload)

    monkeypatch.setattr(wh, "handle_wallet_credited", flaky)
    payload = wallet_credited(ready["wallet_ref"], 600_000 * NAIRA)
    post_webhook(payload)
    event = WebhookEvent.objects.get()
    assert event.status == "failed" and "database hiccup" in event.last_error
    assert not PayIn.objects.exists()  # the failed attempt left nothing half-done

    post_webhook(payload)  # HePaid retry re-drives processing
    event.refresh_from_db()
    assert event.status == "processed"
    assert PayIn.objects.count() == 1

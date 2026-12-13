"""Never pay a beneficiary twice: retries, timeouts, unknown outcomes, definitive refusals."""

import pytest

from conftest import NAIRA
from ledger import services as ledger
from ledger.models import AccountKind
from payments.hepaid import HePaidRequestError, HePaidUnavailable
from payments.transfers import dispatch_pending_for_cycle, dispatch_transfer, recheck_transfer
from splits.models import Allocation
from splits.services import record_pay_in, run_split_for_cycle

pytestmark = pytest.mark.django_db
FEE = 5000


@pytest.fixture
def pending(example_setup, verified_user):
    """A completed split whose two beneficiary transfers have NOT been sent yet."""
    record_pay_in(user=verified_user, amount=600_000 * NAIRA, reference="p1")
    cycle = run_split_for_cycle(user=verified_user, cycle_key=_key(), trigger_source="manual").cycle
    mum = cycle.allocations.get(destination_name="Mum")
    return {"user": verified_user, "cycle": cycle, "mum": mum}


def _key():
    from splits.services import cycle_key_for

    return cycle_key_for()


def bal(user, kind):
    return ledger.get_balance(ledger.get_user_account(user, kind))


def test_reference_is_deterministic_and_doubles_as_idempotency_key(pending, fake_hepaid):
    dispatch_transfer(pending["mum"].id)
    (method, call), = [c for c in fake_hepaid.calls if c[0] == "create_transfer"]
    assert call["reference"] == pending["mum"].reference == f"ps-{pending['cycle'].id.hex}-002"


def test_dispatching_twice_sends_once(pending, fake_hepaid):
    dispatch_transfer(pending["mum"].id)
    dispatch_transfer(pending["mum"].id)
    dispatch_pending_for_cycle(pending["cycle"].id)
    assert fake_hepaid.count("create_transfer") == 2  # Mum once + Brother once
    assert fake_hepaid.transfers_created == 2


def test_timeout_after_hepaid_created_it_never_pays_twice(pending, fake_hepaid):
    """HePaid created the transfer but our request timed out: the outcome is UNKNOWN."""
    fake_hepaid.lose_next_transfer_response = True
    assert dispatch_transfer(pending["mum"].id) == "pending_transfer"
    mum = Allocation.objects.get(pk=pending["mum"].id)
    assert mum.dispatch_attempts == 1  # money still reserved, nothing returned

    # Retry: looks the transfer up FIRST, finds it, and does not create another one.
    assert dispatch_transfer(mum.id) == "processing"
    assert fake_hepaid.count("get_transfer") == 1
    assert fake_hepaid.count("create_transfer") == 1
    assert fake_hepaid.transfers_created == 1


def test_timeout_before_hepaid_saw_it_resends_with_same_reference(pending, fake_hepaid):
    fake_hepaid.fail["create_transfer"] = [HePaidUnavailable("connect timeout")]
    assert dispatch_transfer(pending["mum"].id) == "pending_transfer"
    assert fake_hepaid.transfers_created == 0

    assert dispatch_transfer(pending["mum"].id) == "processing"
    refs = [c["reference"] for m, c in fake_hepaid.calls if m == "create_transfer"]
    assert refs == [pending["mum"].reference] * 2  # same reference/key both times, never a new one
    assert fake_hepaid.transfers_created == 1


def test_retry_request_body_is_identical(pending, fake_hepaid):
    fake_hepaid.fail["create_transfer"] = [HePaidUnavailable("502")]
    dispatch_transfer(pending["mum"].id)
    dispatch_transfer(pending["mum"].id)
    bodies = [{k: v for k, v in c.items()} for m, c in fake_hepaid.calls if m == "create_transfer"]
    assert bodies[0] == bodies[1]  # same key + same body => HePaid replays instead of erroring


def test_lookup_unavailable_does_not_resend(pending, fake_hepaid):
    fake_hepaid.lose_next_transfer_response = True
    dispatch_transfer(pending["mum"].id)
    fake_hepaid.fail["get_transfer"] = [HePaidUnavailable("down")]
    assert dispatch_transfer(pending["mum"].id) == "pending_transfer"
    assert fake_hepaid.count("create_transfer") == 1  # never sends blind while the outcome is unknown


def test_definitive_refusal_fails_and_returns_money(pending, fake_hepaid):
    user = pending["user"]
    before = bal(user, AccountKind.COLLECTION)
    fake_hepaid.fail["create_transfer"] = [
        HePaidRequestError("Amount plus fee exceeds available.", status=422, code="insufficient_balance")
    ]
    assert dispatch_transfer(pending["mum"].id) == "failed"
    mum = Allocation.objects.get(pk=pending["mum"].id)
    assert "insufficient_balance" in mum.failure_reason
    assert bal(user, AccountKind.COLLECTION) == before + 100_000 * NAIRA
    # A failed allocation is final: it is never sent again (no new reference is ever invented).
    dispatch_transfer(mum.id)
    assert fake_hepaid.count("create_transfer") == 1


def test_duplicate_reference_answer_is_looked_up(pending, fake_hepaid):
    fake_hepaid.transfers[pending["mum"].reference] = {"id": "t1", "reference": pending["mum"].reference,
                                                       "status": "Processing", "fee": FEE, "amount": 1}
    fake_hepaid.transfer_bodies[pending["mum"].reference] = {"different": True}
    fake_hepaid.fail["create_transfer"] = [HePaidRequestError("dup", status=409, code="duplicate_reference")]
    assert dispatch_transfer(pending["mum"].id) == "processing"


def test_unverified_user_is_never_disbursed(pending, fake_hepaid):
    user = pending["user"]
    user.kyc_status = "unverified"
    user.save()
    assert dispatch_transfer(pending["mum"].id) == "pending_transfer"
    assert fake_hepaid.count("create_transfer") == 0


def test_inactive_wallet_waits_without_burning_the_key(pending, fake_hepaid):
    account = pending["user"].collection_account
    account.status = "Pending"
    account.save()
    assert dispatch_transfer(pending["mum"].id) == "pending_transfer"
    assert Allocation.objects.get(pk=pending["mum"].id).dispatch_attempts == 0
    assert fake_hepaid.count("create_transfer") == 0


def test_unverified_beneficiary_fails_safely(pending, fake_hepaid):
    ben = pending["mum"].beneficiary
    ben.verified = False
    ben.save()
    assert dispatch_transfer(pending["mum"].id) == "failed"
    assert fake_hepaid.count("create_transfer") == 0


def test_recheck_picks_up_final_status(pending, fake_hepaid):
    dispatch_transfer(pending["mum"].id)
    fake_hepaid.set_transfer(pending["mum"].reference, "Succeeded")
    assert recheck_transfer(pending["mum"].id) == "succeeded"
    assert ledger.get_balance(ledger.get_beneficiary_account(pending["mum"].beneficiary)) == 100_000 * NAIRA


@pytest.mark.django_db(transaction=True)
def test_concurrent_dispatch_sends_once(pending, fake_hepaid):
    """Webhook thread + cron + manual trigger racing on the same allocation: one transfer."""
    import threading

    from django.db import connection

    if connection.vendor != "postgresql":
        pytest.skip("Row locks need PostgreSQL (run with TEST_DB=neon).")
    barrier = threading.Barrier(4)
    errors = []

    def worker():
        try:
            barrier.wait()
            dispatch_transfer(pending["mum"].id)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert fake_hepaid.count("create_transfer") == 1
    assert Allocation.objects.get(pk=pending["mum"].id).status == "processing"


def test_ledger_always_balances_through_the_lifecycle(pending, fake_hepaid):
    user = pending["user"]
    dispatch_pending_for_cycle(pending["cycle"].id)
    brother = Allocation.objects.get(destination_name="Brother")
    fake_hepaid.set_transfer(pending["mum"].reference, "Succeeded")
    fake_hepaid.set_transfer(brother.reference, "Failed", "Bank declined")
    recheck_transfer(pending["mum"].id)
    recheck_transfer(brother.id)
    assert ledger.global_ledger_sum() == 0
    assert not ledger.unbalanced_transactions().exists()
    # Everything is accounted for: held by the user + paid out + fees == pay-in
    s = ledger.user_balance_summary(user)
    assert s["total_held"] + s["paid_out"] + s["fees_paid"] == 600_000 * NAIRA
    assert s["in_transit"] == 0

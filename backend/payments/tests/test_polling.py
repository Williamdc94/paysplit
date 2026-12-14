"""Polling fallback: pay-ins from the wallet statement + transfer look-ups, safe alongside webhooks."""

import threading
from datetime import timedelta

import pytest
from django.db import connection
from django.utils import timezone

from conftest import NAIRA
from ledger import services as ledger
from payments.cron import run_cron
from payments.hepaid import HePaidUnavailable
from payments.models import CollectionAccount, WebhookEvent
from payments.payins import poll_wallet_pay_ins
from payments.tests.payloads import wallet_credited
from splits.models import Allocation, PayCycle, PayIn

pytestmark = pytest.mark.django_db


@pytest.fixture
def ready(example_setup, verified_user):
    account = verified_user.collection_account
    return {**example_setup, "user": verified_user, "account": account, "ref": account.reference}


def test_poll_records_new_top_up_and_runs_the_split(ready, fake_hepaid):
    fake_hepaid.add_statement_entry(ready["ref"], reference="va-dec-salary", amount=600_000 * NAIRA)
    summary = run_cron()
    assert summary["pay_ins_polled"] == 1
    pay_in = PayIn.objects.get()
    assert pay_in.reference == "va-dec-salary" and pay_in.amount == 600_000 * NAIRA
    cycle = PayCycle.objects.get()
    assert cycle.status == "completed" and cycle.trigger_source == "pay_in"
    assert fake_hepaid.transfers_created == 2  # beneficiaries paid, same as via webhook


def test_poll_ignores_everything_that_is_not_an_incoming_top_up(ready, fake_hepaid):
    for type_, amount in (("Withdrawal", -102_500), ("WithdrawalReturned", 102_500), ("MoveIn", 5000),
                          ("WalletCredit", -5000), ("TopUp", 0)):
        fake_hepaid.add_statement_entry(ready["ref"], type_=type_, amount=amount)
    assert poll_wallet_pay_ins(ready["account"]) == 0
    assert not PayIn.objects.exists()


def test_poll_records_fee_as_its_own_entry(ready, fake_hepaid):
    fake_hepaid.add_statement_entry(ready["ref"], amount=246_250, fee=3_750)  # net amount + fee, per docs
    poll_wallet_pay_ins(ready["account"])
    pay_in = PayIn.objects.get()
    assert (pay_in.amount, pay_in.fee) == (246_250, 3_750)
    assert ledger.global_ledger_sum() == 0


def test_polling_twice_records_once(ready, fake_hepaid):
    fake_hepaid.add_statement_entry(ready["ref"], amount=600_000 * NAIRA)
    assert poll_wallet_pay_ins(ready["account"]) == 1
    assert poll_wallet_pay_ins(ready["account"]) == 0
    assert PayIn.objects.count() == 1


def test_webhook_first_then_poll_does_not_double_record(ready, fake_hepaid, post_webhook):
    post_webhook(wallet_credited(ready["ref"], 600_000 * NAIRA, reference="va-shared"))
    fake_hepaid.add_statement_entry(ready["ref"], reference="va-shared", amount=600_000 * NAIRA)
    assert poll_wallet_pay_ins(ready["account"]) == 0
    assert PayIn.objects.count() == 1
    assert ledger.user_balance_summary(ready["user"])["total_held"] == 600_000 * NAIRA  # fees still in transit


def test_poll_first_then_webhook_does_not_double_record(ready, fake_hepaid, post_webhook):
    fake_hepaid.add_statement_entry(ready["ref"], reference="va-shared", amount=600_000 * NAIRA)
    poll_wallet_pay_ins(ready["account"])
    r = post_webhook(wallet_credited(ready["ref"], 600_000 * NAIRA, reference="va-shared"))
    assert r.status_code == 200
    assert WebhookEvent.objects.get().status == "processed"  # handled cleanly, not an error
    assert PayIn.objects.count() == 1
    assert Allocation.objects.count() == 4
    assert fake_hepaid.transfers_created == 2


def test_paths_disagreeing_on_the_month_still_record_once(ready, fake_hepaid, post_webhook):
    # Webhook says 23:59 on 30 Nov (Lagos), the statement entry says 00:01 on 1 Dec.
    post_webhook(wallet_credited(ready["ref"], 1000 * NAIRA, reference="va-midnight",
                                 paid_at="2026-11-30T22:59:00+00:00"))
    fake_hepaid.add_statement_entry(ready["ref"], reference="va-midnight", amount=1000 * NAIRA,
                                    created_at="2026-11-30T23:01:00+00:00")
    assert poll_wallet_pay_ins(ready["account"]) == 0
    assert PayIn.objects.count() == 1


def test_poll_reads_further_pages_and_records_oldest_first(ready, fake_hepaid, settings):
    base = timezone.now() - timedelta(hours=2)
    for i in range(60):  # 60 top-ups: page 1 has 50, page 2 has 10
        fake_hepaid.add_statement_entry(ready["ref"], reference=f"va-{i:03d}", amount=100 * NAIRA,
                                        created_at=(base + timedelta(minutes=i)).isoformat())
    assert poll_wallet_pay_ins(ready["account"]) == 60
    first = PayIn.objects.order_by("created_at").first()
    assert first.reference == "va-000"


def test_poll_finds_an_older_missed_pay_in_behind_a_newer_known_one(ready, fake_hepaid, post_webhook):
    """An older top-up whose webhook never arrived must not hide behind a newer one that did."""
    now = timezone.now()
    fake_hepaid.add_statement_entry(ready["ref"], reference="va-old-missed", amount=100 * NAIRA,
                                    created_at=(now - timedelta(hours=3)).isoformat())
    fake_hepaid.add_statement_entry(ready["ref"], reference="va-new-seen", amount=100 * NAIRA,
                                    created_at=(now - timedelta(hours=1)).isoformat())
    post_webhook(wallet_credited(ready["ref"], 100 * NAIRA, reference="va-new-seen"))
    assert poll_wallet_pay_ins(ready["account"]) == 1
    assert set(PayIn.objects.values_list("reference", flat=True)) == {"va-old-missed", "va-new-seen"}


def test_one_wallet_failing_does_not_stop_the_others(ready, fake_hepaid, make_wallet):
    from conftest import make_user

    other = make_user(email="b@example.com")
    other.kyc_status = "verified"
    other.save()
    CollectionAccount.objects.create(user=other, reference="psw-other", status="Active", account_number="1")
    fake_hepaid.wallets["psw-other"] = {"reference": "psw-other"}
    fake_hepaid.add_statement_entry("psw-other", amount=500 * NAIRA)
    fake_hepaid.fail["list_wallet_transactions"] = [HePaidUnavailable("down")]  # first wallet polled fails
    assert run_cron()["pay_ins_polled"] == 1
    assert PayIn.objects.filter(user=other).count() == 1


def test_inactive_wallets_are_not_polled(ready, fake_hepaid):
    CollectionAccount.objects.filter(pk=ready["account"].pk).update(status="Pending")
    fake_hepaid.wallets[ready["ref"]]["status"] = "Pending"  # HePaid agrees it isn't active yet
    fake_hepaid.add_statement_entry(ready["ref"], amount=100 * NAIRA)
    run_cron()
    assert fake_hepaid.count("list_wallet_transactions") == 0


def test_transfer_outcomes_arrive_by_polling_without_webhooks(ready, fake_hepaid):
    fake_hepaid.add_statement_entry(ready["ref"], amount=600_000 * NAIRA)
    run_cron()
    for reference in list(fake_hepaid.transfers):
        fake_hepaid.set_transfer(reference, "Succeeded")
    run_cron(now=timezone.now() + timedelta(minutes=10))  # next cron tick
    assert Allocation.objects.filter(status="succeeded").count() == 2
    s = ledger.user_balance_summary(ready["user"])
    assert s["paid_out"] == 150_000 * NAIRA and s["fees_paid"] == 2 * 5000 and s["in_transit"] == 0


@pytest.mark.django_db(transaction=True)
def test_webhook_and_poll_racing_record_once(ready, fake_hepaid, webhook_secret):
    """Webhook delivery and the cron poll processing the same top-up at the same instant."""
    if connection.vendor != "postgresql":
        pytest.skip("Row locks need PostgreSQL (run with TEST_DB=neon).")
    from payments.webhooks import handle_event

    payload = wallet_credited(ready["ref"], 600_000 * NAIRA, reference="va-race")
    WebhookEvent.objects.create(event_id=payload["id"], event_type=payload["type"], payload=payload)
    fake_hepaid.add_statement_entry(ready["ref"], reference="va-race", amount=600_000 * NAIRA)
    account = CollectionAccount.objects.select_related("user").get(pk=ready["account"].pk)

    barrier = threading.Barrier(4)
    errors = []

    def run(fn):
        try:
            barrier.wait()
            fn()
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            connection.close()

    jobs = [lambda: handle_event(payload["id"]), lambda: poll_wallet_pay_ins(account)] * 2
    threads = [threading.Thread(target=run, args=(job,)) for job in jobs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert PayIn.objects.count() == 1
    assert Allocation.objects.count() == 4
    assert fake_hepaid.transfers_created == 2
    assert ledger.user_balance_summary(account.user)["total_held"] == 600_000 * NAIRA  # fees still in transit


# --- "Credit a wallet" as the test-mode pay-in ---------------------------------------------


def test_poll_records_a_credit_from_the_organization_balance(ready, fake_hepaid):
    fake_hepaid.add_statement_entry(ready["ref"], type_="Credit", reference="pstest-abc", amount=600_000 * NAIRA)
    assert run_cron()["pay_ins_polled"] == 1
    assert PayIn.objects.get().reference == "pstest-abc"
    assert PayCycle.objects.get().status == "completed"


def test_outgoing_or_zero_credits_are_not_pay_ins(ready, fake_hepaid):
    fake_hepaid.add_statement_entry(ready["ref"], type_="Credit", amount=-500 * NAIRA)
    fake_hepaid.add_statement_entry(ready["ref"], type_="Credit", amount=0)
    assert poll_wallet_pay_ins(ready["account"]) == 0


def _send(*args):
    from io import StringIO

    from django.core.management import call_command

    out = StringIO()
    call_command("send_test_credit", *args, stdout=out)
    return out.getvalue()


def test_test_credit_command_dry_run_sends_nothing(ready, fake_hepaid):
    out = _send("--email", ready["user"].email, "--amount", "600000")
    assert "Dry run" in out
    assert fake_hepaid.count("credit_wallet") == 0


def test_test_credit_command_end_to_end(ready, fake_hepaid):
    _send("--email", ready["user"].email, "--amount", "600000", "--confirm", "--poll-now",
          "--reference", "pstest-e2e")
    pay_in = PayIn.objects.get()
    assert (pay_in.reference, pay_in.amount, pay_in.fee) == ("pstest-e2e", 600_000 * NAIRA, 0)
    assert PayCycle.objects.get().status == "completed"
    assert fake_hepaid.transfers_created == 2
    # Re-running with the same reference never credits or records twice.
    _send("--email", ready["user"].email, "--amount", "600000", "--confirm", "--poll-now",
          "--reference", "pstest-e2e")
    assert len(fake_hepaid.statements[ready["ref"]]) == 1
    assert PayIn.objects.count() == 1


def test_test_credit_command_sends_transfers_itself_when_background_thread_never_runs(ready, fake_hepaid, settings):
    """In a real one-off command the background dispatch thread dies with the process.
    Here background work never runs (on_commit doesn't fire in a test transaction),
    so the transfers must be sent by the command itself, exactly once each."""
    settings.BACKGROUND_TASKS_INLINE = False
    out = _send("--email", ready["user"].email, "--amount", "600000", "--confirm", "--poll-now",
                "--reference", "pstest-bg")
    assert "Beneficiary transfers sent" in out
    assert fake_hepaid.transfers_created == 2
    _send("--email", ready["user"].email, "--amount", "600000", "--confirm", "--poll-now",
          "--reference", "pstest-bg")
    assert fake_hepaid.transfers_created == 2


@pytest.mark.parametrize("change, message", [
    ({"mode": "Live"}, "test-only"),
    ({"available": 100}, "Not enough test balance"),
])
def test_test_credit_command_refuses_live_or_short_balance(ready, fake_hepaid, change, message):
    from django.core.management.base import CommandError

    fake_hepaid.org_balance.update(change)
    with pytest.raises(CommandError, match=message):
        _send("--email", ready["user"].email, "--amount", "600000", "--confirm")
    assert fake_hepaid.count("credit_wallet") == 0


def test_test_credit_command_needs_verified_user_and_valid_amount(ready, fake_hepaid):
    from django.core.management.base import CommandError

    from conftest import make_user

    unverified = make_user(email="unverified@example.com")
    with pytest.raises(CommandError, match="KYC-verified"):
        _send("--email", unverified.email, "--amount", "100", "--confirm")
    with pytest.raises(CommandError, match="naira"):
        _send("--email", ready["user"].email, "--amount", "6e5", "--confirm")

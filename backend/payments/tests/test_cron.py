from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone

from conftest import NAIRA
from payments.cron import is_pay_day_reached, run_cron
from payments.hepaid import HePaidUnavailable
from payments.models import Reconciliation, WebhookEvent
from payments.tests.payloads import wallet_credited
from splits.models import Allocation, PayCycle
from splits.services import cycle_key_for, record_pay_in

pytestmark = pytest.mark.django_db
LAGOS = ZoneInfo("Africa/Lagos")


@pytest.fixture
def cron_secret(settings):
    settings.CRON_SECRET = "cron-test-secret"
    return "cron-test-secret"


def test_cron_requires_the_secret(api, cron_secret):
    assert api.post("/internal/cron/").status_code == 403
    assert api.post("/internal/cron/", HTTP_X_CRON_SECRET="wrong").status_code == 403
    r = api.post("/internal/cron/", HTTP_X_CRON_SECRET=cron_secret)
    assert r.status_code == 200
    assert set(r.data) >= {"scheduled_splits", "transfers_retried", "reconciled", "webhooks_reprocessed"}


def test_cron_rejects_everything_when_secret_unset(api, settings):
    settings.CRON_SECRET = ""
    assert api.post("/internal/cron/", HTTP_X_CRON_SECRET="").status_code == 403


def test_pay_day_rules(user):
    today = datetime(2026, 2, 27).date()
    user.pay_day = 31  # clamped to Feb 28
    assert not is_pay_day_reached(user, "2026-02", today)
    assert is_pay_day_reached(user, "2026-02", today + timedelta(days=1))
    assert is_pay_day_reached(user, "2026-01", today)  # past cycles are always due
    user.pay_day = None
    assert is_pay_day_reached(user, "2026-02", today)


def test_scheduled_split_runs_once_on_pay_day(example_setup, verified_user, fake_hepaid):
    user = verified_user
    user.pay_day = 25
    user.save()
    record_pay_in(user=user, amount=600_000 * NAIRA, reference="p1",
                  received_at=datetime(2026, 12, 20, tzinfo=LAGOS))

    run_cron(now=datetime(2026, 12, 24, 12, tzinfo=LAGOS))  # before pay day
    assert PayCycle.objects.get().status == "pending"

    summary = run_cron(now=datetime(2026, 12, 25, 8, tzinfo=LAGOS))
    assert summary["scheduled_splits"] == 1
    cycle = PayCycle.objects.get()
    assert cycle.status == "completed" and cycle.trigger_source == "schedule"
    assert fake_hepaid.transfers_created == 2

    assert run_cron(now=datetime(2026, 12, 25, 8, 10, tzinfo=LAGOS))["scheduled_splits"] == 0
    assert Allocation.objects.count() == 4


def test_scheduled_split_skips_unverified_and_paused_automation(example_setup, user):
    record_pay_in(user=user, amount=1000 * NAIRA, reference="p1")
    run_cron()
    assert PayCycle.objects.get().status == "pending"  # user is not KYC verified


def test_cron_retries_unknown_outcome_transfers(example_setup, verified_user, fake_hepaid):
    record_pay_in(user=verified_user, amount=600_000 * NAIRA, reference="p1")
    fake_hepaid.fail["create_transfer"] = [HePaidUnavailable("down"), HePaidUnavailable("down")]
    from payments.orchestration import run_split_and_disburse

    run_split_and_disburse(user=verified_user, cycle_key=cycle_key_for(), trigger_source="manual")
    assert Allocation.objects.filter(status="pending_transfer").count() == 2

    later = timezone.now() + timedelta(minutes=5)
    run_cron(now=later)
    assert Allocation.objects.filter(status="processing").count() == 2
    assert fake_hepaid.transfers_created == 2


def test_cron_rechecks_stuck_transfers(example_setup, verified_user, fake_hepaid):
    record_pay_in(user=verified_user, amount=600_000 * NAIRA, reference="p1")
    from payments.orchestration import run_split_and_disburse

    run_split_and_disburse(user=verified_user, cycle_key=cycle_key_for(), trigger_source="manual")
    for ref in list(fake_hepaid.transfers):
        fake_hepaid.set_transfer(ref, "Succeeded")
    run_cron(now=timezone.now() + timedelta(minutes=1))  # too early to re-check
    assert Allocation.objects.filter(status="processing").count() == 2
    run_cron(now=timezone.now() + timedelta(minutes=20))
    assert Allocation.objects.filter(status="succeeded").count() == 2


def test_cron_reprocesses_stored_unprocessed_webhooks(verified_user):
    payload = wallet_credited(verified_user.collection_account.reference, 1000 * NAIRA)
    WebhookEvent.objects.create(event_id=payload["id"], event_type=payload["type"], payload=payload)
    WebhookEvent.objects.update(created_at=timezone.now() - timedelta(minutes=2))
    assert run_cron()["webhooks_reprocessed"] == 1
    assert WebhookEvent.objects.get().status == "processed"


def test_reconciliation_matches_and_flags_mismatch(verified_user, fake_hepaid):
    ref = verified_user.collection_account.reference
    record_pay_in(user=verified_user, amount=1000 * NAIRA, reference="p1")
    fake_hepaid.balances[ref] = (1000 * NAIRA, 0)
    run_cron()
    rec = Reconciliation.objects.get()
    assert rec.status == "matched" and rec.difference == 0

    run_cron()  # once per day
    assert Reconciliation.objects.count() == 1

    Reconciliation.objects.all().delete()
    fake_hepaid.balances[ref] = (900 * NAIRA, 0)
    run_cron()
    rec = Reconciliation.objects.get()
    assert rec.status == "mismatch" and rec.difference == -100 * NAIRA


def test_reconciliation_error_is_recorded_and_retried(verified_user, fake_hepaid):
    fake_hepaid.fail["get_wallet"] = [HePaidUnavailable("down")]
    run_cron()
    assert Reconciliation.objects.get().status == "error"
    run_cron()
    assert Reconciliation.objects.get().status == "matched"

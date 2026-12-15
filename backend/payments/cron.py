"""Work driven by the protected cron endpoint (cron-job.org, every 10 minutes). Each step is
idempotent and bounded, and the whole run stays inside a time budget."""

import calendar
import logging
import time
from datetime import timedelta

from django.conf import settings
from django.db.models import F, Q
from django.utils import timezone

from ledger.services import user_balance_summary
from splits.models import PayCycle
from splits.services import cycle_key_for

from . import hepaid
from .accounts import save_wallet_data
from .models import CollectionAccount, Reconciliation, WebhookEvent
from .orchestration import run_split_and_disburse
from .payins import poll_wallet_pay_ins
from .transfers import dispatch_transfer, due_for_recheck, due_for_retry, recheck_transfer
from .webhooks import handle_event

logger = logging.getLogger(__name__)

BATCH = 50
WEBHOOK_MAX_ATTEMPTS = 10


class Budget:
    def __init__(self, seconds):
        self.deadline = time.monotonic() + seconds

    @property
    def left(self):
        return time.monotonic() < self.deadline


def is_pay_day_reached(user, cycle_key, today):
    """True once the user's monthly pay day (clamped to month end) has arrived for this cycle."""
    current_key = today.strftime("%Y-%m")
    if cycle_key < current_key or user.pay_day is None:
        return True
    if cycle_key > current_key:
        return False
    last_day = calendar.monthrange(today.year, today.month)[1]
    return today.day >= min(user.pay_day, last_day)


def reprocess_webhooks(budget, now):
    done = 0
    stale = now - timedelta(seconds=30)  # give the background thread a head start
    events = WebhookEvent.objects.filter(
        status__in=[WebhookEvent.Status.RECEIVED, WebhookEvent.Status.FAILED],
        created_at__lt=stale, processing_attempts__lt=WEBHOOK_MAX_ATTEMPTS,
    ).order_by("created_at").values_list("event_id", flat=True)[:BATCH]
    for event_id in events:
        if not budget.left:
            break
        handle_event(event_id)
        done += 1
    return done


def poll_pay_ins(budget, now):
    """Fallback for missing/late webhooks: read each active wallet's statement for new top-ups.
    Least-recently-polled wallets go first, so a tight time budget still reaches everyone."""
    done = 0
    accounts = (
        CollectionAccount.objects.filter(status="Active").select_related("user")
        .order_by(F("last_polled_at").asc(nulls_first=True))[:BATCH]
    )
    for account in accounts:
        if not budget.left:
            break
        try:
            done += poll_wallet_pay_ins(account, now=now)
        except hepaid.HePaidNotConfigured:
            raise
        except hepaid.HePaidError as exc:
            logger.warning("Could not poll wallet %s: %s", account.reference, type(exc).__name__)
        except Exception:  # noqa: BLE001 - one wallet must not stop the others
            logger.exception("Polling failed for wallet %s", account.reference)
    return done


def run_scheduled_splits(budget, now):
    done = 0
    today = timezone.localdate(now)
    cycles = (
        PayCycle.objects.filter(
            status=PayCycle.Status.PENDING, pay_in_amount__gt=0,
            user__automation_enabled=True, user__kyc_status="verified",
            cycle_key__lte=cycle_key_for(now),
        ).select_related("user").order_by("cycle_key")[:BATCH]
    )
    for cycle in cycles:
        if not budget.left:
            break
        if not is_pay_day_reached(cycle.user, cycle.cycle_key, today):
            continue
        try:
            result = run_split_and_disburse(user=cycle.user, cycle_key=cycle.cycle_key,
                                            trigger_source="schedule", background=False)
            done += int(result.ran)
        except Exception:  # noqa: BLE001
            logger.exception("Scheduled split failed for cycle %s", cycle.id)
    return done


def retry_pending_transfers(budget, now):
    done = 0
    for allocation_id in due_for_retry(now).order_by("created_at").values_list("id", flat=True)[:BATCH]:
        if not budget.left:
            break
        try:
            dispatch_transfer(allocation_id)
            done += 1
        except hepaid.HePaidNotConfigured:
            break
        except Exception:  # noqa: BLE001
            logger.exception("Transfer retry failed for %s", allocation_id)
    return done


def recheck_stuck_transfers(budget, now):
    done = 0
    for allocation_id in due_for_recheck(now).order_by("last_dispatch_at").values_list("id", flat=True)[:BATCH]:
        if not budget.left:
            break
        try:
            recheck_transfer(allocation_id)
            done += 1
        except hepaid.HePaidNotConfigured:
            break
        except Exception:  # noqa: BLE001
            logger.exception("Transfer recheck failed for %s", allocation_id)
    return done




def refresh_pending_wallets(budget, now):
    done = 0
    for account in CollectionAccount.objects.filter(Q(status="Pending") | Q(account_number=""))[:BATCH]:
        if not budget.left:
            break
        try:
            save_wallet_data(account, hepaid.get_client().get_wallet(account.reference))
            done += 1
        except hepaid.HePaidError:
            logger.warning("Could not refresh wallet %s", account.reference)
    return done


def reconcile(account, today):
    """Compare our ledger (collection + savings + in transit) with HePaid's wallet balance."""
    ledger_total = user_balance_summary(account.user)["total_held"]
    try:
        data = hepaid.get_client().get_wallet(account.reference)
    except hepaid.HePaidError as exc:
        values = dict(status=Reconciliation.Status.ERROR, ledger_total=ledger_total, detail=str(exc)[:500])
    else:
        balance = data.get("balance") or {}
        available, in_transit = int(balance.get("available") or 0), int(balance.get("inTransit") or 0)
        difference = available + in_transit - ledger_total
        status = Reconciliation.Status.MATCHED if difference == 0 else Reconciliation.Status.MISMATCH
        values = dict(status=status, ledger_total=ledger_total, provider_available=available,
                      provider_in_transit=in_transit, difference=difference, detail="")
        if status == Reconciliation.Status.MISMATCH:
            logger.warning("Reconciliation mismatch for %s: provider-ledger=%s kobo", account.reference, difference)
    record, _ = Reconciliation.objects.update_or_create(collection_account=account, date=today, defaults=values)
    return record


def run_reconciliation(budget, now):
    done = 0
    today = timezone.localdate(now)
    already = Reconciliation.objects.filter(date=today).exclude(status=Reconciliation.Status.ERROR)
    accounts = (
        CollectionAccount.objects.filter(status="Active").exclude(reconciliations__in=already)
        .select_related("user")[:BATCH]
    )
    for account in accounts:
        if not budget.left:
            break
        reconcile(account, today)
        done += 1
    return done


def retry_notification_emails(budget, now):
    from notifications.emails import due_for_email, send_notification_email

    done = 0
    for notification_id in due_for_email(now).order_by("created_at").values_list("id", flat=True)[:BATCH]:
        if not budget.left:
            break
        done += int(send_notification_email(notification_id))
    return done


def run_cron(now=None) -> dict:
    now = now or timezone.now()
    budget = Budget(settings.CRON_TIME_BUDGET_SECONDS)
    summary = {}
    for name, step in (
        ("webhooks_reprocessed", reprocess_webhooks),
        ("wallets_refreshed", refresh_pending_wallets),
        ("pay_ins_polled", poll_pay_ins),
        ("scheduled_splits", run_scheduled_splits),
        ("transfers_retried", retry_pending_transfers),
        ("transfers_rechecked", recheck_stuck_transfers),
        ("reconciled", run_reconciliation),
        ("emails_retried", retry_notification_emails),
    ):
        try:
            summary[name] = step(budget, now) if budget.left else 0
        except hepaid.HePaidNotConfigured:
            summary[name] = "hepaid_not_configured"
        except Exception:  # noqa: BLE001 - one failing step must not stop the others
            logger.exception("Cron step %s failed", name)
            summary[name] = "error"
    summary["out_of_time"] = not budget.left
    return summary

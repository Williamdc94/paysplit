"""The one entry point every trigger (pay-in webhook, cron schedule, manual button) uses to run a
split and start paying beneficiaries. The split itself is idempotent (row lock + unique cycle)."""

from core.background import run_in_background
from core.money import format_naira
from notifications.models import Notification
from notifications.services import notify
from splits.services import SplitOutcome, run_split_for_cycle

from .transfers import dispatch_pending_for_cycle

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December")


def cycle_label(cycle_key: str) -> str:
    """'2026-12' -> 'December 2026' (falls back to the key if it isn't YYYY-MM)."""
    try:
        year, month = cycle_key.split("-")
        return f"{MONTHS[int(month) - 1]} {int(year)}"
    except (ValueError, IndexError):
        return cycle_key


def run_split_and_disburse(*, user, cycle_key, trigger_source, background=True):
    result = run_split_for_cycle(user=user, cycle_key=cycle_key, trigger_source=trigger_source)
    if result.outcome == SplitOutcome.COMPLETED:
        cycle = result.cycle
        notify(
            user, Notification.Type.SPLIT_COMPLETED,
            f"Your {cycle_label(cycle.cycle_key)} split is done",
            f"{format_naira(cycle.total_allocated)} allocated, "
            f"{format_naira(cycle.leftover)} left unallocated.",
            {"cycle_id": str(cycle.id), "total_allocated": cycle.total_allocated, "leftover": cycle.leftover},
        )
        if background:
            run_in_background(dispatch_pending_for_cycle, cycle.id)
        else:
            dispatch_pending_for_cycle(cycle.id)
    return result

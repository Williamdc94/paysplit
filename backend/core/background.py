"""Fire-and-forget work without Celery. The cron endpoint is the safety net: anything a
background thread fails to finish (crash, restart, spin-down) is picked up on the next cron run.
In tests (BACKGROUND_TASKS_INLINE=True) the work runs synchronously for determinism."""

import logging
import threading

from django.conf import settings
from django.db import connection, transaction

logger = logging.getLogger(__name__)


def _run(fn, args, kwargs):
    try:
        fn(*args, **kwargs)
    except Exception:  # noqa: BLE001 - logged; cron retries
        logger.exception("Background task %s failed", getattr(fn, "__name__", fn))
    finally:
        if not settings.BACKGROUND_TASKS_INLINE:
            connection.close()


def run_in_background(fn, *args, **kwargs):
    """Production: start a thread after the current transaction commits.
    Tests (inline): run right away, synchronously."""
    if settings.BACKGROUND_TASKS_INLINE:
        _run(fn, args, kwargs)
        return
    transaction.on_commit(lambda: threading.Thread(target=_run, args=(fn, args, kwargs), daemon=True).start())

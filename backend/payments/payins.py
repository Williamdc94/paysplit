"""Pay-ins enter PaySplit through ONE function, whichever path saw them first:
- the `wallet.credited` webhook (main path), or
- polling the wallet's HePaid statement from cron (fallback when webhooks are missing or late).

Both identify a top-up by HePaid's transaction reference (webhook `data.transaction.reference` ==
statement item `reference`). record_pay_in stores that reference with a UNIQUE constraint and checks
it under a row lock, so the two paths can run at the same time without ever double-recording.
"""

import logging
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from core.money import format_naira
from notifications.models import Notification
from notifications.services import notify
from splits.models import PayIn
from splits.services import PayInConflict, cycle_key_for, record_pay_in

from . import hepaid
from .orchestration import run_split_and_disburse

logger = logging.getLogger(__name__)

PAGE_SIZE = 50
# Statement entry types that are money arriving from outside: a bank transfer into the wallet
# (TopUp, also sent as the wallet.credited webhook) and a "Credit a wallet" from the organization's
# balance (Credit, no webhook; used as the test-mode pay-in). PaySplit never credits user wallets
# itself, so any incoming Credit is a genuine pay-in. Everything else (withdrawals and their returns,
# moves, credits to other wallets) is not.
PAY_IN_TYPES = {"TopUp", "Credit"}
LOOKBACK_DAYS = 7


def ingest_pay_in(account, *, reference, amount, fee, received_at, narration="") -> bool:
    """Record a pay-in once and, if it is new, notify and auto-split. Returns True if newly recorded.

    The pay-in and the split commit together: if the split fails, the pay-in is rolled back too and
    the next webhook retry / poll records both.
    """
    user = account.user
    with transaction.atomic():
        try:
            with transaction.atomic():
                result = record_pay_in(user=user, amount=amount, fee=fee, reference=str(reference),
                                       received_at=received_at, source=PayIn.Source.HEPAID,
                                       narration=(narration or "")[:255])
        except IntegrityError:
            # The other path recorded this reference at the same moment (e.g. in a different cycle).
            return False
        if not result.created:
            return False
        notify(user, Notification.Type.PAY_IN_RECEIVED, f"{format_naira(amount)} received",
               "Money arrived in your PaySplit collection account.",
               {"pay_in_id": str(result.pay_in.id), "amount": amount, "fee": fee})
        if user.automation_enabled and user.is_kyc_verified:
            run_split_and_disburse(user=user, cycle_key=cycle_key_for(received_at), trigger_source="pay_in")
    return True


def _new_top_ups(account, client, now):
    """Incoming statement entries (TopUp / Credit) we have not recorded yet, oldest first."""
    oldest_wanted = now - timedelta(days=LOOKBACK_DAYS)
    found = []
    for page in range(1, settings.PAY_IN_POLL_MAX_PAGES + 1):
        data = client.list_wallet_transactions(account.reference, page=page, page_size=PAGE_SIZE) or {}
        items = data.get("items") or []
        for item in items:
            amount = int(item.get("amount") or 0)
            if item.get("type") not in PAY_IN_TYPES or amount <= 0 or not item.get("reference"):
                continue  # withdrawals, fees, moves, credits we made ourselves: not pay-ins
            found.append(item)
        oldest_on_page = parse_datetime(items[-1].get("createdAt") or "") if items else None
        if (len(items) < PAGE_SIZE or page * PAGE_SIZE >= int(data.get("totalCount") or 0)
                or (oldest_on_page and oldest_on_page < oldest_wanted)):
            break
    known = set(PayIn.objects.filter(reference__in=[i["reference"] for i in found])
                .values_list("reference", flat=True))
    return [i for i in reversed(found) if i["reference"] not in known]


def poll_wallet_pay_ins(account, client=None, now=None) -> int:
    """Read the wallet's statement and record any top-up the webhook hasn't delivered."""
    client = client or hepaid.get_client()
    now = now or timezone.now()
    recorded = 0
    for item in _new_top_ups(account, client, now):
        try:
            if ingest_pay_in(
                account,
                reference=item["reference"],
                amount=int(item["amount"]),  # statement amounts are net of HePaid's fee
                fee=max(int(item.get("fee") or 0), 0),
                received_at=parse_datetime(item.get("createdAt") or "") or now,
                narration=item.get("description") or "",
            ):
                recorded += 1
        except PayInConflict:
            logger.warning("Polled pay-in %s conflicts with an existing record; skipped", item["reference"])
    account.last_polled_at = now
    account.save(update_fields=["last_polled_at", "updated_at"])
    return recorded

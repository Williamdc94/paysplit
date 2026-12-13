"""Processing of stored HePaid webhook events. Each handler is idempotent; the event row is
locked while it is processed so the background thread and the cron run never race."""

import logging

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from splits.services import PayInConflict

from .models import CollectionAccount, WebhookEvent
from .payins import ingest_pay_in
from .transfers import apply_webhook_transfer

logger = logging.getLogger(__name__)

TRANSFER_EVENTS = {"transfer.succeeded", "transfer.failed", "transfer.reversed"}


class IgnoredEvent(Exception):
    pass


def handle_wallet_credited(payload):
    data = payload.get("data") or {}
    txn = data.get("transaction") or {}
    wallet = data.get("wallet") or {}
    account = CollectionAccount.objects.select_related("user").filter(reference=wallet.get("reference")).first()
    if account is None:
        raise IgnoredEvent(f"Unknown wallet {wallet.get('reference')!r}")
    if wallet.get("status") and wallet["status"] != account.status:
        account.status = wallet["status"]
        account.save(update_fields=["status", "updated_at"])
    if txn.get("status") != "Succeeded":
        raise IgnoredEvent(f"Transaction status {txn.get('status')!r}")

    paid = int(txn.get("amountPaid") or txn.get("amount") or 0)
    fee = int(txn.get("fee") or 0) if txn.get("feePaidBy") == "Recipient" else 0
    net = paid - fee
    reference = txn.get("reference") or txn.get("id")
    if net <= 0 or not reference:
        raise IgnoredEvent("No positive amount or no reference")

    received_at = parse_datetime(txn.get("paidAt") or "") or timezone.now()
    try:
        # Same function the polling fallback uses; deduped on the transaction reference.
        ingest_pay_in(account, reference=reference, amount=net, fee=fee, received_at=received_at,
                      narration=txn.get("description") or "")
    except PayInConflict as exc:
        raise IgnoredEvent(str(exc)) from exc


def _process(event):
    if event.event_type == "wallet.credited":
        handle_wallet_credited(event.payload)
    elif event.event_type in TRANSFER_EVENTS:
        if not apply_webhook_transfer((event.payload or {}).get("data") or {}):
            raise IgnoredEvent("Transfer reference is not ours")
    else:
        raise IgnoredEvent(f"Event type {event.event_type} is not used")


def handle_event(event_id) -> str:
    """Process one stored event exactly once. Safe to call repeatedly and concurrently."""
    with transaction.atomic():
        event = WebhookEvent.objects.select_for_update().filter(event_id=event_id).first()
        if event is None or event.status in (WebhookEvent.Status.PROCESSED, WebhookEvent.Status.IGNORED):
            return event.status if event else "missing"
        event.processing_attempts += 1
        try:
            with transaction.atomic():  # savepoint: a failure rolls back only the handler's writes
                _process(event)
            event.status, event.last_error = WebhookEvent.Status.PROCESSED, ""
        except IgnoredEvent as exc:
            event.status, event.last_error = WebhookEvent.Status.IGNORED, str(exc)[:2000]
        except Exception as exc:  # noqa: BLE001 - recorded; cron retries
            logger.exception("Webhook event %s failed", event_id)
            event.status, event.last_error = WebhookEvent.Status.FAILED, f"{type(exc).__name__}: {exc}"[:2000]
        event.processed_at = timezone.now()
        event.save(update_fields=["status", "last_error", "processed_at", "processing_attempts", "updated_at"])
        return event.status

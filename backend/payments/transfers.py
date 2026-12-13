"""Paying beneficiaries through HePaid, safely.

Never pay twice:
- Each allocation has ONE deterministic reference (ps-<cycle>-<position>), used as both the HePaid
  transfer `reference` and the `Idempotency-Key`. The request body is deterministic too, so a retry
  is a replay, never a new transfer. We never generate a new reference for an allocation.
- The allocation row is locked (select_for_update) for the whole dispatch, so the webhook thread,
  the cron run and a manual trigger can't send it concurrently.
- If an attempt's outcome is unknown (timeout / 5xx), the next attempt first LOOKS IT UP with
  Get transfer and only re-sends (same reference + key) if HePaid has no record of it.

Ledger moves (all amounts in kobo):
- split time:  collection -> in_transit (amount)              [splits.services]
- accepted:    collection -> in_transit (fee reserve, if any)
- succeeded:   in_transit -> external (amount), in_transit -> fees (fee)
- failed:      in_transit -> collection (amount + reserved fee)  (HePaid returns both)
- reversed:    money back to collection; the fee stays charged (HePaid keeps it)
"""

import logging
from datetime import timedelta
import uuid

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from ledger import services as ledger
from ledger.models import AccountKind, LedgerTransaction
from notifications.models import Notification
from notifications.services import notify
from splits.models import Allocation

from . import hepaid
from .models import CollectionAccount

logger = logging.getLogger(__name__)

S = Allocation.Status
TERMINAL = {S.SUCCEEDED, S.FAILED, S.REVERSED}
PROVIDER_TO_STATUS = {
    "Pending": S.PROCESSING,
    "Processing": S.PROCESSING,
    "Succeeded": S.SUCCEEDED,
    "Failed": S.FAILED,
    "Reversed": S.REVERSED,
}


def narration_for(allocation) -> str:
    return f"PaySplit {allocation.cycle.cycle_key} {allocation.destination_name}"[:100]


def recipient_for(beneficiary) -> dict:
    return {
        "bankCode": beneficiary.bank_code,
        "bankName": beneficiary.bank_name,
        "accountNumber": beneficiary.account_number,
        "accountName": beneficiary.resolved_account_name,
    }


# --- ledger state machine ---------------------------------------------------------

def _accounts(user):
    return (
        ledger.get_user_account(user, AccountKind.COLLECTION),
        ledger.get_user_account(user, AccountKind.IN_TRANSIT),
        ledger.get_user_account(user, AccountKind.FEES),
    )


def _sync_fee(allocation, fee, user):
    """Keep the fee reserved in in_transit equal to HePaid's fee for this transfer."""
    if fee == allocation.fee:
        return
    collection, in_transit, _ = _accounts(user)
    diff = fee - allocation.fee
    src, dst = (collection, in_transit) if diff > 0 else (in_transit, collection)
    ledger.transfer(
        kind=LedgerTransaction.Kind.FEE,
        reference=f"xfer-fee:{allocation.reference}:{uuid.uuid4().hex[:8]}",
        from_account=src, to_account=dst, amount=abs(diff), user=user,
        description=f"Transfer fee {'reserved' if diff > 0 else 'released'} for {allocation.reference}",
        allocation=allocation,
    )
    allocation.fee = fee


def apply_transfer_status(allocation, target, *, fee=None, reason=""):
    """Move an allocation (already locked by the caller) to `target`, writing ledger entries once.

    Idempotent: repeating an update, or receiving updates out of order, never moves money twice.
    """
    user = allocation.cycle.user
    current = allocation.status
    now = timezone.now()

    if current == S.SUCCEEDED and target == S.REVERSED:
        collection = ledger.get_user_account(user, AccountKind.COLLECTION)
        ledger.transfer(
            kind=LedgerTransaction.Kind.REVERSAL, reference=f"xfer-rev:{allocation.reference}",
            from_account=ledger.get_beneficiary_account(allocation.beneficiary), to_account=collection,
            amount=allocation.amount, user=user, allocation=allocation,
            description=f"Reversed by bank: {allocation.destination_name}",
        )
        allocation.status, allocation.failure_reason, allocation.completed_at = target, reason[:255], now
        _notify_problem(allocation, reversed_=True)
        return
    if current in TERMINAL or current not in Allocation.OPEN_TRANSFER_STATUSES:
        return  # already final (or not a transfer): nothing to do
    if target == current == S.PROCESSING and (fee is None or fee == allocation.fee):
        return

    if fee is not None and target != S.FAILED:
        _sync_fee(allocation, fee, user)
    collection, in_transit, fees = _accounts(user)

    if target == S.PROCESSING:
        allocation.status = S.PROCESSING
    elif target == S.SUCCEEDED:
        lines = [
            ledger.Line(in_transit, ledger.DEBIT, allocation.amount + allocation.fee),
            ledger.Line(ledger.get_beneficiary_account(allocation.beneficiary), ledger.CREDIT, allocation.amount),
        ]
        if allocation.fee:
            lines.append(ledger.Line(fees, ledger.CREDIT, allocation.fee))
        ledger.post_transaction(
            kind=LedgerTransaction.Kind.TRANSFER, reference=f"xfer-ok:{allocation.reference}", lines=lines,
            user=user, allocation=allocation, description=f"Paid {allocation.destination_name}",
        )
        allocation.status, allocation.completed_at = S.SUCCEEDED, now
    elif target == S.FAILED:
        ledger.transfer(
            kind=LedgerTransaction.Kind.REVERSAL, reference=f"xfer-fail:{allocation.reference}",
            from_account=in_transit, to_account=collection, amount=allocation.amount + allocation.fee,
            user=user, allocation=allocation, description=f"Transfer failed, returned: {allocation.destination_name}",
        )
        allocation.fee = 0  # HePaid returns the fee on failure
        allocation.status, allocation.failure_reason, allocation.completed_at = S.FAILED, reason[:255], now
        _notify_problem(allocation, reversed_=False)
    elif target == S.REVERSED:  # reversed before we saw it succeed: amount back, fee kept
        lines = [
            ledger.Line(in_transit, ledger.DEBIT, allocation.amount + allocation.fee),
            ledger.Line(collection, ledger.CREDIT, allocation.amount),
        ]
        if allocation.fee:
            lines.append(ledger.Line(fees, ledger.CREDIT, allocation.fee))
        ledger.post_transaction(
            kind=LedgerTransaction.Kind.REVERSAL, reference=f"xfer-rev:{allocation.reference}", lines=lines,
            user=user, allocation=allocation, description=f"Reversed by bank: {allocation.destination_name}",
        )
        allocation.status, allocation.failure_reason, allocation.completed_at = S.REVERSED, reason[:255], now


def _notify_problem(allocation, reversed_):
    verb = "was reversed" if reversed_ else "failed"
    notify(
        allocation.cycle.user, Notification.Type.TRANSFER_FAILED,
        f"Transfer to {allocation.destination_name} {verb}",
        f"The money is back in your unallocated balance. {allocation.failure_reason}".strip(),
        {"allocation_id": str(allocation.id), "reference": allocation.reference, "amount": allocation.amount},
    )


def _apply_provider_data(allocation, data):
    status = data.get("status")
    target = PROVIDER_TO_STATUS.get(status)
    if target is None:
        logger.warning("Unknown HePaid transfer status %r for %s", status, allocation.reference)
        return
    if data.get("id"):
        allocation.hepaid_transfer_id = str(data["id"])
    allocation.provider_status = status
    allocation.last_checked_at = timezone.now()
    fee = data.get("fee")
    apply_transfer_status(allocation, target, fee=int(fee) if fee is not None else None,
                          reason=data.get("failureReason") or "")


def _save(allocation):
    allocation.save()


def _lock(allocation_id):
    return (
        Allocation.objects.select_for_update(of=("self",))
        .select_related("cycle__user", "beneficiary")
        .get(pk=allocation_id)
    )


# --- public operations ---------------------------------------------------------------

def dispatch_transfer(allocation_id, client=None) -> str:
    """Send (or safely re-send) one beneficiary allocation. Returns the allocation's status."""
    with transaction.atomic():
        allocation = _lock(allocation_id)
        if allocation.status != S.PENDING_TRANSFER:
            return allocation.status
        user = allocation.cycle.user
        if not user.is_kyc_verified:
            logger.warning("Not dispatching %s: user is not KYC verified", allocation.reference)
            return allocation.status
        account = CollectionAccount.objects.filter(user=user).first()
        if account is None or account.status != "Active":
            # Don't burn the idempotency key on a request HePaid would refuse; try again later.
            return allocation.status
        beneficiary = allocation.beneficiary
        if not beneficiary.verified or not beneficiary.resolved_account_name:
            apply_transfer_status(allocation, S.FAILED, reason="Beneficiary bank account is not verified.")
            _save(allocation)
            return allocation.status

        client = client or hepaid.get_client()
        now = timezone.now()

        if allocation.dispatch_attempts > 0:
            # The last attempt's outcome is unknown: look it up BEFORE sending anything.
            try:
                data = client.get_transfer(allocation.reference)
            except hepaid.HePaidRequestError as exc:
                if exc.status != 404 and exc.code != "not_found":
                    allocation.last_dispatch_at = now
                    _save(allocation)
                    return allocation.status
                data = None  # HePaid never received it: safe to send with the same reference/key
            except hepaid.HePaidUnavailable:
                allocation.last_dispatch_at = now
                _save(allocation)
                return allocation.status
            if data:
                _apply_provider_data(allocation, data)
                _save(allocation)
                return allocation.status

        allocation.dispatch_attempts += 1
        allocation.last_dispatch_at = now
        try:
            data = client.create_transfer(
                reference=allocation.reference,
                amount=allocation.amount,
                narration=narration_for(allocation),
                recipient=recipient_for(beneficiary),
                source_wallet=account.reference,
            )
        except hepaid.HePaidUnavailable:
            # Outcome unknown. Money stays reserved; the next attempt looks it up first.
            _save(allocation)
            return allocation.status
        except hepaid.HePaidRequestError as exc:
            if exc.code == "duplicate_reference":
                try:
                    data = client.get_transfer(allocation.reference)
                except hepaid.HePaidError:
                    _save(allocation)
                    return allocation.status
            else:
                # Definitive refusal (stored by HePaid against this key): it will never succeed.
                apply_transfer_status(allocation, S.FAILED, reason=f"{exc} ({exc.code})")
                _save(allocation)
                return allocation.status
        _apply_provider_data(allocation, data)
        _save(allocation)
        return allocation.status


def recheck_transfer(allocation_id, client=None) -> str:
    """Ask HePaid for the current state of a transfer we believe is in flight."""
    with transaction.atomic():
        allocation = _lock(allocation_id)
        if allocation.status != S.PROCESSING:
            return allocation.status
        client = client or hepaid.get_client()
        try:
            data = client.get_transfer(allocation.reference)
        except hepaid.HePaidError:
            allocation.last_checked_at = timezone.now()
            _save(allocation)
            return allocation.status
        _apply_provider_data(allocation, data)
        _save(allocation)
        return allocation.status


def apply_webhook_transfer(data) -> bool:
    """Apply a transfer.* webhook payload. Returns False if the reference isn't ours."""
    reference = data.get("reference")
    allocation_id = Allocation.objects.filter(reference=reference).values_list("id", flat=True).first()
    if allocation_id is None:
        return False
    with transaction.atomic():
        allocation = _lock(allocation_id)
        _apply_provider_data(allocation, data)
        _save(allocation)
    return True


def dispatch_pending_for_cycle(cycle_id):
    """Send every not-yet-attempted beneficiary transfer of a cycle."""
    ids = list(
        Allocation.objects.filter(cycle_id=cycle_id, status=S.PENDING_TRANSFER, dispatch_attempts=0)
        .order_by("position").values_list("id", flat=True)
    )
    client = None
    for allocation_id in ids:
        try:
            client = client or hepaid.get_client()
            dispatch_transfer(allocation_id, client=client)
        except hepaid.HePaidNotConfigured:
            logger.error("HePaid is not configured; transfers stay pending.")
            return
        except Exception:  # noqa: BLE001 - one bad allocation must not block the others; cron retries
            logger.exception("Dispatch failed for allocation %s", allocation_id)


def due_for_retry(now=None):
    now = now or timezone.now()
    cutoff = now - timedelta(seconds=settings.TRANSFER_RETRY_AFTER_SECONDS)
    return Allocation.objects.filter(
        status=S.PENDING_TRANSFER, dispatch_attempts__lt=settings.TRANSFER_MAX_DISPATCH_ATTEMPTS,
    ).exclude(dispatch_attempts__gt=0, last_dispatch_at__gt=cutoff)


def due_for_recheck(now=None):
    now = now or timezone.now()
    cutoff = now - timedelta(seconds=settings.TRANSFER_RECHECK_AFTER_SECONDS)
    return Allocation.objects.filter(status=S.PROCESSING, last_dispatch_at__lt=cutoff).exclude(
        last_checked_at__gt=cutoff
    )

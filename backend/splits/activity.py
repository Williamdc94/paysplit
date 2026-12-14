"""Read models for the app's activity feed, receipts and analytics.

The feed merges two kinds of money movement, both already recorded in the ledger:
- pay-ins (money in to the collection account), and
- allocations (money out of it: to a savings wallet or a beneficiary transfer).
Everything here is read-only and scoped to one user.
"""

import calendar
from datetime import date

from django.db.models import BigIntegerField, CharField, F, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from .models import Allocation, PayCycle, PayIn

# Allocation statuses where the money has left (or is leaving) the collection balance.
MOVED_STATUSES = (
    Allocation.Status.SETTLED,
    Allocation.Status.PENDING_TRANSFER,
    Allocation.Status.PROCESSING,
    Allocation.Status.SUCCEEDED,
)
PAY_IN_PREFIX, ALLOCATION_PREFIX = "payin_", "alloc_"
FEED_FIELDS = ("uid", "id", "kind", "title", "reference", "amount", "fee", "status", "occurred_at", "cycle_key")


class FeedFilterError(ValueError):
    pass


def _pay_ins(user):
    return PayIn.objects.filter(user=user).annotate(
        uid=Value(PAY_IN_PREFIX, output_field=CharField()),
        kind=Value("pay_in", output_field=CharField()),
        title=F("narration"),
        status=Value("received", output_field=CharField()),
        occurred_at=F("received_at"),
        cycle_key=F("cycle__cycle_key"),
    )


def _allocations(user):
    return Allocation.objects.filter(cycle__user=user).annotate(
        uid=Value(ALLOCATION_PREFIX, output_field=CharField()),
        kind=F("destination_type"),
        title=F("destination_name"),
        occurred_at=F("created_at"),
        cycle_key=F("cycle__cycle_key"),
    )


def activity_feed(user, *, kind=None, status=None, wallet=None, beneficiary=None, search=None,
                  date_from=None, date_to=None):
    """Return (queryset_of_dicts, total_count), newest first. Filters apply before the UNION."""
    pay_ins, allocations = _pay_ins(user), _allocations(user)

    if kind in (None, "", "all"):
        pass
    elif kind == "pay_in":
        allocations = allocations.none()
    elif kind in ("wallet", "beneficiary"):
        pay_ins = pay_ins.none()
        allocations = allocations.filter(destination_type=kind)
    elif kind == "out":
        pay_ins = pay_ins.none()
    else:
        raise FeedFilterError("kind must be one of: pay_in, wallet, beneficiary, out.")

    if wallet:
        pay_ins = pay_ins.none()
        allocations = allocations.filter(wallet_id=wallet)
    if beneficiary:
        pay_ins = pay_ins.none()
        allocations = allocations.filter(beneficiary_id=beneficiary)

    if status in (None, "", "all"):
        pass
    elif status == "success":
        allocations = allocations.filter(status__in=(Allocation.Status.SETTLED, Allocation.Status.SUCCEEDED))
    elif status == "pending":
        pay_ins = pay_ins.none()
        allocations = allocations.filter(status__in=(Allocation.Status.PENDING_TRANSFER, Allocation.Status.PROCESSING))
    elif status == "failed":
        pay_ins = pay_ins.none()
        allocations = allocations.filter(status__in=(Allocation.Status.FAILED, Allocation.Status.REVERSED))
    elif status == "skipped":
        pay_ins = pay_ins.none()
        allocations = allocations.filter(status__in=Allocation.SKIPPED_STATUSES)
    else:
        raise FeedFilterError("status must be one of: success, pending, failed, skipped.")

    if search:
        pay_ins = pay_ins.filter(Q(narration__icontains=search) | Q(reference__icontains=search))
        allocations = allocations.filter(Q(destination_name__icontains=search) | Q(reference__icontains=search))
    if date_from:
        pay_ins = pay_ins.filter(received_at__date__gte=date_from)
        allocations = allocations.filter(created_at__date__gte=date_from)
    if date_to:
        pay_ins = pay_ins.filter(received_at__date__lte=date_to)
        allocations = allocations.filter(created_at__date__lte=date_to)

    total = pay_ins.count() + allocations.count()
    union = pay_ins.order_by().values(*FEED_FIELDS).union(allocations.order_by().values(*FEED_FIELDS), all=True)
    return union.order_by("-occurred_at", "-reference"), total


def feed_item(row) -> dict:
    """Shape one UNION row for the API: a prefixed id and a signed amount (+ in, - out)."""
    is_pay_in = row["kind"] == "pay_in"
    return {
        "id": f"{row['uid']}{row['id'].hex if hasattr(row['id'], 'hex') else row['id']}",
        "kind": row["kind"],
        "direction": "in" if is_pay_in else "out",
        "title": row["title"] or ("Salary received" if is_pay_in else ""),
        "reference": row["reference"],
        "amount": row["amount"],
        "signed_amount": row["amount"] if is_pay_in else -row["amount"],
        "fee": row["fee"],
        "status": row["status"],
        "occurred_at": row["occurred_at"],
        "cycle_key": row["cycle_key"],
    }


def _mask(account_number: str) -> str:
    return f"******{account_number[-4:]}" if account_number else ""


def transaction_detail(user, item_id: str):
    """Receipt data for one feed item, or None if it isn't the user's."""
    if item_id.startswith(PAY_IN_PREFIX):
        pay_in = (PayIn.objects.filter(user=user, id=_uuid(item_id[len(PAY_IN_PREFIX):]))
                  .select_related("cycle").first())
        if pay_in is None:
            return None
        account = getattr(user, "collection_account", None)
        return {
            "id": item_id,
            "kind": "pay_in",
            "direction": "in",
            "title": pay_in.narration or "Salary received",
            "status": "received",
            "reference": pay_in.reference,
            "amount": pay_in.amount,
            "fee": pay_in.fee,
            "gross_amount": pay_in.amount + pay_in.fee,
            "occurred_at": pay_in.received_at,
            "completed_at": pay_in.received_at,
            "cycle_key": pay_in.cycle.cycle_key,
            "counted_in_split": pay_in.counted_in_cycle,
            "source": pay_in.source,
            "destination": {
                "type": "collection_account",
                "name": "PaySplit collection account",
                "bank_name": account.bank_name if account else "",
                "account_number": _mask(account.account_number) if account else "",
                "account_name": account.account_name if account else "",
            },
        }
    if item_id.startswith(ALLOCATION_PREFIX):
        allocation = (Allocation.objects.filter(cycle__user=user, id=_uuid(item_id[len(ALLOCATION_PREFIX):]))
                      .select_related("cycle", "wallet", "beneficiary", "rule").first())
        if allocation is None:
            return None
        if allocation.destination_type == "beneficiary" and allocation.beneficiary:
            b = allocation.beneficiary
            destination = {"type": "beneficiary", "id": str(b.id), "name": b.name, "bank_name": b.bank_name,
                           "account_number": _mask(b.account_number), "account_name": b.resolved_account_name}
        else:
            w = allocation.wallet
            destination = {"type": "wallet", "id": str(w.id) if w else None, "name": allocation.destination_name,
                           "category": w.category if w else ""}
        return {
            "id": item_id,
            "kind": allocation.destination_type,
            "direction": "out",
            "title": allocation.destination_name,
            "status": allocation.status,
            "reference": allocation.reference,
            "amount": allocation.amount,
            "requested_amount": allocation.requested_amount,
            "fee": allocation.fee,
            "rule": {"type": allocation.rule_type, "value": allocation.rule_value,
                     "name": allocation.rule.name if allocation.rule else ""},
            "failure_reason": allocation.failure_reason,
            "occurred_at": allocation.created_at,
            "completed_at": allocation.completed_at,
            "cycle_key": allocation.cycle.cycle_key,
            "cycle_pay_in_amount": allocation.cycle.pay_in_amount,
            "destination": destination,
        }
    return None


def _uuid(text):
    import uuid

    try:
        return uuid.UUID(text)
    except ValueError:
        return None


def _months_back(count: int, today: date) -> list[str]:
    keys, year, month = [], today.year, today.month
    for _ in range(count):
        keys.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return list(reversed(keys))


def next_split_date(user, today: date | None = None):
    """The next pay day (clamped to the month's end) whose cycle has not completed yet."""
    if not user.pay_day:
        return None
    today = today or timezone.localdate()
    year, month = today.year, today.month
    for _ in range(2):
        run_day = date(year, month, min(user.pay_day, calendar.monthrange(year, month)[1]))
        done = PayCycle.objects.filter(user=user, cycle_key=f"{year:04d}-{month:02d}",
                                       status=PayCycle.Status.COMPLETED).exists()
        if not done:
            return max(run_day, today)
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return date(year, month, min(user.pay_day, calendar.monthrange(year, month)[1]))


def analytics_summary(user, months: int = 6) -> dict:
    today = timezone.localdate()
    keys = _months_back(months, today)
    series = {k: {"month": k, "pay_ins": 0, "to_wallets": 0, "to_beneficiaries": 0, "fees": 0} for k in keys}

    for row in (PayIn.objects.filter(user=user, cycle__cycle_key__in=keys).values("cycle__cycle_key")
                .annotate(total=Sum("amount"), fees=Sum("fee"))):
        series[row["cycle__cycle_key"]]["pay_ins"] += row["total"] or 0
        series[row["cycle__cycle_key"]]["fees"] += row["fees"] or 0
    for row in (Allocation.objects.filter(cycle__user=user, cycle__cycle_key__in=keys)
                .values("cycle__cycle_key", "destination_type")
                .annotate(moved=Coalesce(Sum("amount", filter=Q(status__in=MOVED_STATUSES)), 0,
                                         output_field=BigIntegerField()),
                          fees=Coalesce(Sum("fee"), 0, output_field=BigIntegerField()))):
        month = series[row["cycle__cycle_key"]]
        month["to_wallets" if row["destination_type"] == "wallet" else "to_beneficiaries"] += row["moved"]
        month["fees"] += row["fees"]

    current_key = keys[-1]
    cycle = PayCycle.objects.filter(user=user, cycle_key=current_key).first()
    by_destination = list(
        Allocation.objects.filter(cycle__user=user, cycle__cycle_key=current_key, status__in=MOVED_STATUSES)
        .values("destination_type", "destination_name").annotate(amount=Sum("amount")).order_by("-amount")
    )
    return {
        "months": [series[k] for k in keys],
        "current_cycle": {
            "cycle_key": current_key,
            "status": cycle.status if cycle else None,
            "pay_in_amount": cycle.pay_in_amount if cycle else 0,
            "total_allocated": cycle.total_allocated if cycle else 0,
            "leftover": cycle.leftover if cycle else 0,
            "to_wallets": series[current_key]["to_wallets"],
            "to_beneficiaries": series[current_key]["to_beneficiaries"],
            "by_destination": by_destination,
        },
        "next_split_date": next_split_date(user, today),
    }

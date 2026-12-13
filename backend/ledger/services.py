"""The ONLY way money is written to the ledger is post_transaction()."""

from dataclasses import dataclass

from django.db import transaction
from django.db.models import BigIntegerField, Case, F, Sum, Value, When
from django.db.models.functions import Coalesce

from core.money import is_kobo

from .models import USER_HELD_KINDS, USER_SINGLETON_KINDS, AccountKind, LedgerAccount, LedgerEntry, LedgerTransaction

DEBIT = LedgerEntry.Direction.DEBIT
CREDIT = LedgerEntry.Direction.CREDIT


class LedgerError(Exception):
    pass


class UnbalancedTransactionError(LedgerError):
    pass


@dataclass(frozen=True)
class Line:
    account: LedgerAccount
    direction: str
    amount: int


# --- accounts ----------------------------------------------------------------

def get_clearing_account() -> LedgerAccount:
    account, _ = LedgerAccount.objects.get_or_create(
        user=None, kind=AccountKind.CLEARING, defaults={"name": "External inflows (HePaid)"}
    )
    return account


def get_user_account(user, kind: str) -> LedgerAccount:
    if kind not in USER_SINGLETON_KINDS:
        raise LedgerError(f"{kind} is not a per-user singleton account")
    account, _ = LedgerAccount.objects.get_or_create(
        user=user, kind=kind, defaults={"name": AccountKind(kind).label}
    )
    return account


def get_wallet_account(wallet) -> LedgerAccount:
    account, _ = LedgerAccount.objects.get_or_create(
        wallet=wallet, defaults={"user": wallet.user, "kind": AccountKind.SAVINGS, "name": wallet.name}
    )
    return account


def get_beneficiary_account(beneficiary) -> LedgerAccount:
    account, _ = LedgerAccount.objects.get_or_create(
        beneficiary=beneficiary,
        defaults={"user": beneficiary.user, "kind": AccountKind.EXTERNAL, "name": beneficiary.name},
    )
    return account


# --- posting -----------------------------------------------------------------

def post_transaction(*, kind, reference, lines, user=None, description="", pay_in=None, allocation=None):
    """Write one balanced journal atomically. Raises before writing anything if invalid."""
    lines = list(lines)
    if len(lines) < 2:
        raise UnbalancedTransactionError("A journal needs at least two lines.")
    for line in lines:
        if line.direction not in (DEBIT, CREDIT):
            raise LedgerError(f"Bad direction {line.direction!r}")
        if not is_kobo(line.amount) or line.amount <= 0:
            raise LedgerError(f"Entry amount must be a positive integer of kobo, got {line.amount!r}")
        if line.account.pk is None:
            raise LedgerError("Ledger account must be saved first.")
    debits = sum(line.amount for line in lines if line.direction == DEBIT)
    credits = sum(line.amount for line in lines if line.direction == CREDIT)
    if debits != credits:
        raise UnbalancedTransactionError(f"Debits {debits} != credits {credits} for {reference}")

    with transaction.atomic():
        txn = LedgerTransaction.objects.create(
            kind=kind, reference=reference, user=user, description=description[:255],
            pay_in=pay_in, allocation=allocation,
        )
        LedgerEntry.objects.bulk_create(
            [LedgerEntry(transaction=txn, account=l.account, direction=l.direction, amount=l.amount) for l in lines]
        )
    return txn


def transfer(*, kind, reference, from_account, to_account, amount, **kwargs):
    """Convenience: move `amount` from one account to another (debit source, credit destination)."""
    return post_transaction(
        kind=kind,
        reference=reference,
        lines=[Line(from_account, DEBIT, amount), Line(to_account, CREDIT, amount)],
        **kwargs,
    )


# --- balances ----------------------------------------------------------------

_SIGNED_AMOUNT = Case(
    When(direction=CREDIT, then=F("amount")),
    default=-F("amount"),
    output_field=BigIntegerField(),
)


def _sum_signed(qs) -> int:
    return int(qs.aggregate(b=Coalesce(Sum(_SIGNED_AMOUNT), Value(0), output_field=BigIntegerField()))["b"])


def get_balance(account: LedgerAccount) -> int:
    return _sum_signed(LedgerEntry.objects.filter(account=account))


def get_balances(account_ids) -> dict:
    rows = (
        LedgerEntry.objects.filter(account_id__in=list(account_ids))
        .values("account_id")
        .annotate(b=Sum(_SIGNED_AMOUNT))
    )
    result = {account_id: 0 for account_id in account_ids}
    result.update({row["account_id"]: int(row["b"]) for row in rows})
    return result


def wallet_balances(user) -> dict:
    """{wallet_id: balance_kobo} for all of the user's savings wallets that have a ledger account."""
    accounts = LedgerAccount.objects.filter(user=user, kind=AccountKind.SAVINGS).values_list("id", "wallet_id")
    balances = get_balances([a for a, _ in accounts])
    return {wallet_id: balances[account_id] for account_id, wallet_id in accounts}


def user_balance_summary(user) -> dict:
    accounts = list(LedgerAccount.objects.filter(user=user).values_list("id", "kind"))
    balances = get_balances([a for a, _ in accounts])
    totals = {kind: 0 for kind in AccountKind.values}
    for account_id, kind in accounts:
        totals[kind] += balances[account_id]
    return {
        "collection": totals[AccountKind.COLLECTION],
        "savings": totals[AccountKind.SAVINGS],
        "in_transit": totals[AccountKind.IN_TRANSIT],
        # Money that should physically sit in the user's HePaid wallet (reconciliation target).
        "total_held": sum(totals[k] for k in USER_HELD_KINDS),
        "paid_out": totals[AccountKind.EXTERNAL],
        "fees_paid": totals[AccountKind.FEES],
        "currency": "NGN",
    }


def global_ledger_sum() -> int:
    """Always 0 if every journal balanced. Used by tests and reconciliation."""
    return _sum_signed(LedgerEntry.objects.all())


def unbalanced_transactions():
    """Journals whose own entries do not net to zero (should always be empty)."""
    return (
        LedgerTransaction.objects.annotate(net=Coalesce(Sum(Case(
            When(entries__direction=CREDIT, then=F("entries__amount")),
            default=-F("entries__amount"),
            output_field=BigIntegerField(),
        )), Value(0), output_field=BigIntegerField()))
        .exclude(net=0)
    )

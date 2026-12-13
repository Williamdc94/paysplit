"""Pay-ins and the split run. Every trigger (webhook, schedule, manual) goes through
run_split_for_cycle(), which locks the cycle row so a cycle can never be split twice."""

from dataclasses import dataclass
from enum import StrEnum

from django.db import transaction
from django.utils import timezone

from core.money import require_positive_kobo
from ledger import services as ledger
from ledger.models import AccountKind, LedgerTransaction
from rules.models import SplitRule

from .engine import Outcome, RuleSpec, compute_split
from .models import Allocation, PayCycle, PayIn, TriggerSource


class PayInConflict(Exception):
    """Same reference already recorded with different details: refuse, never guess."""


class SplitError(Exception):
    pass


def cycle_key_for(when=None) -> str:
    return timezone.localtime(when or timezone.now()).strftime("%Y-%m")


def _lock_cycle(user, cycle_key, create: bool):
    if create:
        PayCycle.objects.get_or_create(user=user, cycle_key=cycle_key)  # handles the insert race
    return PayCycle.objects.select_for_update().filter(user=user, cycle_key=cycle_key).first()


# --- pay-ins -----------------------------------------------------------------

@dataclass
class PayInResult:
    pay_in: PayIn
    created: bool


def record_pay_in(*, user, amount, reference, received_at=None, source=PayIn.Source.HEPAID, narration="",
                  fee=0):
    """Record money arriving in the user's collection account, exactly once per reference.

    `amount` is what landed in the wallet (net). If a pay-in fee was charged to the user it is
    passed as `fee` and recorded as its own ledger line (gross = amount + fee came in).
    Pay-ins received before the cycle's split has run are added to the cycle's pay_in_amount.
    Pay-ins after the split stay as unallocated balance.
    """
    require_positive_kobo(amount)
    if fee:
        require_positive_kobo(fee, "fee")
    reference = (reference or "").strip()
    if not reference:
        raise ValueError("A pay-in reference is required.")
    received_at = received_at or timezone.now()

    with transaction.atomic():
        cycle = _lock_cycle(user, cycle_key_for(received_at), create=True)
        # Checked AFTER taking the lock, so concurrent deliveries of the same pay-in serialise here.
        existing = PayIn.objects.filter(reference=reference).first()
        if existing is not None:
            if existing.user_id != user.pk or existing.amount != amount:
                raise PayInConflict(f"Pay-in {reference} already recorded with different details.")
            return PayInResult(existing, created=False)

        counted = cycle.status == PayCycle.Status.PENDING
        pay_in = PayIn.objects.create(
            user=user, cycle=cycle, reference=reference, amount=amount, fee=fee, source=source,
            received_at=received_at, counted_in_cycle=counted, narration=narration[:255],
        )
        lines = [
            ledger.Line(ledger.get_clearing_account(), ledger.DEBIT, amount + fee),
            ledger.Line(ledger.get_user_account(user, AccountKind.COLLECTION), ledger.CREDIT, amount),
        ]
        if fee:
            lines.append(ledger.Line(ledger.get_user_account(user, AccountKind.FEES), ledger.CREDIT, fee))
        ledger.post_transaction(
            kind=LedgerTransaction.Kind.PAY_IN,
            reference=f"payin:{reference}",
            lines=lines,
            user=user,
            description=f"Pay-in {reference}",
            pay_in=pay_in,
        )
        if counted:
            cycle.pay_in_amount += amount
            cycle.save(update_fields=["pay_in_amount", "updated_at"])
    return PayInResult(pay_in, created=True)


# --- split run -----------------------------------------------------------------

class SplitOutcome(StrEnum):
    COMPLETED = "completed"
    ALREADY_COMPLETED = "already_completed"
    NO_PAY_IN = "no_pay_in"
    NO_ACTIVE_RULES = "no_active_rules"


@dataclass
class SplitRunResult:
    outcome: SplitOutcome
    cycle: PayCycle | None

    @property
    def ran(self) -> bool:
        return self.outcome == SplitOutcome.COMPLETED


def active_rules_for_split(user):
    return list(
        SplitRule.objects.filter(user=user, is_active=True)
        .select_related("wallet", "beneficiary")
        .order_by("priority", "created_at", "id")
    )


def allocation_reference(cycle: PayCycle, position: int) -> str:
    """Deterministic and stable: the same allocation always gets the same reference."""
    return f"ps-{cycle.id.hex}-{position:03d}"


def run_split_for_cycle(*, user, cycle_key, trigger_source) -> SplitRunResult:
    if trigger_source not in TriggerSource.values:
        raise ValueError(f"Unknown trigger source {trigger_source!r}")

    with transaction.atomic():
        cycle = _lock_cycle(user, cycle_key, create=False)
        if cycle is None or cycle.pay_in_amount == 0:
            return SplitRunResult(SplitOutcome.NO_PAY_IN, cycle)
        if cycle.status == PayCycle.Status.COMPLETED:
            return SplitRunResult(SplitOutcome.ALREADY_COMPLETED, cycle)

        rules = active_rules_for_split(user)
        if not rules:
            # Leave the cycle pending so the user can add rules and split this month's money.
            return SplitRunResult(SplitOutcome.NO_ACTIVE_RULES, cycle)

        result = compute_split(
            cycle.pay_in_amount,
            [RuleSpec(rule_id=r.id, rule_type=r.rule_type, value=r.value, priority=r.priority) for r in rules],
        )

        collection = ledger.get_user_account(user, AccountKind.COLLECTION)
        if result.total_allocated > ledger.get_balance(collection):
            raise SplitError("Collection balance does not cover this split; refusing to run.")

        rules_by_id = {r.id: r for r in rules}
        in_transit = None
        for line in result.lines:
            rule = rules_by_id[line.rule.rule_id]
            to_wallet = rule.wallet_id is not None
            if line.outcome == Outcome.SKIPPED_INSUFFICIENT_FUNDS:
                status = Allocation.Status.SKIPPED_INSUFFICIENT_FUNDS
            elif line.outcome == Outcome.SKIPPED_ZERO_AMOUNT:
                status = Allocation.Status.SKIPPED_ZERO_AMOUNT
            elif to_wallet:
                status = Allocation.Status.SETTLED
            else:
                status = Allocation.Status.PENDING_TRANSFER

            allocation = Allocation.objects.create(
                cycle=cycle,
                rule=rule,
                position=line.position,
                destination_type=rule.destination_type,
                destination_name=rule.destination_name,
                wallet=rule.wallet,
                beneficiary=rule.beneficiary,
                rule_type=rule.rule_type,
                rule_value=rule.value,
                requested_amount=line.requested_amount,
                amount=line.amount,
                status=status,
                reference=allocation_reference(cycle, line.position),
            )
            if line.amount == 0:
                continue
            if to_wallet:
                destination = ledger.get_wallet_account(rule.wallet)
            else:
                # Reserve the money now; Phase 2 settles it to the beneficiary or returns it.
                in_transit = in_transit or ledger.get_user_account(user, AccountKind.IN_TRANSIT)
                destination = in_transit
            ledger.transfer(
                kind=LedgerTransaction.Kind.ALLOCATION,
                reference=f"alloc:{allocation.reference}",
                from_account=collection,
                to_account=destination,
                amount=line.amount,
                user=user,
                description=f"{cycle.cycle_key} split to {allocation.destination_name}",
                allocation=allocation,
            )

        cycle.status = PayCycle.Status.COMPLETED
        cycle.trigger_source = trigger_source
        cycle.completed_at = timezone.now()
        cycle.total_allocated = result.total_allocated
        cycle.leftover = result.leftover
        cycle.save()
    return SplitRunResult(SplitOutcome.COMPLETED, cycle)

"""The split engine: a PURE function. No database, no I/O, integers only.

Rules (from the project brief):
- Percentages are computed on the PAY-IN amount and rounded DOWN to the kobo.
- Rules run in priority order (stable: ties keep the caller's order).
- A rule the remaining money cannot fully cover is skipped (no partial payments);
  processing continues with the next rule.
- The leftover (including rounding remainder) stays unallocated.
- Invariant: sum(allocated amounts) + leftover == pay_in_amount.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Iterable

from core.money import BPS_DENOMINATOR, is_kobo, percent_of

FIXED = "fixed"
PERCENT = "percent"


class SplitInputError(ValueError):
    pass


class SplitInvariantError(AssertionError):
    pass


class Outcome(StrEnum):
    ALLOCATED = "allocated"
    SKIPPED_INSUFFICIENT_FUNDS = "skipped_insufficient_funds"
    SKIPPED_ZERO_AMOUNT = "skipped_zero_amount"


@dataclass(frozen=True)
class RuleSpec:
    rule_id: Any
    rule_type: str  # "fixed" (value in kobo) | "percent" (value in basis points)
    value: int
    priority: int = 0


@dataclass(frozen=True)
class AllocationLine:
    rule: RuleSpec
    position: int  # 1-based order in which the rule was processed
    requested_amount: int  # what the rule asked for
    amount: int  # what was actually allocated (0 when skipped)
    outcome: Outcome


@dataclass(frozen=True)
class SplitResult:
    pay_in_amount: int
    lines: tuple[AllocationLine, ...]
    total_allocated: int
    leftover: int


def _validate_rule(rule: RuleSpec) -> None:
    if not is_kobo(rule.value) or not is_kobo(rule.priority):
        raise SplitInputError(f"Rule {rule.rule_id}: value and priority must be integers.")
    if rule.rule_type == FIXED:
        if rule.value <= 0:
            raise SplitInputError(f"Rule {rule.rule_id}: fixed amount must be positive.")
    elif rule.rule_type == PERCENT:
        if not 0 < rule.value <= BPS_DENOMINATOR:
            raise SplitInputError(f"Rule {rule.rule_id}: percentage must be 1..10000 basis points.")
    else:
        raise SplitInputError(f"Rule {rule.rule_id}: unknown rule type {rule.rule_type!r}.")


def requested_amount(pay_in_amount: int, rule: RuleSpec) -> int:
    if rule.rule_type == FIXED:
        return rule.value
    return percent_of(pay_in_amount, rule.value)


def compute_split(pay_in_amount: int, rules: Iterable[RuleSpec]) -> SplitResult:
    if not is_kobo(pay_in_amount) or pay_in_amount <= 0:
        raise SplitInputError("pay_in_amount must be a positive integer number of kobo.")
    rules = list(rules)
    for rule in rules:
        _validate_rule(rule)

    ordered = sorted(rules, key=lambda r: r.priority)  # sorted() is stable
    remaining = pay_in_amount
    lines = []
    for position, rule in enumerate(ordered, start=1):
        wanted = requested_amount(pay_in_amount, rule)
        if wanted <= 0:
            outcome, amount = Outcome.SKIPPED_ZERO_AMOUNT, 0
        elif wanted > remaining:
            outcome, amount = Outcome.SKIPPED_INSUFFICIENT_FUNDS, 0
        else:
            outcome, amount = Outcome.ALLOCATED, wanted
            remaining -= wanted
        lines.append(AllocationLine(rule, position, wanted, amount, outcome))

    total = sum(line.amount for line in lines)
    if total + remaining != pay_in_amount or remaining < 0:
        raise SplitInvariantError(f"split does not add up: {total} + {remaining} != {pay_in_amount}")
    return SplitResult(pay_in_amount, tuple(lines), total, remaining)

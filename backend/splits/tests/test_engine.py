"""Pure split-engine tests (no database)."""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from splits.engine import Outcome, RuleSpec, SplitInputError, compute_split

NAIRA = 100


def fixed(rid, naira, priority=0):
    return RuleSpec(rid, "fixed", naira * NAIRA, priority)


def pct(rid, bps, priority=0):
    return RuleSpec(rid, "percent", bps, priority)


def test_claude_md_example_600k():
    rules = [pct("emergency", 1000, 1), fixed("mum", 100_000, 2), fixed("brother", 50_000, 3), fixed("save", 200_000, 4)]
    result = compute_split(600_000 * NAIRA, rules)
    assert [line.amount for line in result.lines] == [60_000 * NAIRA, 100_000 * NAIRA, 50_000 * NAIRA, 200_000 * NAIRA]
    assert all(line.outcome == Outcome.ALLOCATED for line in result.lines)
    assert result.total_allocated == 410_000 * NAIRA
    assert result.leftover == 190_000 * NAIRA


def test_percentage_rounds_down_to_the_kobo():
    # 33.33% of 1,000,001 kobo = 333,300.3333 -> 333,300
    result = compute_split(1_000_001, [pct("a", 3333)])
    assert result.lines[0].amount == 333_300
    assert result.leftover == 1_000_001 - 333_300


def test_rounding_remainder_stays_in_leftover():
    # three 33.33% rules on 100 kobo: 33 each, 1 kobo left over (+0.01% unallocated share)
    result = compute_split(100, [pct("a", 3333, 1), pct("b", 3333, 2), pct("c", 3334, 3)])
    assert [line.amount for line in result.lines] == [33, 33, 33]
    assert result.leftover == 1
    assert result.total_allocated + result.leftover == 100


def test_percentages_are_on_pay_in_not_on_remaining():
    result = compute_split(1000 * NAIRA, [fixed("a", 500, 1), pct("b", 5000, 2)])
    assert result.lines[1].amount == 500 * NAIRA  # 50% of 1000, not 50% of the remaining 500


def test_uncoverable_rule_is_skipped_and_later_rules_still_run():
    rules = [fixed("big", 400, 1), fixed("too_big", 700, 2), fixed("small", 100, 3)]
    result = compute_split(1000 * NAIRA, rules)
    outcomes = [line.outcome for line in result.lines]
    assert outcomes == [Outcome.ALLOCATED, Outcome.SKIPPED_INSUFFICIENT_FUNDS, Outcome.ALLOCATED]
    assert result.lines[1].amount == 0
    assert result.lines[1].requested_amount == 700 * NAIRA
    assert result.total_allocated == 500 * NAIRA
    assert result.leftover == 500 * NAIRA


def test_exactly_covering_rule_is_allocated():
    result = compute_split(1000, [RuleSpec("a", "fixed", 1000, 0)])
    assert result.lines[0].outcome == Outcome.ALLOCATED
    assert result.leftover == 0


def test_percent_rounding_to_zero_is_skipped():
    result = compute_split(99, [pct("tiny", 1)])  # 0.01% of 99 kobo = 0
    assert result.lines[0].outcome == Outcome.SKIPPED_ZERO_AMOUNT
    assert result.leftover == 99


def test_priority_order_with_stable_ties():
    rules = [fixed("third", 1, 5), fixed("first", 1, 1), fixed("second", 1, 1)]
    result = compute_split(1000 * NAIRA, rules)
    assert [line.rule.rule_id for line in result.lines] == ["first", "second", "third"]
    assert [line.position for line in result.lines] == [1, 2, 3]


def test_no_rules_everything_is_leftover():
    result = compute_split(5000, [])
    assert result.lines == ()
    assert result.leftover == 5000


@pytest.mark.parametrize("bad", [0, -1, 1.5, "100", True, None])
def test_rejects_invalid_pay_in(bad):
    with pytest.raises(SplitInputError):
        compute_split(bad, [])


@pytest.mark.parametrize(
    "rule",
    [
        RuleSpec("a", "fixed", 0),
        RuleSpec("a", "fixed", 10.5),
        RuleSpec("a", "percent", 0),
        RuleSpec("a", "percent", 10_001),
        RuleSpec("a", "weird", 10),
    ],
)
def test_rejects_invalid_rules(rule):
    with pytest.raises(SplitInputError):
        compute_split(1000, [rule])


rule_strategy = st.one_of(
    st.builds(lambda v, p: RuleSpec(object(), "fixed", v, p), st.integers(1, 10**11), st.integers(0, 20)),
    st.builds(lambda v, p: RuleSpec(object(), "percent", v, p), st.integers(1, 10_000), st.integers(0, 20)),
)


@settings(max_examples=500, deadline=None)
@given(pay_in=st.integers(1, 10**12), rules=st.lists(rule_strategy, max_size=15))
def test_invariant_sum_plus_leftover_equals_pay_in(pay_in, rules):
    result = compute_split(pay_in, rules)
    assert sum(line.amount for line in result.lines) + result.leftover == pay_in
    assert result.leftover >= 0
    remaining = pay_in
    for line in result.lines:
        rule = line.rule
        expected = rule.value if rule.rule_type == "fixed" else pay_in * rule.value // 10_000
        assert line.requested_amount == expected
        if rule.rule_type == "percent":
            # rounded DOWN: never more than the exact share, and less than 1 kobo below it
            assert line.requested_amount * 10_000 <= pay_in * rule.value < (line.requested_amount + 1) * 10_000
        if line.outcome == Outcome.ALLOCATED:
            assert 0 < line.amount == expected <= remaining
            remaining -= line.amount
        else:
            assert line.amount == 0
            assert expected == 0 or expected > remaining
    assert remaining == result.leftover
    priorities = [line.rule.priority for line in result.lines]
    assert priorities == sorted(priorities)

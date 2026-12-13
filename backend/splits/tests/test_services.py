"""record_pay_in + run_split_for_cycle against the database and the ledger."""

import random
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from django.db import IntegrityError, connection, transaction

from conftest import NAIRA, make_user
from ledger import services as ledger
from ledger.models import AccountKind, LedgerEntry, LedgerTransaction
from rules.models import SplitRule
from splits.models import Allocation, PayCycle, PayIn
from splits.services import (
    PayInConflict,
    SplitOutcome,
    cycle_key_for,
    record_pay_in,
    run_split_for_cycle,
)

pytestmark = pytest.mark.django_db
LAGOS = ZoneInfo("Africa/Lagos")
DEC_15 = datetime(2026, 12, 15, 9, 0, tzinfo=LAGOS)


def pay(user, naira, ref="payin-1", when=DEC_15):
    return record_pay_in(user=user, amount=naira * NAIRA, reference=ref, received_at=when)


def split(user, key="2026-12", source="manual"):
    return run_split_for_cycle(user=user, cycle_key=key, trigger_source=source)


def balance(user, kind):
    return ledger.get_balance(ledger.get_user_account(user, kind))


def assert_every_journal_balances():
    assert not ledger.unbalanced_transactions().exists()
    assert ledger.global_ledger_sum() == 0


# --- the acceptance example ---------------------------------------------------

def test_600k_example_end_to_end(example_setup):
    user = example_setup["user"]
    pay(user, 600_000)
    result = split(user)

    assert result.outcome == SplitOutcome.COMPLETED
    cycle = result.cycle
    assert cycle.status == PayCycle.Status.COMPLETED
    assert cycle.pay_in_amount == 600_000 * NAIRA
    assert cycle.total_allocated == 410_000 * NAIRA
    assert cycle.leftover == 190_000 * NAIRA

    allocations = list(cycle.allocations.order_by("position"))
    assert [a.amount for a in allocations] == [60_000 * NAIRA, 100_000 * NAIRA, 50_000 * NAIRA, 200_000 * NAIRA]
    assert [a.status for a in allocations] == ["settled", "pending_transfer", "pending_transfer", "settled"]
    assert sum(a.amount for a in allocations) + cycle.leftover == cycle.pay_in_amount

    # Ledger reflects it exactly.
    assert balance(user, AccountKind.COLLECTION) == 190_000 * NAIRA
    assert balance(user, AccountKind.IN_TRANSIT) == 150_000 * NAIRA
    assert ledger.get_balance(ledger.get_wallet_account(example_setup["emergency"])) == 60_000 * NAIRA
    assert ledger.get_balance(ledger.get_wallet_account(example_setup["savings"])) == 200_000 * NAIRA
    summary = ledger.user_balance_summary(user)
    assert summary["total_held"] == 600_000 * NAIRA
    assert ledger.get_balance(ledger.get_clearing_account()) == -600_000 * NAIRA
    assert_every_journal_balances()


def test_allocation_references_are_deterministic_and_unique(example_setup):
    user = example_setup["user"]
    pay(user, 600_000)
    cycle = split(user).cycle
    refs = list(cycle.allocations.order_by("position").values_list("reference", flat=True))
    assert refs == [f"ps-{cycle.id.hex}-{i:03d}" for i in range(1, 5)]


def test_snapshot_survives_rule_changes(example_setup):
    user = example_setup["user"]
    pay(user, 600_000)
    cycle = split(user).cycle
    rule = example_setup["rules"][1]
    rule.value = 1 * NAIRA
    rule.save()
    rule.delete()
    alloc = cycle.allocations.get(position=2)
    assert alloc.rule is None
    assert alloc.rule_value == 100_000 * NAIRA
    assert alloc.destination_name == "Mum"


# --- idempotency ----------------------------------------------------------------

def test_running_same_cycle_twice_creates_nothing(example_setup):
    user = example_setup["user"]
    pay(user, 600_000)
    first = split(user, source="pay_in")
    counts = (Allocation.objects.count(), LedgerTransaction.objects.count(), LedgerEntry.objects.count())

    for source in ("pay_in", "schedule", "manual"):
        again = split(user, source=source)
        assert again.outcome == SplitOutcome.ALREADY_COMPLETED
        assert not again.ran

    assert (Allocation.objects.count(), LedgerTransaction.objects.count(), LedgerEntry.objects.count()) == counts
    assert PayCycle.objects.get(pk=first.cycle.pk).trigger_source == "pay_in"


def test_database_forbids_a_second_cycle_with_the_same_key(user):
    PayCycle.objects.create(user=user, cycle_key="2026-12")
    with pytest.raises(IntegrityError), transaction.atomic():
        PayCycle.objects.create(user=user, cycle_key="2026-12")


def test_same_pay_in_reference_is_recorded_once(user):
    first = pay(user, 1000, ref="evt-abc")
    second = pay(user, 1000, ref="evt-abc")
    assert first.created and not second.created
    assert PayIn.objects.count() == 1
    assert LedgerTransaction.objects.filter(kind="pay_in").count() == 1
    assert PayCycle.objects.get(user=user).pay_in_amount == 1000 * NAIRA
    assert balance(user, AccountKind.COLLECTION) == 1000 * NAIRA


def test_same_reference_with_different_amount_is_refused(user):
    pay(user, 1000, ref="evt-abc")
    with pytest.raises(PayInConflict):
        pay(user, 2000, ref="evt-abc")
    assert balance(user, AccountKind.COLLECTION) == 1000 * NAIRA


@pytest.mark.django_db(transaction=True)
def test_concurrent_split_runs_only_once(example_setup):
    if connection.vendor != "postgresql":
        pytest.skip("Row locks need PostgreSQL (run with TEST_DB=neon).")
    user = example_setup["user"]
    pay(user, 600_000)

    barrier = threading.Barrier(4)
    outcomes, errors = [], []

    def worker():
        try:
            barrier.wait()
            outcomes.append(split(user).outcome)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    assert sorted(outcomes) == sorted([SplitOutcome.COMPLETED] + [SplitOutcome.ALREADY_COMPLETED] * 3)
    assert Allocation.objects.count() == 4
    assert balance(user, AccountKind.COLLECTION) == 190_000 * NAIRA


@pytest.mark.django_db(transaction=True)
def test_concurrent_duplicate_pay_in_recorded_once(user):
    if connection.vendor != "postgresql":
        pytest.skip("Row locks need PostgreSQL (run with TEST_DB=neon).")
    barrier = threading.Barrier(4)
    errors = []

    def worker():
        try:
            barrier.wait()
            pay(user, 600_000, ref="evt-dup")
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    assert PayIn.objects.count() == 1
    assert PayCycle.objects.get(user=user).pay_in_amount == 600_000 * NAIRA
    assert balance(user, AccountKind.COLLECTION) == 600_000 * NAIRA


# --- multiple pay-ins ----------------------------------------------------------------

def test_pay_ins_before_split_are_added_together(example_setup):
    user = example_setup["user"]
    pay(user, 400_000, ref="p1")
    pay(user, 200_000, ref="p2", when=datetime(2026, 12, 20, tzinfo=LAGOS))
    cycle = PayCycle.objects.get(user=user, cycle_key="2026-12")
    assert cycle.pay_in_amount == 600_000 * NAIRA
    assert LedgerTransaction.objects.filter(kind="pay_in").count() == 2

    result = split(user)
    assert result.cycle.total_allocated == 410_000 * NAIRA
    assert result.cycle.leftover == 190_000 * NAIRA


def test_pay_in_after_split_stays_unallocated(example_setup):
    user = example_setup["user"]
    pay(user, 600_000, ref="p1")
    split(user)
    late = pay(user, 50_000, ref="p2", when=datetime(2026, 12, 28, tzinfo=LAGOS))

    assert late.created and not late.pay_in.counted_in_cycle
    cycle = PayCycle.objects.get(user=user, cycle_key="2026-12")
    assert cycle.pay_in_amount == 600_000 * NAIRA  # unchanged; the cycle stays consistent
    assert balance(user, AccountKind.COLLECTION) == (190_000 + 50_000) * NAIRA
    assert split(user).outcome == SplitOutcome.ALREADY_COMPLETED
    assert_every_journal_balances()


def test_pay_in_goes_to_the_cycle_of_its_lagos_date(user):
    # 23:30 UTC on 30 Nov is 00:30 on 1 Dec in Lagos.
    when = datetime(2026, 11, 30, 23, 30, tzinfo=ZoneInfo("UTC"))
    assert cycle_key_for(when) == "2026-12"
    pay(user, 1000, when=when)
    assert PayCycle.objects.get(user=user).cycle_key == "2026-12"


# --- edge cases -----------------------------------------------------------------

def test_insufficient_funds_rule_is_skipped_and_later_rules_run(user, make_wallet, make_beneficiary):
    a, c = make_wallet(user, "A"), make_wallet(user, "C")
    b = make_beneficiary(user, "B")
    SplitRule.objects.create(user=user, wallet=a, rule_type="fixed", value=400 * NAIRA, priority=1)
    SplitRule.objects.create(user=user, beneficiary=b, rule_type="fixed", value=700 * NAIRA, priority=2)
    SplitRule.objects.create(user=user, wallet=c, rule_type="fixed", value=100 * NAIRA, priority=3)
    pay(user, 1000)

    cycle = split(user).cycle
    statuses = list(cycle.allocations.order_by("position").values_list("status", "amount"))
    assert statuses == [
        ("settled", 400 * NAIRA),
        ("skipped_insufficient_funds", 0),
        ("settled", 100 * NAIRA),
    ]
    assert cycle.leftover == 500 * NAIRA
    assert balance(user, AccountKind.IN_TRANSIT) == 0
    # Skipped allocations write no ledger entries.
    assert not LedgerTransaction.objects.filter(allocation__status="skipped_insufficient_funds").exists()


def test_inactive_rules_are_ignored(example_setup):
    user = example_setup["user"]
    SplitRule.objects.filter(pk=example_setup["rules"][3].pk).update(is_active=False)
    pay(user, 600_000)
    cycle = split(user).cycle
    assert cycle.allocations.count() == 3
    assert cycle.leftover == 390_000 * NAIRA


def test_no_pay_in_means_nothing_to_split(example_setup):
    result = split(example_setup["user"])
    assert result.outcome == SplitOutcome.NO_PAY_IN
    assert not PayCycle.objects.exists()


def test_no_active_rules_leaves_cycle_pending_for_later(user, make_wallet):
    pay(user, 1000)
    result = split(user)
    assert result.outcome == SplitOutcome.NO_ACTIVE_RULES
    assert result.cycle.status == PayCycle.Status.PENDING

    SplitRule.objects.create(user=user, wallet=make_wallet(user), rule_type="percent", value=5000)
    assert split(user).outcome == SplitOutcome.COMPLETED


def test_unknown_trigger_source_rejected(user):
    with pytest.raises(ValueError):
        split(user, source="hacker")


def test_split_only_touches_its_own_user(example_setup, make_wallet):
    other = make_user(email="other@example.com")
    SplitRule.objects.create(user=other, wallet=make_wallet(other), rule_type="percent", value=10_000)
    pay(other, 999, ref="other-pay")
    pay(example_setup["user"], 600_000)
    split(example_setup["user"])
    assert PayCycle.objects.get(user=other).status == PayCycle.Status.PENDING
    assert balance(other, AccountKind.COLLECTION) == 999 * NAIRA


@pytest.mark.parametrize("seed", range(8))
def test_random_splits_always_add_up_in_db_and_ledger(seed, user, make_wallet, make_beneficiary):
    rng = random.Random(seed)
    for i in range(rng.randint(1, 8)):
        dest = (
            {"wallet": make_wallet(user, f"W{i}")}
            if rng.random() < 0.5
            else {"beneficiary": make_beneficiary(user, f"B{i}")}
        )
        if rng.random() < 0.5:
            SplitRule.objects.create(user=user, rule_type="percent", value=rng.randint(1, 3000), priority=i, **dest)
        else:
            SplitRule.objects.create(
                user=user, rule_type="fixed", value=rng.randint(100, 300_000 * NAIRA), priority=i, **dest
            )
    pay_in = rng.randint(1, 1_000_000 * NAIRA)
    record_pay_in(user=user, amount=pay_in, reference=f"r{seed}", received_at=DEC_15)
    cycle = split(user).cycle

    allocated = sum(cycle.allocations.values_list("amount", flat=True))
    assert allocated + cycle.leftover == pay_in
    assert balance(user, AccountKind.COLLECTION) == cycle.leftover
    assert ledger.user_balance_summary(user)["total_held"] == pay_in
    assert_every_journal_balances()

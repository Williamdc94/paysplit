import pytest
from django.db import DatabaseError, IntegrityError, connection, transaction

from ledger import services as ledger
from ledger.models import AccountKind, AppendOnlyError, LedgerAccount, LedgerEntry, LedgerTransaction
from ledger.services import CREDIT, DEBIT, LedgerError, Line, UnbalancedTransactionError

pytestmark = pytest.mark.django_db


@pytest.fixture
def accounts(user):
    return ledger.get_clearing_account(), ledger.get_user_account(user, AccountKind.COLLECTION)


def test_balanced_journal_is_posted(accounts, user):
    clearing, collection = accounts
    txn = ledger.transfer(kind="pay_in", reference="r1", from_account=clearing, to_account=collection,
                          amount=5000, user=user)
    assert txn.entries.count() == 2
    assert ledger.get_balance(collection) == 5000
    assert ledger.get_balance(clearing) == -5000
    assert ledger.global_ledger_sum() == 0


def test_multi_line_journal_with_fee_is_balanced(accounts, user):
    clearing, collection = accounts
    fees = ledger.get_user_account(user, AccountKind.FEES)
    ledger.post_transaction(
        kind="pay_in", reference="r1", user=user,
        lines=[Line(clearing, DEBIT, 10_000), Line(collection, CREDIT, 9_950), Line(fees, CREDIT, 50)],
    )
    assert ledger.get_balance(collection) == 9_950
    assert ledger.get_balance(fees) == 50
    assert not ledger.unbalanced_transactions().exists()


def test_unbalanced_journal_is_rejected_and_nothing_written(accounts):
    clearing, collection = accounts
    with pytest.raises(UnbalancedTransactionError):
        ledger.post_transaction(
            kind="pay_in", reference="bad", lines=[Line(clearing, DEBIT, 100), Line(collection, CREDIT, 99)]
        )
    assert not LedgerTransaction.objects.exists()
    assert not LedgerEntry.objects.exists()


@pytest.mark.parametrize("amount", [0, -5, 10.0, "100", True, None])
def test_non_integer_or_non_positive_amounts_rejected(accounts, amount):
    clearing, collection = accounts
    with pytest.raises(LedgerError):
        ledger.post_transaction(
            kind="pay_in", reference="bad", lines=[Line(clearing, DEBIT, amount), Line(collection, CREDIT, amount)]
        )
    assert not LedgerEntry.objects.exists()


def test_single_line_journal_rejected(accounts):
    with pytest.raises(UnbalancedTransactionError):
        ledger.post_transaction(kind="pay_in", reference="bad", lines=[Line(accounts[0], DEBIT, 1)])


def test_duplicate_reference_rejected(accounts):
    clearing, collection = accounts
    ledger.transfer(kind="pay_in", reference="same", from_account=clearing, to_account=collection, amount=1)
    with pytest.raises(IntegrityError), transaction.atomic():
        ledger.transfer(kind="pay_in", reference="same", from_account=clearing, to_account=collection, amount=1)
    assert ledger.get_balance(collection) == 1


def test_entries_cannot_be_updated_or_deleted(accounts):
    clearing, collection = accounts
    txn = ledger.transfer(kind="pay_in", reference="r1", from_account=clearing, to_account=collection, amount=100)
    entry = txn.entries.first()

    entry.amount = 1
    with pytest.raises(AppendOnlyError):
        entry.save()
    with pytest.raises(AppendOnlyError):
        entry.delete()
    with pytest.raises(AppendOnlyError):
        LedgerEntry.objects.filter(pk=entry.pk).update(amount=1)
    with pytest.raises(AppendOnlyError):
        LedgerEntry.objects.all().delete()
    with pytest.raises(AppendOnlyError):
        txn.delete()
    with pytest.raises(AppendOnlyError):
        LedgerTransaction.objects.all().update(description="x")
    assert ledger.get_balance(collection) == 100


def test_database_trigger_blocks_raw_sql_mutation(accounts):
    if connection.vendor != "postgresql":
        pytest.skip("Append-only trigger is PostgreSQL only (run with TEST_DB=neon).")
    clearing, collection = accounts
    ledger.transfer(kind="pay_in", reference="r1", from_account=clearing, to_account=collection, amount=100)
    for sql in ("UPDATE ledger_ledgerentry SET amount = 1", "DELETE FROM ledger_ledgerentry"):
        with pytest.raises(DatabaseError), transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(sql)
    assert ledger.get_balance(collection) == 100


def test_account_singletons_are_enforced(user):
    a = ledger.get_user_account(user, AccountKind.COLLECTION)
    assert ledger.get_user_account(user, AccountKind.COLLECTION) == a
    with pytest.raises(IntegrityError), transaction.atomic():
        LedgerAccount.objects.create(user=user, kind=AccountKind.COLLECTION, name="dupe")


def test_savings_account_must_have_wallet(user):
    with pytest.raises(IntegrityError), transaction.atomic():
        LedgerAccount.objects.create(user=user, kind=AccountKind.SAVINGS, name="no wallet")


def test_balance_summary(user, make_wallet):
    clearing = ledger.get_clearing_account()
    collection = ledger.get_user_account(user, AccountKind.COLLECTION)
    wallet = ledger.get_wallet_account(make_wallet(user))
    ledger.transfer(kind="pay_in", reference="p", from_account=clearing, to_account=collection, amount=1000)
    ledger.transfer(kind="allocation", reference="a", from_account=collection, to_account=wallet, amount=300)
    summary = ledger.user_balance_summary(user)
    assert summary["collection"] == 700
    assert summary["savings"] == 300
    assert summary["total_held"] == 1000

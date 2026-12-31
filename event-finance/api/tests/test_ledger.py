import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tally import ledger
from tally.models import JournalLine, LedgerImmutableError


def test_rejects_unbalanced(session):
    with pytest.raises(ledger.UnbalancedEntry):
        ledger.post(session, "bad", [ledger.Line("a", debit_cents=100), ledger.Line("b", credit_cents=99)], "test")


def test_rejects_two_sided_line(session):
    with pytest.raises(ledger.UnbalancedEntry):
        ledger.post(session, "bad", [ledger.Line("a", 5, 5), ledger.Line("b", credit_cents=0)], "test")


def test_reversal_zeroes_accounts(session):
    e = ledger.post(session, "x", [ledger.Line("a", debit_cents=500), ledger.Line("b", credit_cents=500)], "test")
    ledger.reverse(session, e.id, "test")
    assert ledger.balances(session) == {"a": 0, "b": 0}


def test_lines_are_immutable(session):
    ledger.post(session, "x", [ledger.Line("a", debit_cents=1), ledger.Line("b", credit_cents=1)], "test")
    line = session.query(JournalLine).first()
    line.debit_cents = 2
    with pytest.raises(LedgerImmutableError):
        session.flush()
    session.rollback()


def test_entries_cannot_be_deleted(session):
    e = ledger.post(session, "x", [ledger.Line("a", debit_cents=1), ledger.Line("b", credit_cents=1)], "test")
    session.delete(e)
    with pytest.raises(LedgerImmutableError):
        session.flush()
    session.rollback()


amounts = st.lists(st.integers(min_value=1, max_value=10_000_000), min_size=1, max_size=6)
accounts = st.sampled_from(["assets:cash", "liabilities:payouts_payable", "expenses:travel:flight", "equity:x"])


@settings(max_examples=60, deadline=None)
@given(postings=st.lists(st.tuples(amounts, accounts, accounts), min_size=1, max_size=15))
def test_ledger_always_balances(postings):
    """Any sequence of valid postings (split debits against one credit) keeps the books at zero."""
    from sqlalchemy.orm import sessionmaker

    from tally.db import Base, make_engine

    eng = make_engine("sqlite://")
    Base.metadata.create_all(eng)
    with sessionmaker(bind=eng)() as s:
        for debits, dr_acct, cr_acct in postings:
            lines = [ledger.Line(dr_acct, debit_cents=d) for d in debits]
            lines.append(ledger.Line(cr_acct, credit_cents=sum(debits)))
            ledger.post(s, "p", lines, "prop")
        assert ledger.is_balanced(s)


@pytest.mark.parametrize("value", [True, 1.5, 2.0, float("inf"), "100", None])
def test_rejects_non_integer_cents_before_posting(session, value):
    lines = [ledger.Line("a", debit_cents=value), ledger.Line("b", credit_cents=value)]
    with pytest.raises(ledger.UnbalancedEntry, match="integer cents"):
        ledger.post(session, "invalid cents", lines, "test")
    assert ledger.balances(session) == {}


def test_rejects_boolean_zero_on_credit_side():
    lines = [ledger.Line("a", 100, False), ledger.Line("b", credit_cents=100)]
    with pytest.raises(ledger.UnbalancedEntry, match="integer cents"):
        ledger.validate(lines)

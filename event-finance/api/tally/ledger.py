"""Double-entry ledger. Every posting must balance; nothing is ever edited or deleted."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import JournalEntry, JournalLine

CASH = "assets:cash"
PAYABLE = "liabilities:payouts_payable"
SPONSOR_FUNDING = "equity:sponsor_funding"


def expense_account(category: str) -> str:
    return f"expenses:travel:{category}"


@dataclass(frozen=True)
class Line:
    account: str
    debit_cents: int = 0
    credit_cents: int = 0


class UnbalancedEntry(ValueError):
    pass


def validate(lines: list[Line]) -> None:
    if len(lines) < 2:
        raise UnbalancedEntry("an entry needs at least two lines")
    for ln in lines:
        # bool is an int subclass, but True must never post a one-cent line.
        if type(ln.debit_cents) is not int or type(ln.credit_cents) is not int:
            raise UnbalancedEntry("amounts must be integer cents")
        if ln.debit_cents < 0 or ln.credit_cents < 0:
            raise UnbalancedEntry("amounts must be non-negative")
        if (ln.debit_cents == 0) == (ln.credit_cents == 0):
            raise UnbalancedEntry(f"line on {ln.account} must be exactly one of debit or credit")
    debits = sum(ln.debit_cents for ln in lines)
    credits = sum(ln.credit_cents for ln in lines)
    if debits != credits:
        raise UnbalancedEntry(f"debits {debits} != credits {credits}")


def post(
    session: Session,
    memo: str,
    lines: list[Line],
    posted_by: str,
    claim_id: int | None = None,
    reverses_id: int | None = None,
) -> JournalEntry:
    validate(lines)
    entry = JournalEntry(memo=memo, posted_by=posted_by, claim_id=claim_id, reverses_id=reverses_id)
    session.add(entry)
    session.flush()
    for ln in lines:
        session.add(
            JournalLine(entry_id=entry.id, account=ln.account, debit_cents=ln.debit_cents, credit_cents=ln.credit_cents)
        )
    session.flush()
    return entry


def reverse(session: Session, entry_id: int, posted_by: str, memo: str | None = None) -> JournalEntry:
    """Correct a posting by adding its mirror image."""
    original = session.get(JournalEntry, entry_id)
    if original is None:
        raise KeyError(entry_id)
    lines = [Line(ln.account, debit_cents=ln.credit_cents, credit_cents=ln.debit_cents) for ln in original.lines]
    return post(
        session,
        memo or f"Reversal of entry {entry_id}",
        lines,
        posted_by,
        claim_id=original.claim_id,
        reverses_id=original.id,
    )


def balances(session: Session) -> dict[str, int]:
    """Net balance per account as debits minus credits (cents)."""
    rows = session.execute(
        select(
            JournalLine.account,
            func.sum(JournalLine.debit_cents) - func.sum(JournalLine.credit_cents),
        ).group_by(JournalLine.account)
    ).all()
    out: dict[str, int] = defaultdict(int)
    for account, net in rows:
        out[account] = int(net or 0)
    return dict(out)


def is_balanced(session: Session) -> bool:
    return sum(balances(session).values()) == 0

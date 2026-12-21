"""Workflow on top of the pure engines: run checks, approve, reject, release."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import ledger
from .models import Check, Claim, ClaimStatus, Event
from .policy import ClaimInput, EventWindow, evaluate

ROLES = {"attendee", "organizer", "controller"}
CAN_DECIDE = {"organizer", "controller"}
CAN_RELEASE = {"controller"}  # the organizer and the agent can never move money


class WorkflowError(ValueError):
    pass


class PermissionDenied(WorkflowError):
    pass


def to_input(c: Claim) -> ClaimInput:
    a = c.attendee
    return ClaimInput(
        claim_id=c.id,
        attendee_id=a.id,
        origin=a.origin,
        has_submission=a.has_submission,
        category=c.category.value,
        vendor=c.vendor,
        receipt_date=c.receipt_date,
        amount_minor=c.amount_minor,
        currency=c.currency,
    )


def run_checks(session: Session, event: Event) -> dict[str, int]:
    """Re-run policy on every undecided claim, oldest submission first."""
    window = EventWindow(event.starts_on, event.ends_on)
    claims = session.scalars(select(Claim).order_by(Claim.submitted_at, Claim.id)).all()
    seen: set[tuple] = set()
    counts = {"ready": 0, "flagged": 0, "skipped": 0}
    for c in claims:
        run = evaluate(to_input(c), window, seen)
        if c.status not in (ClaimStatus.submitted, ClaimStatus.ready, ClaimStatus.flagged):
            counts["skipped"] += 1  # decided claims keep their recorded checks
            continue
        c.checks.clear()
        c.checks.extend(
            Check(kind=r.kind, passed=r.passed, reason=r.reason, rule_version=r.rule_version) for r in run.checks
        )
        c.usd_cents = run.usd_cents
        c.status = ClaimStatus.ready if run.passed else ClaimStatus.flagged
        counts[c.status.value] += 1
    session.flush()
    return counts


def _require(role: str, allowed: set[str], action: str) -> None:
    if role not in allowed:
        raise PermissionDenied(f"role '{role}' cannot {action}")


def approve(session: Session, claim: Claim, role: str, note: str | None = None) -> Claim:
    _require(role, CAN_DECIDE, "approve claims")
    if claim.status not in (ClaimStatus.ready, ClaimStatus.flagged):
        raise WorkflowError(f"claim {claim.id} is {claim.status.value}, not reviewable")
    if claim.status == ClaimStatus.flagged and not (note and note.strip()):
        raise WorkflowError("approving a flagged claim needs a note explaining the override")
    claim.status = ClaimStatus.approved
    claim.decided_by = role
    claim.decision_note = note
    session.flush()
    return claim


def reject(session: Session, claim: Claim, role: str, note: str | None = None) -> Claim:
    _require(role, CAN_DECIDE, "reject claims")
    if claim.status in (ClaimStatus.released, ClaimStatus.rejected):
        raise WorkflowError(f"claim {claim.id} is already {claim.status.value}")
    claim.status = ClaimStatus.rejected
    claim.decided_by = role
    claim.decision_note = note
    session.flush()
    return claim


def budget_remaining(session: Session, event: Event) -> int:
    bal = ledger.balances(session)
    spent = sum(v for k, v in bal.items() if k.startswith("expenses:"))
    return event.budget_cents - spent


def release(session: Session, claim: Claim, role: str, event: Event) -> list:
    """Accrue the expense, then pay it out over the simulated rail. Two balanced entries."""
    _require(role, CAN_RELEASE, "release payouts")
    if claim.status != ClaimStatus.approved:
        raise WorkflowError(f"claim {claim.id} is {claim.status.value}; only approved claims can be released")
    amount = claim.usd_cents
    if amount is None:
        raise WorkflowError("claim has no USD amount")
    if amount > budget_remaining(session, event):
        raise WorkflowError("release would exceed the event budget")
    exp = ledger.expense_account(claim.category.value)
    accrue = ledger.post(
        session,
        f"Reimburse claim {claim.id} ({claim.category.value}, {claim.vendor})",
        [ledger.Line(exp, debit_cents=amount), ledger.Line(ledger.PAYABLE, credit_cents=amount)],
        posted_by=role,
        claim_id=claim.id,
    )
    pay = ledger.post(
        session,
        f"Simulated payout for claim {claim.id}",
        [ledger.Line(ledger.PAYABLE, debit_cents=amount), ledger.Line(ledger.CASH, credit_cents=amount)],
        posted_by=role,
        claim_id=claim.id,
    )
    claim.status = ClaimStatus.released
    session.flush()
    return [accrue, pay]

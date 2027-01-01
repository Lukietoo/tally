"""Workflow on top of the pure engines: run checks, approve, reject, release."""

from __future__ import annotations

import json
import statistics

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from . import ledger
from .anomaly import FareObs, fare_checks
from .models import Category, Check, Claim, ClaimStatus, Event
from .policy import CheckResult, ClaimInput, EventWindow, cap_for, evaluate, fingerprint
from .receipt_images import PHASH_MATCH_BITS, hamming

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
        phash=c.receipt.phash if c.receipt else None,
    )


def receipt_review_check(claim: Claim) -> CheckResult | None:
    """Turn unresolved model-reading warnings into a review-queue finding."""
    receipt = claim.receipt
    if not receipt or not receipt.confidence_json:
        return None
    review = json.loads(receipt.confidence_json).get("review", {})
    if not review:
        return None
    labels = {"receipt_date": "date", "total_minor": "total"}
    fields = ", ".join(labels.get(k, k.replace("_", " ")) for k in sorted(review))
    return CheckResult("receipt_review", False, f"Receipt needs human confirmation: {fields}")


def run_checks(session: Session, event: Event) -> dict[str, int]:
    """Re-run policy and anomaly checks on every undecided claim, oldest submission first.

    Decided claims (approved, rejected, released) keep their recorded checks, but still
    count as earlier receipts and as fare peers.
    """
    window = EventWindow(event.starts_on, event.ends_on)
    claims = session.scalars(select(Claim).order_by(Claim.submitted_at, Claim.id)).all()
    seen: dict[tuple, tuple[int, str | None]] = {}
    seen_hashes: dict[str, int] = {}
    runs = {c.id: evaluate(to_input(c), window, seen, seen_hashes) for c in claims}

    fares = [
        FareObs(c.id, c.attendee.origin, runs[c.id].usd_cents)
        for c in claims
        if c.category == Category.flight and runs[c.id].usd_cents
    ]
    fare_results = fare_checks(fares)

    counts = {"ready": 0, "flagged": 0, "skipped": 0}
    for c in claims:
        if c.status not in (ClaimStatus.submitted, ClaimStatus.ready, ClaimStatus.flagged):
            counts["skipped"] += 1
            continue
        results = list(runs[c.id].checks)
        if c.id in fare_results:
            results.append(fare_results[c.id])
        review = receipt_review_check(c)
        if review:
            results.append(review)
        c.checks.clear()
        c.checks.extend(
            Check(kind=r.kind, passed=r.passed, reason=r.reason, rule_version=r.rule_version) for r in results
        )
        c.usd_cents = runs[c.id].usd_cents
        c.status = ClaimStatus.ready if all(r.passed for r in results) else ClaimStatus.flagged
        counts[c.status.value] += 1
    session.flush()
    return counts


def evidence(session: Session, claim: Claim, event: Event) -> dict:
    """What a reviewer needs beside the receipt: the cap, the dates, the peer fares, the earlier copy."""
    window = EventWindow(event.starts_on, event.ends_on)
    this = to_input(claim)
    claims = session.scalars(select(Claim).order_by(Claim.submitted_at, Claim.id)).all()

    fares = [
        c for c in claims
        if claim.category == Category.flight and c.category == Category.flight
        and c.attendee.origin == claim.attendee.origin and c.usd_cents
    ]
    duplicate = None
    if any(k.kind in ("duplicate", "duplicate_image") and not k.passed for k in claim.checks):
        earlier = [to_input(c) for c in claims[: claims.index(claim)]]
        same_image = [e for e in earlier if this.phash and e.phash and hamming(this.phash, e.phash) <= PHASH_MATCH_BITS]
        same_fields = [e for e in earlier if fingerprint(e) == fingerprint(this)]
        match = next(iter(same_image or same_fields), None)
        duplicate = session.get(Claim, match.claim_id) if match else None
    return {
        "cap_cents": cap_for(this)[1],
        "earliest": window.earliest,
        "latest": window.latest,
        "peer_median_cents": int(statistics.median(c.usd_cents for c in fares)) if fares else None,
        "peers": [{"claim_id": c.id, "attendee_name": c.attendee.name, "usd_cents": c.usd_cents} for c in fares],
        "duplicate_of": duplicate,
    }


def _require(role: str, allowed: set[str], action: str) -> None:
    if role not in allowed:
        raise PermissionDenied(f"role '{role}' cannot {action}")


def approve(session: Session, claim: Claim, role: str, note: str | None = None) -> Claim:
    _require(role, CAN_DECIDE, "approve claims")
    if claim.status not in (ClaimStatus.ready, ClaimStatus.flagged):
        raise WorkflowError(f"claim {claim.id} is {claim.status.value}, not reviewable")
    if claim.usd_cents is None or claim.usd_cents <= 0:
        raise WorkflowError("claim needs a positive USD amount; correct the receipt total or currency before approving")
    review = receipt_review_check(claim)
    # A legacy ready claim may predate this check. Its unresolved extraction
    # warnings still require a human note rather than a silent approval.
    if (claim.status == ClaimStatus.flagged or review) and not (note and note.strip()):
        raise WorkflowError("approving a flagged claim needs a note explaining the override")
    if review and not any(k.kind == review.kind for k in claim.checks):
        claim.checks.append(Check(kind=review.kind, passed=False, reason=review.reason,
                                  rule_version=review.rule_version))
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
    if amount is None or amount <= 0:
        raise WorkflowError("claim needs a positive USD amount before release")
    if amount > budget_remaining(session, event):
        raise WorkflowError("release would exceed the event budget")
    # Move approved -> released in one conditional UPDATE before posting, so two
    # requests releasing the same claim can't both pass the status check above
    # on a stale read and pay it twice. The loser matches no row and stops here;
    # its transaction rolls back.
    won = session.execute(
        update(Claim)
        .where(Claim.id == claim.id, Claim.status == ClaimStatus.approved)
        .values(status=ClaimStatus.released)
        .execution_options(synchronize_session=False)
    ).rowcount
    if won != 1:
        raise WorkflowError(f"claim {claim.id} was already released or changed by another request")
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

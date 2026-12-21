"""HTTP API. Role comes from the X-Role header so the demo can switch personas without auth."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime
from contextlib import asynccontextmanager
from typing import Annotated, Iterator

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from . import ledger, scoreboard, services
from .db import SessionLocal, init_db
from .models import Check, Claim, ClaimStatus, Event, JournalEntry

@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Tally API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_db() -> Iterator[Session]:
    with SessionLocal.begin() as s:
        yield s


def get_role(x_role: Annotated[str, Header()] = "attendee") -> str:
    if x_role not in services.ROLES:
        raise HTTPException(400, f"unknown role {x_role}")
    return x_role


def get_event(db: Session) -> Event:
    ev = db.scalars(select(Event).limit(1)).first()
    if ev is None:
        raise HTTPException(404, "no event seeded; run python -m tally.seed --reset")
    return ev


Db = Annotated[Session, Depends(get_db)]
Role = Annotated[str, Depends(get_role)]


# ---------- schemas ----------
class CheckOut(BaseModel):
    kind: str
    passed: bool
    reason: str
    rule_version: str


class ClaimOut(BaseModel):
    id: int
    attendee_id: int
    attendee_name: str
    origin: str
    category: str
    status: str
    vendor: str
    receipt_date: date
    amount_minor: int
    currency: str
    usd_cents: int | None
    submitted_at: datetime
    failed_checks: list[str]


class ClaimDetail(ClaimOut):
    checks: list[CheckOut]
    decided_by: str | None
    decision_note: str | None


class Decision(BaseModel):
    note: str | None = None


class LineOut(BaseModel):
    account: str
    debit_cents: int
    credit_cents: int


class EntryOut(BaseModel):
    id: int
    created_at: datetime
    memo: str
    claim_id: int | None
    posted_by: str
    reverses_id: int | None
    lines: list[LineOut]


def claim_out(c: Claim, detail: bool = False) -> ClaimOut | ClaimDetail:
    base = dict(
        id=c.id,
        attendee_id=c.attendee_id,
        attendee_name=c.attendee.name,
        origin=c.attendee.origin,
        category=c.category.value,
        status=c.status.value,
        vendor=c.vendor,
        receipt_date=c.receipt_date,
        amount_minor=c.amount_minor,
        currency=c.currency,
        usd_cents=c.usd_cents,
        submitted_at=c.submitted_at,
        failed_checks=[k.kind for k in c.checks if not k.passed],
    )
    if not detail:
        return ClaimOut(**base)
    return ClaimDetail(
        **base,
        checks=[CheckOut(kind=k.kind, passed=k.passed, reason=k.reason, rule_version=k.rule_version) for k in c.checks],
        decided_by=c.decided_by,
        decision_note=c.decision_note,
    )


def load_claim(db: Session, claim_id: int) -> Claim:
    c = db.get(Claim, claim_id)
    if c is None:
        raise HTTPException(404, "claim not found")
    return c


def act(fn, *args):
    try:
        return fn(*args)
    except services.PermissionDenied as e:
        raise HTTPException(403, str(e))
    except services.WorkflowError as e:
        raise HTTPException(409, str(e))


# ---------- routes ----------
@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.get("/event")
def event(db: Db) -> dict:
    ev = get_event(db)
    return {
        "name": ev.name,
        "venue_city": ev.venue_city,
        "starts_on": ev.starts_on,
        "ends_on": ev.ends_on,
        "budget_cents": ev.budget_cents,
        "budget_remaining_cents": services.budget_remaining(db, ev),
    }


@app.get("/claims", response_model=list[ClaimOut])
def list_claims(
    db: Db,
    status: ClaimStatus | None = None,
    category: str | None = None,
    limit: int = Query(100, le=500),
    offset: int = 0,
):
    q = select(Claim).options(selectinload(Claim.attendee), selectinload(Claim.checks)).order_by(Claim.id)
    if status:
        q = q.where(Claim.status == status)
    if category:
        q = q.where(Claim.category == category)
    return [claim_out(c) for c in db.scalars(q.limit(limit).offset(offset))]


@app.get("/claims/{claim_id}", response_model=ClaimDetail)
def get_claim(claim_id: int, db: Db):
    return claim_out(load_claim(db, claim_id), detail=True)


@app.post("/claims/{claim_id}/approve", response_model=ClaimDetail)
def approve_claim(claim_id: int, body: Decision, db: Db, role: Role):
    return claim_out(act(services.approve, db, load_claim(db, claim_id), role, body.note), detail=True)


@app.post("/claims/{claim_id}/reject", response_model=ClaimDetail)
def reject_claim(claim_id: int, body: Decision, db: Db, role: Role):
    return claim_out(act(services.reject, db, load_claim(db, claim_id), role, body.note), detail=True)


@app.post("/claims/{claim_id}/release", response_model=list[EntryOut])
def release_claim(claim_id: int, db: Db, role: Role):
    entries = act(services.release, db, load_claim(db, claim_id), role, get_event(db))
    return [entry_out(e) for e in entries]


@app.post("/checks/run")
def rerun_checks(db: Db, role: Role) -> dict:
    if role not in services.CAN_DECIDE:
        raise HTTPException(403, "only staff can run checks")
    return services.run_checks(db, get_event(db))


def entry_out(e: JournalEntry) -> EntryOut:
    return EntryOut(
        id=e.id,
        created_at=e.created_at,
        memo=e.memo,
        claim_id=e.claim_id,
        posted_by=e.posted_by,
        reverses_id=e.reverses_id,
        lines=[LineOut(account=ln.account, debit_cents=ln.debit_cents, credit_cents=ln.credit_cents) for ln in e.lines],
    )


@app.get("/ledger/entries", response_model=list[EntryOut])
def ledger_entries(db: Db, claim_id: int | None = None, account: str | None = None, limit: int = Query(200, le=1000)):
    q = select(JournalEntry).options(selectinload(JournalEntry.lines)).order_by(JournalEntry.id.desc())
    if claim_id is not None:
        q = q.where(JournalEntry.claim_id == claim_id)
    entries = db.scalars(q.limit(limit)).all()
    if account:
        entries = [e for e in entries if any(ln.account == account for ln in e.lines)]
    return [entry_out(e) for e in entries]


@app.get("/ledger/balances")
def ledger_balances(db: Db) -> dict:
    bal = ledger.balances(db)
    return {"balances": bal, "balanced": sum(bal.values()) == 0}


@app.get("/dashboard/summary")
def dashboard(db: Db) -> dict:
    ev = get_event(db)
    claims = db.scalars(select(Claim)).all()
    bal = ledger.balances(db)
    failed = db.execute(select(Check.kind).where(Check.passed.is_(False))).scalars().all()
    pending = [c for c in claims if c.status in (ClaimStatus.ready, ClaimStatus.flagged, ClaimStatus.approved)]
    return {
        "budget_cents": ev.budget_cents,
        "spent_cents": sum(v for k, v in bal.items() if k.startswith("expenses:")),
        "remaining_cents": services.budget_remaining(db, ev),
        "pending_usd_cents": sum(c.usd_cents or 0 for c in pending),
        "claims_by_status": dict(Counter(c.status.value for c in claims)),
        "requested_by_category": {
            cat: sum(c.usd_cents or 0 for c in claims if c.category.value == cat)
            for cat in sorted({c.category.value for c in claims})
        },
        "spent_by_category": {k.split(":")[-1]: v for k, v in bal.items() if k.startswith("expenses:")},
        "failed_checks": dict(Counter(failed)),
    }


@app.get("/scoreboard")
def get_scoreboard(db: Db) -> dict:
    return scoreboard.score(db)

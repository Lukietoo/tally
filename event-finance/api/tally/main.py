"""HTTP API. Role comes from the X-Role header so the demo can switch personas without auth."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime
from contextlib import asynccontextmanager
from typing import Annotated, Iterator

import json
import os
from uuid import uuid4

import anthropic
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from . import extract, ledger, receipt_images, scoreboard, services
from .config import RECEIPT_DIR
from .db import SessionLocal, init_db
from .models import Attendee, Category, Check, Claim, ClaimStatus, Event, JournalEntry, Receipt

@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Tally API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("TALLY_WEB_ORIGINS", "http://localhost:3000").split(","),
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


class ReceiptOut(BaseModel):
    image_url: str | None
    extracted: dict | None
    confidence: dict | None
    review: dict[str, str]


class ClaimDetail(ClaimOut):
    checks: list[CheckOut]
    decided_by: str | None
    decision_note: str | None
    receipt: ReceiptOut | None


class PeerFare(BaseModel):
    claim_id: int
    attendee_name: str
    usd_cents: int


class EvidenceOut(BaseModel):
    cap_cents: int
    earliest: date
    latest: date
    event_starts_on: date
    event_ends_on: date
    peer_median_cents: int | None
    peers: list[PeerFare]
    duplicate_of: ClaimOut | None


class FieldEdit(BaseModel):
    vendor: str | None = None
    receipt_date: date | None = None
    amount_minor: int | None = None
    currency: str | None = Field(None, pattern=r"^[A-Za-z]{3}$")  # ISO 4217 code
    category: Category | None = None
    note: str | None = None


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
        receipt=receipt_out(c),
    )


def receipt_out(c: Claim) -> ReceiptOut | None:
    r = c.receipt
    if r is None:
        return None
    meta = json.loads(r.confidence_json) if r.confidence_json else {}
    return ReceiptOut(
        image_url=f"/claims/{c.id}/receipt" if r.image_url else None,
        extracted=json.loads(r.extracted_json) if r.extracted_json else None,
        confidence=meta.get("confidence"),
        review=meta.get("review", {}),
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


class AttendeeOut(BaseModel):
    id: int
    name: str
    origin: str
    has_submission: bool


@app.get("/attendees", response_model=list[AttendeeOut])
def list_attendees(db: Db):
    return [
        AttendeeOut(id=a.id, name=a.name, origin=a.origin, has_submission=a.has_submission)
        for a in db.scalars(select(Attendee).order_by(Attendee.name))
    ]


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


@app.get("/claims/{claim_id}/evidence", response_model=EvidenceOut)
def claim_evidence(claim_id: int, db: Db):
    ev = get_event(db)
    e = services.evidence(db, load_claim(db, claim_id), ev)
    duplicate = e.pop("duplicate_of")
    return EvidenceOut(
        **e,
        event_starts_on=ev.starts_on,
        event_ends_on=ev.ends_on,
        duplicate_of=claim_out(duplicate) if duplicate else None,
    )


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


def get_extractor():
    """Swapped out in tests so they never call the paid API."""
    return extract.extract_receipt


MAX_UPLOAD_BYTES = 10 * 1024 * 1024


@app.post("/claims/upload", response_model=ClaimDetail)
async def upload_receipt(
    db: Db,
    role: Role,
    attendee_id: Annotated[int, Form()],
    file: Annotated[UploadFile, File()],
    extractor=Depends(get_extractor),
):
    """Receipt photo in, checked claim out. Claude reads it; the policy engine judges it."""
    if db.get(Attendee, attendee_id) is None:
        raise HTTPException(404, "attendee not found")
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "receipt image over 10 MB")
    media_type = file.content_type or ""
    try:  # decode first: a broken file should fail before we pay for an API call
        image_hash = receipt_images.phash_bytes(data)
    except Exception:  # noqa: BLE001  (Pillow raises several types on bad images)
        raise HTTPException(422, "could not decode the image")
    try:
        result = extractor(data, media_type)
    except extract.ExtractionError as e:
        raise HTTPException(422, str(e))
    except anthropic.APIError as e:
        raise HTTPException(502, f"Claude could not read the receipt: {e.__class__.__name__}")
    except TypeError as e:
        # The SDK raises TypeError when it finds no credentials at all.
        if "authentication" not in str(e):
            raise
        raise HTTPException(503, "No Claude credentials on the API server. Run `ant auth login` or set ANTHROPIC_API_KEY.")

    x = result.fields
    claim = Claim(
        attendee_id=attendee_id,
        category=Category(x.category),
        vendor=x.vendor,
        receipt_date=result.receipt_date or date.today(),
        amount_minor=x.total_minor,
        currency=x.currency,
    )
    db.add(claim)
    db.flush()
    RECEIPT_DIR.mkdir(parents=True, exist_ok=True)
    ext = {"image/png": "png", "image/webp": "webp", "image/gif": "gif"}.get(media_type, "jpg")
    filename = f"{claim.id}-{uuid4().hex[:8]}.{ext}"
    (RECEIPT_DIR / filename).write_bytes(data)
    review = dict(result.review)
    if result.receipt_date is None:
        review["receipt_date"] = review.get("receipt_date", "Unreadable date; set to today until fixed")
    db.add(
        Receipt(
            claim_id=claim.id,
            image_url=filename,
            phash=image_hash,
            extracted_json=x.model_dump_json(),
            confidence_json=json.dumps({"confidence": x.confidence.model_dump(), "review": review, "model": result.model}),
        )
    )
    db.flush()
    services.run_checks(db, get_event(db))
    db.refresh(claim)
    return claim_out(claim, detail=True)


@app.get("/claims/{claim_id}/receipt")
def receipt_image(claim_id: int):
    # Not the Db dependency: that holds its connection until the file has been sent, and the
    # review page asks for every flagged photo at once.
    with SessionLocal.begin() as db:
        receipt = load_claim(db, claim_id).receipt
        filename = receipt.image_url if receipt else None
    if not filename:
        raise HTTPException(404, "no receipt image")
    path = (RECEIPT_DIR / filename).resolve()
    if RECEIPT_DIR.resolve() not in path.parents or not path.exists():
        raise HTTPException(404, "receipt image missing")
    return FileResponse(path)


@app.patch("/claims/{claim_id}", response_model=ClaimDetail)
def edit_claim(claim_id: int, body: FieldEdit, db: Db, role: Role):
    """A person corrects fields Claude misread; checks re-run on the corrected values."""
    if role not in services.CAN_DECIDE:
        raise HTTPException(403, "only staff can correct claim fields")
    c = load_claim(db, claim_id)
    if c.status not in (ClaimStatus.submitted, ClaimStatus.ready, ClaimStatus.flagged):
        raise HTTPException(409, f"claim is {c.status.value}; decided claims can't be edited")
    changes = body.model_dump(exclude_unset=True, exclude={"note"})
    cleared = sorted(k for k, v in changes.items() if v is None)
    if cleared:  # every claim field is required; a null used to fail the flush with a 500
        raise HTTPException(422, f"can't clear {', '.join(cleared)}; send a value or leave the field out")
    for k, v in changes.items():
        setattr(c, k, v.upper() if k == "currency" and v else v)
    if c.receipt and c.receipt.confidence_json and changes:
        meta = json.loads(c.receipt.confidence_json)
        for k in changes:
            meta.get("review", {}).pop("total_minor" if k == "amount_minor" else k, None)
        meta.setdefault("corrections", []).append({"by": role, "fields": sorted(changes), "note": body.note})
        c.receipt.confidence_json = json.dumps(meta)
    db.flush()
    services.run_checks(db, get_event(db))
    db.refresh(c)
    return claim_out(c, detail=True)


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

"""Database tables. All money is integer cents; ledger tables are insert-only."""

from __future__ import annotations

import enum
from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    event,
)
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Category(str, enum.Enum):
    flight = "flight"
    ground = "ground"
    lodging = "lodging"
    food = "food"


class ClaimStatus(str, enum.Enum):
    submitted = "submitted"  # not yet checked
    ready = "ready"  # all checks passed
    flagged = "flagged"  # at least one check failed, needs a human look
    approved = "approved"
    rejected = "rejected"
    released = "released"  # payout posted to the ledger


class Event(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    venue_city: Mapped[str] = mapped_column(String(80))
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    budget_cents: Mapped[int] = mapped_column(Integer)


class Attendee(Base):
    __tablename__ = "attendees"
    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id"))
    name: Mapped[str] = mapped_column(String(120))
    origin: Mapped[str] = mapped_column(String(8))  # airport-style code, "LOCAL" for Bay Area
    team_id: Mapped[int | None] = mapped_column(Integer)
    has_submission: Mapped[bool] = mapped_column(Boolean, default=True)
    claims: Mapped[list[Claim]] = relationship(back_populates="attendee")


class Claim(Base):
    __tablename__ = "claims"
    id: Mapped[int] = mapped_column(primary_key=True)
    attendee_id: Mapped[int] = mapped_column(ForeignKey("attendees.id"), index=True)
    category: Mapped[Category] = mapped_column(Enum(Category))
    status: Mapped[ClaimStatus] = mapped_column(Enum(ClaimStatus), default=ClaimStatus.submitted)
    vendor: Mapped[str] = mapped_column(String(120))
    receipt_date: Mapped[date] = mapped_column(Date)
    amount_minor: Mapped[int] = mapped_column(Integer)  # in the receipt's currency
    currency: Mapped[str] = mapped_column(String(3))
    usd_cents: Mapped[int | None] = mapped_column(Integer)  # set by the policy run
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    decided_by: Mapped[str | None] = mapped_column(String(40))
    decision_note: Mapped[str | None] = mapped_column(Text)

    attendee: Mapped[Attendee] = relationship(back_populates="claims")
    checks: Mapped[list[Check]] = relationship(back_populates="claim", cascade="all, delete-orphan")
    receipt: Mapped[Receipt | None] = relationship(back_populates="claim", uselist=False)


class Receipt(Base):
    """Receipt image and the raw model output, kept for audit (filled in week 2)."""

    __tablename__ = "receipts"
    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id"), unique=True)
    image_url: Mapped[str | None] = mapped_column(String(500))
    phash: Mapped[str | None] = mapped_column(String(32))
    extracted_json: Mapped[str | None] = mapped_column(Text)
    confidence_json: Mapped[str | None] = mapped_column(Text)
    claim: Mapped[Claim] = relationship(back_populates="receipt")


class Check(Base):
    __tablename__ = "checks"
    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    passed: Mapped[bool] = mapped_column(Boolean)
    reason: Mapped[str] = mapped_column(Text)
    rule_version: Mapped[str] = mapped_column(String(20))
    claim: Mapped[Claim] = relationship(back_populates="checks")


class SeedLabel(Base):
    """Ground truth for planted problems in the demo data. Only the scoreboard reads it."""

    __tablename__ = "seed_labels"
    claim_id: Mapped[int] = mapped_column(ForeignKey("claims.id"), primary_key=True)
    issue: Mapped[str] = mapped_column(String(40))


class JournalEntry(Base):
    __tablename__ = "journal_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    memo: Mapped[str] = mapped_column(String(200))
    claim_id: Mapped[int | None] = mapped_column(ForeignKey("claims.id"), index=True)
    posted_by: Mapped[str] = mapped_column(String(40))
    reverses_id: Mapped[int | None] = mapped_column(ForeignKey("journal_entries.id"))
    lines: Mapped[list[JournalLine]] = relationship(back_populates="entry")


class JournalLine(Base):
    __tablename__ = "journal_lines"
    __table_args__ = (
        CheckConstraint("debit_cents >= 0 AND credit_cents >= 0", name="nonneg"),
        CheckConstraint("(debit_cents = 0) <> (credit_cents = 0)", name="one_side"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("journal_entries.id"), index=True)
    account: Mapped[str] = mapped_column(String(60), index=True)
    debit_cents: Mapped[int] = mapped_column(Integer, default=0)
    credit_cents: Mapped[int] = mapped_column(Integer, default=0)
    entry: Mapped[JournalEntry] = relationship(back_populates="lines")


class LedgerImmutableError(RuntimeError):
    pass


@event.listens_for(Session, "before_flush")
def _block_ledger_mutation(session: Session, _ctx, _instances) -> None:
    """Ledger rows are append-only: corrections are reversing entries, never edits."""
    for obj in list(session.dirty) + list(session.deleted):
        if isinstance(obj, (JournalEntry, JournalLine)):
            if obj in session.deleted or session.is_modified(obj, include_collections=False):
                raise LedgerImmutableError(f"{type(obj).__name__} {obj.id} is immutable")

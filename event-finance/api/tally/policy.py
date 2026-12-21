"""Deterministic reimbursement policy. Pure functions: no DB, no LLM, no clock.

Every rule returns a CheckResult with a human-readable reason, so the UI can show
exactly why a claim passed or was flagged.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from .money import UnsupportedCurrency, fmt_usd, to_usd_cents

RULE_VERSION = "2026.10-v1"

# Origins outside the US get the international flight cap.
INTERNATIONAL_ORIGINS = {"YVR", "YYZ", "MEX", "LHR", "BLR"}

CAPS_USD_CENTS = {
    "flight_domestic": 60_000,
    "flight_international": 150_000,
    "ground": 15_000,
    "lodging": 25_000,
    "food": 4_000,
}

DAYS_BEFORE_EVENT = 14  # earliest allowed receipt date, relative to start
DAYS_AFTER_EVENT = 3  # latest allowed receipt date, relative to end


@dataclass(frozen=True)
class ClaimInput:
    claim_id: int
    attendee_id: int
    origin: str
    has_submission: bool
    category: str
    vendor: str
    receipt_date: date
    amount_minor: int
    currency: str


@dataclass(frozen=True)
class EventWindow:
    starts_on: date
    ends_on: date

    @property
    def earliest(self) -> date:
        return self.starts_on - timedelta(days=DAYS_BEFORE_EVENT)

    @property
    def latest(self) -> date:
        return self.ends_on + timedelta(days=DAYS_AFTER_EVENT)


@dataclass(frozen=True)
class CheckResult:
    kind: str
    passed: bool
    reason: str
    rule_version: str = RULE_VERSION


@dataclass
class PolicyRun:
    usd_cents: int | None
    checks: list[CheckResult] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks)


def fingerprint(c: ClaimInput) -> tuple:
    """Exact-match key for duplicate receipts. Week 2 adds image pHash on top."""
    return (c.vendor.strip().lower(), c.receipt_date, c.amount_minor, c.currency.upper())


def cap_for(c: ClaimInput) -> tuple[str, int]:
    if c.category == "flight":
        key = "flight_international" if c.origin in INTERNATIONAL_ORIGINS else "flight_domestic"
    else:
        key = c.category
    return key, CAPS_USD_CENTS[key]


def evaluate(c: ClaimInput, window: EventWindow, seen: set[tuple]) -> PolicyRun:
    """Run every rule on one claim. `seen` holds fingerprints of earlier claims."""
    checks: list[CheckResult] = []

    # 1. Currency
    try:
        usd = to_usd_cents(c.amount_minor, c.currency)
        rate_note = "" if c.currency == "USD" else f" ({c.currency} converted at reference rate)"
        checks.append(CheckResult("currency", True, f"{fmt_usd(usd)}{rate_note}"))
    except UnsupportedCurrency:
        checks.append(CheckResult("currency", False, f"{c.currency} is not a supported currency"))
        return PolicyRun(usd_cents=None, checks=checks)

    # 2. Category cap
    key, cap = cap_for(c)
    label = key.replace("_", " ")
    if usd <= cap:
        checks.append(CheckResult("cap", True, f"{fmt_usd(usd)} is within the {label} cap of {fmt_usd(cap)}"))
    else:
        checks.append(
            CheckResult("cap", False, f"{fmt_usd(usd)} exceeds the {label} cap of {fmt_usd(cap)} by {fmt_usd(usd - cap)}")
        )

    # 3. Travel window
    if window.earliest <= c.receipt_date <= window.latest:
        checks.append(CheckResult("window", True, f"{c.receipt_date} is inside the travel window"))
    else:
        checks.append(
            CheckResult(
                "window",
                False,
                f"{c.receipt_date} is outside the travel window {window.earliest} to {window.latest}",
            )
        )

    # 4. Eligibility: only hackers with a project on record get reimbursed
    if c.has_submission:
        checks.append(CheckResult("eligible", True, "Attendee has a project submission"))
    else:
        checks.append(CheckResult("eligible", False, "No project submission on record for this attendee"))

    # 5. Exact duplicate of an earlier receipt
    fp = fingerprint(c)
    if fp in seen:
        checks.append(CheckResult("duplicate", False, "Same vendor, date and amount as an earlier receipt"))
    else:
        checks.append(CheckResult("duplicate", True, "No earlier receipt matches"))
    seen.add(fp)

    return PolicyRun(usd_cents=usd, checks=checks)

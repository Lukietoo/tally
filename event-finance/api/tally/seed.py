"""Seed a fictional 300-person hackathon with 20 planted problems.

Planted (labelled in seed_labels, read only by the scoreboard):
  10 inflated_fare   4 blatant (2.4x to 3.2x peers), 6 gamed to sit just under the cap
   5 duplicate       an existing receipt submitted again later
   5 out_of_window   receipt dated 30 to 60 days before the event

Run:  python -m tally.seed --reset
"""

from __future__ import annotations

import argparse
import random
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy.orm import Session

from . import ledger
from .db import Base, SessionLocal, engine, init_db
from .money import USD_PER_UNIT
from .models import Attendee, Category, Claim, Event, SeedLabel

EVENT_START = date(2026, 10, 23)
EVENT_END = date(2026, 10, 25)
BUDGET_CENTS = 150_000_00
N_ATTENDEES = 300

# origin -> (weight, typical economy round trip to OAK/SFO in USD, receipt currency)
ORIGINS: dict[str, tuple[int, int, str]] = {
    "LOCAL": (120, 0, "USD"),
    "LAX": (25, 180, "USD"),
    "SAN": (10, 170, "USD"),
    "SEA": (18, 220, "USD"),
    "PDX": (10, 200, "USD"),
    "DEN": (10, 260, "USD"),
    "AUS": (10, 300, "USD"),
    "ORD": (12, 320, "USD"),
    "ATL": (8, 340, "USD"),
    "JFK": (15, 380, "USD"),
    "BOS": (12, 400, "USD"),
    "YVR": (12, 350, "CAD"),
    "YYZ": (10, 520, "CAD"),
    "MEX": (8, 450, "MXN"),
    "LHR": (6, 1050, "GBP"),
    "BLR": (4, 1150, "INR"),
}
AIRLINES = ["United", "Alaska", "Delta", "Southwest", "American", "JetBlue"]
INTL_AIRLINES = {"CAD": "Air Canada", "MXN": "Aeromexico", "GBP": "British Airways", "INR": "Air India"}
GROUND = ["Uber", "Lyft", "BART Clipper", "Waymo"]
FOOD = ["Sliver Pizzeria", "Top Dog", "Cheese Board", "Ramen Shop", "Philz Coffee", "Gather"]
HOTELS = ["Graduate Berkeley", "Hotel Shattuck Plaza", "Berkeley City Club"]

FIRST = (
    "Ava Ben Chloe Dev Elena Farah Gabe Hana Ivan Jade Kai Lena Milo Nadia Omar Priya Quinn Rosa Sam Tara "
    "Uma Vik Wren Xin Yara Zane Arjun Bea Cole Dana Eli Fern Gus Hugo Isla Jon Kira Leo Maya Noor"
).split()
LAST = (
    "Ahn Banks Chen Diaz Evans Fox Garcia Hill Ito Jain Kim Lopez Moss Nair Ortiz Park Quinn Reyes Shah Tran "
    "Ueda Vega Wong Xu Young Zhou Bell Cruz Dunn Ford"
).split()


def _to_minor(usd: float, currency: str) -> int:
    """USD dollars -> minor units of `currency` at the reference rate."""
    return round(usd / float(USD_PER_UNIT[currency]) * 100)


def _ts(d: date, rng: random.Random) -> datetime:
    return datetime.combine(d, time(rng.randint(8, 22), rng.randint(0, 59)), tzinfo=timezone.utc)


def reset(eng=engine) -> None:
    from . import models  # noqa: F401

    Base.metadata.drop_all(eng)
    init_db(eng)


def seed(session: Session, rng_seed: int = 2026) -> Event:
    rng = random.Random(rng_seed)
    ev = Event(
        name="Northside Hacks 2026",
        venue_city="Berkeley, CA",
        starts_on=EVENT_START,
        ends_on=EVENT_END,
        budget_cents=BUDGET_CENTS,
    )
    session.add(ev)
    session.flush()

    # Sponsor money lands in the bank before the event.
    ledger.post(
        session,
        "Sponsor funding for travel and reimbursements",
        [ledger.Line(ledger.CASH, debit_cents=BUDGET_CENTS), ledger.Line(ledger.SPONSOR_FUNDING, credit_cents=BUDGET_CENTS)],
        posted_by="system",
    )

    codes = list(ORIGINS)
    weights = [ORIGINS[c][0] for c in codes]
    attendees: list[Attendee] = []
    used_names: set[str] = set()
    for i in range(N_ATTENDEES):
        while True:
            name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
            if name not in used_names:
                used_names.add(name)
                break
        a = Attendee(event_id=ev.id, name=name, origin=rng.choices(codes, weights)[0], team_id=i // 4 + 1)
        attendees.append(a)
    session.add_all(attendees)
    session.flush()

    claims: list[Claim] = []

    def add(a: Attendee, cat: Category, vendor: str, d: date, minor: int, cur: str, submitted: date) -> Claim:
        c = Claim(
            attendee_id=a.id,
            category=cat,
            vendor=vendor,
            receipt_date=d,
            amount_minor=minor,
            currency=cur,
            submitted_at=_ts(submitted, rng),
        )
        claims.append(c)
        return c

    after = lambda: EVENT_END + timedelta(days=rng.randint(1, 10))  # noqa: E731

    for a in attendees:
        _, fare, cur = ORIGINS[a.origin]
        if a.origin != "LOCAL":
            usd = fare * rng.lognormvariate(0, 0.12)
            vendor = INTL_AIRLINES.get(cur) or rng.choice(AIRLINES)
            add(a, Category.flight, vendor, EVENT_START - timedelta(days=rng.randint(3, 12)), _to_minor(usd, cur), cur, after())
            if cur in ("GBP", "INR") or rng.random() < 0.08:
                nights = rng.choice([2, 2, 3])
                add(a, Category.lodging, rng.choice(HOTELS), EVENT_END, round(rng.uniform(70, 80) * nights * 100), "USD", after())
        if rng.random() < (0.6 if a.origin != "LOCAL" else 0.35):
            d = EVENT_START + timedelta(days=rng.randint(0, 2))
            add(a, Category.ground, rng.choice(GROUND), d, round(rng.uniform(4, 85) * 100), "USD", after())
        if rng.random() < 0.15:
            d = EVENT_START + timedelta(days=rng.randint(0, 2))
            add(a, Category.food, rng.choice(FOOD), d, round(rng.uniform(8, 36) * 100), "USD", after())

    labels: dict[int, str] = {}  # index into `claims` -> issue

    # 10 inflated fares. 4 are blatant (2.4x to 3.2x, the cap catches them); 6 are gamed to sit
    # just under the cap while still ~2x the peer fare, so only peer comparison can catch them.
    from .policy import ClaimInput, cap_for

    flights = [i for i, c in enumerate(claims) if c.category == Category.flight]
    att_by_id = {a.id: a for a in attendees}

    def cap_usd(i: int) -> int:
        a = att_by_id[claims[i].attendee_id]
        ci = ClaimInput(0, a.id, a.origin, True, "flight", "", EVENT_START, 0, "USD")
        return cap_for(ci)[1]

    gameable = [i for i in flights if cap_usd(i) / 100 >= 1.8 * ORIGINS[att_by_id[claims[i].attendee_id].origin][1]]
    for i in rng.sample(gameable, 6):
        cur = claims[i].currency
        claims[i].amount_minor = _to_minor(cap_usd(i) / 100 * rng.uniform(0.85, 0.97), cur)
        labels[i] = "inflated_fare"
    for i in rng.sample([i for i in flights if i not in labels], 4):
        claims[i].amount_minor = round(claims[i].amount_minor * rng.uniform(2.4, 3.2))
        labels[i] = "inflated_fare"

    # 5 receipts dated well before the event.
    clean = [i for i in range(len(claims)) if i not in labels]
    for i in rng.sample(clean, 5):
        claims[i].receipt_date = EVENT_START - timedelta(days=rng.randint(30, 60))
        labels[i] = "out_of_window"

    # 5 duplicates of clean receipts, resubmitted 1 to 5 days later (3 by someone else).
    clean = [i for i in range(len(claims)) if i not in labels]
    for n, i in enumerate(rng.sample(clean, 5)):
        src = claims[i]
        who = src.attendee_id if n < 2 else rng.choice([a for a in attendees if a.id != src.attendee_id]).id
        dup = Claim(
            attendee_id=who,
            category=src.category,
            vendor=src.vendor,
            receipt_date=src.receipt_date,
            amount_minor=src.amount_minor,
            currency=src.currency,
            submitted_at=src.submitted_at + timedelta(days=rng.randint(1, 5)),
        )
        claims.append(dup)
        labels[len(claims) - 1] = "duplicate"

    session.add_all(claims)
    session.flush()
    session.add_all(SeedLabel(claim_id=claims[i].id, issue=issue) for i, issue in labels.items())
    session.flush()
    return ev


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--reset", action="store_true", help="drop and recreate all tables first")
    p.add_argument("--seed", type=int, default=2026)
    args = p.parse_args()
    if args.reset:
        reset()
    else:
        init_db()
    from .services import run_checks

    with SessionLocal.begin() as s:
        ev = seed(s, args.seed)
        counts = run_checks(s, ev)
    print(f"Seeded {ev.name}: {counts}")


if __name__ == "__main__":
    main()

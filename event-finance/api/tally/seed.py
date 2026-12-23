"""Seed a fictional 300-person hackathon with 20 planted problems.

Planted (labelled in seed_labels, read only by the scoreboard):
  10 inflated_fare   4 blatant (2.4x to 3.2x peers), 6 gamed to sit just under the cap
   5 duplicate       a receipt image sent again later (3 with the typed total or date edited)
   5 out_of_window   receipt dated 30 to 60 days before the event

Run:  python -m tally.seed --reset
"""

from __future__ import annotations

import argparse
import random
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, time, timedelta, timezone
from multiprocessing import get_context
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import ledger, receipt_images
from .db import Base, SessionLocal, engine, init_db
from .money import USD_PER_UNIT
from .config import RECEIPT_DIR
from .models import Attendee, ClaimStatus, Category, Claim, Event, Receipt, SeedLabel
from .policy import CAPS_USD_CENTS, INTERNATIONAL_ORIGINS
from .receipt_images import ReceiptSpec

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


def seed(session: Session, rng_seed: int = 2026, image_dir: Path | None = None, paper_dir: Path | None = None) -> Event:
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
            # Honest attendees book within policy: natural fares stay under 90% of the cap.
            cap_key = "flight_international" if a.origin in INTERNATIONAL_ORIGINS else "flight_domestic"
            cap_dollars = CAPS_USD_CENTS[cap_key] / 100
            usd = min(fare * rng.lognormvariate(0, 0.12), 0.9 * cap_dollars)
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
    # just under the cap while still 1.9x+ the peer fare, so only peer comparison catches them.
    from .policy import ClaimInput, cap_for

    flights = [i for i, c in enumerate(claims) if c.category == Category.flight]
    att_by_id = {a.id: a for a in attendees}

    def cap_usd(i: int) -> int:
        a = att_by_id[claims[i].attendee_id]
        ci = ClaimInput(0, a.id, a.origin, True, "flight", "", EVENT_START, 0, "USD")
        return cap_for(ci)[1]

    gameable = [i for i in flights if cap_usd(i) / 100 >= 2.2 * ORIGINS[att_by_id[claims[i].attendee_id].origin][1]]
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

    # 5 duplicates: the same receipt image sent again 1 to 5 days later (3 by someone else).
    # 2 keep the typed fields identical; 3 have the total or date edited, so only the image
    # match can catch them.
    clean = [i for i in range(len(claims)) if i not in labels]
    image_source: dict[int, int] = {}  # claim index -> index whose receipt image it reuses
    for n, i in enumerate(rng.sample(clean, 5)):
        src = claims[i]
        who = src.attendee_id if n < 2 else rng.choice([a for a in attendees if a.id != src.attendee_id]).id
        amount, rdate = src.amount_minor, src.receipt_date
        if n >= 2:
            if rng.random() < 0.6:
                amount += rng.randint(300, 1500)
            else:
                rdate += timedelta(days=1)
        dup = Claim(
            attendee_id=who,
            category=src.category,
            vendor=src.vendor,
            receipt_date=rdate,
            amount_minor=amount,
            currency=src.currency,
            submitted_at=src.submitted_at + timedelta(days=rng.randint(1, 5)),
        )
        claims.append(dup)
        labels[len(claims) - 1] = "duplicate"
        image_source[len(claims) - 1] = i

    session.add_all(claims)
    session.flush()
    session.add_all(SeedLabel(claim_id=claims[i].id, issue=issue) for i, issue in labels.items())

    # Receipt images: rendered from what the receipt says, duplicates as resubmitted copies.
    jobs: list[ImageJob] = []
    for i in range(len(claims)):
        src_i = image_source.get(i, i)
        src = claims[src_i]
        spec = ReceiptSpec(src.vendor, src.receipt_date, src.amount_minor, src.currency, src.category.value)
        copy_seed = rng_seed * 100_000 + i if i in image_source else None
        jobs.append((spec, rng_seed * 100_000 + src_i, copy_seed))
    if paper_dir is not None:
        paper_dir.mkdir(parents=True, exist_ok=True)
        for c, (spec, render_seed, _) in zip(claims, jobs):
            receipt_images.paper(spec, render_seed).save(paper_dir / f"{c.id}.png", compress_level=1)
    if image_dir is not None:
        image_dir.mkdir(parents=True, exist_ok=True)
    for c, (image_hash, jpeg) in zip(claims, _draw_all(jobs)):
        filename = None
        if image_dir is not None:
            filename = f"{c.id}.jpg"
            (image_dir / filename).write_bytes(jpeg)
        session.add(Receipt(claim_id=c.id, image_url=filename, phash=image_hash))
    session.flush()
    return ev


ImageJob = tuple[ReceiptSpec, int, int | None]  # what it says, render seed, copy seed if resubmitted
_drawn: dict[ImageJob, tuple[str, bytes]] = {}


def _draw(job: ImageJob) -> tuple[str, bytes]:
    spec, render_seed, copy_seed = job
    img = receipt_images.render(spec, render_seed)
    if copy_seed is not None:
        img = receipt_images.resubmitted_copy(img, copy_seed)
    return receipt_images.phash(img), receipt_images.to_jpeg(img)


def _draw_all(jobs: list[ImageJob]) -> list[tuple[str, bytes]]:
    """Drawing is the slow part of seeding, so use every core, and remember the results:
    tests reseed the same event many times."""
    todo = [j for j in dict.fromkeys(jobs) if j not in _drawn]
    if todo:
        with ProcessPoolExecutor(mp_context=get_context("spawn")) as pool:
            _drawn.update(zip(todo, pool.map(_draw, todo, chunksize=8)))
    return [_drawn[j] for j in jobs]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--reset", action="store_true", help="drop and recreate all tables first")
    p.add_argument("--seed", type=int, default=2026)
    p.add_argument(
        "--demo-activity",
        type=int,
        default=0,
        metavar="N",
        help="approve and release the N earliest ready claims, so the ledger has history",
    )
    p.add_argument("--papers", type=Path, metavar="DIR", help="also save each receipt as a cut-out PNG (for the demo video)")
    args = p.parse_args()
    if args.reset:
        reset()
    else:
        init_db()
    from .services import approve, release, run_checks

    with SessionLocal.begin() as s:
        ev = seed(s, args.seed, image_dir=RECEIPT_DIR, paper_dir=args.papers)
        counts = run_checks(s, ev)
        if args.demo_activity:
            ready = s.scalars(
                select(Claim).where(Claim.status == ClaimStatus.ready).order_by(Claim.submitted_at)
            ).all()
            for i, c in enumerate(ready[: args.demo_activity]):
                approve(s, c, "organizer")
                if i % 3:  # leave every third approval waiting on the controller
                    release(s, c, "controller", ev)
    print(f"Seeded {ev.name}: {counts}" + (f", {args.demo_activity} approved (2/3 released)" if args.demo_activity else ""))


if __name__ == "__main__":
    main()

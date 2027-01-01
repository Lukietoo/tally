"""Two requests releasing the same claim at once must pay it once.

Reproduced over HTTP before the fix: six concurrent POST /claims/46/release
calls left 12 journal entries (six payouts) for one claim. Here the race is
made deterministic with two sessions that both load the claim before either
releases it."""
from datetime import date

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from tally import services
from tally.db import Base, make_engine
from tally.models import Attendee, Category, Claim, ClaimStatus, Event, JournalEntry


@pytest.fixture
def two_sessions(tmp_path):
    eng = make_engine(f"sqlite:///{tmp_path / 'race.db'}")  # a file, so both sessions share it
    Base.metadata.create_all(eng)
    make = sessionmaker(bind=eng, expire_on_commit=False)
    with make.begin() as s:
        ev = Event(name="Test Hacks", venue_city="Berkeley, CA", starts_on=date(2026, 10, 23),
                   ends_on=date(2026, 10, 25), budget_cents=1_000_000)
        s.add(ev)
        s.flush()
        a = Attendee(event_id=ev.id, name="Ada", origin="LAX")
        s.add(a)
        s.flush()
        s.add(Claim(attendee_id=a.id, category=Category.flight, status=ClaimStatus.approved,
                    vendor="United", receipt_date=date(2026, 10, 20), amount_minor=25_000,
                    currency="USD", usd_cents=25_000))
    yield make
    eng.dispose()


def test_concurrent_release_pays_once(two_sessions):
    a, b = two_sessions(), two_sessions()
    claim_a, claim_b = a.get(Claim, 1), b.get(Claim, 1)  # both see "approved"
    ev_a, ev_b = a.get(Event, 1), b.get(Event, 1)

    services.release(a, claim_a, "controller", ev_a)
    a.commit()
    with pytest.raises(services.WorkflowError):
        services.release(b, claim_b, "controller", ev_b)
    b.rollback()

    with two_sessions() as check:
        assert check.scalar(select(func.count()).select_from(JournalEntry)) == 2  # accrue + pay
        assert check.get(Claim, 1).status == ClaimStatus.released
    a.close()
    b.close()


def test_release_still_works_once(two_sessions):
    with two_sessions.begin() as s:
        entries = services.release(s, s.get(Claim, 1), "controller", s.get(Event, 1))
        assert len(entries) == 2
    with two_sessions() as s:
        assert s.get(Claim, 1).status == ClaimStatus.released
        with pytest.raises(services.WorkflowError):
            services.release(s, s.get(Claim, 1), "controller", s.get(Event, 1))

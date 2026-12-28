import pytest
from sqlalchemy import select

from tally import ledger, services
from tally.models import Claim, ClaimStatus, SeedLabel
from tally.scoreboard import score


def first(session, status):
    return session.scalars(select(Claim).where(Claim.status == status).order_by(Claim.id)).first()


def test_seed_shape(seeded):
    s, _ = seeded
    labels = s.execute(select(SeedLabel.issue)).scalars().all()
    assert len(labels) == 20
    assert sorted(set(labels)) == ["duplicate", "inflated_fare", "out_of_window"]
    assert len(set(s.scalars(select(Claim.attendee_id)))) > 150


def test_seed_is_deterministic(session):
    from tally.seed import seed

    seed(session, 7)
    a = [(c.vendor, c.amount_minor) for c in session.scalars(select(Claim).order_by(Claim.id))]
    from sqlalchemy.orm import sessionmaker

    from tally.db import Base, make_engine

    eng = make_engine("sqlite://")
    Base.metadata.create_all(eng)
    with sessionmaker(bind=eng)() as s2:
        seed(s2, 7)
        b = [(c.vendor, c.amount_minor) for c in s2.scalars(select(Claim).order_by(Claim.id))]
    assert a == b


def test_policy_catches_rule_based_plants_with_no_false_positives(seeded):
    s, _ = seeded
    sb = score(s)
    assert sb["by_issue"]["out_of_window"]["caught"] == 5
    assert sb["by_issue"]["duplicate"]["caught"] == 5
    assert sb["false_positives"] == 0


def test_organizer_cannot_release(seeded):
    s, ev = seeded
    c = first(s, ClaimStatus.ready)
    services.approve(s, c, "organizer")
    with pytest.raises(services.PermissionDenied):
        services.release(s, c, "organizer", ev)


def test_attendee_cannot_approve(seeded):
    s, _ = seeded
    with pytest.raises(services.PermissionDenied):
        services.approve(s, first(s, ClaimStatus.ready), "attendee")


def test_flagged_needs_note(seeded):
    s, _ = seeded
    c = first(s, ClaimStatus.flagged)
    with pytest.raises(services.WorkflowError):
        services.approve(s, c, "organizer")
    services.approve(s, c, "organizer", "Confirmed with attendee")
    assert c.status == ClaimStatus.approved


def test_release_posts_balanced_entries_and_moves_budget(seeded):
    s, ev = seeded
    c = first(s, ClaimStatus.ready)
    before = services.budget_remaining(s, ev)
    services.approve(s, c, "organizer")
    entries = services.release(s, c, "controller", ev)
    assert len(entries) == 2
    assert c.status == ClaimStatus.released
    assert services.budget_remaining(s, ev) == before - c.usd_cents
    bal = ledger.balances(s)
    assert bal[ledger.PAYABLE] == 0  # accrued then paid
    assert ledger.is_balanced(s)


def test_cannot_release_twice(seeded):
    s, ev = seeded
    c = first(s, ClaimStatus.ready)
    services.approve(s, c, "controller")
    services.release(s, c, "controller", ev)
    with pytest.raises(services.WorkflowError):
        services.release(s, c, "controller", ev)


def test_budget_guard(seeded):
    s, ev = seeded
    ev.budget_cents = 1
    c = first(s, ClaimStatus.ready)
    services.approve(s, c, "controller")
    with pytest.raises(services.WorkflowError, match="budget"):
        services.release(s, c, "controller", ev)


def test_full_pipeline_catches_every_planted_problem(seeded):
    s, _ = seeded
    sb = score(s)
    assert sb["caught"] == 20 and sb["false_positives"] == 0
    # The cap alone catches only the 4 blatant fares; peer comparison catches all 10.
    assert sb["caught_by_check"]["cap"] == 4
    assert sb["caught_by_check"]["fare_anomaly"] == 10
    # Typed-field matching catches 2 duplicates; the image catches the 3 with edited totals too.
    assert sb["caught_by_check"]["duplicate"] == 2
    assert sb["caught_by_check"]["duplicate_image"] == 5


@pytest.mark.parametrize("amount", [None, 0, -100])
def test_release_refuses_legacy_nonpayable_approval(seeded, amount):
    s, ev = seeded
    c = first(s, ClaimStatus.ready)
    services.approve(s, c, "organizer")
    c.usd_cents = amount
    before = services.budget_remaining(s, ev)
    with pytest.raises(services.WorkflowError, match="positive"):
        services.release(s, c, "controller", ev)
    assert c.status == ClaimStatus.approved
    assert services.budget_remaining(s, ev) == before

import pytest
from sqlalchemy.orm import sessionmaker

from tally.db import Base, make_engine
from tally.seed import seed
from tally.services import run_checks


@pytest.fixture
def session():
    eng = make_engine("sqlite://")  # in-memory, fresh per test
    from tally import models  # noqa: F401

    Base.metadata.create_all(eng)
    with sessionmaker(bind=eng, expire_on_commit=False)() as s:
        yield s


@pytest.fixture
def seeded(session):
    ev = seed(session, 2026)
    run_checks(session, ev)
    return session, ev

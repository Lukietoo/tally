import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy import create_engine

from tally import main
from tally.db import Base
from tally.seed import seed
from tally.services import run_checks


@pytest.fixture
def client(monkeypatch):
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(eng)
    Local = sessionmaker(bind=eng, expire_on_commit=False)
    with Local.begin() as s:
        run_checks(s, seed(s, 2026))
    monkeypatch.setattr(main, "SessionLocal", Local)
    monkeypatch.setattr(main, "init_db", lambda: None)  # tables already made above
    with TestClient(main.app) as c:
        yield c


def test_full_flow(client):
    ready = client.get("/claims", params={"status": "ready", "limit": 1}).json()[0]
    cid = ready["id"]
    assert client.post(f"/claims/{cid}/approve", json={}, headers={"X-Role": "attendee"}).status_code == 403
    assert client.post(f"/claims/{cid}/approve", json={}, headers={"X-Role": "organizer"}).json()["status"] == "approved"
    assert client.post(f"/claims/{cid}/release", headers={"X-Role": "organizer"}).status_code == 403
    entries = client.post(f"/claims/{cid}/release", headers={"X-Role": "controller"}).json()
    assert len(entries) == 2
    assert client.get("/ledger/balances").json()["balanced"] is True
    assert client.get("/ledger/entries", params={"claim_id": cid}).json()
    summary = client.get("/dashboard/summary").json()
    assert summary["spent_cents"] == ready["usd_cents"]


def test_flagged_detail_has_reasons(client):
    flagged = client.get("/claims", params={"status": "flagged", "limit": 1}).json()[0]
    detail = client.get(f"/claims/{flagged['id']}").json()
    bad = [c for c in detail["checks"] if not c["passed"]]
    assert bad and all(c["reason"] for c in bad)


def test_scoreboard_endpoint(client):
    sb = client.get("/scoreboard").json()
    assert sb["planted"] == 20

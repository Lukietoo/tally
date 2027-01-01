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
def client(monkeypatch, tmp_path):
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(eng)
    Local = sessionmaker(bind=eng, expire_on_commit=False)
    with Local.begin() as s:
        run_checks(s, seed(s, 2026))
    monkeypatch.setattr(main, "SessionLocal", Local)
    monkeypatch.setattr(main, "init_db", lambda: None)  # tables already made above
    monkeypatch.setattr(main, "RECEIPT_DIR", tmp_path)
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


def test_evidence_agrees_with_the_failed_checks(client):
    """The numbers drawn beside a receipt must be the ones the check used."""
    seen = set()
    for c in client.get("/claims", params={"status": "flagged", "limit": 500}).json():
        e = client.get(f"/claims/{c['id']}/evidence").json()
        reasons = {k["kind"]: k["reason"] for k in client.get(f"/claims/{c['id']}").json()["checks"] if not k["passed"]}
        seen |= set(reasons)
        if "fare_anomaly" in reasons:
            assert f"peer median ${e['peer_median_cents'] / 100:,.2f} across {len(e['peers'])} flights" in reasons["fare_anomaly"]
            assert c["id"] in [p["claim_id"] for p in e["peers"]]
        if "cap" in reasons:
            assert c["usd_cents"] > e["cap_cents"]
        if "window" in reasons:
            assert not e["earliest"] <= c["receipt_date"] <= e["latest"]
        for kind in ("duplicate", "duplicate_image"):
            if kind in reasons:
                assert f"claim {e['duplicate_of']['id']}" in reasons[kind]
        assert bool(e["duplicate_of"]) == bool({"duplicate", "duplicate_image"} & set(reasons))
    assert {"fare_anomaly", "cap", "window", "duplicate"} <= seen


def test_scoreboard_endpoint(client):
    sb = client.get("/scoreboard").json()
    assert sb["planted"] == 20


def fake_extractor(total=4185, conf=0.98, vendor="Lyft"):
    from tally.extract import ExtractionResult, FieldConfidence, ReceiptExtraction, review_flags

    x = ReceiptExtraction(
        is_receipt=True, vendor=vendor, receipt_date="2026-10-24", currency="USD", total_minor=total,
        category="ground", line_items=[],
        confidence=FieldConfidence(vendor=0.99, receipt_date=0.99, currency=0.99, total_minor=conf, category=0.99),
    )

    def run(data, media_type):
        d, review = review_flags(x)
        return ExtractionResult(fields=x, receipt_date=d, review=review, model="test")

    return run


def jpeg_bytes(seed=1):
    from datetime import date

    from tally.receipt_images import ReceiptSpec, render, to_jpeg

    return to_jpeg(render(ReceiptSpec("Lyft", date(2026, 10, 24), 4185, "USD", "ground"), seed))


def upload(client, data, attendee_id=1):
    return client.post(
        "/claims/upload",
        data={"attendee_id": str(attendee_id)},
        files={"file": ("r.jpg", data, "image/jpeg")},
        headers={"X-Role": "attendee"},
    )


def test_upload_creates_checked_claim(client):
    main.app.dependency_overrides[main.get_extractor] = lambda: fake_extractor()
    try:
        r = upload(client, jpeg_bytes())
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "ready" and body["usd_cents"] == 4185
        assert body["receipt"]["review"] == {}
        assert client.get(body["receipt"]["image_url"]).status_code == 200
        # The same image again, with the total "edited", is caught by the image hash.
        main.app.dependency_overrides[main.get_extractor] = lambda: fake_extractor(total=5185)
        again = upload(client, jpeg_bytes(), attendee_id=2).json()
        assert again["status"] == "flagged" and "duplicate_image" in again["failed_checks"]
    finally:
        main.app.dependency_overrides.clear()


def test_low_confidence_then_human_fix(client):
    main.app.dependency_overrides[main.get_extractor] = lambda: fake_extractor(conf=0.5)
    try:
        body = upload(client, jpeg_bytes(seed=2)).json()
        assert "total_minor" in body["receipt"]["review"]
        assert body["status"] == "flagged" and "receipt_review" in body["failed_checks"]
        cid = body["id"]
        flagged = client.get("/claims", params={"status": "flagged", "limit": 500}).json()
        assert cid in [row["id"] for row in flagged]
        assert client.post(f"/claims/{cid}/approve", json={}, headers={"X-Role": "organizer"}).status_code == 409
        assert not client.get("/ledger/entries", params={"claim_id": cid}).json()
        assert client.patch(f"/claims/{cid}", json={"amount_minor": 4000}, headers={"X-Role": "attendee"}).status_code == 403
        fixed = client.patch(
            f"/claims/{cid}", json={"amount_minor": 4000, "note": "read $40.00 on the paper"}, headers={"X-Role": "organizer"}
        ).json()
        assert fixed["amount_minor"] == 4000 and "total_minor" not in fixed["receipt"]["review"]
        assert fixed["status"] == "ready" and "receipt_review" not in fixed["failed_checks"]
        assert client.post(f"/claims/{cid}/approve", json={}, headers={"X-Role": "organizer"}).status_code == 200
    finally:
        main.app.dependency_overrides.clear()


def test_upload_rejects_non_image(client):
    main.app.dependency_overrides[main.get_extractor] = lambda: fake_extractor()
    try:
        assert upload(client, b"not an image").status_code == 422
    finally:
        main.app.dependency_overrides.clear()


def test_attendees_list(client):
    people = client.get("/attendees").json()
    assert len(people) == 300 and {"id", "name", "origin"} <= set(people[0])


def test_upload_without_credentials_is_a_clear_503(client):
    def no_creds(data, media_type):
        raise TypeError('"Could not resolve authentication method. Expected one of api_key"')

    main.app.dependency_overrides[main.get_extractor] = lambda: no_creds
    try:
        r = upload(client, jpeg_bytes())
    finally:
        main.app.dependency_overrides.clear()
    assert r.status_code == 503
    assert "ant auth login" in r.json()["detail"]


@pytest.mark.parametrize("total", [0, -100])
def test_nonpayable_upload_requires_correction(client, total):
    main.app.dependency_overrides[main.get_extractor] = lambda: fake_extractor(total=total)
    try:
        body = upload(client, jpeg_bytes(seed=3)).json()
        assert body["status"] == "flagged"
        assert "amount" in body["failed_checks"]
        assert body["usd_cents"] is None
        cid = body["id"]
        decision = client.post(f"/claims/{cid}/approve", json={"note": "Override"}, headers={"X-Role": "organizer"})
        assert decision.status_code == 409
        assert "positive" in decision.json()["detail"]
        assert not client.get("/ledger/entries", params={"claim_id": cid}).json()

        fixed = client.patch(f"/claims/{cid}", json={"amount_minor": 4185}, headers={"X-Role": "organizer"})
        assert fixed.status_code == 200
        assert fixed.json()["status"] == "ready"
        assert client.post(f"/claims/{cid}/approve", json={}, headers={"X-Role": "organizer"}).status_code == 200
        assert client.post(f"/claims/{cid}/release", headers={"X-Role": "controller"}).status_code == 200
    finally:
        main.app.dependency_overrides.clear()

@pytest.mark.parametrize("legacy", [False, True])
def test_unresolved_review_override_is_recorded(client, legacy):
    main.app.dependency_overrides[main.get_extractor] = lambda: fake_extractor(conf=0.5, vendor="Fictional transit")
    try:
        body = upload(client, jpeg_bytes(seed=5)).json()
        cid = body["id"]
        if legacy:
            from tally.models import Claim, ClaimStatus

            with main.SessionLocal.begin() as session:
                claim = session.get(Claim, cid)
                claim.status = ClaimStatus.ready
                claim.checks[:] = [k for k in claim.checks if k.kind != "receipt_review"]
        assert client.post(
            f"/claims/{cid}/approve", json={}, headers={"X-Role": "organizer"},
        ).status_code == 409
        r = client.post(
            f"/claims/{cid}/approve", json={"note": "Verified total against the paper receipt"},
            headers={"X-Role": "organizer"},
        )
        assert r.status_code == 200
        result = r.json()
        assert result["decision_note"] == "Verified total against the paper receipt"
        assert "receipt_review" in result["failed_checks"]
        assert "total_minor" in result["receipt"]["review"]
    finally:
        main.app.dependency_overrides.clear()


@pytest.mark.parametrize("body", [
    {"vendor": None}, {"amount_minor": None}, {"currency": None},
    {"receipt_date": None}, {"category": None}, {"vendor": "United", "amount_minor": None},
])
def test_edit_rejects_clearing_a_required_field(client, body):
    flagged = client.get("/claims", params={"status": "flagged", "limit": 1}).json()[0]
    r = client.patch(f"/claims/{flagged['id']}", json=body, headers={"X-Role": "organizer"})
    assert r.status_code == 422
    after = client.get(f"/claims/{flagged['id']}").json()
    assert {k: after[k] for k in ("vendor", "amount_minor", "currency")} == \
        {k: flagged[k] for k in ("vendor", "amount_minor", "currency")}


@pytest.mark.parametrize("currency,status", [("cad", 200), ("US DOLLARS", 422), ("U$", 422)])
def test_edit_checks_currency_code_shape(client, currency, status):
    flagged = client.get("/claims", params={"status": "flagged", "limit": 1}).json()[0]
    r = client.patch(f"/claims/{flagged['id']}", json={"currency": currency}, headers={"X-Role": "organizer"})
    assert r.status_code == status
    if status == 200:
        assert r.json()["currency"] == "CAD"

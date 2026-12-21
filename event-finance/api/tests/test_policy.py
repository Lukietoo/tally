from datetime import date

from tally.policy import CAPS_USD_CENTS, ClaimInput, EventWindow, evaluate

W = EventWindow(date(2026, 10, 23), date(2026, 10, 25))


def claim(**kw):
    base = dict(
        claim_id=1, attendee_id=1, origin="LAX", has_submission=True, category="flight",
        vendor="United", receipt_date=date(2026, 10, 15), amount_minor=20000, currency="USD",
    )
    base.update(kw)
    return ClaimInput(**base)


def failed(run):
    return {c.kind for c in run.checks if not c.passed}


def test_clean_claim_passes():
    run = evaluate(claim(), W, set())
    assert run.passed and run.usd_cents == 20000


def test_domestic_cap():
    run = evaluate(claim(amount_minor=CAPS_USD_CENTS["flight_domestic"] + 1), W, set())
    assert failed(run) == {"cap"}
    assert "exceeds" in next(c.reason for c in run.checks if c.kind == "cap")


def test_international_cap_applies_by_origin():
    # $700 is over the domestic cap but fine from London
    assert failed(evaluate(claim(origin="LHR", amount_minor=70000), W, set())) == set()
    assert failed(evaluate(claim(origin="BOS", amount_minor=70000), W, set())) == {"cap"}


def test_cap_boundary_inclusive():
    assert evaluate(claim(amount_minor=CAPS_USD_CENTS["flight_domestic"]), W, set()).passed


def test_window_edges():
    assert evaluate(claim(receipt_date=W.earliest), W, set()).passed
    assert evaluate(claim(receipt_date=W.latest), W, set()).passed
    assert failed(evaluate(claim(receipt_date=date(2026, 9, 1)), W, set())) == {"window"}


def test_foreign_currency_converted_before_cap():
    run = evaluate(claim(origin="YYZ", currency="CAD", amount_minor=100000), W, set())
    assert run.usd_cents == 73000 and run.passed


def test_unsupported_currency_stops_early():
    run = evaluate(claim(currency="JPY"), W, set())
    assert run.usd_cents is None and failed(run) == {"currency"}


def test_ineligible():
    assert failed(evaluate(claim(has_submission=False), W, set())) == {"eligible"}


def test_duplicate_flags_only_the_second():
    seen = set()
    first = evaluate(claim(claim_id=1), W, seen)
    second = evaluate(claim(claim_id=2, attendee_id=9, vendor=" UNITED "), W, seen)
    assert first.passed
    assert failed(second) == {"duplicate"}

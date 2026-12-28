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
    run = evaluate(claim(), W, {})
    assert run.passed and run.usd_cents == 20000


def test_domestic_cap():
    run = evaluate(claim(amount_minor=CAPS_USD_CENTS["flight_domestic"] + 1), W, {})
    assert failed(run) == {"cap"}
    assert "exceeds" in next(c.reason for c in run.checks if c.kind == "cap")


def test_international_cap_applies_by_origin():
    # $700 is over the domestic cap but fine from London
    assert failed(evaluate(claim(origin="LHR", amount_minor=70000), W, {})) == set()
    assert failed(evaluate(claim(origin="BOS", amount_minor=70000), W, {})) == {"cap"}


def test_cap_boundary_inclusive():
    assert evaluate(claim(amount_minor=CAPS_USD_CENTS["flight_domestic"]), W, {}).passed


def test_window_edges():
    assert evaluate(claim(receipt_date=W.earliest), W, {}).passed
    assert evaluate(claim(receipt_date=W.latest), W, {}).passed
    assert failed(evaluate(claim(receipt_date=date(2026, 9, 1)), W, {})) == {"window"}


def test_foreign_currency_converted_before_cap():
    run = evaluate(claim(origin="YYZ", currency="CAD", amount_minor=100000), W, {})
    assert run.usd_cents == 73000 and run.passed


def test_unsupported_currency_stops_early():
    run = evaluate(claim(currency="JPY"), W, {})
    assert run.usd_cents is None and failed(run) == {"currency"}


def test_ineligible():
    assert failed(evaluate(claim(has_submission=False), W, {})) == {"eligible"}


def test_duplicate_flags_only_the_second():
    seen = {}
    first = evaluate(claim(claim_id=1), W, seen)
    second = evaluate(claim(claim_id=2, attendee_id=9, vendor=" UNITED "), W, seen)
    assert first.passed
    assert failed(second) == {"duplicate"}


def test_same_fields_different_image_is_not_a_duplicate():
    """Two roommates with identical hotel bills: the images differ, so no flag."""
    seen, hashes = {}, {}
    a = evaluate(claim(claim_id=1, phash="0" * 64), W, seen, hashes)
    b = evaluate(claim(claim_id=2, attendee_id=2, phash="f" * 64), W, seen, hashes)
    assert a.passed and b.passed
    assert "different receipt image" in next(c.reason for c in b.checks if c.kind == "duplicate")


def test_same_image_edited_fields_is_a_duplicate():
    seen, hashes = {}, {}
    evaluate(claim(claim_id=1, phash="0" * 64), W, seen, hashes)
    edited = evaluate(claim(claim_id=2, amount_minor=21500, phash="0" * 63 + "3"), W, seen, hashes)
    assert failed(edited) == {"duplicate_image"}
    assert "claim 1" in next(c.reason for c in edited.checks if c.kind == "duplicate_image")


def test_same_fields_same_image_fails_both():
    seen, hashes = {}, {}
    evaluate(claim(claim_id=1, phash="0" * 64), W, seen, hashes)
    assert failed(evaluate(claim(claim_id=2, phash="0" * 64), W, seen, hashes)) == {"duplicate", "duplicate_image"}


def test_nonpayable_totals_are_flagged():
    for amount, currency in [(0, "USD"), (-100, "USD"), (1, "INR")]:
        run = evaluate(claim(amount_minor=amount, currency=currency), W, {})
        assert run.usd_cents is None
        assert failed(run) == {"amount"}

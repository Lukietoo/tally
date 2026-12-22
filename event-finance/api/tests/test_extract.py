from types import SimpleNamespace

import pytest

from tally import extract
from tally.extract import ExtractionError, FieldConfidence, LineItem, ReceiptExtraction, extract_receipt, review_flags


def fields(**kw):
    base = dict(
        is_receipt=True,
        vendor="Lyft",
        receipt_date="2026-10-24",
        currency="usd",
        total_minor=4185,
        category="ground",
        line_items=[LineItem(description="Ride", amount_minor=3685), LineItem(description="Tip", amount_minor=500)],
        confidence=FieldConfidence(vendor=0.99, receipt_date=0.97, currency=0.95, total_minor=0.98, category=0.9),
    )
    base.update(kw)
    return ReceiptExtraction(**base)


class FakeMessages:
    def __init__(self, parsed, stop_reason="end_turn"):
        self.parsed, self.stop_reason, self.calls = parsed, stop_reason, []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(parsed_output=self.parsed, stop_reason=self.stop_reason, model=kwargs["model"])


def fake_client(parsed, stop_reason="end_turn"):
    msgs = FakeMessages(parsed, stop_reason)
    return SimpleNamespace(beta=SimpleNamespace(messages=msgs)), msgs


def test_clean_extraction_needs_no_review():
    client, msgs = fake_client(fields())
    r = extract_receipt(b"img", "image/jpeg", client=client)
    assert r.review == {} and r.fields.currency == "USD" and str(r.receipt_date) == "2026-10-24"
    call = msgs.calls[0]
    assert call["output_format"] is ReceiptExtraction
    assert call["fallbacks"] == "default"
    assert call["messages"][0]["content"][0]["source"]["media_type"] == "image/jpeg"


def test_low_confidence_field_goes_to_review():
    x = fields(confidence=FieldConfidence(vendor=0.99, receipt_date=0.4, currency=0.95, total_minor=0.98, category=0.9))
    _, review = review_flags(x)
    assert set(review) == {"receipt_date"}


def test_line_items_that_dont_add_up_go_to_review():
    _, review = review_flags(fields(total_minor=5000))
    assert "total_minor" in review and "sum to 4185" in review["total_minor"]


def test_bad_date_and_currency_go_to_review():
    parsed, review = review_flags(fields(receipt_date="Oct 24", currency="JPY"))
    assert parsed is None and {"receipt_date", "currency"} <= set(review)


@pytest.mark.parametrize("stop", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_unusable_stop_reasons_raise(stop):
    client, _ = fake_client(fields(), stop_reason=stop)
    with pytest.raises(ExtractionError, match=stop):
        extract_receipt(b"img", "image/png", client=client)


def test_not_a_receipt_raises():
    client, _ = fake_client(fields(is_receipt=False))
    with pytest.raises(ExtractionError, match="receipt"):
        extract_receipt(b"img", "image/png", client=client)


def test_rejects_unsupported_media_before_calling_api():
    client, msgs = fake_client(fields())
    with pytest.raises(ExtractionError):
        extract_receipt(b"%PDF", "application/pdf", client=client)
    assert msgs.calls == []


def test_default_model():
    assert extract.MODEL.startswith("claude-")

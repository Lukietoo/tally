"""Receipt reading with Claude: image in, validated fields out.

Claude only reads. It never decides an amount or whether a claim is allowed; the policy
engine does that from the fields returned here, and a person reviews any field that is
uncertain.

Credentials: the zero-arg client picks up `ant auth login` or ANTHROPIC_API_KEY.
"""

from __future__ import annotations

import base64
import os
from dataclasses import dataclass, field
from datetime import date
from typing import Literal

import anthropic
import pydantic
from pydantic import BaseModel, Field

from .money import USD_PER_UNIT

MODEL = os.environ.get("TALLY_CLAUDE_MODEL", "claude-opus-5-6")
REVIEW_BELOW = 0.8  # fields Claude is less sure of than this go to a person
MEDIA_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}

SYSTEM = """You read travel and food receipts for a hackathon's reimbursement desk.

Return exactly what the receipt shows. Do not guess a value the image does not contain:
if a field is unreadable, give your best reading and a low confidence for it.

- vendor: the business name as printed.
- receipt_date: the transaction date as YYYY-MM-DD.
- currency: the ISO 4217 code. Infer it from symbols or the issuer's country only when the
  receipt doesn't print a code, and lower your confidence when you infer.
- total_minor: the amount actually charged, in minor units (cents). $41.50 -> 4150.
  Use the final total after tax and tip, not a subtotal.
- line_items: each printed line with its amount in minor units. Leave it empty if the
  receipt has no itemization.
- category: flight (airfare), ground (rideshare, taxi, transit, parking), lodging (hotel),
  food (meals, coffee, groceries).
- confidence: 0 to 1 for each field, how sure you are that you read it correctly.
- is_receipt: false if the image is not a receipt at all; then fill the other fields with
  empty or zero values."""


class LineItem(BaseModel):
    description: str
    amount_minor: int


class FieldConfidence(BaseModel):
    vendor: float = Field(ge=0, le=1)
    receipt_date: float = Field(ge=0, le=1)
    currency: float = Field(ge=0, le=1)
    total_minor: float = Field(ge=0, le=1)
    category: float = Field(ge=0, le=1)


class ReceiptExtraction(BaseModel):
    is_receipt: bool
    vendor: str
    receipt_date: str
    currency: str
    total_minor: int
    category: Literal["flight", "ground", "lodging", "food"]
    line_items: list[LineItem]
    confidence: FieldConfidence


class ExtractionError(RuntimeError):
    pass


@dataclass
class ExtractionResult:
    fields: ReceiptExtraction
    receipt_date: date | None
    review: dict[str, str] = field(default_factory=dict)  # field -> why a person should look
    model: str = MODEL


def review_flags(x: ReceiptExtraction) -> tuple[date | None, dict[str, str]]:
    """Deterministic cross-checks on top of Claude's self-reported confidence.

    Model confidence is a hint, not a calibrated probability, so code also checks what it
    can: the date parses, the currency is one we convert, the line items add up.
    """
    review: dict[str, str] = {}
    for name, conf in x.confidence.model_dump().items():
        if conf < REVIEW_BELOW:
            review[name] = f"Claude's confidence {conf:.2f} is below {REVIEW_BELOW}"

    try:
        parsed = date.fromisoformat(x.receipt_date)
    except ValueError:
        parsed = None
        review["receipt_date"] = f"'{x.receipt_date}' is not a valid date"

    if x.currency.upper() not in USD_PER_UNIT:
        review["currency"] = f"{x.currency} is not a supported currency"

    if x.total_minor <= 0:
        review["total_minor"] = "Total must be positive"
    elif x.line_items:
        items = sum(li.amount_minor for li in x.line_items)
        if items != x.total_minor:
            review.setdefault(
                "total_minor", f"Line items sum to {items}, total reads {x.total_minor} (minor units)"
            )
    return parsed, review


def extract_receipt(
    image: bytes,
    media_type: str,
    client: anthropic.Anthropic | None = None,
    model: str = MODEL,
) -> ExtractionResult:
    if media_type not in MEDIA_TYPES:
        raise ExtractionError(f"unsupported image type {media_type}")
    client = client or anthropic.Anthropic()
    try:
        response = client.beta.messages.parse(
            model=model,
            max_tokens=4000,
            system=SYSTEM,
            output_config={"effort": "low"},  # a transcription task; depth doesn't help much
            output_format=ReceiptExtraction,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",  # re-run on a fallback model if a safety classifier declines
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": media_type,
                                "data": base64.b64encode(image).decode(),
                            },
                        },
                        {"type": "text", "text": "Read this receipt."},
                    ],
                }
            ],
        )
    except pydantic.ValidationError as e:  # cut-off or malformed JSON
        raise ExtractionError(f"model output did not match the schema: {e.error_count()} errors") from e
    except anthropic.APIStatusError as e:
        raise ExtractionError(f"Claude API error {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise ExtractionError("could not reach the Claude API") from e

    if response.stop_reason != "end_turn" or response.parsed_output is None:
        raise ExtractionError(f"no usable output (stop_reason={response.stop_reason})")
    fields = response.parsed_output
    if not fields.is_receipt:
        raise ExtractionError("the image does not look like a receipt")
    fields.currency = fields.currency.upper()
    parsed_date, review = review_flags(fields)
    return ExtractionResult(fields=fields, receipt_date=parsed_date, review=review, model=response.model)


def main() -> None:
    """Paid smoke test: read a receipt image (or a rendered sample) with Claude.

    python -m tally.extract [path/to/receipt.jpg]
    """
    import sys
    from pathlib import Path

    from . import receipt_images

    if len(sys.argv) > 1:
        path = Path(sys.argv[1])
        data = path.read_bytes()
        media = {".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}.get(path.suffix.lower(), "image/jpeg")
    else:
        spec = receipt_images.ReceiptSpec("Lyft", date(2026, 10, 24), 4185, "USD", "ground")
        data, media = receipt_images.to_jpeg(receipt_images.render(spec, 7)), "image/jpeg"
        print(f"No image given; rendered a sample: {spec}")
    result = extract_receipt(data, media)
    print(result.fields.model_dump_json(indent=2))
    print("Needs review:", result.review or "nothing")


if __name__ == "__main__":
    main()

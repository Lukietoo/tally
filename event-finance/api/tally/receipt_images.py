"""Synthetic receipt images for the demo event, plus perceptual hashing.

Every receipt gets a layout seeded from its own fields (width, margins, item count, paper
tint, header block), so different receipts look different to pHash. A resubmitted receipt
is the same image re-saved: rescaled, re-exposed and JPEG-recompressed. Bytes differ
completely; the 256-bit perceptual hash moves by a few bits.
"""

from __future__ import annotations

import io
import random
from dataclasses import dataclass
from datetime import date

import imagehash
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

LINE_LABELS = {
    "flight": ["Base fare", "Taxes and fees", "Seat selection", "Checked bag", "Carrier surcharge"],
    "ground": ["Ride", "Booking fee", "Tip", "Tolls", "Service fee"],
    "lodging": ["Room", "Occupancy tax", "Resort fee", "Parking"],
    "food": ["Pizza", "Coffee", "Sandwich", "Salad", "Drink", "Tax", "Tip"],
}
PHASH_SIZE = 16  # 16x16 = 256-bit hash
PHASH_MATCH_BITS = 24  # Hamming distance (of 256) at or under which two receipts match


@dataclass(frozen=True)
class ReceiptSpec:
    vendor: str
    receipt_date: date
    amount_minor: int
    currency: str
    category: str


def _font(size: int) -> ImageFont.ImageFont:
    return ImageFont.load_default(size=size)


def _money(minor: int, currency: str) -> str:
    return f"{currency} {minor / 100:,.2f}"


def render(spec: ReceiptSpec, seed: int) -> Image.Image:
    """Draw a plausible receipt. Same spec + seed -> same pixels."""
    rng = random.Random(seed)
    w = rng.randint(380, 520)
    n_items = rng.randint(1, 6) if spec.category != "flight" else rng.randint(2, 4)
    line_h = rng.randint(26, 34)
    h = 260 + n_items * line_h + rng.randint(0, 220)
    tint = tuple(rng.randint(236, 255) for _ in range(3))
    img = Image.new("RGB", (w, h), tint)
    d = ImageDraw.Draw(img)
    ink = (rng.randint(10, 60),) * 3
    margin = rng.randint(18, 40)

    # Header: a solid logo block whose size and position vary per vendor and receipt.
    bw, bh = rng.randint(60, w - 2 * margin), rng.randint(20, 70)
    bx = rng.choice([margin, (w - bw) // 2, w - margin - bw])
    d.rectangle([bx, 16, bx + bw, 16 + bh], fill=tuple(rng.randint(40, 200) for _ in range(3)))
    y = 30 + bh
    d.text((margin, y), spec.vendor.upper(), fill=ink, font=_font(rng.randint(22, 30)))
    y += 40
    d.text((margin, y), f"Date: {spec.receipt_date.isoformat()}", fill=ink, font=_font(16))
    y += 34
    d.line([margin, y, w - margin, y], fill=ink, width=rng.randint(1, 3))
    y += 12

    # Line items that sum to the total.
    remaining = spec.amount_minor
    for i in range(n_items):
        part = remaining if i == n_items - 1 else rng.randint(1, max(1, remaining // (n_items - i)))
        remaining -= part
        label = rng.choice(LINE_LABELS.get(spec.category, ["Item"]))
        d.text((margin, y), label, fill=ink, font=_font(15))
        d.text((w - margin - 110, y), f"{part / 100:,.2f}", fill=ink, font=_font(15))
        y += line_h

    # Blocky "barcode" with a per-receipt pattern: strong low-frequency signal for pHash.
    y += 10
    x = margin
    while x < w - margin:
        bar = rng.randint(2, 14)
        if rng.random() < 0.55:
            d.rectangle([x, y, x + bar, y + rng.randint(30, 60)], fill=ink)
        x += bar + rng.randint(1, 6)
    y += 70
    # A store stamp or logo mark somewhere on the paper: large, low-frequency, unique per receipt.
    for _ in range(rng.randint(1, 2)):
        r = rng.randint(28, 70)
        sx, sy = rng.randint(margin, w - margin - r), rng.randint(16, max(17, h - r - 16))
        shade = tuple(rng.randint(90, 210) for _ in range(3))
        if rng.random() < 0.5:
            d.ellipse([sx, sy, sx + r, sy + r], outline=shade, width=rng.randint(4, 9))
        else:
            d.rectangle([sx, sy, sx + r, sy + r // 2], fill=shade)
    d.text((margin, y), "TOTAL", fill=ink, font=_font(22))
    d.text((w - margin - 170, y), _money(spec.amount_minor, spec.currency), fill=ink, font=_font(22))
    return img


def resubmitted_copy(img: Image.Image, seed: int) -> Image.Image:
    """The same receipt image sent again: rescaled, re-exposed and recompressed (a screenshot,
    a forwarded copy, an export from a photo app). Bytes and size change; pHash barely moves.
    Note: pHash is not rotation- or crop-invariant, so a genuinely new photo of the same paper
    would need feature matching (e.g. ORB) instead. Out of scope here."""
    rng = random.Random(seed)
    scale = rng.uniform(0.7, 0.95)
    out = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
    out = ImageEnhance.Brightness(out).enhance(rng.uniform(0.88, 1.08))
    out = ImageEnhance.Contrast(out).enhance(rng.uniform(0.9, 1.1))
    buf = io.BytesIO()
    out.save(buf, "JPEG", quality=rng.randint(55, 80))
    buf.seek(0)
    return Image.open(buf).convert("RGB")


def to_jpeg(img: Image.Image, quality: int = 85) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def phash(img: Image.Image) -> str:
    return str(imagehash.phash(img, hash_size=PHASH_SIZE))


def phash_bytes(data: bytes) -> str:
    return phash(Image.open(io.BytesIO(data)).convert("RGB"))


def hamming(a: str, b: str) -> int:
    """Bits that differ between two hex hashes."""
    return (int(a, 16) ^ int(b, 16)).bit_count()

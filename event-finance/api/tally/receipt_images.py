"""Synthetic receipt images for the demo event, plus perceptual hashing.

Each receipt is printed as thermal paper (`paper`) and then photographed on a table
(`render`): surface, angle, light and creases all come from the receipt's seed. A resubmitted
receipt is the same photo re-saved: rescaled, re-exposed and JPEG-recompressed. Bytes differ
completely; the 256-bit perceptual hash moves by a few bits.

Everything is fictional, and every receipt says so in its footer.
"""

from __future__ import annotations

import io
import random
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

import imagehash
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

PHASH_SIZE = 16  # 16x16 = 256-bit hash
PHASH_MATCH_BITS = 14  # Hamming distance (of 256) at or under which two receipts match


@dataclass(frozen=True)
class ReceiptSpec:
    vendor: str
    receipt_date: date
    amount_minor: int
    currency: str
    category: str


FONT = Path(__file__).parent / "fonts" / "VT323-Regular.ttf"
PAPER_W = 440
PHOTO = (720, 960)


@lru_cache(maxsize=16)
def _font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT), size)


def _split(total: int, shares: list[float]) -> list[int]:
    """Cut integer cents by rough shares; the first line absorbs rounding, so parts always sum."""
    rest = [round(total * x) for x in shares[1:]]
    return [total - sum(rest), *rest]


FOOD_MENU = ["Latte", "Cheese slice", "Turkey club", "Garden salad", "Iced tea", "Drip coffee", "Hot dog", "Fries", "Bagel", "Lemonade"]


def _body(spec: ReceiptSpec, rng: random.Random) -> tuple[list[str], list[tuple[str, int]], list[tuple[str, int]]]:
    """(info lines, items, charges after the subtotal). Items plus charges equal the total."""
    total = spec.amount_minor
    if spec.category == "flight":
        items = _split(total, [1, 0.068, rng.uniform(0.02, 0.04), rng.uniform(0.012, 0.02)])
        info = [f"TICKET  {rng.randint(10**9, 10**10 - 1)}", f"CONF    {''.join(rng.choices('ABCDEFGHJKLMNPQRSTUVWXYZ23456789', k=6))}", "CLASS   MAIN CABIN"]
        labels = ["AIR TRANSPORTATION", "TRANSPORT TAX", "PASSENGER FACILITY", "SECURITY FEE"]
        n = rng.randint(3, 4)
        if n == 3:
            items = [items[0] + items[3], *items[1:3]]
        return info, list(zip(labels, items)), []
    if spec.category == "ground":
        shares = [1, rng.uniform(0.08, 0.14)] + ([rng.uniform(0.1, 0.2)] if rng.random() < 0.6 else [])
        info = [f"TRIP    {rng.randint(100000, 999999)}", f"DIST    {rng.randint(12, 210) / 10:.1f} MI"]
        return info, list(zip(["TRIP FARE", "BOOKING FEE", "TIP"], _split(total, shares))), []
    if spec.category == "lodging":
        nights = rng.randint(1, 3)
        room, tax, fee = _split(total, [1, 0.105, rng.uniform(0.015, 0.03)])
        per = room // nights
        rooms = [(f"ROOM NIGHT {i + 1}", per + (room - per * nights if i == 0 else 0)) for i in range(nights)]
        return [f"FOLIO   {rng.randint(10000, 99999)}", f"ROOM    {rng.randint(101, 618)}"], rooms, [("OCCUPANCY TAX", tax), ("TOURISM FEE", fee)]
    food, tax, *tip = _split(total, [1, 0.085] + ([rng.uniform(0.1, 0.16)] if rng.random() < 0.6 else []))
    n = rng.randint(2, 5)
    cuts = [rng.uniform(0.6, 1.4) for _ in range(n)]
    parts = _split(food, [c / sum(cuts) for c in cuts])
    info = [f"ORDER   {rng.randint(100, 999)}", f"SERVER  {rng.choice(['MAYA', 'THEO', 'JUNE', 'OMAR', 'ISLA'])}"]
    items = [(f"1 {x.upper()}", p) for x, p in zip(rng.sample(FOOD_MENU, n), parts)]
    return info, items, [("SALES TAX", tax)] + ([("TIP", tip[0])] if tip else [])


def paper(spec: ReceiptSpec, seed: int) -> Image.Image:
    """The printed receipt itself, cut out (RGBA). Same spec + seed -> same pixels."""
    rng = random.Random(seed)
    info, items, charges = _body(spec, rng)
    w, m = PAPER_W, 30
    ink = Image.new("L", (w, 1400), 0)
    d = ImageDraw.Draw(ink)
    y = 40

    def text(left: str, right: str = "", size: int = 27, center: bool = False, bold: bool = False) -> None:
        nonlocal y
        f = _font(size)
        stroke = 1 if bold else 0
        x = (w - d.textlength(left, font=f)) / 2 if center else m
        d.text((x, y), left, fill=255, font=f, stroke_width=stroke)
        if right:
            d.text((w - m - d.textlength(right, font=f), y), right, fill=255, font=f, stroke_width=stroke)
        y += round(size * 0.93)

    def rule(ch: str = "-") -> None:
        nonlocal y
        y += 3
        text((ch * 60)[: int((w - 2 * m) / d.textlength(ch, font=_font(27)))])
        y += 3

    def cents(minor: int) -> str:
        return f"{minor // 100:,}.{minor % 100:02d}"

    name = spec.vendor.upper()
    size = 58
    while d.textlength(name, font=_font(size)) > w - 2 * m:
        size -= 3
    text(name, size=size, center=True, bold=True)
    y += 4
    where = {"flight": "PASSENGER RECEIPT", "ground": "TRIP RECEIPT", "lodging": "GUEST FOLIO", "food": "BERKELEY, CA"}
    text(where.get(spec.category, "RECEIPT"), center=True)
    y += 12
    clock = f"{rng.randint(7, 22):02d}:{rng.randint(0, 59):02d}"
    text(f"DATE    {spec.receipt_date.isoformat()}", clock)
    for line in info:
        text(line)
    rule()
    for label, part in items:
        text(label, cents(part))
    if charges:
        rule()
        text("SUBTOTAL", cents(sum(p for _, p in items)))
        for label, part in charges:
            text(label, cents(part))
    rule("=")
    y += 2
    text("TOTAL", f"{spec.currency} {cents(spec.amount_minor)}", size=42, bold=True)
    y += 8
    text(rng.choice(["VISA", "MASTERCARD", "AMEX", "DEBIT"]), f"************{rng.randint(1000, 9999)}")
    text("AUTH", f"{rng.randint(100000, 999999)}")
    text("APPROVED")
    y += 14
    if rng.random() < 0.75:
        x, end, tall = m + 26, w - m - 26, rng.randint(46, 64)
        while x < end:
            bar = rng.choice([2, 2, 3, 4, 6])
            d.rectangle([x, y, min(x + bar - 1, end), y + tall], fill=255)
            x += bar + rng.choice([2, 2, 3, 5])
        y += tall + 6
        text(" ".join(str(rng.randint(1000, 9999)) for _ in range(4)), size=24, center=True)
        y += 6
    text(rng.choice(["THANK YOU", "THANK YOU FOR YOUR BUSINESS", "HAVE A GREAT DAY", "CUSTOMER COPY"]), center=True)
    text("DEMO DATA - NOT A REAL RECEIPT", size=22, center=True)
    h = y + rng.randint(26, 70)

    # Thermal print: slightly soft, with faint streaks where the print head runs cold.
    np_rng = np.random.default_rng(seed)
    a = np.asarray(ink.crop((0, 0, w, h)).filter(ImageFilter.GaussianBlur(0.55)), dtype=np.float32) / 255
    streaks = np.repeat(np_rng.uniform(0.8, 1.0, w // 6 + 1), 6)[:w]
    a = a * streaks[None, :] * rng.uniform(0.82, 0.95)

    # Paper: off-white, curling away from the light at the sides, with a crease or two.
    xs, ys = np.linspace(-1, 1, w, dtype=np.float32), np.arange(h, dtype=np.float32)
    shade = np.repeat((1 - 0.07 * np.abs(xs) ** 3)[None, :], h, axis=0)
    shade *= (1 + 0.018 * np.sin(ys / rng.uniform(70, 130) + rng.uniform(0, 6)))[:, None]
    for _ in range(rng.randint(1, 3)):
        at, slope = rng.uniform(0.15, 0.85) * h, rng.uniform(-0.05, 0.05)
        dist = ys[:, None] - at - slope * (np.arange(w, dtype=np.float32)[None, :] - w / 2)
        shade += 0.05 * np.exp(-((dist + 3) ** 2) / 9) - 0.10 * np.exp(-((dist - 2) ** 2) / 14)
        shade -= 0.035 * np.exp(-np.clip(dist, 0, None) / 45) * (dist > 0)
    shade += np_rng.normal(0, 0.006, (h, w)).astype(np.float32)
    white = np.array([250, 248, 242], dtype=np.float32) - rng.uniform(0, 7) * np.array([0.3, 0.6, 1.4], dtype=np.float32)
    rgb = white * shade[..., None]
    rgb = rgb * (1 - a[..., None]) + np.array([44, 43, 52], dtype=np.float32) * a[..., None]
    out = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).convert("RGBA")

    # Serrated edges from the printer's tear bar.
    mask = Image.new("L", (w, h), 255)
    md = ImageDraw.Draw(mask)
    for x in range(0, w, 10):
        md.polygon([(x, 0), (x + 10, 0), (x + 5, 6)], fill=0)
        md.polygon([(x, h), (x + 10, h), (x + 5, h - 7)], fill=0)
    out.putalpha(mask)
    return out


@lru_cache(maxsize=8)
def _surface(kind: int) -> Image.Image:
    """A large tabletop to crop from: walnut, oak, slate, linen or concrete."""
    r = np.random.default_rng(900 + kind)
    w, h = 1500, 1500

    def noise(gw: int, gh: int) -> np.ndarray:
        g = Image.fromarray((r.random((gh, gw)) * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)
        return np.asarray(g, dtype=np.float32) / 255 - 0.5

    if kind < 2:  # wood: grain stretched along the boards, with gaps between them
        base = np.array([(92, 60, 40), (176, 134, 92)][kind], dtype=np.float32)
        warp = noise(4, 14) * 60
        rows = np.arange(h, dtype=np.float32)[:, None] + warp
        v = 1 + 0.10 * np.sin(rows / 7.5 + noise(6, 40) * 5) + 0.30 * noise(9, 420) + 0.22 * noise(3, 30)
        board = (np.arange(h) // 290).astype(int)
        v *= r.uniform(0.86, 1.1, board.max() + 1)[board][:, None]
        v[np.arange(h) % 290 < 4] *= 0.45
    elif kind == 3:  # linen: a fine weave
        base = np.array((190, 182, 166), dtype=np.float32)
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        v = 1 + 0.05 * np.sin(xx * 1.6) + 0.05 * np.sin(yy * 1.6) + 0.18 * noise(500, 60) * 0.5 + 0.1 * noise(8, 8)
    else:  # slate or concrete
        base = np.array((66, 72, 78) if kind == 2 else (150, 149, 145), dtype=np.float32)
        v = 1 + 0.32 * noise(6, 6) + 0.16 * noise(60, 60) + 0.10 * noise(500, 500)
    return Image.fromarray(np.clip(base * v[..., None], 0, 255).astype(np.uint8))


def render(spec: ReceiptSpec, seed: int) -> Image.Image:
    """A phone photo of the receipt lying on a table. Same spec + seed -> same pixels."""
    slip = paper(spec, seed)
    rng = random.Random(seed ^ 0x5EED)
    w, h = PHOTO
    x, y = rng.randint(0, 1500 - w), rng.randint(0, 1500 - h)
    photo = _surface(rng.randrange(5)).crop((x, y, x + w, y + h))

    scale = min((h * rng.uniform(0.86, 0.95)) / slip.height, (w * rng.uniform(0.68, 0.84)) / slip.width)
    slip = slip.resize((round(slip.width * scale), round(slip.height * scale)), Image.BICUBIC)
    slip = slip.rotate(rng.uniform(-6, 6), Image.BILINEAR, expand=True)
    px = (w - slip.width) // 2 + rng.randint(-40, 40)
    py = (h - slip.height) // 2 + rng.randint(-14, 14)

    # Soft shadow at quarter size: a wide blur is cheap there and looks the same.
    small = Image.new("L", (w // 4, h // 4), 0)
    small.paste(slip.getchannel("A").resize((slip.width // 4, slip.height // 4)).point(lambda v: v * 0.62), ((px + rng.randint(6, 16)) // 4, (py + rng.randint(10, 22)) // 4))
    shadow = small.filter(ImageFilter.GaussianBlur(3.5)).resize((w, h), Image.BILINEAR)
    photo.paste((12, 10, 10), (0, 0), shadow)
    photo.paste(slip, (px, py), slip)

    # Window light from one side, falling off across the frame.
    lx, ly = rng.uniform(-1, 1), rng.uniform(-1, 0.3)
    gx, gy = np.linspace(-1, 1, w, dtype=np.float32), np.linspace(-1, 1, h, dtype=np.float32)[:, None]
    light = 1.03 - 0.10 * ((gx - lx) ** 2 + (gy - ly) ** 2) ** 0.5
    warm = np.array([1.0, rng.uniform(0.975, 1.0), rng.uniform(0.93, 1.0)], dtype=np.float32)
    arr = np.asarray(photo, dtype=np.float32) * light[..., None] * warm
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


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

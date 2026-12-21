"""Currency conversion with exact decimal math. Amounts are integer minor units (cents)."""

from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Decimal

# Fixed reference rates (USD per 1 unit), labelled as demo inputs, not live quotes.
RATES_AS_OF = "2026-10-01"
USD_PER_UNIT: dict[str, Decimal] = {
    "USD": Decimal("1"),
    "CAD": Decimal("0.73"),
    "MXN": Decimal("0.055"),
    "GBP": Decimal("1.27"),
    "EUR": Decimal("1.09"),
    "INR": Decimal("0.012"),
}


class UnsupportedCurrency(ValueError):
    pass


def to_usd_cents(amount_minor: int, currency: str) -> int:
    """Convert minor units of `currency` to USD cents, banker's rounding.

    >>> to_usd_cents(10000, "CAD")   # CA$100.00
    7300
    """
    rate = USD_PER_UNIT.get(currency.upper())
    if rate is None:
        raise UnsupportedCurrency(currency)
    return int((Decimal(amount_minor) * rate).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def fmt_usd(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    return f"{sign}${abs(cents) / 100:,.2f}"

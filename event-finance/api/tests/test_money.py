import pytest

from tally.money import UnsupportedCurrency, fmt_usd, to_usd_cents


def test_usd_identity():
    assert to_usd_cents(12345, "USD") == 12345


def test_cad_conversion():
    assert to_usd_cents(10000, "CAD") == 7300


def test_bankers_rounding():
    # 50 INR paise * 0.012 = 0.6 -> 1 ; 125 * 0.012 = 1.5 -> 2 (half to even)
    assert to_usd_cents(125, "INR") == 2
    assert to_usd_cents(375, "INR") == 4  # 4.5 -> 4


def test_unsupported():
    with pytest.raises(UnsupportedCurrency):
        to_usd_cents(100, "JPY")


def test_fmt():
    assert fmt_usd(123456) == "$1,234.56"
    assert fmt_usd(-5) == "-$0.05"

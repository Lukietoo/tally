from hypothesis import given, settings
from hypothesis import strategies as st

from tally.anomaly import MIN_PEERS, Z_THRESHOLD, FareObs, fare_checks, robust_z


def obs(origin, cents_list, start=1):
    return [FareObs(start + i, origin, c) for i, c in enumerate(cents_list)]


def test_robust_z_flags_the_outlier_only():
    zs = robust_z([100, 102, 98, 101, 99, 300])
    assert zs[-1] > Z_THRESHOLD
    assert all(abs(z) < Z_THRESHOLD for z in zs[:-1])


def test_outlier_cannot_hide_by_inflating_the_spread():
    """A mean/stdev z-score lets big outliers mask themselves; median/MAD doesn't."""
    fares = [40000, 41000, 39000, 40500, 39500, 41500, 38500, 120000, 125000]
    res = fare_checks(obs("BOS", fares))
    assert not res[8].passed and not res[9].passed
    assert all(res[i].passed for i in range(1, 8))


def test_cheap_fares_never_fail():
    res = fare_checks(obs("LAX", [18000, 18500, 17500, 19000, 18200, 6000]))
    assert res[6].passed


def test_too_few_peers_passes_with_a_note():
    res = fare_checks(obs("BLR", [100000] * (MIN_PEERS - 1)))
    assert all(r.passed and "too few peers" in r.reason for r in res.values())


def test_pooled_scale_lets_small_routes_borrow_spread():
    """Denver's 6 fares happen to be nearly identical, so Denver alone would call a 1.2x fare
    extreme. Pooled with LAX's normal ~10% spread, it stays quiet."""
    lax = obs("LAX", [15000, 21000, 17000, 19500, 16000, 20500, 18000, 22000, 14500, 18500])
    den = obs("DEN", [26000, 26050, 25950, 26020, 25980, 31200], start=100)
    res = fare_checks(lax + den)
    assert res[105].passed  # 1.2x the Denver median
    assert robust_z([26000, 26050, 25950, 26020, 25980, 31200])[-1] > Z_THRESHOLD  # alone: flagged


def test_evidence_string_has_the_numbers():
    res = fare_checks(obs("SEA", [22000, 22500, 21500, 22200, 21800, 60000]))
    reason = res[6].reason
    assert "$600.00" in reason and "peer median" in reason and "SEA" in reason


@settings(max_examples=50, deadline=None)
@given(
    base=st.integers(min_value=10_000, max_value=150_000),
    noise=st.lists(st.floats(min_value=-0.05, max_value=0.05), min_size=MIN_PEERS, max_size=30),
)
def test_tight_routes_never_flag(base, noise):
    """Fares within +-5% of each other are never anomalies, whatever the route's price level."""
    fares = [int(base * (1 + n)) for n in noise]
    assert all(r.passed for r in fare_checks(obs("X", fares)).values())

"""Peer comparison for fares: robust z-scores that a few bad claims can't drag around.

Fares are roughly log-normal, so we work in log space. Each origin gets its own center, the
median log fare. The spread is pooled across all origins: every fare's distance from its own
origin's median goes into one pool, and the scale is that pool's median absolute deviation
(MAD). Ten flights from Denver are too few to estimate a spread on their own, but how much a
fare wanders from its route's typical price is about the same everywhere. Each claim gets the
Iglewicz-Hoaglin modified z-score:

    z = 0.6745 * (log(fare) - median_origin) / MAD_pooled

A plain mean/stdev z-score fails here: one $2,600 fare inflates the stdev and hides itself.
Medians and MADs ignore up to half the data being wrong.

    >>> robust_z([100, 102, 98, 101, 99, 300])[-1] > 3.5
    True
"""

from __future__ import annotations

import math
import statistics
from collections import defaultdict
from dataclasses import dataclass

from .money import fmt_usd
from .policy import RULE_VERSION, CheckResult

Z_THRESHOLD = 3.5  # Iglewicz and Hoaglin's recommended cutoff
MIN_PEERS = 5  # below this a median says little; pass with a note instead of guessing
MAD_FLOOR = 0.02  # log units (~2%): stops near-identical fares from making z explode


@dataclass(frozen=True)
class FareObs:
    claim_id: int
    origin: str
    usd_cents: int


def robust_z(values: list[float]) -> list[float]:
    logs = [math.log(v) for v in values]
    med = statistics.median(logs)
    mad = max(statistics.median(abs(x - med) for x in logs), MAD_FLOOR)
    return [0.6745 * (x - med) / mad for x in logs]


def fare_checks(fares: list[FareObs]) -> dict[int, CheckResult]:
    """One 'fare_anomaly' check per flight claim. Only unusually HIGH fares fail."""
    by_origin: dict[str, list[FareObs]] = defaultdict(list)
    for f in fares:
        if f.usd_cents > 0:
            by_origin[f.origin].append(f)

    centers = {
        o: statistics.median(math.log(f.usd_cents) for f in g) for o, g in by_origin.items() if len(g) >= MIN_PEERS
    }
    residuals = [math.log(f.usd_cents) - centers[o] for o, g in by_origin.items() if o in centers for f in g]
    scale = max(statistics.median(abs(r) for r in residuals), MAD_FLOOR) if residuals else MAD_FLOOR

    out: dict[int, CheckResult] = {}
    for origin, group in by_origin.items():
        if origin not in centers:
            for f in group:
                out[f.claim_id] = CheckResult(
                    "fare_anomaly", True, f"Only {len(group)} flights from {origin}; too few peers to compare"
                )
            continue
        median_cents = int(statistics.median(f.usd_cents for f in group))
        for f in group:
            z = 0.6745 * (math.log(f.usd_cents) - centers[origin]) / scale
            evidence = (
                f"{fmt_usd(f.usd_cents)} vs peer median {fmt_usd(median_cents)} "
                f"across {len(group)} flights from {origin} "
                f"({f.usd_cents / median_cents:.1f}x, robust z {z:+.1f})"
            )
            out[f.claim_id] = CheckResult("fare_anomaly", z <= Z_THRESHOLD, evidence, RULE_VERSION)
    return out

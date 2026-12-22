"""Measure detection against the planted problems: recall per issue and false positives.

Run:  python -m tally.scoreboard
"""

from __future__ import annotations

import json
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import SessionLocal
from .models import Check, Claim, SeedLabel


def score(session: Session) -> dict:
    labels = dict(session.execute(select(SeedLabel.claim_id, SeedLabel.issue)).all())
    failed = session.execute(select(Check.claim_id, Check.kind).where(Check.passed.is_(False))).all()
    flagged: dict[int, set[str]] = {}
    for cid, kind in failed:
        flagged.setdefault(cid, set()).add(kind)

    planted = Counter(labels.values())
    caught = Counter(issue for cid, issue in labels.items() if cid in flagged)
    false_pos = sorted(cid for cid in flagged if cid not in labels)
    total_claims = session.scalar(select(Claim.id).order_by(Claim.id.desc()).limit(1)) or 0
    return {
        "claims": total_claims,
        "planted": sum(planted.values()),
        "caught": sum(caught.values()),
        "false_positives": len(false_pos),
        "by_issue": {k: {"planted": planted[k], "caught": caught[k]} for k in sorted(planted)},
        "caught_by_check": dict(Counter(k for cid in labels if cid in flagged for k in flagged[cid])),
        "false_positive_ids": false_pos[:20],
    }


def main() -> None:
    with SessionLocal() as s:
        print(json.dumps(score(s), indent=2))


if __name__ == "__main__":
    main()

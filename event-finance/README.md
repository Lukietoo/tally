# Event finance (Tally)

> Separate project from the bill splitter at the repo root. It has its own Python backend and is the one place in this repo that will call the Anthropic API (week 2), so the root `CLAUDE.md` rules don't apply here.

A finance control room for a hackathon. Attendees submit travel receipts, Claude reads them, a deterministic policy engine checks them, statistical checks flag the odd ones, and a controller releases payouts into an append-only double-entry ledger. Built as a portfolio project; all data is a seeded fictional event and no real money moves.

The rule that shapes everything: **the model reads, code decides the money, a human releases it.**

## Status

| Week | Scope | State |
| --- | --- | --- |
| 1 | FastAPI, schema, seed data with planted problems, policy engine, ledger, tests | Done |
| 2 | Claude receipt extraction, robust z-score fare anomalies, image pHash duplicates | Next |
| 3 | Next.js dashboard, claim review, approval queue, ledger drill-down | |
| 4 | Deploy, demo video | |

## Scoreboard

The seed plants 20 problems in a 300-person event (403 claims). `python -m tally.scoreboard` measures what the checks catch.

| Planted | Count | Caught by rules (week 1) |
| --- | --- | --- |
| Out-of-window receipts | 5 | 5 (window rule) |
| Duplicate receipts | 5 | 5 (exact fingerprint) |
| Inflated fares, blatant | 4 | 4 (cap rule) |
| Inflated fares, gamed just under the cap | 6 | 0, needs peer comparison (week 2) |
| **Total** | **20** | **14, 0 false positives** |

## Run the API

```sh
cd event-finance/api
pip install -e ".[dev]"
python -m tally.seed --reset     # SQLite at ./tally.db; set TALLY_DATABASE_URL for Postgres
python -m tally.scoreboard
uvicorn tally.main:app --reload  # http://localhost:8000/docs
python -m pytest
```

Send `X-Role: attendee | organizer | controller` to switch personas. Organizers can approve or reject; only the controller can release. Approving a flagged claim requires a note.

## Design

- **Money** is integer cents. FX uses fixed reference rates with banker's rounding (`tally/money.py`).
- **Policy** (`tally/policy.py`) is pure functions over a frozen claim: currency, category cap (domestic vs international flights), travel window, eligibility, duplicate fingerprint. Each check returns a reason string the UI shows verbatim, and a rule version.
- **Ledger** (`tally/ledger.py`) rejects any entry whose debits and credits differ, and a session hook refuses edits or deletes on journal rows. Corrections are reversing entries. Release posts two entries: accrue (expense / payouts payable) and simulated payout (payouts payable / cash).
- **Tests** include a Hypothesis property test that random valid postings always leave the books balanced.

Inspired by [Eve](https://github.com/uijincho/eve) from Cal Hacks; this is an independent, narrower build.

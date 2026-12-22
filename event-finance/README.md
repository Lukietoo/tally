# Event finance (Tally)

> Separate project from the bill splitter at the repo root. It has its own Python backend and is the one place in this repo that calls the Anthropic API, so the root `CLAUDE.md` rules don't apply here.

A finance control room for a hackathon. Attendees submit travel receipts, Claude reads them, a deterministic policy engine checks them, statistical checks flag the odd ones, and a controller releases payouts into an append-only double-entry ledger. Built as a portfolio project; all data is a seeded fictional event and no real money moves.

The rule that shapes everything: **the model reads, code decides the money, a human releases it.**

[![403 receipts, 20 are bad: watch the 28-second demo](demo/poster.jpg)](demo/tally-demo.mp4)

## Status

| Week | Scope | State |
| --- | --- | --- |
| 1 | FastAPI, schema, seed data with planted problems, policy engine, ledger, tests | Done |
| 2 | Claude receipt extraction, robust z-score fare anomalies, image pHash duplicates | Done |
| 3 | Next.js dashboard, claim review, approval queue, ledger drill-down | Done |
| 4 | Demo video, deploy config | Done, not deployed yet |

## Scoreboard

The seed plants 20 problems in a 300-person event (403 claims, each with a rendered receipt image). `python -m tally.scoreboard` measures what the checks catch.

| Planted | Count | Caught by |
| --- | --- | --- |
| Out-of-window receipts | 5 | 5, travel-window rule |
| Inflated fares, blatant (2.4x to 3.2x peers) | 4 | 4, cap rule and fare anomaly |
| Inflated fares, gamed to sit just under the cap | 6 | 6, fare anomaly only |
| Duplicate receipts, fields unchanged | 2 | 2, field match and image match |
| Duplicate receipts, total or date edited | 3 | 3, image match only |
| **Total** | **20** | **20, 0 false positives** |

Across 31 different random events (12,306 claims), the checks caught 620 of 620 planted problems with 2 false positives, both honest fares about 1.5x their route's median.

## Run the API

```sh
cd event-finance/api
pip install -e ".[dev]"
python -m tally.seed --reset --demo-activity 90  # SQLite at ./tally.db; set TALLY_DATABASE_URL for Postgres
python -m tally.scoreboard
uvicorn tally.main:app --reload  # http://localhost:8000/docs
python -m pytest
```

Receipt reading calls Claude (`claude-opus-5-6` by default, override with `TALLY_CLAUDE_MODEL`). Tests never call the API. For a paid smoke test:

```sh
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
python -m tally.extract                 # renders a sample receipt and reads it
python -m tally.extract my_receipt.jpg  # or read your own
```

`--demo-activity 90` approves the 90 earliest clean claims and releases two thirds of them, so the ledger has history. Leave it off for an untouched queue.

Send `X-Role: attendee | organizer | controller` to switch personas. Organizers can approve or reject; only the controller can release. Approving a flagged claim requires a note.

## Run the dashboard

```sh
cd event-finance/web
npm install
npm run dev   # http://localhost:3000, talks to the API at NEXT_PUBLIC_TALLY_API (default http://localhost:8000)
```

Pages: an overview (budget, spend by category, why claims were flagged, the scoreboard), the claims queue with filters and search, a claim review page (the receipt beside Claude's fields, every check with its reason, approve, reject, release, correct a field), the ledger with per-account drill-down, and receipt upload. The persona switcher in the header sets `X-Role`. Without Claude credentials on the API, uploads return a clear 503 and everything else still works.

## Deploy

1. **API on Render:** New > Blueprint, pick this repo, set the Blueprint path to `event-finance/render.yaml`. The Docker image has the demo event baked in, so visitors' changes vanish when the container restarts. Give `TALLY_WEB_ORIGINS` a placeholder for now.
2. **Dashboard on Vercel:** import this repo as a new project with root directory `event-finance/web`, and set `NEXT_PUBLIC_TALLY_API` to the Render URL.
3. Set `TALLY_WEB_ORIGINS` on Render to the Vercel URL, with no trailing slash.

Leave Claude credentials off the public API. Personas are a demo switch, not real auth, so anyone could upload receipts on your bill.

## Record the demo

Seed with `--papers ../demo/papers` so the opening can use the receipt cut-outs. Then, with the API and `npm run build && npm start` in `web/`, run `node demo/record.js out.mp4` (needs Playwright and ffmpeg). `node demo/record.js --stills dir` renders just the opening as images.

## Design

- **Money** is integer cents. FX uses fixed reference rates with banker's rounding (`tally/money.py`).
- **Policy** (`tally/policy.py`) is pure functions over a frozen claim: currency, category cap (domestic vs international flights), travel window, eligibility, duplicate fingerprint. Each check returns a reason string the UI shows verbatim, and a rule version.
- **Receipt reading** (`tally/extract.py`): Claude returns a Pydantic-validated `ReceiptExtraction` (structured outputs) with a confidence per field. Code then cross-checks what it can (date parses, currency supported, line items sum to the total), because model confidence is a hint, not a probability. Anything doubtful lands in `review` for a person, who fixes it with `PATCH /claims/{id}`; checks re-run on the corrected values.
- **Fare anomalies** (`tally/anomaly.py`): modified z-score on log fares. Each origin gets its own median; the spread (MAD) is pooled across origins, because 10 flights from Denver can't estimate a spread alone but how far fares wander from their route's norm is similar everywhere. Median and MAD resist the outliers they're looking for, unlike mean and stdev.
- **Duplicate images** (`tally/receipt_images.py`): 256-bit perceptual hash, match at 14 bits or fewer. Re-saved copies land within a few bits; the closest distinct receipts are 24 apart. pHash doesn't survive rotation or cropping, so a new photo of the same paper would need feature matching; that's out of scope. When two claims have identical fields but different images (roommates with the same hotel bill), the image wins and nothing is flagged.
- **Ledger** (`tally/ledger.py`) rejects any entry whose debits and credits differ, and a session hook refuses edits or deletes on journal rows. Corrections are reversing entries. Release posts two entries: accrue (expense / payouts payable) and simulated payout (payouts payable / cash).
- **Tests** include a Hypothesis property test that random valid postings always leave the books balanced.

Inspired by [Eve](https://github.com/uijincho/eve) from Cal Hacks; this is an independent, narrower build.

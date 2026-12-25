# Event finance notes

Results, deploy steps and design. Start with the [README](../README.md).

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

## Deploy

1. **API on Render:** New > Blueprint, pick this repo, set the Blueprint path to `event-finance/render.yaml`. The Docker image has the demo event baked in, so visitors' changes vanish when the container restarts. Give `TALLY_WEB_ORIGINS` a placeholder for now.
2. **Dashboard on Vercel:** import this repo as a new project with root directory `event-finance/web`, and set `NEXT_PUBLIC_TALLY_API` to the Render URL.
3. Set `TALLY_WEB_ORIGINS` on Render to the Vercel URL, with no trailing slash.

Leave Claude credentials off the public API. Personas are a demo switch, not real auth, so anyone could upload receipts on your bill.

## Record the demo

Seed with `--papers ../demo/papers` so the opening can use the receipt cut-outs. Then, with the API and `npm run build && npm start` in `web/`, run `node demo/record.js out.mp4` (needs Playwright and ffmpeg). `FPS=3 node demo/record.js draft.mp4` makes a quick draft. Recording rejects and pays claims, so reseed the database before each take.

## Design

- **Money** is integer cents. FX uses fixed reference rates with banker's rounding (`tally/money.py`).
- **Policy** (`tally/policy.py`) is pure functions over a frozen claim: currency, category cap (domestic vs international flights), travel window, eligibility, duplicate fingerprint. Each check returns a reason string the UI shows verbatim, and a rule version.
- **Receipt reading** (`tally/extract.py`): Claude returns a Pydantic-validated `ReceiptExtraction` (structured outputs) with a confidence per field. Code then cross-checks what it can (date parses, currency supported, line items sum to the total), because model confidence is a hint, not a probability. Anything doubtful lands in `review` for a person, who fixes it with `PATCH /claims/{id}`; checks re-run on the corrected values.
- **Fare anomalies** (`tally/anomaly.py`): modified z-score on log fares. Each origin gets its own median; the spread (MAD) is pooled across origins, because 10 flights from Denver can't estimate a spread alone but how far fares wander from their route's norm is similar everywhere. Median and MAD resist the outliers they're looking for, unlike mean and stdev.
- **Duplicate images** (`tally/receipt_images.py`): 256-bit perceptual hash, match at 14 bits or fewer. Re-saved copies land within a few bits; the closest distinct receipts are 24 apart. pHash doesn't survive rotation or cropping, so a new photo of the same paper would need feature matching; that's out of scope. When two claims have identical fields but different images (roommates with the same hotel bill), the image wins and nothing is flagged.
- **Ledger** (`tally/ledger.py`) rejects any entry whose debits and credits differ, and a session hook refuses edits or deletes on journal rows. Corrections are reversing entries. Release posts two entries: accrue (expense / payouts payable) and simulated payout (payouts payable / cash).
- **Tests** include a Hypothesis property test that random valid postings always leave the books balanced.

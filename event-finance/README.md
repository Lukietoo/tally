# Tally: event finance

Hackathons pay students back for flights and trains, and someone has to read every receipt. Tally reads them with Claude, checks each one against the travel rules and what other people paid, and shows why anything was flagged. A person still approves, and a different person pays.

[![29-second demo](demo/poster.jpg)](demo/tally-demo.mp4)

The event, people and receipts are made up, and no real money moves. It isn't deployed.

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
npm run dev   # http://localhost:3000, expects the API on http://localhost:8000
```

It opens on the flagged receipts. The arrow keys move between them, and rejecting or approving one brings up the next.

Set `NEXT_PUBLIC_TALLY_API` if the API is somewhere else. Without Claude credentials, uploads fail with a clear error and everything else works.

## What doesn't work well

- The checks catch all 20 problems planted in the demo event, but those were planted on purpose. Real receipts will be messier.
- A new photo of the same paper receipt isn't caught as a duplicate, only edited or re-saved copies of the image.
- Exchange rates are fixed.
- The role switcher is for the demo and isn't a login.

Test results, deploy steps and design decisions: [docs/notes.md](docs/notes.md).

Inspired by [Eve](https://github.com/uijincho/eve) from Cal Hacks.

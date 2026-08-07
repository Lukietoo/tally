# Project rules

Tally — collaborative bill splitting. Everyone at a table opens the same link, taps the
items they ordered, and gets told who owes whom in the fewest possible payments.
Full spec: @docs/BRIEF.md

Build phase by phase. Do not skip ahead. Ask before starting work outside the current
phase.

## Non-negotiables

1. **Integer cents everywhere. Never floats.** No `parseFloat` on money, no division
   that produces fractional cents without explicit remainder handling. A bill that is
   off by a penny destroys trust in the whole app.
2. **Balances are derived, never stored.** The database holds facts only: item prices
   and who claimed what. Every total is computed on read. Do not add a `total_cents`
   column to any table, and do not cache computed balances.
3. Realtime must work before the settlement math is built (Phase 2 gate).
4. RLS policies written alongside every table, never bolted on later.
5. `SUPABASE_SECRET_KEY` is server-side only. Never `NEXT_PUBLIC_`. Never imported into
   a client component.
6. Mobile-first. This is used on phones at a restaurant table. Desktop is the secondary
   target.

## Stack conventions

- Next.js 16 App Router, TypeScript strict mode. No `any`. No `@ts-ignore`.
- Tailwind for styling. No component library.
- Supabase JS client. Two instances in separate files: a browser client using
  `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`, and a server-only client using
  `SUPABASE_SECRET_KEY`. Never import the server one from a client component.
- This project uses Supabase's current API key format (`sb_publishable_` / `sb_secret_`).
  The legacy `anon` / `service_role` keys do not exist here — if you see those names in
  a tutorial or generated code, translate them.
- Vitest for units, Playwright for E2E.
- No Anthropic API, no OpenAI, no OCR service. This project has no paid dependencies and
  must stay that way.

## Auth model

Supabase **anonymous sign-ins**, not OAuth. A guest lands on a bill link, types a display
name, and is in — no signup step.

- Call `signInAnonymously()` on first visit, then create a `participants` row.
- Anonymous users assume the `authenticated` Postgres role and carry an `is_anonymous`
  claim in their JWT, so normal RLS policies apply.
- Bill pages must use **dynamic rendering**. Supabase has reported user metadata being
  cached across distinct anonymous users under Next.js static rendering.
- An anonymous user who signs out cannot sign back in as themselves. Persist the session
  and never clear it casually.

## Money rules

- All amounts stored and computed as integer cents.
- When an item splits unevenly ($10.00 across 3 people), distribute remainder cents
  deterministically — lowest participant UUID first — so every device computes an
  identical result.
- Tax and tip distribute proportionally to each person's subtotal, not evenly.
- Every money function gets a unit test asserting the sum of parts equals the whole.

## Settlement algorithm

Minimum cash flow, greedy:

1. Net balance per person = owed minus paid
2. Split into creditors and debtors
3. Repeatedly match largest creditor with largest debtor, settling `min(|debt|, credit)`
4. Remove anyone at zero; repeat

At most N−1 transactions for N people. Property-based tests required: for any random
balance set summing to zero, assert everyone settles exactly, no payment is negative,
and transaction count never exceeds N−1.

## Concurrency rules

- Two people claiming the same item is **correct behavior**, not a conflict — they split
  it. The unique constraint on `(item_id, participant_id)` prevents duplicates; treat a
  constraint violation as success, not an error.
- Deleting an item cascades its claims. Other clients must render from actual state, not
  assume a claimed item still exists.
- Editing a price does not touch claims. Balances just recompute.
- Optimistic updates echo: the realtime event arrives carrying the claim you already
  rendered. Either skip optimistic updates or deduplicate by ID. Never render both.

## Known landmines

- **Realtime must be enabled per-table in Supabase.** Off by default. Check this before
  debugging anything else when events are not arriving.
- **Every realtime `useEffect` returns an unsubscribe function.** Without it, duplicate
  subscriptions and duplicate renders on remount.
- **RLS failures are silent** — empty result, not an error. Suspect RLS first.
- **Presence is ephemeral.** Supabase Realtime presence channel only. Never write it to
  the database. `participants` is membership, not presence.
- **Mobile Safari differs.** Viewport height, input zoom, and tap latency are not what a
  resized desktop window shows.

## Working style

- Use plan mode for anything touching realtime subscriptions, RLS, or money math.
- Commit at every phase's "done when" criterion, not before.
- You cannot see multiple browsers at once. When a change affects multiplayer behavior,
  say so explicitly and state what needs manual verification.
- Money logic is pure and fully testable — write the tests, run them, don't ask for
  manual verification there.
- Prefer fixing the root cause over adding a workaround. If a workaround is genuinely
  right, say why.

# Project Brief — Tally

*Working name. Change it if you find better.*

**Timeline:** 3 weeks. Phased so that cutting the last phase still leaves a finished product.

---

## 1. One-line summary

A web app where everyone at the table opens the same link, taps the items they
ordered, and gets told exactly who owes whom — collapsing the tangle of "six people
owe each other" into the fewest possible payments.

---

## 2. The problem

Splitting a restaurant bill fairly takes about four minutes and nobody ever does it.
Someone says "let's just split evenly," the person who got a salad quietly subsidizes
the person who got steak and two cocktails, and everyone accepts this as the cost of
eating together.

The existing tools don't solve it because they're single-player. One person becomes
the accountant: squinting at a receipt, typing in fifteen items, then guessing who had
what. It's tedious enough that people skip it, which means the tool only gets used for
big shared expenses like rent — never for the Tuesday dinner where it would actually
matter.

The insight: **the work is parallelizable.** Six people tapping their own items
simultaneously takes fifteen seconds. One person assigning items for six people takes
four minutes. Multiplayer isn't a feature here — it's what makes the problem tractable.

Then there's the second tedium, which nobody even attempts: once everyone owes
everyone, working out the minimum set of payments is a real optimization problem.
People just do it badly and move on.

---

## 3. Scope

### In scope for v1
- Create a bill, get a shareable link
- Anyone with the link joins by entering a display name — no account, no download
- Live presence — see who else is at the table
- Anyone can add, edit, or delete line items
- Tap an item to claim it; tap again to release
- Multiple people can claim the same item — cost splits evenly among claimants
- Everything syncs live to every device
- Tax and tip distributed proportionally to each person's subtotal
- Settlement view: minimum set of payments that clears all debts
- Bills persist and reload on revisit

### Explicitly out of scope
- **No OCR or receipt photo scanning.** Manual entry only. This is the biggest cut and
  the right one — see section 10.
- **No payment integration.** It tells you who owes whom. Venmo does the rest.
- **No permissions model.** Anyone at the table can edit anything.
- **No groups, friends, or history across bills.** Each bill is standalone.
- **No currency handling.** USD, integer cents, done.

### Deferred (v2 candidates)
- Client-side OCR via Tesseract.js (free, no API cost) to pre-fill items from a photo
- Cross-bill balances between recurring groups
- Unequal splits (percentage or share-based rather than even)
- Venmo/Cash App deep links on the settlement screen

---

## 4. The core architectural idea

**Two ideas, and both matter.**

**First: the database is the broadcast mechanism.** Claims are written to a Postgres
table; Supabase Realtime pushes those row changes to every phone at the table. No
WebSocket code, no connection state, no peer synchronization. Every device is a
subscriber — nobody is the host.

**Second: money is never stored as a computed total.** The database stores only facts:
this item costs this much, these people claimed it. Every balance is derived from those
facts on read. This matters because concurrent edits to a stored total is the classic
way to corrupt financial data — two people claim items at the same instant, both read
the old total, both write, one write is lost, and the numbers silently stop adding up.

Derived state can't drift. It's slightly more computation and it removes an entire
category of bug.

Flow for a single claim:

1. Someone taps an item → insert a row into `claims`
2. All devices receive the realtime event
3. Each device recomputes every balance locally from items + claims
4. Every screen updates

---

## 5. Stack

Unchanged from the scaffold you already have.

| Layer | Choice | Rationale |
|---|---|---|
| Framework | Next.js 16 (App Router) | Already scaffolded |
| Language | TypeScript, strict mode | Non-negotiable |
| Database | Supabase Postgres | Free tier covers this permanently |
| Realtime | Supabase Realtime (postgres_changes + presence) | The hard part, solved |
| Auth | Supabase anonymous sign-ins | See below |
| Styling | Tailwind | Already scaffolded |
| Hosting | Vercel | Already deployed |
| Testing | Vitest (unit), Playwright (multi-browser E2E) | The money test |

**On auth:** GitHub OAuth is wrong for this product — your friends at dinner don't have
GitHub accounts, and any signup step kills adoption at the exact moment you need it.
Use Supabase's anonymous sign-ins instead. Each guest gets a real `auth.users` row and
a real JWT, so RLS works normally, but the user experience is just "type your name."

Anonymous users assume the `authenticated` Postgres role, and their JWT carries an
`is_anonymous` claim you can check in policies. Note that Supabase warns about user
metadata being cached across anonymous users under Next.js static rendering — use
dynamic rendering on bill pages.

You can delete the GitHub OAuth app you set up. Keep the Supabase project.

---

## 6. Data model

**`bills`**
`id` (uuid), `title`, `tax_cents` (int), `tip_cents` (int), `created_at`,
`last_activity_at`

**`participants`**
`id` (uuid), `bill_id` (FK), `user_id` (FK auth.users), `display_name`, `color`,
`joined_at`
Unique on `(bill_id, user_id)`.

`color` is assigned on join and used to show claim ownership at a glance.

**`items`**
`id` (uuid), `bill_id` (FK), `label`, `price_cents` (int), `quantity` (int, default 1),
`created_by` (FK participants), `created_at`

**`claims`**
`id` (uuid), `item_id` (FK), `participant_id` (FK), `created_at`
Unique on `(item_id, participant_id)` — claiming twice is a no-op, not a duplicate.

Index on `(bill_id, created_at)` for items; `(item_id)` for claims.

### Money rules

**Store integer cents everywhere. Never floats.** `0.1 + 0.2 !== 0.3` in JavaScript,
and a bill that's off by a penny destroys trust in the entire app.

When an item splits unevenly — $10.00 across 3 people is $3.333… — distribute the
remainder cents deterministically (lowest participant UUID first) so every device
computes the identical answer. Assert that the sum of all shares equals the bill total;
this belongs in your unit tests.

### Row Level Security

- A user can read a bill's data only if they have a `participants` row for it
- Any authenticated user can insert into `participants` (that's joining by link)
- Claims can only be inserted or deleted with your own `participant_id`
- Items can be edited by any participant of that bill

The unguessable bill UUID is the capability token. Be honest about this in your README:
anyone with the link has access, which is correct for the product and worth stating
rather than overclaiming.

---

## 7. Settlement — the algorithm that makes this a portfolio project

Six people at dinner produces up to 15 possible IOUs. Nobody wants to make 15 Venmo
payments. The minimum is at most 5.

**This is the minimum cash flow problem, and the greedy solution is provably within a
factor of the optimum:**

1. Compute each person's net balance: what they owe minus what they paid
2. Split into creditors (positive) and debtors (negative)
3. Repeatedly match the largest creditor with the largest debtor, settling
   `min(|debt|, credit)` between them
4. Remove whoever hits zero; repeat until all balances are zero

For N people this yields at most N−1 transactions instead of N(N−1)/2.

**Test this hard.** Property-based tests: for any random set of balances summing to
zero, assert that the output settles everyone exactly, that no payment is negative, and
that transaction count never exceeds N−1. This is the piece of code most worth being
able to defend in an interview, and it's small enough to get genuinely right.

---

## 8. Concurrency — the part to get right

**Two people claim the same item simultaneously.** This is correct behavior, not a
conflict — they split it. The unique constraint on `(item_id, participant_id)` means a
double-tap can't create a duplicate. Handle the constraint violation as success, not as
an error.

**Someone deletes an item another person just claimed.** The FK cascade removes the
claims. The other person's screen needs to update without a crash — render from what's
actually in state rather than assuming a claimed item still exists.

**Someone edits a price while others are claiming.** Last write wins on the item row;
claims are unaffected because they reference the item, not the price. Balances just
recompute. This is where deriving state instead of storing totals pays off.

**Optimistic updates and echo.** Tapping an item should feel instant, but the realtime
event will arrive moments later carrying the same claim. Either skip optimistic updates
in v1, or deduplicate by ID. Do not render both.

---

## 9. Build phases

### Phase 0 — Scaffold and deploy ✅
Done. Next.js on Vercel with a live URL.

### Phase 1 — Bills and joining (days 1–3)
Anonymous sign-in on first visit. Create a bill, get a link. Opening that link prompts
for a display name and creates a `participants` row. RLS policies written and tested.

*Done when:* two browsers open the same link, each enters a name, and both appear in
the participant list.

### Phase 2 — Live items and claims (days 4–8)
Items table, claims table, realtime subscriptions, presence. Add and edit items. Tap to
claim, tap to release. Claims show participant colors.

*Done when:* you tap an item on your phone and it lights up on your laptop in under a
second.

**This is the make-or-break checkpoint.** If realtime works by end of week 1, the rest
is achievable. If it doesn't, stop and fix it before proceeding.

### Phase 3 — The math (days 9–12)
Per-person subtotals. Proportional tax and tip. Remainder-cent distribution. The
settlement algorithm. Vitest coverage on all of it, including property-based tests.

*Done when:* a bill with awkward numbers and overlapping claims produces per-person
totals that sum exactly to the bill total, and a settlement list that clears every
balance.

**This phase is pure logic with no UI dependency** — it's the one you can hand to Claude
Code most completely, and the one where tests substitute for manual verification.

### Phase 4 — Feel (days 13–17)
The difference between a demo and something people use. Mobile-first layout — this gets
used on phones at a table, so it's the primary target, not an afterthought. Fast item
entry. Clear visual claim ownership. A settlement screen that reads like an answer, not
a spreadsheet.

### Phase 5 — Hardening (days 18–21)
- Reconnection after a phone locks mid-session
- Concurrent claims and deletes
- Empty and error states
- Playwright test driving three browser contexts against one bill
- README with a screencast of three phones side by side

---

## 10. Known hard parts

**Manual entry is still tedious, and you should be honest about it.** You've solved the
assignment tedium and the settlement tedium, not the typing tedium. This is a real
limitation. Two mitigations: entry is itself multiplayer, so several people can type
items simultaneously, and client-side OCR via Tesseract.js is a genuine v2 that costs
nothing. Don't build OCR in v1 — it'll eat a week and it's not where the interesting
engineering is.

**Floating point.** Integer cents everywhere. This will bite you at least once anyway.

**Realtime must be enabled per-table in Supabase.** Off by default. First thing to check
when events aren't arriving.

**RLS fails silently.** Empty result, not an error. Suspect it first.

**Anonymous sessions are fragile by design.** A signed-out anonymous user cannot sign
back in as themselves — there's no identity to recover. Persist the session properly and
accept that clearing browser data means losing your seat at the bill.

**Mobile Safari.** This is a phone app. Test on an actual iPhone, not just a resized
desktop window. Viewport height, input zoom, and tap latency all differ.

---

## 11. What to demo

A screencast, three phone-shaped windows side by side, roughly 40 seconds:

1. One window creates a bill and adds four items
2. Two more join by link; presence shows three people
3. All three tap items simultaneously — every screen updates live
4. Two people tap the same appetizer; it splits between them
5. Tax and tip entered; per-person totals update
6. Settlement screen: six possible IOUs collapse to two payments

Put it at the top of the README.

---

## 12. Metrics for the resume

- Realtime propagation latency (insert → render on second device)
- Settlement reduction: "reduced N(N−1)/2 possible transactions to at most N−1"
- Test coverage on the money logic specifically
- Max concurrent participants tested on one bill
- Lighthouse mobile score

"Sub-200ms claim propagation across devices" and "provably minimal settlement" are
much stronger than "built a bill splitting app."

---

## 13. Non-negotiables

1. **Integer cents. Never floats.**
2. **Balances derived from facts, never stored as totals.**
3. **Realtime working before the math.** Phase 2 is the foundation.
4. **RLS from the start.**
5. **Mobile-first, tested on a real phone.**
6. **If Phase 2 isn't done by end of week 1, cut Phase 4 polish** — a working ugly
   version beats a beautiful broken one.

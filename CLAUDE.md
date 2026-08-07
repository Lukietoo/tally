# Project rules

Multiplayer AI agent sessions. Multiple users join a session by link and watch one agent's
output stream to all of them simultaneously. Full spec: @docs/BRIEF.md

Build phase by phase. Do not skip ahead. Ask before starting work outside the current phase.

## Non-negotiables

1. Deploy to Vercel on day 1, before there is anything worth deploying.
2. Realtime must work with two humans before any AI is added (Phase 2 gate).
3. RLS policies written alongside every table, never bolted on later.
4. `SUPABASE_SECRET_KEY` is server-side only. Never `NEXT_PUBLIC_`. Never imported into a
   client component.
5. If Phase 2 is not done by end of week 1, cut Phase 4 rather than compressing the rest.

## Stack conventions

- Next.js 15 App Router, TypeScript strict mode. No `any`. No `@ts-ignore`.
- Anthropic model ID: `claude-sonnet-5`. Do not substitute another string.
- Tailwind for styling. No component library.
- Supabase JS client. Two instances, kept in separate files: a browser client using
  `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`, and a server-only client using
  `SUPABASE_SECRET_KEY`. Never import the server one from a client component.
- This project uses Supabase's current API key format (`sb_publishable_` /
  `sb_secret_`). The legacy `anon` / `service_role` keys do not exist here — if you see
  those names in a tutorial or in generated code, translate them.
- Vitest for units, Playwright for E2E.

## The streaming contract

One row per agent message, updated on a throttle. Never one row per token.

- Server accumulates tokens in a buffer.
- Every ~150ms, write the full accumulated string to that row's `content`.
- Clients receive UPDATE events and re-render the whole message.
- Clients MUST compare `updated_at` and ignore any update older than what they already
  hold. Realtime events can arrive out of order, and since each update carries full
  content rather than a delta, a stale one would visibly rewind the text.

## The interruption contract

Cooperative cancellation through the database — a cancellation token across process
boundaries.

- Stop button sets `cancel_requested = true` on the message row.
- The streaming loop checks that flag between chunks, but not on every chunk. Check every
  N chunks or every ~200ms. A slightly delayed stop is fine.
- On cancel: break the loop, stop consuming the Anthropic stream, set status
  `interrupted`. Partial content stays. The message must not vanish.

## Known landmines

- **Realtime must be enabled per-table in Supabase.** It is off by default. If events are
  not arriving, check this before debugging anything else.
- **Every realtime `useEffect` returns an unsubscribe function.** Without it you get
  duplicate subscriptions and duplicate rendered messages on every remount.
- **RLS failures are silent.** A misconfigured policy returns an empty result, not an
  error. When data is mysteriously missing, suspect RLS first.
- **Presence is ephemeral.** Supabase Realtime presence channel only. Never write presence
  to the database. `session_members` is membership, not presence.
- **Message ordering under concurrency.** Always order by `created_at`, then `id` as
  tiebreaker, so every client renders identically.
- **Optimistic updates echo.** Rendering your own message locally before the server
  confirms means the realtime event arrives and renders it twice. Skip optimistic updates
  in v1, or deduplicate by ID.
- **Vercel function duration.** Set `maxDuration` on the agent route and cap `max_tokens`.
  Verify the actual limit on the current plan before Phase 3.

## Working style

- Use plan mode for anything touching realtime subscriptions, RLS, or the streaming loop.
- Commit at every phase's "done when" criterion, not before.
- You cannot see two browser windows. When a change affects multiplayer behavior, say so
  explicitly and state what needs manual verification.
- Prefer fixing the root cause over adding a workaround. If a workaround is genuinely the
  right call, say why.

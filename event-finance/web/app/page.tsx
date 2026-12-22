"use client";

import Link from "next/link";
import { BarList, Card, ErrorBox, Loading, MeterRow, PageHeader, SegmentedBar, StatTile, StatusBadge } from "@/components/ui";
import { api, CATEGORY_LABELS, CHECK_LABELS, ISSUE_LABELS, usd, type Category } from "@/lib/api";
import { useApi } from "@/lib/use-api";

export default function Overview() {
  const { data, error } = useApi(async () => {
    const [event, summary, score, claims] = await Promise.all([api.event(), api.summary(), api.scoreboard(), api.claims()]);
    return { event, summary, score, claims };
  });

  if (error) return <ErrorBox message={error} />;
  if (!data) return <Loading />;
  const { event, summary, score, claims } = data;

  const sumWhere = (s: string[]) => claims.filter((c) => s.includes(c.status)).reduce((t, c) => t + (c.usd_cents ?? 0), 0);
  const released = summary.spent_cents;
  const approved = sumWhere(["approved"]);
  const inReview = sumWhere(["ready", "flagged"]);
  const remaining = Math.max(0, event.budget_cents - released - approved - inReview);
  const flagged = claims.filter((c) => c.status === "flagged");
  const ready = claims.filter((c) => c.status === "ready");

  const categories = (Object.entries(summary.requested_by_category) as [Category, number][])
    .sort((a, b) => b[1] - a[1])
    .map(([cat, cents]) => ({
      label: CATEGORY_LABELS[cat],
      value: cents,
      detail: `${claims.filter((c) => c.category === cat).length} claims requested`,
    }));
  const flags = Object.entries(summary.failed_checks)
    .sort((a, b) => b[1] - a[1])
    .map(([kind, n]) => ({ label: CHECK_LABELS[kind] ?? kind, value: n, detail: `${n} claims failed this check` }));

  return (
    <>
      <PageHeader
        title="Overview"
        subtitle={`${event.name} · ${claims.length} claims from ${new Set(claims.map((c) => c.attendee_id)).size} attendees`}
      />

      <div className="grid gap-4 md:grid-cols-[1.4fr_1fr_1fr]">
        <StatTile hero label="Budget left after everything in the queue" value={usd(remaining, { compact: true })} note={`of ${usd(event.budget_cents, { compact: true })} sponsor budget`} />
        <StatTile label="Ready to approve" value={String(ready.length)} note={`${usd(sumWhere(["ready"]), { compact: true })} that passed every check`} />
        <StatTile label="Flagged for review" value={String(flagged.length)} note="Each one says why, with the evidence" />
      </div>

      <Card title="Where the budget stands" subtitle="Released payouts, approvals waiting on the controller, claims still in review" className="mt-4">
        <SegmentedBar
          total={Math.max(event.budget_cents, released + approved + inReview)}
          format={(v) => usd(v)}
          parts={[
            { label: "Released", value: released, color: "var(--series-1)" },
            { label: "Approved, not released", value: approved, color: "var(--series-2)" },
            { label: "In review", value: inReview, color: "var(--series-3)" },
            { label: "Unallocated", value: remaining, color: "var(--neutral-mark)", ink: "var(--ink)" },
          ]}
        />
      </Card>

      <div className="mt-4 grid gap-4 md:grid-cols-2">
        <Card title="Requested by category" subtitle="USD after conversion, all claims">
          <BarList rows={categories} format={(v) => usd(v, { compact: true })} />
        </Card>
        <Card title="Why claims were flagged" subtitle="Failed checks; one claim can fail more than one">
          <BarList rows={flags} format={(v) => String(v)} />
        </Card>
      </div>

      <div className="mt-4 grid gap-4 md:grid-cols-[1fr_1.2fr]">
        <Card
          title="Detection scoreboard"
          subtitle={`${score.planted} problems planted in the demo data`}
          action={
            <span className="rounded-full bg-good-soft px-2 py-0.5 text-xs font-medium text-good-ink">
              ✓ {score.caught}/{score.planted} caught · {score.false_positives} false positives
            </span>
          }
        >
          <div className="flex flex-col gap-3">
            {Object.entries(score.by_issue).map(([issue, v]) => (
              <MeterRow key={issue} label={ISSUE_LABELS[issue] ?? issue} value={v.caught} max={v.planted} figure={`${v.caught}/${v.planted}`} />
            ))}
          </div>
          <p className="mt-4 text-xs leading-relaxed text-ink-2">
            Six of the inflated fares were gamed to sit just under the cap, so only the peer comparison catches them. Three
            duplicates had their totals edited, so only the image hash catches them.
          </p>
        </Card>

        <Card title="Needs a look" subtitle="Flagged claims, largest first" action={<Link href="/claims?status=flagged" className="text-xs font-medium text-accent hover:underline">All flagged →</Link>}>
          <ul className="divide-y divide-[var(--border)]">
            {flagged
              .sort((a, b) => (b.usd_cents ?? 0) - (a.usd_cents ?? 0))
              .slice(0, 6)
              .map((c) => (
                <li key={c.id}>
                  <Link href={`/claims/${c.id}`} className="-mx-2 flex items-center justify-between gap-3 rounded-lg px-2 py-2.5 hover:bg-surface-2">
                    <div className="min-w-0">
                      <div className="truncate text-sm font-medium">
                        {c.attendee_name} · {c.vendor}
                      </div>
                      <div className="truncate text-xs text-ink-2">{c.failed_checks.map((k) => CHECK_LABELS[k] ?? k).join(", ")}</div>
                    </div>
                    <div className="flex shrink-0 items-center gap-3">
                      <span className="tabular text-sm font-medium">{usd(c.usd_cents)}</span>
                      <StatusBadge status={c.status} />
                    </div>
                  </Link>
                </li>
              ))}
          </ul>
        </Card>
      </div>
    </>
  );
}

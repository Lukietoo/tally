"use client";

import Link from "next/link";
import { api, cityOf, dayOf, money, usd, wholeUsd, type ClaimDetail, type Evidence } from "@/lib/api";

const failed = (c: ClaimDetail, kind: string) => c.checks.some((k) => k.kind === kind && !k.passed);

/** The finding in one or two plain sentences: what is odd about this receipt. */
export function finding(c: ClaimDetail, e: Evidence): { head: string; more: string[] } {
  const more: string[] = [];
  const twin = e.duplicate_of;
  if (failed(c, "cap")) more.push(`It's also ${usd((c.usd_cents ?? 0) - e.cap_cents)} over the ${wholeUsd(e.cap_cents)} cap.`);

  if (twin) {
    const what = c.receipt?.image_url && failed(c, "duplicate_image") ? "photo" : "receipt";
    if (c.amount_minor !== twin.amount_minor || c.currency !== twin.currency) {
      more.push(`The amount was entered as ${money(c.amount_minor, c.currency)}. The earlier claim says ${money(twin.amount_minor, twin.currency)}.`);
    }
    if (c.receipt_date !== twin.receipt_date) {
      more.push(`The date was entered as ${dayOf(c.receipt_date)}. The earlier claim says ${dayOf(twin.receipt_date)}.`);
    }
    return {
      head:
        twin.attendee_id === c.attendee_id
          ? `${c.attendee_name} sent this ${what} twice.`
          : `${c.attendee_name} sent the same ${what} as ${twin.attendee_name}.`,
      more,
    };
  }
  if (failed(c, "fare_anomaly") && e.peer_median_cents !== null) {
    return {
      head: `${c.attendee_name} paid ${usd(c.usd_cents)} to fly from ${cityOf(c.origin)}. Most people paid about ${wholeUsd(e.peer_median_cents)}.`,
      more,
    };
  }
  if (failed(c, "window")) {
    return {
      head: `${c.attendee_name}'s receipt is from ${dayOf(c.receipt_date)}. Only ${dayOf(e.earliest)} to ${dayOf(e.latest)} is covered.`,
      more,
    };
  }
  if (failed(c, "cap")) {
    return { head: `${c.attendee_name} spent ${usd(c.usd_cents)}, over the ${wholeUsd(e.cap_cents)} cap.`, more: [] };
  }
  const other = c.checks.find((k) => !k.passed);
  return { head: other ? `${other.reason}.` : `${c.attendee_name}, ${usd(c.usd_cents)}`, more };
}

/** The receipt photo, or both photos when this one was sent before. */
export function Photos({ claim: c, evidence: e }: { claim: ClaimDetail; evidence: Evidence }) {
  const twin = e.duplicate_of;
  if (!c.receipt?.image_url) return <p className="p-8 text-sm text-ink-3">No photo on file.</p>;
  const photo = (id: number, vendor: string) => (
    // eslint-disable-next-line @next/next/no-img-element
    <img src={api.receiptUrl(`/claims/${id}/receipt`)} alt={`Receipt from ${vendor}, claim ${id}`} className="block aspect-3/4 w-full object-cover" />
  );
  if (!twin) return photo(c.id, c.vendor);

  const rows = (x: typeof twin, mark: boolean) => (
    <dl className="grid grid-cols-[4.5rem_1fr] gap-y-1 px-4 py-3 text-sm">
      <dt className="text-ink-2">Sent by</dt>
      <dd>{x.attendee_name}</dd>
      <dt className="text-ink-2">Date</dt>
      <dd className={mark && x.receipt_date !== twin.receipt_date ? "font-semibold text-flag" : ""}>{dayOf(x.receipt_date)}</dd>
      <dt className="text-ink-2">Amount</dt>
      <dd className={`tabular ${mark && x.amount_minor !== twin.amount_minor ? "font-semibold text-flag" : ""}`}>{money(x.amount_minor, x.currency)}</dd>
    </dl>
  );
  // The typed details sit above the photos so the difference is on screen without scrolling.
  return (
    <div className="grid grid-cols-2 gap-px">
      <figure className="flex flex-col-reverse justify-end">
        {photo(twin.id, twin.vendor)}
        <figcaption>
          <Link href={`/claims/${twin.id}`} className="block px-4 pt-3 text-sm font-semibold underline underline-offset-2">
            Claim {twin.id}, sent first
          </Link>
          {rows(twin, false)}
        </figcaption>
      </figure>
      <figure className="flex flex-col-reverse justify-end">
        {photo(c.id, c.vendor)}
        <figcaption>
          <div className="px-4 pt-3 text-sm font-semibold">Claim {c.id}</div>
          {rows(c, true)}
        </figcaption>
      </figure>
    </div>
  );
}

const pct = (v: number, lo: number, hi: number) => `${(((v - lo) / (hi - lo)) * 100).toFixed(2)}%`;

/** Every fare from the same city on one dollar line, with this one in red. */
function FareLine({ claim: c, evidence: e }: { claim: ClaimDetail; evidence: Evidence }) {
  const mine = c.usd_cents ?? 0;
  const median = e.peer_median_cents ?? 0;
  const hi = Math.max(e.cap_cents, ...e.peers.map((p) => p.usd_cents)) * 1.08;
  const at = (v: number) => ({ left: pct(v, 0, hi) });
  return (
    <figure>
      <div
        className="relative mx-2 h-28"
        role="img"
        aria-label={`${e.peers.length} fares from ${cityOf(c.origin)}. Middle fare ${usd(median)}, cap ${usd(e.cap_cents)}, this one ${usd(mine)}.`}
      >
        <div className="absolute inset-x-0 top-14 h-px bg-ink" />
        <div className="absolute top-9 h-10 w-px bg-ink" style={at(median)} />
        <div className="absolute top-2 -translate-x-1/2 whitespace-nowrap text-sm text-ink-2" style={at(median)}>
          middle fare {usd(median)}
        </div>
        <div className="absolute top-9 h-10 w-px border-l border-dashed border-ink" style={at(e.cap_cents)} />
        <div className="absolute top-20 -translate-x-1/2 whitespace-nowrap text-sm text-ink-2" style={at(e.cap_cents)}>
          cap {wholeUsd(e.cap_cents)}
        </div>
        {e.peers
          .filter((p) => p.claim_id !== c.id)
          .map((p) => (
            <Link
              key={p.claim_id}
              href={`/claims/${p.claim_id}`}
              title={`${p.attendee_name}, ${usd(p.usd_cents)}`}
              aria-hidden
              tabIndex={-1}
              className="absolute top-14 h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full border border-page bg-mark hover:bg-ink"
              style={at(p.usd_cents)}
            />
          ))}
        <div className="absolute top-14 h-4 w-4 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-page bg-flag" style={at(mine)} />
        <div className="absolute top-5 -translate-x-1/2 whitespace-nowrap text-sm font-semibold text-flag" style={at(mine)}>
          {usd(mine)}
        </div>
      </div>
      <figcaption className="text-sm text-ink-2">
        Each dot is one of the {e.peers.length} flights people claimed from {cityOf(c.origin)}.
      </figcaption>
    </figure>
  );
}

const day = (iso: string) => {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return Date.UTC(y, m - 1, d) / 86_400_000;
};

/** The covered dates as a bar, the event inside it, and where this receipt falls. */
function DateLine({ claim: c, evidence: e }: { claim: ClaimDetail; evidence: Evidence }) {
  const mine = day(c.receipt_date);
  const lo = Math.min(mine, day(e.earliest)) - 5;
  const hi = Math.max(mine, day(e.latest)) + 5;
  const span = (a: string, b: string) => ({ left: pct(day(a), lo, hi), right: `calc(100% - ${pct(day(b) + 1, lo, hi)})` });
  return (
    <div
      className="relative mx-2 h-28"
      role="img"
      aria-label={`Covered from ${dayOf(e.earliest)} to ${dayOf(e.latest)}. This receipt is from ${dayOf(c.receipt_date)}.`}
    >
      <div className="absolute inset-x-0 top-14 h-px bg-ink" />
      <div className="absolute top-12 h-4 bg-mark" style={span(e.earliest, e.latest)} />
      <div className="absolute top-12 h-4 bg-ink" style={span(e.event_starts_on, e.event_ends_on)} />
      <div className="absolute top-5 whitespace-nowrap text-right text-sm" style={{ right: `calc(100% - ${pct(day(e.latest) + 1, lo, hi)})` }}>
        hackathon {dayOf(e.event_starts_on)}–{e.event_ends_on.slice(8)}
      </div>
      <div className="absolute top-20 whitespace-nowrap text-right text-sm text-ink-2" style={{ right: `calc(100% - ${pct(day(e.latest) + 1, lo, hi)})` }}>
        covered {dayOf(e.earliest)} to {dayOf(e.latest)}
      </div>
      <div className="absolute top-14 h-4 w-4 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-page bg-flag" style={{ left: pct(mine, lo, hi) }} />
      <div className="absolute top-5 -translate-x-2 whitespace-nowrap text-sm font-semibold text-flag" style={{ left: pct(mine, lo, hi) }}>
        {dayOf(c.receipt_date)}
      </div>
    </div>
  );
}

export function EvidenceChart({ claim, evidence }: { claim: ClaimDetail; evidence: Evidence }) {
  if (failed(claim, "fare_anomaly")) return <FareLine claim={claim} evidence={evidence} />;
  if (failed(claim, "window")) return <DateLine claim={claim} evidence={evidence} />;
  return null;
}

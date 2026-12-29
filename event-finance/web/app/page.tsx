"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Decision } from "@/components/decision";
import { EvidenceChart, finding, Photos } from "@/components/evidence";
import { ErrorBox, Loading } from "@/components/ui";
import { api, CATEGORY_LABELS, usd, type Claim } from "@/lib/api";
import { useApi } from "@/lib/use-api";

// The strip is grouped by what went wrong, in this order. A claim goes in the first group it fits.
const GROUPS: { label: string; has: (c: Claim) => boolean }[] = [
  { label: "Fare too high", has: (c) => c.failed_checks.includes("fare_anomaly") || c.failed_checks.includes("cap") },
  { label: "Sent before", has: (c) => c.failed_checks.some((k) => k.startsWith("duplicate")) },
  { label: "Wrong dates", has: (c) => c.failed_checks.includes("window") },
  { label: "Receipt needs confirmation", has: (c) => c.failed_checks.includes("receipt_review") },
  { label: "Other", has: () => true },
];

function group(claims: Claim[]) {
  const left = new Set(claims);
  return GROUPS.map(({ label, has }) => {
    const items = [...left].filter(has).sort((a, b) => (b.usd_cents ?? 0) - (a.usd_cents ?? 0));
    items.forEach((c) => left.delete(c));
    return { label, items };
  }).filter((g) => g.items.length);
}

export default function FlaggedPage() {
  const { data: claims, error, reload } = useApi(api.claims);
  const [picked, setPicked] = useState<number | null>(null);
  const groups = group((claims ?? []).filter((c) => c.status === "flagged"));
  const order = groups.flatMap((g) => g.items.map((c) => c.id));
  const id = picked !== null && order.includes(picked) ? picked : order[0];

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLElement && e.target.closest("input, select, textarea")) return;
      const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
      const next = order[order.indexOf(id) + step];
      if (step && next !== undefined) setPicked(next);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  if (error) return <ErrorBox message={error} />;
  if (!claims) return <Loading />;
  if (id === undefined) {
    return (
      <p className="px-6 py-16">
        Nothing is flagged. {claims.filter((c) => c.status === "ready").length} claims passed every check and are{" "}
        <Link href="/claims?status=ready" className="underline underline-offset-2">
          ready to approve
        </Link>
        .
      </p>
    );
  }

  // After a decision the claim leaves the strip, so move to the one that was next to it.
  const advance = async () => {
    const i = order.indexOf(id);
    setPicked(order[i + 1] ?? order[i - 1] ?? null);
    await reload();
  };

  return (
    <div className="flex flex-col lg:h-[calc(100dvh-3.25rem)]">
      <div className="flex shrink-0 gap-3 overflow-x-auto border-b border-line px-4 pb-3 pt-2 md:px-6">
        {groups.map((g) => (
          <div key={g.label} style={{ flex: `${g.items.length} 0 auto` }}>
            <h2 className="mb-1.5 whitespace-nowrap text-sm">
              {g.label} <span className="text-ink-2">{g.items.length}</span>
            </h2>
            <div className="flex gap-1">
              {g.items.map((c) => (
                <button
                  key={c.id}
                  onClick={() => setPicked(c.id)}
                  aria-pressed={c.id === id}
                  aria-label={`${c.attendee_name}, ${c.vendor}, ${usd(c.usd_cents)}`}
                  title={`${c.attendee_name}, ${usd(c.usd_cents)}`}
                  data-claim={c.id}
                  className={`h-17 w-12.75 shrink-0 overflow-hidden ${c.id === id ? "outline-3 outline-flag" : "hover:outline-2 hover:outline-ink"}`}
                >
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={api.receiptUrl(`/claims/${c.id}/receipt`)} alt="" className="h-full w-full object-cover" />
                </button>
              ))}
            </div>
          </div>
        ))}
      </div>
      <Desk key={id} id={id} onDone={advance} />
    </div>
  );
}

function Desk({ id, onDone }: { id: number; onDone: () => Promise<void> }) {
  const { data, error } = useApi(async () => {
    const [claim, evidence] = await Promise.all([api.claim(id), api.evidence(id)]);
    return { claim, evidence };
  }, [id]);
  if (error) return <ErrorBox message={error} />;
  if (!data) return <div className="flex-1" />;
  const { claim: c, evidence: e } = data;
  const { head, more } = finding(c, e);
  const passed = c.checks.filter((k) => k.passed).length;

  return (
    <div className="min-h-0 flex-1 lg:flex">
      <div className={`shrink-0 overflow-y-auto bg-surface-2 ${e.duplicate_of ? "lg:w-1/2" : "lg:aspect-3/4 lg:h-full"}`}>
        <Photos claim={c} evidence={e} />
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-6 overflow-y-auto px-4 py-6 md:px-9 md:py-8">
        <div className="max-w-2xl">
          <h1 className="text-2xl font-semibold leading-snug text-balance md:text-[1.75rem]">{head}</h1>
          {more.map((m) => (
            <p key={m} className="mt-2">
              {m}
            </p>
          ))}
        </div>
        <div className="max-w-2xl">
          <EvidenceChart claim={c} evidence={e} />
        </div>
        <div className="max-w-md">
          <Decision claim={c} onDone={onDone} />
        </div>
        <p className="mt-auto text-sm text-ink-2">
          {c.vendor}, {CATEGORY_LABELS[c.category].toLowerCase().replace(/s$/, "")}. {passed} other {passed === 1 ? "check" : "checks"} passed.{" "}
          <Link href={`/claims/${c.id}`} className="text-ink underline underline-offset-2">
            See the whole claim
          </Link>
        </p>
      </div>
    </div>
  );
}

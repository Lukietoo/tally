"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";
import { ErrorBox, Loading, PageHeader, StatusBadge } from "@/components/ui";
import { api, CATEGORY_LABELS, CHECK_LABELS, money, shortDate, usd, type Category, type Claim, type ClaimStatus } from "@/lib/api";
import { useApi } from "@/lib/use-api";

const STATUSES: (ClaimStatus | "all")[] = ["all", "flagged", "ready", "approved", "released", "rejected"];
type SortKey = "submitted_at" | "usd_cents" | "attendee_name";

export function ClaimsQueue() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const status = (params.get("status") as ClaimStatus | null) ?? "all";
  const category = (params.get("category") as Category | null) ?? "all";
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<{ key: SortKey; desc: boolean }>({ key: "submitted_at", desc: true });
  const { data, error } = useApi(api.claims);

  const setParam = (k: string, v: string) => {
    const next = new URLSearchParams(params.toString());
    if (v === "all") next.delete(k);
    else next.set(k, v);
    router.replace(`${pathname}${next.size ? `?${next}` : ""}`, { scroll: false });
  };

  const rows = useMemo(() => {
    if (!data) return [];
    const needle = q.trim().toLowerCase();
    const filtered = data.filter(
      (c) =>
        (status === "all" || c.status === status) &&
        (category === "all" || c.category === category) &&
        (!needle || c.attendee_name.toLowerCase().includes(needle) || c.vendor.toLowerCase().includes(needle) || String(c.id) === needle),
    );
    const dir = sort.desc ? -1 : 1;
    return filtered.sort((a, b) => {
      const av = a[sort.key] ?? 0;
      const bv = b[sort.key] ?? 0;
      return av < bv ? -dir : av > bv ? dir : 0;
    });
  }, [data, status, category, q, sort]);

  if (error) return <ErrorBox message={error} />;
  if (!data) return <Loading />;

  const counts = data.reduce<Record<string, number>>((m, c) => ((m[c.status] = (m[c.status] ?? 0) + 1), m), {});
  const total = rows.reduce((t, c) => t + (c.usd_cents ?? 0), 0);

  const header = (key: SortKey, label: string, right = false) => (
    <th
      className={`px-4 py-2.5 font-medium ${right ? "text-right" : "text-left"}`}
      aria-sort={sort.key === key ? (sort.desc ? "descending" : "ascending") : "none"}
    >
      <button onClick={() => setSort((s) => ({ key, desc: s.key === key ? !s.desc : true }))} className="inline-flex items-center gap-1 hover:text-ink">
        {label}
        {sort.key === key && <span aria-hidden>{sort.desc ? "↓" : "↑"}</span>}
      </button>
    </th>
  );

  return (
    <>
      <PageHeader title="Claims" subtitle={`${rows.length} shown · ${usd(total)} requested`} />

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="flex rounded-lg bg-surface-2 p-0.5" role="tablist" aria-label="Status">
          {STATUSES.map((s) => (
            <button
              key={s}
              role="tab"
              aria-selected={status === s}
              onClick={() => setParam("status", s)}
              className={`rounded-md px-3 py-1.5 text-xs font-medium capitalize ${status === s ? "bg-surface text-ink shadow-sm" : "text-ink-2 hover:text-ink"}`}
            >
              {s} <span className="tabular text-ink-3">{s === "all" ? data.length : counts[s] ?? 0}</span>
            </button>
          ))}
        </div>
        <select
          value={category}
          onChange={(e) => setParam("category", e.target.value)}
          className="rounded-lg border border-line bg-surface px-3 py-1.5 text-sm"
          aria-label="Category"
        >
          <option value="all">All categories</option>
          {(Object.keys(CATEGORY_LABELS) as Category[]).map((c) => (
            <option key={c} value={c}>
              {CATEGORY_LABELS[c]}
            </option>
          ))}
        </select>
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search name, vendor or #id"
          className="w-56 rounded-lg border border-line bg-surface px-3 py-1.5 text-sm placeholder:text-ink-3"
        />
      </div>

      <div className="overflow-x-auto rounded-xl border border-line bg-surface">
        <table className="w-full text-sm">
          <thead className="border-b border-line text-xs text-ink-2">
            <tr>
              <th className="px-4 py-2.5 text-left font-medium">#</th>
              {header("attendee_name", "Attendee")}
              <th className="px-4 py-2.5 text-left font-medium">Receipt</th>
              <th className="px-4 py-2.5 text-left font-medium">Status</th>
              <th className="px-4 py-2.5 text-left font-medium">Checks</th>
              {header("usd_cents", "Amount (USD)", true)}
              {header("submitted_at", "Submitted", true)}
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, 200).map((c) => (
              <Row key={c.id} c={c} />
            ))}
          </tbody>
        </table>
        {rows.length > 200 && <p className="px-4 py-3 text-xs text-ink-3">Showing the first 200 of {rows.length}. Filter to narrow it down.</p>}
        {rows.length === 0 && <p className="px-4 py-10 text-center text-sm text-ink-3">No claims match these filters.</p>}
      </div>
    </>
  );
}

function Row({ c }: { c: Claim }) {
  return (
    <tr className="border-b border-line last:border-0 hover:bg-surface-2">
      <td className="tabular px-4 py-2.5 text-ink-3">
        <Link href={`/claims/${c.id}`} className="hover:underline">
          {c.id}
        </Link>
      </td>
      <td className="px-4 py-2.5">
        <Link href={`/claims/${c.id}`} className="font-medium hover:underline">
          {c.attendee_name}
        </Link>
        <div className="text-xs text-ink-3">from {c.origin === "LOCAL" ? "Bay Area" : c.origin}</div>
      </td>
      <td className="px-4 py-2.5">
        <div>{c.vendor}</div>
        <div className="text-xs text-ink-3">
          {CATEGORY_LABELS[c.category]} · {shortDate(c.receipt_date)}
          {c.currency !== "USD" && ` · ${money(c.amount_minor, c.currency)}`}
        </div>
      </td>
      <td className="px-4 py-2.5">
        <StatusBadge status={c.status} />
      </td>
      <td className="px-4 py-2.5 text-xs">
        {c.failed_checks.length === 0 ? (
          <span className="text-good-ink">✓ All passed</span>
        ) : (
          <span className="text-warning-ink">▲ {c.failed_checks.map((k) => CHECK_LABELS[k] ?? k).join(", ")}</span>
        )}
      </td>
      <td className="tabular px-4 py-2.5 text-right font-medium">{usd(c.usd_cents)}</td>
      <td className="tabular px-4 py-2.5 text-right text-ink-2">{shortDate(c.submitted_at)}</td>
    </tr>
  );
}

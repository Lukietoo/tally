"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";
import { Page } from "@/components/shell";
import { ErrorBox, Loading, Status } from "@/components/ui";
import { api, CATEGORY_LABELS, CHECK_LABELS, cityOf, money, shortDate, usd, type Category, type Claim, type ClaimStatus } from "@/lib/api";
import { useApi } from "@/lib/use-api";

const STATUSES: (ClaimStatus | "all")[] = ["all", "flagged", "ready", "approved", "released", "rejected"];
const STATUS_TABS: Record<ClaimStatus | "all", string> = {
  all: "All",
  submitted: "Not checked",
  flagged: "Flagged",
  ready: "Ready",
  approved: "Approved",
  released: "Paid",
  rejected: "Rejected",
};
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
      className={`py-2 pr-4 font-medium ${right ? "text-right" : "text-left"}`}
      aria-sort={sort.key === key ? (sort.desc ? "descending" : "ascending") : "none"}
    >
      <button onClick={() => setSort((s) => ({ key, desc: s.key === key ? !s.desc : true }))} className="hover:text-ink">
        {label}
        {sort.key === key && <span aria-hidden> {sort.desc ? "↓" : "↑"}</span>}
      </button>
    </th>
  );

  return (
    <Page title="All claims" intro={`${rows.length} claims, ${usd(total)}`}>
      <div className="mb-3 flex flex-wrap items-center gap-x-6 gap-y-3 text-sm">
        <div className="flex flex-wrap gap-x-4" role="tablist" aria-label="Status">
          {STATUSES.map((s) => (
            <button
              key={s}
              role="tab"
              aria-selected={status === s}
              onClick={() => setParam("status", s)}
              className={`border-b-2 py-1.5 ${status === s ? "border-ink font-semibold" : "border-transparent text-ink-2 hover:text-ink"}`}
            >
              {STATUS_TABS[s]} <span className="tabular font-normal text-ink-2">{s === "all" ? data.length : counts[s] ?? 0}</span>
            </button>
          ))}
        </div>
        <select
          value={category}
          onChange={(e) => setParam("category", e.target.value)}
          className="h-9 rounded border border-line bg-page px-2"
          aria-label="Category"
        >
          <option value="all">Every category</option>
          {(Object.keys(CATEGORY_LABELS) as Category[]).map((c) => (
            <option key={c} value={c}>
              {CATEGORY_LABELS[c]}
            </option>
          ))}
        </select>
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Name, vendor or claim number"
          aria-label="Search claims"
          className="h-9 w-60 rounded border border-line bg-page px-3 placeholder:text-ink-3"
        />
      </div>

      <div className="overflow-x-auto">
        <table className="w-full min-w-2xl text-sm">
          <thead className="border-b border-ink text-ink-2">
            <tr>
              <th className="w-12 py-2 pr-4 text-left font-medium">No.</th>
              {header("attendee_name", "Who")}
              <th className="py-2 pr-4 text-left font-medium">Receipt</th>
              <th className="py-2 pr-4 text-left font-medium">Status</th>
              {header("submitted_at", "Sent in")}
              {header("usd_cents", "Amount", true)}
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, 200).map((c) => (
              <Row key={c.id} c={c} />
            ))}
          </tbody>
        </table>
        {rows.length > 200 && <p className="py-3 text-sm text-ink-2">Showing the first 200. Filter to see the rest.</p>}
        {rows.length === 0 && <p className="py-10 text-sm text-ink-2">No claims match.</p>}
      </div>
    </Page>
  );
}

function Row({ c }: { c: Claim }) {
  return (
    <tr className="border-b border-line align-top hover:bg-surface-2">
      <td className="tabular py-2 pr-4 text-ink-2">{c.id}</td>
      <td className="py-2 pr-4">
        <Link href={`/claims/${c.id}`} className="font-medium underline-offset-2 hover:underline">
          {c.attendee_name}
        </Link>
        <div className="text-ink-2">{cityOf(c.origin).replace(/^the /, "")}</div>
      </td>
      <td className="py-2 pr-4">
        {c.vendor}
        <div className="text-ink-2">
          {CATEGORY_LABELS[c.category]}, {shortDate(c.receipt_date)}
        </div>
      </td>
      <td className="py-2 pr-4">
        <Status status={c.status} />
        {c.failed_checks.length > 0 && <div className="text-ink-2">{c.failed_checks.map((k) => CHECK_LABELS[k] ?? k).join("; ")}</div>}
      </td>
      <td className="tabular py-2 pr-4 text-ink-2">{shortDate(c.submitted_at)}</td>
      <td className="tabular py-2 text-right font-medium">
        {usd(c.usd_cents)}
        {c.currency !== "USD" && <div className="font-normal text-ink-2">{money(c.amount_minor, c.currency)}</div>}
      </td>
    </tr>
  );
}

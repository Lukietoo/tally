"use client";

import { useState } from "react";
import { Decision } from "@/components/decision";
import { EvidenceChart, finding, Photos } from "@/components/evidence";
import { useRole } from "@/components/role";
import { Button, ErrorBox, Loading, Section, Status } from "@/components/ui";
import {
  accountName,
  api,
  CATEGORY_LABELS,
  CHECK_LABELS,
  cityOf,
  money,
  shortDate,
  usd,
  type Category,
  type ClaimDetail,
  type Entry,
} from "@/lib/api";
import { useApi } from "@/lib/use-api";

const EDITABLE = new Set(["submitted", "ready", "flagged"]);

export function ClaimReview({ id }: { id: number }) {
  const { role } = useRole();
  const { data, error, reload } = useApi(async () => {
    const [claim, evidence, entries] = await Promise.all([api.claim(id), api.evidence(id), api.entries(id)]);
    return { claim, evidence, entries };
  }, [id]);
  const [busy, setBusy] = useState(false);
  const [editError, setEditError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);

  if (error) return <ErrorBox message={error} />;
  if (!data) return <Loading />;
  const { claim: c, evidence: e, entries } = data;
  const failed = c.checks.filter((k) => !k.passed);
  const { head, more } = failed.length
    ? finding(c, e)
    : { head: `${c.attendee_name}, ${usd(c.usd_cents)}`, more: [`All ${c.checks.length} checks passed.`] };

  async function save(fields: Record<string, unknown>) {
    setBusy(true);
    setEditError(null);
    try {
      await api.edit(c.id, role, fields);
      setEditing(false);
      await reload();
    } catch (err) {
      setEditError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="lg:grid lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
      <div className="bg-surface-2 lg:sticky lg:top-0 lg:max-h-dvh lg:self-start lg:overflow-y-auto">
        <Photos claim={c} evidence={e} />
      </div>
      <div className="max-w-3xl px-4 py-6 md:px-9 md:py-8">
        <p className="text-sm text-ink-2">
          Claim {c.id}, <Status status={c.status} />
        </p>
        <h1 className="mt-1 text-2xl font-semibold leading-snug text-balance md:text-[1.75rem]">{head}</h1>
        {more.map((m) => (
          <p key={m} className="mt-2">
            {m}
          </p>
        ))}
        <p className="mt-2 text-sm text-ink-2">
          {c.vendor}, {CATEGORY_LABELS[c.category].toLowerCase().replace(/s$/, "")}. Traveled from {cityOf(c.origin)}, sent in {shortDate(c.submitted_at)}.
          {c.currency !== "USD" && ` Paid ${money(c.amount_minor, c.currency)}, converted at a fixed rate.`}
        </p>
        <div className="my-6">
          <EvidenceChart claim={c} evidence={e} />
        </div>

        <Section title="Decision">
          <Decision claim={c} onDone={reload} />
        </Section>

        <Section title="Checks">
          <ul className="text-sm">
            {[...failed, ...c.checks.filter((k) => k.passed)].map((k) => (
              <li key={k.kind} className="grid gap-x-4 py-1.5 sm:grid-cols-[4rem_1fr]">
                <span className={k.passed ? "text-ink-2" : "font-semibold text-flag"}>{k.passed ? "Passed" : "Failed"}</span>
                <span>
                  {CHECK_LABELS[k.kind] ?? k.kind}
                  <span className="block text-ink-2">{k.reason}</span>
                </span>
              </li>
            ))}
          </ul>
        </Section>

        <Fields
          key={`${c.id}|${editing}|${c.vendor}|${c.receipt_date}|${c.amount_minor}|${c.currency}|${c.category}`}
          claim={c}
          editing={editing}
          canEdit={role !== "attendee" && EDITABLE.has(c.status)}
          onEdit={() => setEditing(true)}
          onCancel={() => {
            setEditError(null);
            setEditing(false);
          }}
          onSave={save}
          busy={busy}
          error={editError}
        />

        {entries.length > 0 && <Entries entries={entries} />}
      </div>
    </div>
  );
}

const FIELD_ROWS: { key: string; review: string; label: string }[] = [
  { key: "vendor", review: "vendor", label: "Vendor" },
  { key: "receipt_date", review: "receipt_date", label: "Date" },
  { key: "amount_minor", review: "total_minor", label: "Total" },
  { key: "currency", review: "currency", label: "Currency" },
  { key: "category", review: "category", label: "Category" },
];

function Fields({ claim: c, editing, canEdit, onEdit, onCancel, onSave, busy, error }: {
  claim: ClaimDetail;
  editing: boolean;
  canEdit: boolean;
  onEdit: () => void;
  onCancel: () => void;
  onSave: (fields: Record<string, unknown>) => void;
  busy: boolean;
  error: string | null;
}) {
  const review = c.receipt?.review ?? {};
  const confidence = c.receipt?.confidence ?? null;
  const [draft, setDraft] = useState({
    vendor: c.vendor,
    receipt_date: c.receipt_date,
    amount: (c.amount_minor / 100).toFixed(2),
    currency: c.currency,
    category: c.category,
    note: "",
  });

  const shown: Record<string, string> = {
    vendor: c.vendor,
    receipt_date: shortDate(c.receipt_date),
    amount_minor: money(c.amount_minor, c.currency),
    currency: c.currency,
    category: CATEGORY_LABELS[c.category],
  };

  function save() {
    // Parse dollars to integer cents without floating point: split on the decimal point.
    const m = draft.amount.trim().match(/^(\d+)(?:\.(\d{1,2}))?$/);
    if (!m) return;
    const cents = Number(m[1]) * 100 + Number((m[2] ?? "0").padEnd(2, "0"));
    const fields: Record<string, unknown> = {};
    if (draft.vendor !== c.vendor) fields.vendor = draft.vendor;
    if (draft.receipt_date !== c.receipt_date) fields.receipt_date = draft.receipt_date;
    if (cents !== c.amount_minor) fields.amount_minor = cents;
    if (draft.currency !== c.currency) fields.currency = draft.currency;
    if (draft.category !== c.category) fields.category = draft.category;
    if (draft.note) fields.note = draft.note;
    onSave(fields);
  }

  return (
    <Section title="What the receipt says" action={canEdit && !editing ? <Button onClick={onEdit}>Correct it</Button> : undefined}>
      {confidence && <p className="mb-3 text-sm text-ink-2">Read by Claude. Anything in red needs a person to confirm it.</p>}
      {!editing ? (
        <dl className="grid grid-cols-[7rem_1fr] gap-x-4 gap-y-2 text-sm">
          {FIELD_ROWS.map((f) => {
            const flag = review[f.review];
            const conf = confidence?.[f.review];
            return (
              <div key={f.key} className={`contents ${flag ? "[&>*]:bg-flag-soft" : ""}`}>
                <dt className="py-1 text-ink-2">{f.label}</dt>
                <dd className="py-1">
                  <span className="font-medium">{shown[f.key]}</span>
                  {conf !== undefined && <span className="tabular ml-2 text-xs text-ink-3">{Math.round(conf * 100)}% sure</span>}
                  {flag && <div className="text-sm text-flag">{flag}</div>}
                </dd>
              </div>
            );
          })}
        </dl>
      ) : (
        <form
          className="grid grid-cols-[7rem_1fr] items-center gap-x-4 gap-y-2.5 text-sm"
          onSubmit={(e) => {
            e.preventDefault();
            save();
          }}
        >
          <label htmlFor="f-vendor" className="text-ink-2">Vendor</label>
          <input id="f-vendor" className="rounded border border-line bg-page px-2.5 py-1.5" value={draft.vendor} onChange={(e) => setDraft({ ...draft, vendor: e.target.value })} />
          <label htmlFor="f-date" className="text-ink-2">Date</label>
          <input id="f-date" type="date" className="rounded border border-line bg-page px-2.5 py-1.5" value={draft.receipt_date} onChange={(e) => setDraft({ ...draft, receipt_date: e.target.value })} />
          <label htmlFor="f-amount" className="text-ink-2">Total</label>
          <input id="f-amount" inputMode="decimal" pattern="\d+(\.\d{1,2})?" className="tabular rounded border border-line bg-page px-2.5 py-1.5" value={draft.amount} onChange={(e) => setDraft({ ...draft, amount: e.target.value })} />
          <label htmlFor="f-cur" className="text-ink-2">Currency</label>
          <select id="f-cur" className="rounded border border-line bg-page px-2.5 py-1.5" value={draft.currency} onChange={(e) => setDraft({ ...draft, currency: e.target.value })}>
            {["USD", "CAD", "MXN", "GBP", "EUR", "INR"].map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
          <label htmlFor="f-cat" className="text-ink-2">Category</label>
          <select id="f-cat" className="rounded border border-line bg-page px-2.5 py-1.5" value={draft.category} onChange={(e) => setDraft({ ...draft, category: e.target.value as Category })}>
            {(Object.keys(CATEGORY_LABELS) as Category[]).map((x) => (
              <option key={x} value={x}>
                {CATEGORY_LABELS[x]}
              </option>
            ))}
          </select>
          <label htmlFor="f-note" className="text-ink-2">Why</label>
          <input id="f-note" placeholder="e.g. total reads $40.00 on the paper" className="rounded border border-line bg-page px-2.5 py-1.5 placeholder:text-ink-3" value={draft.note} onChange={(e) => setDraft({ ...draft, note: e.target.value })} />
          <div />
          <div className="flex gap-2">
            <Button type="submit" primary disabled={busy}>
              Save and re-run checks
            </Button>
            <Button onClick={onCancel}>Cancel</Button>
          </div>
        </form>
      )}
      {error && <p role="alert" className="mt-3 text-sm text-flag">{error}</p>}
    </Section>
  );
}

function Entries({ entries }: { entries: Entry[] }) {
  return (
    <Section title="Ledger entries">
      {[...entries].reverse().map((e) => (
        <div key={e.id} className="mb-4 text-sm">
          <p>
            {e.memo} <span className="text-ink-2">(entry {e.id}, by the {e.posted_by})</span>
          </p>
          <table className="mt-1 w-full">
            <tbody>
              {e.lines.map((l, i) => (
                <tr key={i} className="border-b border-line">
                  <td className={`py-1.5 ${l.credit_cents ? "pl-6" : ""}`}>{accountName(l.account)}</td>
                  <td className="tabular w-28 py-1.5 text-right">{l.debit_cents ? usd(l.debit_cents) : ""}</td>
                  <td className="tabular w-28 py-1.5 text-right">{l.credit_cents ? usd(l.credit_cents) : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </Section>
  );
}

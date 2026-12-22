"use client";

import Link from "next/link";
import { useState } from "react";
import { useRole } from "@/components/role";
import { Button, Card, ErrorBox, Loading, StatusBadge } from "@/components/ui";
import {
  api,
  CATEGORY_LABELS,
  CHECK_LABELS,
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
    const [claim, entries] = await Promise.all([api.claim(id), api.entries(id)]);
    return { claim, entries };
  }, [id]);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);

  if (error) return <ErrorBox message={error} />;
  if (!data) return <Loading />;
  const { claim: c, entries } = data;
  const staff = role === "organizer" || role === "controller";
  const reviewable = c.status === "ready" || c.status === "flagged";
  const failed = c.checks.filter((k) => !k.passed);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setActionError(null);
    try {
      await action();
      setNote("");
      await reload();
    } catch (e) {
      setActionError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <Link href="/claims" className="text-sm text-ink-2 hover:text-ink">
        ← Claims
      </Link>
      <div className="mt-2 mb-6 flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-3">
            <h1 className="text-2xl font-semibold tracking-tight">
              {c.attendee_name} · {c.vendor}
            </h1>
            <StatusBadge status={c.status} />
          </div>
          <p className="mt-1 text-sm text-ink-2">
            Claim #{c.id} · {CATEGORY_LABELS[c.category]} · from {c.origin === "LOCAL" ? "the Bay Area" : c.origin} · submitted{" "}
            {shortDate(c.submitted_at)}
          </p>
        </div>
        <div className="text-right">
          <div className="text-3xl font-semibold tracking-tight">{usd(c.usd_cents)}</div>
          {c.currency !== "USD" && <div className="text-xs text-ink-2">{money(c.amount_minor, c.currency)} at the reference rate</div>}
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <div className="lg:sticky lg:top-20 lg:self-start">
          <Card title="Receipt">
            {c.receipt?.image_url ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={api.receiptUrl(c.receipt.image_url)} alt={`Receipt from ${c.vendor}`} className="mx-auto max-h-[70vh] rounded-lg border border-line" />
            ) : (
              <p className="py-10 text-center text-sm text-ink-3">No image on file</p>
            )}
          </Card>
        </div>

        <div className="flex flex-col gap-5">
          <Card
            title="Checks"
            subtitle={failed.length ? `${failed.length} of ${c.checks.length} failed` : `All ${c.checks.length} passed`}
          >
            <ul className="flex flex-col gap-2">
              {[...failed, ...c.checks.filter((k) => k.passed)].map((k) => (
                <li
                  key={k.kind}
                  className={`flex gap-3 rounded-lg px-3 py-2.5 text-sm ${k.passed ? "bg-surface-2" : "bg-warning-soft"}`}
                >
                  <span aria-hidden className={`mt-0.5 text-xs ${k.passed ? "text-good-ink" : "text-warning-ink"}`}>
                    {k.passed ? "✓" : "▲"}
                  </span>
                  <div className="min-w-0">
                    <div className="font-medium">
                      {CHECK_LABELS[k.kind] ?? k.kind}
                      <span className="sr-only">{k.passed ? " passed" : " failed"}</span>
                    </div>
                    <div className="text-ink-2">{k.reason}</div>
                  </div>
                </li>
              ))}
            </ul>
            <p className="mt-3 text-[11px] text-ink-3">Rules {c.checks[0]?.rule_version}. Amounts and decisions come from code, never from the model.</p>
          </Card>

          <FieldsCard
            key={`${c.vendor}|${c.receipt_date}|${c.amount_minor}|${c.currency}|${c.category}`}
            claim={c}
            editing={editing}
            canEdit={staff && EDITABLE.has(c.status)}
            onEdit={() => setEditing(true)}
            onCancel={() => setEditing(false)}
            onSave={(fields) =>
              run(async () => {
                await api.edit(c.id, role, fields);
                setEditing(false);
              })
            }
            busy={busy}
          />

          <Card title="Decision">
            {c.status === "released" ? (
              <p className="text-sm text-good-ink">✓ Released by the controller and posted to the ledger below.</p>
            ) : c.status === "rejected" ? (
              <p className="text-sm text-ink-2">
                Rejected by the {c.decided_by}
                {c.decision_note ? `: “${c.decision_note}”` : "."}
              </p>
            ) : (
              <div className="flex flex-col gap-3">
                {c.status === "approved" && (
                  <p className="text-sm text-ink-2">
                    Approved by the {c.decided_by}
                    {c.decision_note ? `: “${c.decision_note}”` : ""}. Waiting for the controller to release {usd(c.usd_cents)}.
                  </p>
                )}
                {reviewable && (
                  <textarea
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    rows={2}
                    placeholder={c.status === "flagged" ? "Required to approve a flagged claim: why is it OK?" : "Note (optional)"}
                    className="rounded-lg border border-line bg-surface px-3 py-2 text-sm placeholder:text-ink-3"
                    disabled={!staff}
                  />
                )}
                <div className="flex flex-wrap items-center gap-2">
                  {reviewable && (
                    <>
                      <Button
                        variant="primary"
                        disabled={!staff || busy || (c.status === "flagged" && !note.trim())}
                        onClick={() => run(() => api.approve(c.id, role, note || undefined))}
                      >
                        Approve
                      </Button>
                      <Button variant="danger" disabled={!staff || busy} onClick={() => run(() => api.reject(c.id, role, note || undefined))}>
                        Reject
                      </Button>
                    </>
                  )}
                  {c.status === "approved" && (
                    <Button
                      variant="primary"
                      disabled={role !== "controller" || busy}
                      title={role !== "controller" ? "Only the controller can release money" : undefined}
                      onClick={() => run(() => api.release(c.id, role))}
                    >
                      Release {usd(c.usd_cents)}
                    </Button>
                  )}
                </div>
                {!staff && <p className="text-xs text-ink-3">Switch to Organizer or Controller in the header to decide.</p>}
                {c.status === "approved" && role !== "controller" && (
                  <p className="text-xs text-ink-3">Only the controller can release money. Organizers and the agent can approve, never pay.</p>
                )}
              </div>
            )}
            {actionError && (
              <div className="mt-3">
                <ErrorBox message={actionError} />
              </div>
            )}
          </Card>

          {entries.length > 0 && <EntriesCard entries={entries} />}
        </div>
      </div>
    </>
  );
}

const FIELD_ROWS: { key: string; review: string; label: string }[] = [
  { key: "vendor", review: "vendor", label: "Vendor" },
  { key: "receipt_date", review: "receipt_date", label: "Date" },
  { key: "amount_minor", review: "total_minor", label: "Total" },
  { key: "currency", review: "currency", label: "Currency" },
  { key: "category", review: "category", label: "Category" },
];

function FieldsCard({ claim: c, editing, canEdit, onEdit, onCancel, onSave, busy }: {
  claim: ClaimDetail;
  editing: boolean;
  canEdit: boolean;
  onEdit: () => void;
  onCancel: () => void;
  onSave: (fields: Record<string, unknown>) => void;
  busy: boolean;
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
    <Card
      title="Fields"
      subtitle={confidence ? "Read by Claude; highlighted fields need a person to confirm" : "From the seeded demo data"}
      action={canEdit && !editing ? <Button onClick={onEdit}>Correct a field</Button> : undefined}
    >
      {!editing ? (
        <dl className="grid grid-cols-[7rem_1fr] gap-x-4 gap-y-2 text-sm">
          {FIELD_ROWS.map((f) => {
            const flag = review[f.review];
            const conf = confidence?.[f.review];
            return (
              <div key={f.key} className={`contents ${flag ? "[&>*]:bg-warning-soft" : ""}`}>
                <dt className="rounded-l-md py-1 pl-2 text-ink-2">{f.label}</dt>
                <dd className="rounded-r-md py-1 pr-2">
                  <span className="font-medium">{shown[f.key]}</span>
                  {conf !== undefined && <span className="tabular ml-2 text-xs text-ink-3">{Math.round(conf * 100)}% sure</span>}
                  {flag && <div className="text-xs text-warning-ink">▲ {flag}</div>}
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
          <input id="f-vendor" className="rounded-lg border border-line bg-surface px-2.5 py-1.5" value={draft.vendor} onChange={(e) => setDraft({ ...draft, vendor: e.target.value })} />
          <label htmlFor="f-date" className="text-ink-2">Date</label>
          <input id="f-date" type="date" className="rounded-lg border border-line bg-surface px-2.5 py-1.5" value={draft.receipt_date} onChange={(e) => setDraft({ ...draft, receipt_date: e.target.value })} />
          <label htmlFor="f-amount" className="text-ink-2">Total</label>
          <input id="f-amount" inputMode="decimal" pattern="\d+(\.\d{1,2})?" className="tabular rounded-lg border border-line bg-surface px-2.5 py-1.5" value={draft.amount} onChange={(e) => setDraft({ ...draft, amount: e.target.value })} />
          <label htmlFor="f-cur" className="text-ink-2">Currency</label>
          <select id="f-cur" className="rounded-lg border border-line bg-surface px-2.5 py-1.5" value={draft.currency} onChange={(e) => setDraft({ ...draft, currency: e.target.value })}>
            {["USD", "CAD", "MXN", "GBP", "EUR", "INR"].map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
          <label htmlFor="f-cat" className="text-ink-2">Category</label>
          <select id="f-cat" className="rounded-lg border border-line bg-surface px-2.5 py-1.5" value={draft.category} onChange={(e) => setDraft({ ...draft, category: e.target.value as Category })}>
            {(Object.keys(CATEGORY_LABELS) as Category[]).map((x) => (
              <option key={x} value={x}>
                {CATEGORY_LABELS[x]}
              </option>
            ))}
          </select>
          <label htmlFor="f-note" className="text-ink-2">Why</label>
          <input id="f-note" placeholder="e.g. total reads $40.00 on the paper" className="rounded-lg border border-line bg-surface px-2.5 py-1.5 placeholder:text-ink-3" value={draft.note} onChange={(e) => setDraft({ ...draft, note: e.target.value })} />
          <div />
          <div className="flex gap-2">
            <Button type="submit" variant="primary" disabled={busy}>
              Save and re-run checks
            </Button>
            <Button onClick={onCancel}>Cancel</Button>
          </div>
        </form>
      )}
    </Card>
  );
}

export function EntriesCard({ entries, title = "Ledger entries" }: { entries: Entry[]; title?: string }) {
  return (
    <Card title={title} subtitle="Every entry balances; corrections are reversals, never edits">
      <div className="flex flex-col gap-3">
        {[...entries].reverse().map((e) => (
          <div key={e.id} className="rounded-lg border border-line">
            <div className="flex items-center justify-between border-b border-line px-3 py-2 text-xs text-ink-2">
              <span>
                <span className="font-medium text-ink">#{e.id}</span> {e.memo}
              </span>
              <span>by {e.posted_by}</span>
            </div>
            <table className="w-full text-sm">
              <tbody>
                {e.lines.map((l, i) => (
                  <tr key={i}>
                    <td className={`px-3 py-1.5 font-mono text-xs ${l.credit_cents ? "pl-8" : ""}`}>{l.account}</td>
                    <td className="tabular w-28 px-3 py-1.5 text-right">{l.debit_cents ? usd(l.debit_cents) : ""}</td>
                    <td className="tabular w-28 px-3 py-1.5 text-right">{l.credit_cents ? usd(l.credit_cents) : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
      </div>
    </Card>
  );
}

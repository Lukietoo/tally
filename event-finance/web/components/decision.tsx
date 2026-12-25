"use client";

import { useState } from "react";
import { useRole } from "@/components/role";
import { Button } from "@/components/ui";
import { api, usd, type ClaimDetail } from "@/lib/api";

/** Approve, reject or pay. `onDone` runs after the server has accepted the change. */
export function Decision({ claim: c, onDone }: { claim: ClaimDetail; onDone: () => Promise<void> | void }) {
  const { role } = useRole();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const staff = role !== "attendee";

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      setNote("");
      await onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  const quoted = c.decision_note ? `, with the note “${c.decision_note}”` : "";
  if (c.status === "released") return <p className="text-sm">Paid {usd(c.usd_cents)}. The ledger entries are below.</p>;
  if (c.status === "rejected") return <p className="text-sm">Rejected by the {c.decided_by}{quoted}.</p>;

  return (
    <div>
      {c.status === "approved" ? (
        <>
          <p className="mb-3 text-sm">
            Approved by the {c.decided_by}
            {quoted}.{role !== "controller" && " Only the controller can pay it."}
          </p>
          <Button primary disabled={role !== "controller" || busy} onClick={() => run(() => api.release(c.id, role))}>
            Pay {usd(c.usd_cents)}
          </Button>
        </>
      ) : (
        <>
          <label className="block text-sm">
            <span className="text-ink-2">{c.status === "flagged" ? "Note (needed to approve a flagged claim)" : "Note (optional)"}</span>
            <input
              value={note}
              onChange={(e) => setNote(e.target.value)}
              disabled={!staff}
              className="mt-1 block h-10 w-full rounded border border-line bg-page px-3 text-ink"
            />
          </label>
          <div className="mt-3 flex gap-2">
            <Button disabled={!staff || busy} onClick={() => run(() => api.reject(c.id, role, note || undefined))}>
              Reject
            </Button>
            <Button primary disabled={!staff || busy || (c.status === "flagged" && !note.trim())} onClick={() => run(() => api.approve(c.id, role, note || undefined))}>
              Approve {usd(c.usd_cents)}
            </Button>
          </div>
          {!staff && <p className="mt-2 text-sm text-ink-2">Attendees can&apos;t decide claims. Switch role at the top of the page.</p>}
        </>
      )}
      {error && <p role="alert" className="mt-3 text-sm text-flag">{error}</p>}
    </div>
  );
}

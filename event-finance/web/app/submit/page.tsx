"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { useRole } from "@/components/role";
import { Button, Card, ErrorBox, PageHeader, StatusBadge } from "@/components/ui";
import { api, CHECK_LABELS, usd, type ClaimDetail } from "@/lib/api";
import { useApi } from "@/lib/use-api";

export default function SubmitPage() {
  const { role } = useRole();
  const { data: people, error } = useApi(api.attendees);
  const [attendee, setAttendee] = useState<number | "">("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ClaimDetail | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const preview = useMemo(() => (file ? URL.createObjectURL(file) : null), [file]);
  useEffect(() => () => (preview ? URL.revokeObjectURL(preview) : undefined), [preview]);

  async function submit() {
    if (attendee === "" || !file) return;
    setBusy(true);
    setUploadError(null);
    setResult(null);
    try {
      setResult(await api.upload(attendee, file, role));
    } catch (e) {
      setUploadError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Submit a receipt"
        subtitle="Claude reads the photo into fields. Code checks them against policy. A person approves, and only the controller pays."
      />
      {error && <ErrorBox message={error} />}
      <div className="grid gap-5 md:grid-cols-2">
        <Card title="Receipt">
          <div className="flex flex-col gap-4">
            <label className="flex flex-col gap-1.5 text-sm">
              <span className="text-ink-2">Attendee</span>
              <select
                value={attendee}
                onChange={(e) => setAttendee(e.target.value ? Number(e.target.value) : "")}
                className="rounded-lg border border-line bg-surface px-3 py-2"
              >
                <option value="">Choose who is claiming</option>
                {people?.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.origin === "LOCAL" ? "Bay Area" : p.origin})
                  </option>
                ))}
              </select>
            </label>
            <label className="flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-line bg-surface-2 px-4 py-8 text-center text-sm text-ink-2 hover:bg-accent-soft">
              {preview ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={preview} alt="Selected receipt" className="max-h-72 rounded-lg" />
              ) : (
                <>
                  <span className="text-2xl" aria-hidden>
                    ⇪
                  </span>
                  <span>Choose a photo of a receipt (JPEG, PNG or WebP, up to 10 MB)</span>
                </>
              )}
              <input type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            </label>
            <Button variant="primary" disabled={attendee === "" || !file || busy} onClick={submit}>
              {busy ? "Reading the receipt…" : "Submit"}
            </Button>
          </div>
        </Card>

        <Card title="What happens">
          {uploadError && <ErrorBox message={uploadError} />}
          {!result && !uploadError && (
            <ol className="flex list-decimal flex-col gap-2 pl-5 text-sm text-ink-2">
              <li>Claude reads vendor, date, total, currency and category, with a confidence for each.</li>
              <li>Code cross-checks the reading: the date parses, the line items add up to the total.</li>
              <li>The policy engine converts currency and checks caps, the travel window and duplicates.</li>
              <li>Flights are compared with other fares from the same city.</li>
              <li>The claim lands in the queue as ready or flagged, with every reason written out.</li>
            </ol>
          )}
          {result && (
            <div className="flex flex-col gap-3 text-sm">
              <div className="flex items-center justify-between">
                <div>
                  <div className="font-medium">
                    Claim #{result.id} · {result.vendor}
                  </div>
                  <div className="text-ink-2">{usd(result.usd_cents)}</div>
                </div>
                <StatusBadge status={result.status} />
              </div>
              {result.failed_checks.length > 0 && (
                <p className="text-warning-ink">▲ {result.failed_checks.map((k) => CHECK_LABELS[k] ?? k).join(", ")}</p>
              )}
              {Object.keys(result.receipt?.review ?? {}).length > 0 && (
                <p className="text-warning-ink">▲ Fields to confirm: {Object.keys(result.receipt?.review ?? {}).join(", ")}</p>
              )}
              <Link href={`/claims/${result.id}`} className="font-medium text-accent hover:underline">
                Open the claim →
              </Link>
            </div>
          )}
        </Card>
      </div>
    </>
  );
}

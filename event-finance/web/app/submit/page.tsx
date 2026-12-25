"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { useRole } from "@/components/role";
import { Page } from "@/components/shell";
import { Button, ErrorBox, Status } from "@/components/ui";
import { api, CHECK_LABELS, cityOf, usd, type ClaimDetail } from "@/lib/api";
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

  const toConfirm = Object.keys(result?.receipt?.review ?? {});
  return (
    <Page title="Submit a receipt" intro="Claude reads the photo, then the claim is checked against the travel rules and everyone else's receipts.">
      {error && <ErrorBox message={error} />}
      <div className="flex max-w-md flex-col gap-5 text-sm">
        <label className="flex flex-col gap-1.5">
          Who is it for?
          <select
            value={attendee}
            onChange={(e) => setAttendee(e.target.value ? Number(e.target.value) : "")}
            className="h-10 rounded border border-line bg-page px-3"
          >
            <option value="">Choose a person</option>
            {people?.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}, {cityOf(p.origin).replace(/^the /, "")}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1.5">
          Photo of the receipt
          <input
            type="file"
            accept="image/jpeg,image/png,image/webp"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            className="rounded border border-line p-2 file:mr-3 file:rounded file:border file:border-ink file:bg-page file:px-3 file:py-1 file:text-ink"
          />
          <span className="text-ink-2">JPEG, PNG or WebP, up to 10 MB</span>
        </label>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        {preview && <img src={preview} alt="The receipt you chose" className="max-h-80 self-start" />}
        <div>
          <Button primary disabled={attendee === "" || !file || busy} onClick={submit}>
            {busy ? "Reading the receipt…" : "Submit"}
          </Button>
        </div>
        {uploadError && (
          <p role="alert" className="text-flag">
            {uploadError}
          </p>
        )}
        {result && (
          <div className="border-t border-line pt-4">
            <p className="font-semibold">
              {result.vendor}, {usd(result.usd_cents)}
            </p>
            <p>
              <Status status={result.status} />
              {result.failed_checks.length > 0 && `: ${result.failed_checks.map((k) => CHECK_LABELS[k] ?? k).join("; ")}`}
            </p>
            {toConfirm.length > 0 && <p className="text-flag">Needs a person to confirm: {toConfirm.join(", ").replaceAll("_", " ")}</p>}
            <Link href={`/claims/${result.id}`} className="underline underline-offset-2">
              Open claim {result.id}
            </Link>
          </div>
        )}
      </div>
    </Page>
  );
}

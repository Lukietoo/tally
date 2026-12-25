"use client";

import Link from "next/link";
import { useState } from "react";
import { Page } from "@/components/shell";
import { ErrorBox, Loading } from "@/components/ui";
import { accountName, api, shortDate, usd, type ClaimStatus } from "@/lib/api";
import { useApi } from "@/lib/use-api";

// Normal balance side per account type: assets and expenses are debit-normal.
const debitNormal = (account: string) => account.startsWith("assets:") || account.startsWith("expenses:");

export default function LedgerPage() {
  const { data, error } = useApi(async () => {
    const [entries, bal, event, claims] = await Promise.all([api.entries(), api.balances(), api.event(), api.claims()]);
    return { entries, bal, event, claims };
  });
  const [account, setAccount] = useState<string | null>(null);

  if (error) return <ErrorBox message={error} />;
  if (!data) return <Loading />;
  const { entries, bal, event, claims } = data;
  const accounts = Object.entries(bal.balances).sort(([a], [b]) => a.localeCompare(b));
  const shown = account ? entries.filter((e) => e.lines.some((l) => l.account === account)) : entries;

  const sum = (...s: ClaimStatus[]) => claims.filter((c) => s.includes(c.status)).reduce((t, c) => t + (c.usd_cents ?? 0), 0);
  const paid = sum("released");
  const approved = sum("approved");
  const waiting = sum("submitted", "ready", "flagged");
  const budget = [
    { label: "Paid", cents: paid, cls: "bg-ink" },
    { label: "Approved, not paid", cents: approved, cls: "bg-ink-3" },
    { label: "Waiting for a decision", cents: waiting, cls: "bg-mark" },
    { label: "Left if all of it is approved", cents: event.budget_cents - paid - approved - waiting, cls: "bg-surface-2" },
  ];

  return (
    <Page title="Ledger" intro="Every payment is recorded twice, once where the money left and once where it went. Entries are never edited. Mistakes get a reversing entry.">
      <section aria-label="Budget" className="mb-9">
        <div className="flex h-5" aria-hidden>
          {budget.map((b) => (
            <div key={b.label} className={b.cls} style={{ width: `${(Math.max(0, b.cents) / event.budget_cents) * 100}%` }} />
          ))}
        </div>
        <dl className="mt-3 flex flex-wrap gap-x-9 gap-y-3 text-sm">
          {budget.map((b) => (
            <div key={b.label}>
              <dt className="flex items-center gap-1.5 text-ink-2">
                <span className={`h-2.5 w-2.5 border border-line ${b.cls}`} aria-hidden />
                {b.label}
              </dt>
              <dd className="tabular text-lg font-semibold">{usd(b.cents)}</dd>
            </div>
          ))}
          <div>
            <dt className="text-ink-2">Budget</dt>
            <dd className="tabular text-lg font-semibold">{usd(event.budget_cents)}</dd>
          </div>
        </dl>
      </section>

      <div className="grid gap-9 lg:grid-cols-[17rem_minmax(0,1fr)]">
        <section>
          <h2 className="border-b border-ink pb-2 font-semibold">Accounts</h2>
          <ul>
            {accounts.map(([acct, net]) => (
              <li key={acct} className="border-b border-line">
                <button
                  onClick={() => setAccount(account === acct ? null : acct)}
                  aria-pressed={account === acct}
                  className={`flex w-full justify-between gap-3 py-2 text-left text-sm hover:underline ${account === acct ? "font-semibold" : ""}`}
                >
                  {accountName(acct)}
                  <span className="tabular">{usd(debitNormal(acct) ? net : 0 - net)}</span>
                </button>
              </li>
            ))}
          </ul>
          <p className={`mt-3 text-sm ${bal.balanced ? "text-ink-2" : "font-semibold text-flag"}`}>
            {bal.balanced ? "Debits and credits match." : "Debits and credits don't match."}
          </p>
        </section>

        <section className="min-w-0 overflow-x-auto">
          <table className="w-full min-w-lg text-sm">
            <thead className="border-b border-ink text-left">
              <tr>
                <th className="pb-2 pr-3 text-base font-semibold">
                  {account ? accountName(account) : "Entries"}
                  {account && (
                    <button onClick={() => setAccount(null)} className="ml-3 text-sm font-normal underline underline-offset-2">
                      Show all
                    </button>
                  )}
                </th>
                <th className="pb-2 pr-3 font-medium text-ink-2">Account</th>
                <th className="pb-2 pr-3 text-right font-medium text-ink-2">Debit</th>
                <th className="pb-2 text-right font-medium text-ink-2">Credit</th>
              </tr>
            </thead>
            {shown.map((e) => (
              <tbody key={e.id} className="border-b border-line">
                {e.lines.map((l, i) => (
                  <tr key={i} className="align-top">
                    {i === 0 && (
                      <td rowSpan={e.lines.length} className="py-2 pr-3">
                        {e.claim_id ? (
                          <Link href={`/claims/${e.claim_id}`} className="underline-offset-2 hover:underline">
                            {e.memo}
                          </Link>
                        ) : (
                          e.memo
                        )}
                        <div className="text-ink-2">{shortDate(e.created_at)}</div>
                      </td>
                    )}
                    <td className={`py-1.5 pr-3 ${l.credit_cents ? "pl-5" : ""}`}>{accountName(l.account)}</td>
                    <td className="tabular py-1.5 pr-3 text-right">{l.debit_cents ? usd(l.debit_cents) : ""}</td>
                    <td className="tabular py-1.5 text-right">{l.credit_cents ? usd(l.credit_cents) : ""}</td>
                  </tr>
                ))}
              </tbody>
            ))}
          </table>
        </section>
      </div>
    </Page>
  );
}

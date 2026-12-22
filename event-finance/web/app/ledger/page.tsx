"use client";

import Link from "next/link";
import { useState } from "react";
import { Card, ErrorBox, Loading, PageHeader } from "@/components/ui";
import { api, shortDate, usd } from "@/lib/api";
import { useApi } from "@/lib/use-api";

// Normal balance side per account type: assets and expenses are debit-normal.
const debitNormal = (account: string) => account.startsWith("assets:") || account.startsWith("expenses:");

export default function LedgerPage() {
  const { data, error } = useApi(async () => {
    const [entries, bal] = await Promise.all([api.entries(), api.balances()]);
    return { entries, bal };
  });
  const [account, setAccount] = useState<string | null>(null);

  if (error) return <ErrorBox message={error} />;
  if (!data) return <Loading />;
  const { entries, bal } = data;
  const accounts = Object.entries(bal.balances).sort(([a], [b]) => a.localeCompare(b));
  const shown = account ? entries.filter((e) => e.lines.some((l) => l.account === account)) : entries;
  const debits = entries.flatMap((e) => e.lines).reduce((t, l) => t + l.debit_cents, 0);
  const credits = entries.flatMap((e) => e.lines).reduce((t, l) => t + l.credit_cents, 0);

  return (
    <>
      <PageHeader
        title="Ledger"
        subtitle="Append-only double-entry journal. Nothing here is ever edited or deleted."
        action={
          <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${bal.balanced ? "bg-good-soft text-good-ink" : "bg-critical-soft text-critical-ink"}`}>
            {bal.balanced ? "✓ Balanced" : "✕ Out of balance"} · debits {usd(debits)} = credits {usd(credits)}
          </span>
        }
      />

      <div className="grid gap-5 lg:grid-cols-[minmax(0,4fr)_minmax(0,8fr)]">
        <Card title="Account balances" subtitle="Click an account to see its entries">
          <ul className="flex flex-col">
            {accounts.map(([acct, net]) => {
              const shownNet = debitNormal(acct) ? net : 0 - net; // 0 - 0, not -0
              return (
                <li key={acct}>
                  <button
                    onClick={() => setAccount(account === acct ? null : acct)}
                    className={`flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-sm ${account === acct ? "bg-accent-soft" : "hover:bg-surface-2"}`}
                    aria-pressed={account === acct}
                  >
                    <span className="font-mono text-xs">{acct}</span>
                    <span className="tabular font-medium">{usd(shownNet)}</span>
                  </button>
                </li>
              );
            })}
          </ul>
          <p className="mt-3 text-[11px] leading-relaxed text-ink-3">
            Shown on each account&apos;s normal side. Releasing a claim posts two entries: the expense accrues to payouts payable, then the
            simulated payout clears payable against cash.
          </p>
        </Card>

        <Card title={account ? `Entries touching ${account}` : "Journal"} subtitle={`${shown.length} entries, newest first`}>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="border-b border-line text-xs text-ink-2">
                <tr>
                  <th className="py-2 pr-3 text-left font-medium">Entry</th>
                  <th className="py-2 pr-3 text-left font-medium">Account</th>
                  <th className="py-2 pr-3 text-right font-medium">Debit</th>
                  <th className="py-2 text-right font-medium">Credit</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((e) =>
                  e.lines.map((l, i) => (
                    <tr key={`${e.id}-${i}`} className={i === e.lines.length - 1 ? "border-b border-line" : ""}>
                      <td className="py-1.5 pr-3 align-top">
                        {i === 0 && (
                          <div>
                            <div className="font-medium">
                              #{e.id} <span className="font-normal text-ink-2">{shortDate(e.created_at)}</span>
                            </div>
                            <div className="text-xs text-ink-2">
                              {e.claim_id ? (
                                <Link href={`/claims/${e.claim_id}`} className="text-accent hover:underline">
                                  {e.memo}
                                </Link>
                              ) : (
                                e.memo
                              )}
                            </div>
                          </div>
                        )}
                      </td>
                      <td className={`py-1.5 pr-3 font-mono text-xs ${l.credit_cents ? "pl-6" : ""} ${account === l.account ? "font-semibold" : ""}`}>{l.account}</td>
                      <td className="tabular py-1.5 pr-3 text-right">{l.debit_cents ? usd(l.debit_cents) : ""}</td>
                      <td className="tabular py-1.5 text-right">{l.credit_cents ? usd(l.credit_cents) : ""}</td>
                    </tr>
                  )),
                )}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
    </>
  );
}

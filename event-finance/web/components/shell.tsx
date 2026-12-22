"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { RoleSwitcher } from "./role";

const NAV = [
  { href: "/", label: "Overview", icon: "M3 13h8V3H3v10zm0 8h8v-6H3v6zm10 0h8V11h-8v10zm0-18v6h8V3h-8z" },
  { href: "/claims", label: "Claims", icon: "M9 5h11M9 12h11M9 19h11M4 5h.01M4 12h.01M4 19h.01" },
  { href: "/ledger", label: "Ledger", icon: "M4 4h16v16H4zM4 9h16M9 4v16" },
  { href: "/submit", label: "Submit receipt", icon: "M12 16V4m0 0l-4 4m4-4l4 4M4 20h16" },
];

export function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const active = (href: string) => (href === "/" ? path === "/" : path.startsWith(href));
  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-56 shrink-0 flex-col border-r border-line bg-surface px-3 py-5 md:flex">
        <Link href="/" className="mb-8 flex items-center gap-2 px-2">
          <span className="grid h-7 w-7 place-items-center rounded-lg bg-ink text-sm font-bold text-surface">T</span>
          <span className="text-[15px] font-semibold tracking-tight">Tally</span>
        </Link>
        <nav className="flex flex-col gap-0.5">
          {NAV.map((n) => (
            <Link
              key={n.href}
              href={n.href}
              className={`flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm transition-colors ${
                active(n.href) ? "bg-surface-2 font-medium text-ink" : "text-ink-2 hover:bg-surface-2 hover:text-ink"
              }`}
            >
              <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                <path d={n.icon} />
              </svg>
              {n.label}
            </Link>
          ))}
        </nav>
        <p className="mt-auto px-2 text-[11px] leading-relaxed text-ink-3">
          Demo data: a fictional event. Payouts are simulated; no real money moves.
        </p>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-10 flex flex-col-reverse gap-2 border-b border-line bg-surface/85 px-4 py-2 backdrop-blur md:h-14 md:flex-row md:items-center md:justify-between md:gap-4 md:px-6 md:py-0">
          <div className="flex items-center gap-4 overflow-x-auto whitespace-nowrap md:hidden">
            {NAV.map((n) => (
              <Link key={n.href} href={n.href} className={`text-sm ${active(n.href) ? "font-medium" : "text-ink-2"}`}>
                {n.label}
              </Link>
            ))}
          </div>
          <div className="hidden text-sm text-ink-2 md:block">Northside Hacks 2026 · Berkeley, CA</div>
          <RoleSwitcher />
        </header>
        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 md:px-6 md:py-8">{children}</main>
      </div>
    </div>
  );
}

"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { RoleSwitcher } from "./role";

const NAV = [
  { href: "/", label: "Flagged" },
  { href: "/claims", label: "All claims" },
  { href: "/ledger", label: "Ledger" },
  { href: "/submit", label: "Submit a receipt" },
];

export function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const active = (href: string) => (href === "/" ? path === "/" : path.startsWith(href));
  return (
    <>
      <header className="flex flex-wrap items-center justify-between gap-x-8 border-b border-line px-4 md:h-13 md:px-6">
        <nav className="-mx-1 flex items-center gap-x-5 overflow-x-auto whitespace-nowrap px-1 text-sm">
          {NAV.map((n) => (
            <Link
              key={n.href}
              href={n.href}
              aria-current={active(n.href) ? "page" : undefined}
              className={`border-b-2 py-3.5 ${active(n.href) ? "border-ink font-semibold" : "border-transparent text-ink-2 hover:text-ink"}`}
            >
              {n.label}
            </Link>
          ))}
        </nav>
        <RoleSwitcher />
      </header>
      <main>{children}</main>
    </>
  );
}

/** Pages other than the review desk: a plain column of content. */
export function Page({ title, intro, children }: { title: string; intro?: ReactNode; children: ReactNode }) {
  return (
    <div className="mx-auto max-w-6xl px-4 py-7 md:px-6">
      <h1 className="text-2xl font-semibold">{title}</h1>
      {intro && <p className="mt-1 max-w-2xl text-sm text-ink-2">{intro}</p>}
      <div className="mt-6">{children}</div>
    </div>
  );
}

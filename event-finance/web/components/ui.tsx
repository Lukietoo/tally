"use client";

import { useState, type ReactNode } from "react";
import type { ClaimStatus } from "@/lib/api";

export function Card({ title, subtitle, action, children, className = "" }: {
  title?: string;
  subtitle?: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`rounded-xl border border-line bg-surface p-5 ${className}`}>
      {(title || action) && (
        <div className="mb-4 flex items-start justify-between gap-4">
          <div>
            {title && <h2 className="text-sm font-semibold">{title}</h2>}
            {subtitle && <p className="mt-0.5 text-xs text-ink-2">{subtitle}</p>}
          </div>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

export function PageHeader({ title, subtitle, action }: { title: string; subtitle?: ReactNode; action?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-ink-2">{subtitle}</p>}
      </div>
      {action}
    </div>
  );
}

export function StatTile({ label, value, note, hero = false }: { label: string; value: string; note?: ReactNode; hero?: boolean }) {
  return (
    <div className="rounded-xl border border-line bg-surface p-5">
      <div className="text-xs text-ink-2">{label}</div>
      <div className={`mt-1 font-semibold tracking-tight ${hero ? "text-5xl" : "text-3xl"}`}>{value}</div>
      {note && <div className="mt-1.5 text-xs text-ink-2">{note}</div>}
    </div>
  );
}

const STATUS_STYLE: Record<ClaimStatus, { label: string; cls: string; icon: string }> = {
  submitted: { label: "Submitted", cls: "bg-surface-2 text-ink-2", icon: "○" },
  ready: { label: "Ready", cls: "bg-accent-soft text-accent", icon: "●" },
  flagged: { label: "Flagged", cls: "bg-warning-soft text-warning-ink", icon: "▲" },
  approved: { label: "Approved", cls: "bg-good-soft text-good-ink", icon: "✓" },
  rejected: { label: "Rejected", cls: "bg-critical-soft text-critical-ink", icon: "✕" },
  released: { label: "Released", cls: "bg-good-soft text-good-ink", icon: "$" },
};

export function StatusBadge({ status }: { status: ClaimStatus }) {
  const s = STATUS_STYLE[status];
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ${s.cls}`}>
      <span aria-hidden className="text-[10px]">{s.icon}</span>
      {s.label}
    </span>
  );
}

export function Button({ children, variant = "secondary", disabled, onClick, title, type = "button" }: {
  children: ReactNode;
  variant?: "primary" | "secondary" | "danger";
  disabled?: boolean;
  onClick?: () => void;
  title?: string;
  type?: "button" | "submit";
}) {
  const styles = {
    primary: "bg-ink text-surface hover:opacity-90",
    secondary: "border border-line bg-surface text-ink hover:bg-surface-2",
    danger: "border border-line bg-surface text-critical-ink hover:bg-critical-soft",
  }[variant];
  return (
    <button
      type={type}
      title={title}
      disabled={disabled}
      onClick={onClick}
      className={`inline-flex items-center justify-center gap-1.5 rounded-lg px-3.5 py-2 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-40 ${styles}`}
    >
      {children}
    </button>
  );
}

export function ErrorBox({ message }: { message: string }) {
  return (
    <div role="alert" className="rounded-xl border border-line bg-critical-soft px-4 py-3 text-sm text-critical-ink">
      {message}
    </div>
  );
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return <div className="py-16 text-center text-sm text-ink-3">{label}…</div>;
}

/** Ranked horizontal bars, one hue, value at the tip, hover tooltip on each row. */
export function BarList({ rows, format, color = "var(--series-1)" }: {
  rows: { label: string; value: number; detail?: string }[];
  format: (v: number) => string;
  color?: string;
}) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  const [hover, setHover] = useState<number | null>(null);
  return (
    <ul className="flex flex-col gap-2.5">
      {rows.map((r, i) => (
        <li
          key={r.label}
          className="group relative grid grid-cols-[8.5rem_1fr] items-center gap-3"
          tabIndex={0}
          onPointerEnter={() => setHover(i)}
          onPointerLeave={() => setHover(null)}
          onFocus={() => setHover(i)}
          onBlur={() => setHover(null)}
          aria-label={`${r.label}: ${format(r.value)}${r.detail ? `, ${r.detail}` : ""}`}
        >
          <span className="truncate text-sm text-ink-2">{r.label}</span>
          <div className="flex items-center gap-2">
            <div
              className="h-5 rounded-r-[4px] transition-opacity"
              style={{ width: `${Math.max(1.5, (r.value / max) * 82)}%`, background: color, opacity: hover === null || hover === i ? 1 : 0.55 }}
            />
            <span className="tabular text-sm font-medium">{format(r.value)}</span>
          </div>
          {hover === i && r.detail && (
            <div className="pointer-events-none absolute left-36 top-7 z-10 rounded-lg border border-line bg-surface px-3 py-2 text-xs shadow-lg">
              <div className="font-semibold">{format(r.value)}</div>
              <div className="text-ink-2">{r.detail}</div>
            </div>
          )}
        </li>
      ))}
    </ul>
  );
}

/** One whole split into parts: tall segmented bar with legend (parts in block order). */
export function SegmentedBar({ parts, format, total }: {
  parts: { label: string; value: number; color: string; ink?: string }[];
  format: (v: number) => string;
  total: number;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const visible = parts.filter((p) => p.value > 0);
  return (
    <div>
      <div className="relative flex h-7 gap-[2px]" role="img" aria-label={parts.map((p) => `${p.label} ${format(p.value)}`).join(", ")}>
        {visible.map((p, i) => {
          const pct = (p.value / total) * 100;
          return (
            <div
              key={p.label}
              className="relative flex items-center overflow-visible rounded-[4px] px-2 text-xs font-medium"
              style={{ width: `${pct}%`, background: p.color, color: p.ink ?? "#ffffff", opacity: hover === null || hover === i ? 1 : 0.6 }}
              onPointerEnter={() => setHover(i)}
              onPointerLeave={() => setHover(null)}
            >
              {pct > 9 && <span className="tabular whitespace-nowrap">{Math.round(pct)}%</span>}
              {hover === i && (
                <div className="pointer-events-none absolute left-0 top-9 z-10 whitespace-nowrap rounded-lg border border-line bg-surface px-3 py-2 text-xs text-ink shadow-lg">
                  <div className="font-semibold">{format(p.value)}</div>
                  <div className="text-ink-2">
                    {p.label} · {((p.value / total) * 100).toFixed(1)}% of budget
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>
      <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-1.5 text-xs text-ink-2">
        {parts.map((p) => (
          <li key={p.label} className="flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm" style={{ background: p.color }} aria-hidden />
            {p.label} <span className="tabular font-medium text-ink">{format(p.value)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Meter list: name, bar against its own whole, figure. */
export function MeterRow({ label, value, max, figure }: { label: string; value: number; max: number; figure: string }) {
  const full = value >= max;
  return (
    <div className="grid grid-cols-[9.5rem_1fr_4rem] items-center gap-3">
      <span className="text-sm text-ink-2">{label}</span>
      <div className="h-2 rounded-full" style={{ background: "var(--track)" }} role="meter" aria-valuenow={value} aria-valuemax={max} aria-label={label}>
        <div className="h-2 rounded-full" style={{ width: `${(value / Math.max(1, max)) * 100}%`, background: full ? "var(--good)" : "var(--accent)" }} />
      </div>
      <span className="tabular text-right text-sm font-medium">{figure}</span>
    </div>
  );
}

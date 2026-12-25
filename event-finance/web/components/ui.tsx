"use client";

import type { ReactNode } from "react";
import type { ClaimStatus } from "@/lib/api";

export function Section({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section className="border-t border-line py-5">
      <div className="mb-3 flex items-baseline justify-between gap-4">
        <h2 className="font-semibold">{title}</h2>
        {action}
      </div>
      {children}
    </section>
  );
}

const STATUS: Record<ClaimStatus, string> = {
  submitted: "Not checked yet",
  ready: "Ready to approve",
  flagged: "Flagged",
  approved: "Approved, not paid",
  rejected: "Rejected",
  released: "Paid",
};

export function Status({ status }: { status: ClaimStatus }) {
  return <span className={status === "flagged" ? "font-medium text-flag" : "text-ink-2"}>{STATUS[status]}</span>;
}

export function Button({ children, primary = false, disabled, onClick, type = "button" }: {
  children: ReactNode;
  primary?: boolean;
  disabled?: boolean;
  onClick?: () => void;
  type?: "button" | "submit";
}) {
  return (
    <button
      type={type}
      disabled={disabled}
      onClick={onClick}
      className={`min-h-10 rounded border px-4 text-sm font-medium disabled:cursor-not-allowed disabled:opacity-40 ${
        primary ? "border-ink bg-ink text-page" : "border-ink bg-page text-ink enabled:hover:bg-surface-2"
      }`}
    >
      {children}
    </button>
  );
}

export function ErrorBox({ message }: { message: string }) {
  return (
    <p role="alert" className="m-4 border-l-2 border-flag bg-flag-soft px-4 py-3 text-sm">
      {message}
    </p>
  );
}

export function Loading() {
  return <p className="px-6 py-16 text-sm text-ink-3">Loading…</p>;
}

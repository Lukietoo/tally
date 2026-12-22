"use client";

import { createContext, useContext, useSyncExternalStore, type ReactNode } from "react";
import type { Role } from "@/lib/api";

const RoleContext = createContext<{ role: Role; setRole: (r: Role) => void }>({
  role: "organizer",
  setRole: () => {},
});

const KEY = "tally-role";

// The role lives in localStorage so it survives reloads; useSyncExternalStore keeps the
// server render ("organizer") and the client in step without a setState-in-effect.
const listeners = new Set<() => void>();
const subscribe = (fn: () => void) => {
  listeners.add(fn);
  window.addEventListener("storage", fn);
  return () => {
    listeners.delete(fn);
    window.removeEventListener("storage", fn);
  };
};
const read = (): Role => {
  const saved = window.localStorage.getItem(KEY);
  return saved === "attendee" || saved === "organizer" || saved === "controller" ? saved : "organizer";
};

export function RoleProvider({ children }: { children: ReactNode }) {
  const role = useSyncExternalStore(subscribe, read, () => "organizer" as Role);
  const setRole = (r: Role) => {
    window.localStorage.setItem(KEY, r);
    listeners.forEach((fn) => fn());
  };
  return <RoleContext.Provider value={{ role, setRole }}>{children}</RoleContext.Provider>;
}

export const useRole = () => useContext(RoleContext);

const ROLES: { id: Role; label: string; hint: string }[] = [
  { id: "attendee", label: "Attendee", hint: "Submits receipts" },
  { id: "organizer", label: "Organizer", hint: "Reviews, approves, rejects" },
  { id: "controller", label: "Controller", hint: "The only role that releases money" },
];

export function RoleSwitcher() {
  const { role, setRole } = useRole();
  return (
    <div className="flex items-center gap-2">
      <span className="text-xs text-ink-2">Viewing as</span>
      <div role="radiogroup" aria-label="Demo persona" className="flex rounded-lg bg-surface-2 p-0.5">
        {ROLES.map((r) => (
          <button
            key={r.id}
            role="radio"
            aria-checked={role === r.id}
            title={r.hint}
            onClick={() => setRole(r.id)}
            className={`rounded-md px-3 py-1 text-xs font-medium transition-colors ${
              role === r.id ? "bg-surface text-ink shadow-sm" : "text-ink-2 hover:text-ink"
            }`}
          >
            {r.label}
          </button>
        ))}
      </div>
    </div>
  );
}

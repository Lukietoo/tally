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
    <label className="flex items-center gap-2 py-2 text-sm text-ink-2">
      <span className="mr-3">Demo data, no real money</span>
      Role
      <select
        aria-label="Demo role"
        value={role}
        title={ROLES.find((r) => r.id === role)?.hint}
        onChange={(e) => setRole(e.target.value as Role)}
        className="rounded border border-line bg-page px-2 py-1 font-medium text-ink"
      >
        {ROLES.map((r) => (
          <option key={r.id} value={r.id}>
            {r.label}
          </option>
        ))}
      </select>
    </label>
  );
}

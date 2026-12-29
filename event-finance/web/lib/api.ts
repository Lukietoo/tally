// Typed client for the Tally FastAPI backend. The role travels in the X-Role header.

export const API_URL = process.env.NEXT_PUBLIC_TALLY_API ?? "http://localhost:8000";

export type Role = "attendee" | "organizer" | "controller";
export type ClaimStatus = "submitted" | "ready" | "flagged" | "approved" | "rejected" | "released";
export type Category = "flight" | "ground" | "lodging" | "food";

export interface EventInfo {
  name: string;
  venue_city: string;
  starts_on: string;
  ends_on: string;
  budget_cents: number;
  budget_remaining_cents: number;
}

export interface Check {
  kind: string;
  passed: boolean;
  reason: string;
  rule_version: string;
}

export interface Claim {
  id: number;
  attendee_id: number;
  attendee_name: string;
  origin: string;
  category: Category;
  status: ClaimStatus;
  vendor: string;
  receipt_date: string;
  amount_minor: number;
  currency: string;
  usd_cents: number | null;
  submitted_at: string;
  failed_checks: string[];
}

export interface ReceiptInfo {
  image_url: string | null;
  extracted: Record<string, unknown> | null;
  confidence: Record<string, number> | null;
  review: Record<string, string>;
}

export interface ClaimDetail extends Claim {
  checks: Check[];
  decided_by: string | null;
  decision_note: string | null;
  receipt: ReceiptInfo | null;
}

export interface Line {
  account: string;
  debit_cents: number;
  credit_cents: number;
}

export interface Entry {
  id: number;
  created_at: string;
  memo: string;
  claim_id: number | null;
  posted_by: string;
  reverses_id: number | null;
  lines: Line[];
}

export interface Evidence {
  cap_cents: number;
  earliest: string;
  latest: string;
  event_starts_on: string;
  event_ends_on: string;
  peer_median_cents: number | null;
  peers: { claim_id: number; attendee_name: string; usd_cents: number }[];
  duplicate_of: Claim | null;
}

export interface Attendee {
  id: number;
  name: string;
  origin: string;
  has_submission: boolean;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init: RequestInit = {}, role?: Role): Promise<T> {
  const headers = new Headers(init.headers);
  if (role) headers.set("X-Role", role);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { ...init, headers, cache: "no-store" });
  } catch {
    throw new ApiError(0, `Can't reach the Tally API at ${API_URL}. Is it running?`);
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body: unknown = await res.json();
      if (body && typeof body === "object" && "detail" in body) detail = String((body as { detail: unknown }).detail);
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

export const api = {
  event: () => request<EventInfo>("/event"),
  claims: () => request<Claim[]>("/claims?limit=500"),
  claim: (id: number) => request<ClaimDetail>(`/claims/${id}`),
  evidence: (id: number) => request<Evidence>(`/claims/${id}/evidence`),
  attendees: () => request<Attendee[]>("/attendees"),
  entries: (claimId?: number) =>
    request<Entry[]>(claimId === undefined ? "/ledger/entries?limit=1000" : `/ledger/entries?claim_id=${claimId}`),
  balances: () => request<{ balances: Record<string, number>; balanced: boolean }>("/ledger/balances"),
  approve: (id: number, role: Role, note?: string) =>
    request<ClaimDetail>(`/claims/${id}/approve`, { method: "POST", body: JSON.stringify({ note }) }, role),
  reject: (id: number, role: Role, note?: string) =>
    request<ClaimDetail>(`/claims/${id}/reject`, { method: "POST", body: JSON.stringify({ note }) }, role),
  release: (id: number, role: Role) => request<Entry[]>(`/claims/${id}/release`, { method: "POST" }, role),
  edit: (id: number, role: Role, fields: Record<string, unknown>) =>
    request<ClaimDetail>(`/claims/${id}`, { method: "PATCH", body: JSON.stringify(fields) }, role),
  upload: (attendeeId: number, file: File, role: Role) => {
    const form = new FormData();
    form.set("attendee_id", String(attendeeId));
    form.set("file", file);
    return request<ClaimDetail>("/claims/upload", { method: "POST", body: form }, role);
  },
  receiptUrl: (path: string) => `${API_URL}${path}`,
};

// ---------- formatting ----------

export function usd(cents: number | null | undefined, opts: { compact?: boolean } = {}): string {
  if (cents === null || cents === undefined) return "—";
  const dollars = cents / 100;
  if (opts.compact && Math.abs(dollars) >= 10_000) {
    return `$${new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(dollars)}`;
  }
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(dollars);
}

/** Nearest dollar, for sentences. Display only, never fed back into a calculation. */
export const wholeUsd = (cents: number): string => usd(Math.round(cents / 100) * 100).replace(".00", "");

export function money(minor: number, currency: string): string {
  try {
    return new Intl.NumberFormat("en-US", { style: "currency", currency }).format(minor / 100);
  } catch {
    return `${currency} ${(minor / 100).toFixed(2)}`;
  }
}

export function shortDate(iso: string): string {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return `${months[m - 1]} ${d}, ${y}`;
}

/** "Oct 9", for sentences and chart labels where the year is obvious. */
export const dayOf = (iso: string): string => shortDate(iso).split(",")[0].replace(" ", "\u00a0");

const CITIES: Record<string, string> = {
  ATL: "Atlanta", AUS: "Austin", BLR: "Bengaluru", BOS: "Boston", DEN: "Denver", JFK: "New York", LAX: "Los Angeles",
  LHR: "London", LOCAL: "the Bay Area", MEX: "Mexico City", ORD: "Chicago", PDX: "Portland", SAN: "San Diego",
  SEA: "Seattle", YVR: "Vancouver", YYZ: "Toronto",
};
export const cityOf = (origin: string): string => CITIES[origin] ?? origin;

export const CHECK_LABELS: Record<string, string> = {
  currency: "Currency",
  cap: "Spending cap",
  window: "Travel dates",
  eligible: "Project submission",
  duplicate: "Duplicate details",
  duplicate_image: "Duplicate photo",
  fare_anomaly: "Fare for the route",
  receipt_review: "Receipt needs confirmation",
};

export const CATEGORY_LABELS: Record<Category, string> = {
  flight: "Flights",
  ground: "Ground transport",
  lodging: "Lodging",
  food: "Food",
};

/** "expenses:travel:flight" -> "Travel, flight"; "assets:cash" -> "Cash". */
export function accountName(account: string): string {
  const words = account.split(":").slice(1).join(", ").replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

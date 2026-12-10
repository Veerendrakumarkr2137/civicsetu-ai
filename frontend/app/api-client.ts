export type Role = "citizen" | "worker" | "officer" | "supervisor" | "department_head" | "district_authority" | "state_authority" | "admin";
export type Actor = { id: string; name: string; role: Role; department: string | null; region: string | null };
export type Config = { demo: boolean; speech: boolean };
export type Region = { id: string; name: string; kind: "state" | "district" | "subdistrict" | "hobli"; parent: string | null; source: string; has_children?: boolean | null };
export type DepartmentLink = { id: string; name: string; pilot_order?: number | null; common_issues?: { label: string; count: number }[] };
export type Language = "en" | "hi" | "mr";
export type Impact = "unspecified" | "individual" | "community" | "essential" | "immediate";
export const priorities = ["P0 Immediate danger", "P1 High impact", "P2 Standard", "P3 Low impact"];
export const impacts: Record<Impact, string> = {
  unspecified: "Unsure", individual: "One person or household", community: "Multiple households or a community",
  essential: "Essential service disrupted", immediate: "Immediate danger",
};
export type Catalog = {
  org: string; name: string; provenance: string; locations: string[];
  regional: boolean; can_filter_region?: boolean; departments: DepartmentLink[]; workspace_division: string | null;
  categories: { id: string; label: string; department: string }[];
};
export type Draft = {
  id: string; version: number;
  fields: {
    description: string; language: Language; location: string; category_label: string | null;
    geography?: Region[]; coverage?: boolean;
    selected_category: string | null; questions: { field: string; text: string }[];
    answers: Record<string, string>; ready: boolean; review: boolean; urgent: boolean;
    impact?: Impact; priority?: number; priority_reason?: string;
  };
};
export type Grievance = {
  id: string; reference: string; status: string; category: string | null; department: string | null;
  division: string | null; location: string; created: string; updated: string; deadline: string | null;
  geography: Region[];
  risk: string | null; rejections: number; sensitive: boolean; identity_hidden: boolean;
  priority: number; pending_review: boolean;
};
export type HigherReview = {
  id: string; kind: string; cycle: number; status: "OPEN" | "ACKNOWLEDGED" | "DECIDED"; level: number;
  created: string; due: string; acknowledged: string | null; decided: string | null;
  assigned: boolean; can_act: boolean; reason: string | null; decision: string | null; response: string | null;
  finding: string | null; authority_name: string;
};
export type CaseDetail = Grievance & {
  description: string | null; facts: Record<string, string>; policy: Record<string, unknown>; incident: string | null;
  department_id: string | null; category_id: string | null;
  first_route: { queue: string; department: string | null; received_at: string } | null;
  timeline: { action: string; actor: string; role: string; created: string; correlation: string; details: Record<string, unknown> }[];
  evidence: { id: string; kind: string; cycle: number; created: string; captured_at: string | null; accuracy: number | null }[];
  workers: { id: string; name: string }[];
  work_order: { cycle: number; status: string; worker: string | null; supervisor: string | null;
    worker_name: string | null; supervisor_name: string | null; instructions: string | null } | null;
  supervised: boolean;
  assignment_needs_staff: boolean;
  risk_factors: Record<string, unknown> | null;
  priority_reason: string; impact: Impact; responsible_officer: string | null;
  original_deadline: string | null; acknowledgement_due: string | null; acknowledged_at: string | null;
  progress_due: string | null; last_progress_at: string | null; reviews: HigherReview[];
  escalations: { trigger: string; notified: boolean; level: number; created: string; deadline: string; state: string; delivery?: string }[];
};
export type Notification = { id: string; message: string; read: boolean; created: string; reference?: string | null };
export type Department = { id: string; name: string; divisions: {
  id: string; name: string; jurisdictions: string[]; subdivisions: number;
}[]; active_memberships: number };

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function request<T>(path: string, options: RequestInit): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.method && options.method !== "GET") headers.set("X-CivicSetu-Request", "1");
  if (typeof options.body === "string") headers.set("Content-Type", "application/json");
  let response: Response;
  try {
    response = await fetch(`/api${path}`, { ...options, headers, cache: "no-store" });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError(0, "Connection unavailable. Check your internet connection and try again.");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, typeof data?.detail === "string" ? data.detail : "The service is temporarily unavailable.");
  if (data === null) throw new ApiError(502, "The service returned an unexpected response.");
  return data as T;
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const read = !options.method || options.method === "GET";
  for (const retryDelay of [250, 650]) {
    try {
      return await request<T>(path, options);
    } catch (error) {
      if (!read || options.signal?.aborted || !(error instanceof ApiError) ||
          ![0, 500, 502, 503, 504].includes(error.status)) throw error;
      await new Promise(resolve => setTimeout(resolve, retryDelay));
    }
  }
  return request<T>(path, options);
}

export const roleNames: Record<Role, string> = {
  citizen: "Citizen portal", worker: "Field workspace", officer: "Officer workspace",
  supervisor: "Supervisor workspace", admin: "Platform administration", department_head: "Department head",
  district_authority: "Deputy Commissioner", state_authority: "State authority",
};
export function label(value: string) {
  return value.toLowerCase().replaceAll("_", " ").replace(/^./, first => first.toUpperCase());
}
export function date(value: string | null) {
  return value ? new Intl.DateTimeFormat("en-IN", {
    dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata",
  }).format(new Date(value)) : "Pending review";
}

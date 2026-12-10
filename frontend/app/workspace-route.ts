import type { Role } from "./api-client";

export const workspaceTabs = ["grievances", "report", "departments", "notifications", "directory", "traces", "routing"] as const;
export type Tab = typeof workspaceTabs[number];
export type WorkspaceRoute = { tab: Tab; department?: string; reference?: string };

export function grievanceReference(value: string) {
  const reference = value.trim().toUpperCase();
  return /^GRV-[A-Z0-9-]{1,48}$/.test(reference) ? reference : undefined;
}

export function readWorkspaceRoute(): WorkspaceRoute {
  const search = new URLSearchParams(window.location.search);
  const view = search.get("view");
  const tab = workspaceTabs.find(known => known === view) ?? "grievances";
  return { tab, department: search.get("department")?.slice(0, 120) || undefined,
    reference: tab === "grievances" || tab === "routing" ? grievanceReference(search.get("case") ?? "") : undefined };
}

export function routeForRole(route: WorkspaceRoute, role: Role): WorkspaceRoute {
  if ((route.tab === "report" && role !== "citizen") ||
      ((route.tab === "directory" || route.tab === "traces") && role !== "admin")) {
    return { tab: "grievances" };
  }
  if (route.tab === "routing" && !["admin", "officer", "supervisor"].includes(role)) {
    return { tab: "grievances", reference: route.reference };
  }
  return route;
}

export function workspaceUrl(route: WorkspaceRoute) {
  const search = new URLSearchParams();
  if (route.tab !== "grievances") search.set("view", route.tab);
  if (route.department) search.set("department", route.department);
  if (route.reference) search.set("case", route.reference);
  const query = search.toString();
  return `${window.location.pathname}${query ? `?${query}` : ""}`;
}

export function writeWorkspaceRoute(route: WorkspaceRoute, replace = false) {
  const path = workspaceUrl(route);
  if (`${window.location.pathname}${window.location.search}${window.location.hash}` === path) return;
  if (replace) window.history.replaceState(null, "", path);
  else window.history.pushState(null, "", path);
}

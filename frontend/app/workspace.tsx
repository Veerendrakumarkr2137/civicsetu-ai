"use client";

import { Activity, ArrowRight, Bell, Building2, CheckCircle2, ChevronRight, CircleAlert, ClipboardList, Clock3,
  FileText, Layers3, LogOut, MapPin, Plus, RefreshCw, Search, ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api, date, label, priorities, roleNames, type Actor, type CaseDetail, type Catalog,
  type Config, type Department, type DepartmentLink, type Draft, type Grievance, type Notification, type Region } from "./api-client";
import CaseView, { Priority, Status } from "./case-view";
import GeographyPicker, { geographyLabel, useRegionOptions } from "./geography-picker";
import IntakeForm from "./intake-form";
import RegionalRouting from "./regional-routing";
import SignIn, { Brand, type StaffWorkspaceHint } from "./sign-in";
import { grievanceReference, readWorkspaceRoute, routeForRole, workspaceUrl, writeWorkspaceRoute, type Tab, type WorkspaceRoute } from "./workspace-route";

type Metrics = { total: number; active: number; closed: number; attention: number; breached: number };
type Workload = { department: string | null; division: string | null; active: number; at_risk: number; overdue: number; repeated_disputes: number };
type WorkflowTrace = { correlation: string; reference: string; created: string; steps: {
  action: string; status: string | null; details: Record<string, string | number>;
}[] };
const emptyMetrics: Metrics = { total: 0, active: 0, closed: 0, attention: 0, breached: 0 };
const statuses = ["HUMAN_REVIEW_REQUIRED", "ASSIGNED", "IN_PROGRESS", "AWAITING_SUPERVISOR_VERIFICATION",
  "AWAITING_CITIZEN_VERIFICATION", "CORRECTIVE_ACTION", "ACCEPTED", "CLOSED"];
const pageSize = 50;
const nav = [
  { id: "grievances", icon: ClipboardList, title: "Grievances" },
  { id: "routing", icon: CircleAlert, title: "Routing review" },
  { id: "report", icon: Plus, title: "Report an issue" },
  { id: "departments", icon: Layers3, title: "Department sections" },
  { id: "notifications", icon: Bell, title: "Notifications" },
  { id: "directory", icon: Building2, title: "Department directory" },
  { id: "traces", icon: Activity, title: "Workflow traces" },
] as const;

export default function Workspace() {
  const [actor, setActor] = useState<Actor | null>();
  const [config, setConfig] = useState<Config>();
  const [error, setError] = useState("");
  const [staffEntry, setStaffEntry] = useState<{ hint?: StaffWorkspaceHint }>();
  const clearSession = useCallback((entry?: { hint?: StaffWorkspaceHint }) => {
    setStaffEntry(entry); setActor(null);
  }, []);

  const connect = useCallback(async () => {
    setError("");
    try {
      const [settings, session] = await Promise.all([
        api<Config>("/config"),
        api<Actor>("/me").catch(problem => {
          if (problem instanceof ApiError && problem.status === 401) return null;
          throw problem;
        }),
      ]);
      setConfig(settings); setActor(session);
    } catch (problem) { setError((problem as Error).message); }
  }, []);

  useEffect(() => { void connect(); }, [connect]);

  if (!config || actor === undefined) return <main className="center-page"><Brand />
    {error ? <><p className="alert danger" role="alert">{error}</p><button className="primary" onClick={() => void connect()}>Retry connection</button></>
      : <p role="status" className="muted">Connecting to CivicSetu…</p>}</main>;
  if (!actor) return <SignIn config={config} requestedCase={readWorkspaceRoute().reference} staffHint={staffEntry?.hint}
    returningToStaff={!!staffEntry} onLogin={(session, entry) => {
    if (entry) writeWorkspaceRoute(routeForRole(entry, session.role), true);
    setActor(session);
  }} />;
  return <Dashboard key={actor.id} actor={actor} config={config} onLogout={clearSession} />;
}

function Dashboard({ actor, config, onLogout }: {
  actor: Actor; config: Config; onLogout: (entry?: { hint?: StaffWorkspaceHint }) => void;
}) {
  const [route, setRoute] = useState(() => routeForRole(readWorkspaceRoute(), actor.role));
  const activeRoute = useRef(route);
  const { tab, reference: selected = "" } = route;
  const routingInbox = tab === "routing";
  const caseQueue = tab === "grievances" || routingInbox;
  const department = (caseQueue && route.department) || "";
  const reportDepartment = (tab === "report" && route.department) || "";
  const [catalog, setCatalog] = useState<Catalog>();
  const [records, setRecords] = useState<Grievance[]>();
  const [paging, setPaging] = useState({ key: "", page: 0 });
  const [metrics, setMetrics] = useState<Metrics>(emptyMetrics);
  const [workload, setWorkload] = useState<Workload[]>([]);
  const [notifications, setNotifications] = useState<Notification[]>();
  const [departments, setDepartments] = useState<Department[]>();
  const [traces, setTraces] = useState<WorkflowTrace[]>();
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [resume, setResume] = useState<Draft>();
  const [detail, setDetail] = useState<CaseDetail>();
  const [caseUnavailable, setCaseUnavailable] = useState(false);
  const refreshSequence = useRef(0);
  const syncFailed = useRef(false);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [risk, setRisk] = useState("");
  const [priority, setPriority] = useState("");
  const [pendingReview, setPendingReview] = useState(false);
  const [queueArea, setQueueArea] = useState<Region[]>([]);
  const [error, setError] = useState("");
  const [syncError, setSyncError] = useState("");
  const [resourceErrors, setResourceErrors] = useState<Record<string, string>>({});
  const [resourceAttempt, setResourceAttempt] = useState(0);
  const [refreshing, setRefreshing] = useState(false);
  const [online, setOnline] = useState(true);
  const [lastSync, setLastSync] = useState(false);
  const citizen = actor.role === "citizen";
  const oversight = ["supervisor", "admin", "department_head", "district_authority", "state_authority"].includes(actor.role);
  const region = queueArea.at(-1)?.id ?? "";
  const caseStatus = routingInbox ? "HUMAN_REVIEW_REQUIRED" : status;
  const queryKey = JSON.stringify([department, region, search, caseStatus, priority, risk, pendingReview]);
  const page = paging.key === queryKey ? paging.page : 0;

  const failure = useCallback((problem: unknown, report: (message: string) => void = setError) => {
    if (problem instanceof ApiError && problem.status === 401) onLogout();
    else if (!(problem instanceof DOMException && problem.name === "AbortError")) report((problem as Error).message);
  }, [onLogout]);

  const reportSyncFailure = useCallback((problem: unknown) => {
    syncFailed.current = true;
    setLastSync(false);
    failure(problem, setSyncError);
  }, [failure]);

  const refresh = useCallback(async (signal?: AbortSignal) => {
    const sequence = ++refreshSequence.current;
    const current = () => !signal?.aborted && sequence === refreshSequence.current;
    const scopeParams = new URLSearchParams({ department, region });
    const params = new URLSearchParams({ search, status: caseStatus, risk, department, region });
    params.set("offset", String(page * pageSize));
    params.set("limit", String(pageSize + 1));
    if (priority) params.set("priority", priority);
    if (pendingReview) params.set("pending_review", "true");
    const apply = <T,>(request: Promise<T>, update: (value: T) => void) => request.then(value => {
      if (current()) update(value);
    });
    const queries = [
      apply(api<Grievance[]>(`/cases?${params}`, { signal }), setRecords),
      apply(api<Metrics>(`/metrics?${scopeParams}`, { signal }), setMetrics),
      apply(api<Notification[]>("/notifications", { signal }), setNotifications),
    ];
    if (oversight) queries.push(apply(api<Workload[]>(`/workload?${scopeParams}`, { signal }), setWorkload));
    if (selected) queries.push(apply(api<CaseDetail>(`/cases/${encodeURIComponent(selected)}`, { signal }).catch(problem => {
      if (problem instanceof ApiError && problem.status === 404) return null;
      throw problem;
    }), value => {
      setDetail(value ?? undefined); setCaseUnavailable(value === null);
    }));
    const results = await Promise.allSettled(queries);
    if (!current()) return false;
    const rejected = results.filter(result => result.status === "rejected");
    if (rejected.length) {
      const unauthorized = rejected.find(({ reason }) => reason instanceof ApiError && reason.status === 401);
      reportSyncFailure((unauthorized ?? rejected[0]).reason);
      return false;
    }
    syncFailed.current = false;
    setLastSync(true); setSyncError("");
    return true;
  }, [search, caseStatus, risk, department, region, priority, pendingReview, page, selected, tab, reportSyncFailure, oversight]);

  const loadResource = useCallback(async <T,>(key: string, path: string, signal: AbortSignal, update: (data: T) => void) => {
    try {
      const data = await api<T>(path, { signal });
      if (signal.aborted) return;
      update(data);
      setResourceErrors(previous => previous[key] ? { ...previous, [key]: "" } : previous);
    } catch (problem) {
      if (!signal.aborted) failure(problem, message => setResourceErrors(previous => ({ ...previous, [key]: message })));
    }
  }, [failure]);

  useEffect(() => {
    const controller = new AbortController();
    void loadResource<Catalog>("catalog", "/catalog", controller.signal, setCatalog);
    return () => controller.abort();
  }, [resourceAttempt, loadResource]);

  useEffect(() => {
    const controller = new AbortController();
    const stream = new EventSource("/api/events");
    let revision = "";
    let checking = false;
    const checkRevision = async () => {
      if (checking || !navigator.onLine) return;
      checking = true;
      try {
        const snapshot = await api<{ revision: unknown[] }>("/sync", { signal: controller.signal });
        const next = JSON.stringify(snapshot.revision);
        if ((next !== revision || syncFailed.current) && await refresh(controller.signal)) {
          revision = next;
        }
      } catch (problem) {
        if (!controller.signal.aborted) reportSyncFailure(problem);
      }
      finally { checking = false; }
    };
    const debounce = setTimeout(() => void checkRevision(), 180);
    stream.addEventListener("update", () => void checkRevision());
    const fallback = setInterval(() => void checkRevision(), 4000);
    const connectivity = () => {
      setOnline(navigator.onLine);
      if (navigator.onLine) void checkRevision();
    };
    setOnline(navigator.onLine);
    window.addEventListener("online", connectivity);
    window.addEventListener("offline", connectivity);
    return () => {
      clearTimeout(debounce); clearInterval(fallback); stream.close(); controller.abort();
      window.removeEventListener("online", connectivity); window.removeEventListener("offline", connectivity);
    };
  }, [refresh, reportSyncFailure]);

  useEffect(() => {
    const controller = new AbortController();
    if (tab === "directory") void loadResource<Department[]>(tab, "/admin/directory", controller.signal, setDepartments);
    if (tab === "traces") void loadResource<WorkflowTrace[]>(tab, "/admin/workflow-traces", controller.signal, setTraces);
    if (tab === "report") void loadResource<Draft[]>(tab, "/drafts", controller.signal, setDrafts);
    return () => controller.abort();
  }, [tab, resourceAttempt, loadResource]);

  const showRoute = useCallback((next: WorkspaceRoute) => {
    const previous = activeRoute.current;
    if (previous.tab === next.tab && previous.department === next.department && previous.reference === next.reference) return;
    activeRoute.current = next;
    refreshSequence.current += 1;
    setRoute(next); setDetail(undefined); setCaseUnavailable(false); setResume(undefined); setError("");
  }, []);

  useEffect(() => {
    function restore() { showRoute(routeForRole(readWorkspaceRoute(), actor.role)); }
    window.addEventListener("popstate", restore);
    return () => window.removeEventListener("popstate", restore);
  }, [actor.role, showRoute]);

  function navigate(tab: Tab, department?: string, reference?: string, replace = false) {
    const next = { tab, department, reference };
    writeWorkspaceRoute(next, replace);
    showRoute(next);
    window.scrollTo(0, 0);
  }

  function report(dept = "") { setResume(undefined); navigate("report", dept || undefined); }
  function open(record: Grievance, replace = false) { navigate("grievances", department || undefined, record.reference, replace); }

  async function reload() {
    setRefreshing(true); setError("");
    await refresh();
    setRefreshing(false);
  }

  async function signOut(switchWorkspace = false) {
    try {
      await api("/auth/logout", { method: "POST" });
      writeWorkspaceRoute({ tab: "grievances", reference: switchWorkspace ? selected || undefined : undefined }, true);
      const hint: StaffWorkspaceHint | undefined = detail?.department_id ? {
        state: detail.geography[0]?.id ?? "legacy", district: detail.geography[1]?.id,
        department: detail.department_id,
        role: detail.supervised && !detail.assignment_needs_staff && (detail.status === "AWAITING_SUPERVISOR_VERIFICATION" ||
          (["ASSIGNED", "CORRECTIVE_ACTION"].includes(detail.status) && !detail.evidence.some(item =>
            item.kind === "SITE_BEFORE" && item.cycle === detail.rejections))) ? "supervisor" :
          detail.work_order?.worker && ["ASSIGNED", "CORRECTIVE_ACTION", "IN_PROGRESS"].includes(detail.status) ? "worker" : "officer",
      } : undefined;
      onLogout(switchWorkspace ? { hint } : undefined);
    }
    catch (problem) { failure(problem); }
  }

  async function markRead(item: Notification) {
    if (item.read) return;
    try {
      await api(`/notifications/${item.id}/read`, { method: "POST" });
      setNotifications(previous => previous?.map(known => known.id === item.id ? { ...known, read: true } : known));
    } catch (problem) { failure(problem); }
  }

  const departmentName = catalog?.departments.find(item => item.id === (department || actor.department))?.name;
  const title = routingInbox ? "Routing review" : department ? departmentName ?? "Grievance queue" : citizen ? "My grievances" : actor.role === "worker" ? "Assigned work" :
    actor.role === "state_authority" ? "State oversight" : actor.role === "district_authority" ? "District oversight" : "Grievance queue";
  const workspaceTitle = roleNames[actor.role];
  const unseen = notifications?.filter(item => !item.read).length ?? 0;
  const hasFilters = !!(search || status || risk || region || priority || pendingReview);
  const clearFilters = () => {
    setSearch(""); setStatus(""); setRisk(""); setPriority(""); setPendingReview(false); setQueueArea([]);
  };
  const currentSection = caseQueue ? title : nav.find(item => item.id === tab)?.title;
  return <div className="shell">
    <a className="skip" href="#workspace-main">Skip to workspace</a>
    <aside className="sidebar">
      <Brand />
      {(departmentName || catalog?.workspace_division) && !citizen && <p className="division-context"><strong>{departmentName ?? workspaceTitle}</strong>
        {catalog?.workspace_division && <span>{catalog.workspace_division}</span>}</p>}
      <div className="nav-group">
        <nav aria-label="Workspace navigation">
          {nav.filter(item => routeForRole({ tab: item.id }, actor.role).tab === item.id)
            .map(({ id, icon: Icon, title: name }) =>
              <button key={id} onClick={() => {
                if (id === "report") report();
                else if (id === "routing") { clearFilters(); navigate(id); }
                else { if (id === "grievances") clearFilters(); navigate(id); }
              }} aria-current={tab === id ? "page" : undefined}
                aria-description={id === "notifications" && unseen > 0 ? `${unseen} unread notifications` : undefined}>
                <Icon size={19} />{id === "grievances" ? citizen ? "My grievances" : actor.role === "worker" ? "Assigned work" : "Grievance queue" : name}
                {id === "notifications" && unseen > 0 && <span className="nav-count" aria-hidden="true">{unseen}</span>}
              </button>)}
        </nav>
      </div>
      <div className="sidebar-bottom">
        {config.demo && <div className="mode"><ShieldCheck size={17} /> Simulation mode</div>}
        {config.demo && !selected && <button onClick={() => void signOut(true)}><RefreshCw size={17} /> Switch demo workspace</button>}
        <button onClick={() => void signOut()}><LogOut size={18} /> Sign out</button>
      </div>
    </aside>
    <div className="shell-body">
      <header className="topbar">
        <div className="breadcrumb"><span>{workspaceTitle}</span><ChevronRight size={14} /><strong>{currentSection}</strong></div>
        <div className="top-actions">
          <button className="icon-button bell" title="Notifications" aria-label="Notifications" onClick={() => navigate("notifications")}>
            <Bell size={20} />{unseen > 0 && <i />}</button>
          <div className="profile"><span className="avatar">{actor.name.split(" ").slice(0, 2).map(part => part[0]?.toUpperCase()).join("")}</span>
            <div><strong>{actor.name}</strong><small>{label(actor.role)}</small></div></div>
        </div>
      </header>
      <main className="workspace-main" id="workspace-main">
        {!online && <p className="alert warning" role="status">You are offline. Saved records can be refreshed after reconnecting.</p>}
        {error && <p className="alert danger" role="alert">{error}</p>}
        {syncError && <div className="alert danger" role="alert">{syncError} <button className="text-button" onClick={() => void reload()}>Retry</button></div>}
        {(resourceErrors.catalog || resourceErrors[tab]) && <div className="alert danger" role="alert">
          {resourceErrors.catalog || resourceErrors[tab]} <button className="text-button" onClick={() => {
            setResourceErrors({}); setResourceAttempt(value => value + 1);
          }}>Retry loading workspace data</button></div>}
        {caseQueue && selected && (detail && catalog ?
          <CaseView key={selected} record={detail} actor={actor} catalog={catalog} onChanged={data => { setDetail(data); void refresh(); }}
            onBack={() => navigate(routingInbox ? "routing" : "grievances", department || undefined)}
            onSwitchWorkspace={config.demo ? () => void signOut(true) : undefined} /> : <section className="panel stack">
            {caseUnavailable ? <><h1>Grievance unavailable</h1><p>{citizen
              ? "Check the reference or sign in with the account that filed the grievance."
              : "Check that your workspace covers the case’s department and area. Field workers need an active assignment. Platform admins can check their organization’s queue."}</p>
              {config.demo && <button className="secondary" onClick={() => void signOut(true)}>Switch demo workspace</button>}</> :
              !syncError && !resourceErrors.catalog && <p role="status" className="muted">Loading grievance…</p>}
            <button className="text-button" onClick={() => navigate(routingInbox ? "routing" : "grievances", department || undefined)}>Back to grievances</button>
          </section>)}
        {caseQueue && !selected && <>
          <header className="page-title">
            <div><h1>{title}</h1><p>{routingInbox ? "Open a file to verify its category and send it to the receiving department." : citizen ? "Track the status of your reports and verify completed work." :
              actor.role === "worker" ? "Record progress and report completion for your assigned work." :
                actor.role === "state_authority" ? "Monitor every department in your state and refer unresolved cases to department heads." :
                  actor.role === "district_authority" ? "Review unresolved work and referrals in your district." :
                "Review cases, monitor deadlines, and coordinate the department response."}</p></div>
            {citizen ? <button className="primary" onClick={() => report(department)}><Plus size={19} /> New grievance</button> :
              <button className="secondary" onClick={() => void reload()} disabled={refreshing}><RefreshCw size={16} /> {refreshing ? "Refreshing…" : "Refresh"}</button>}
          </header>
          {!routingInbox && <div className="metric-grid">
            {[{ title: "Total grievances", value: metrics.total, icon: Layers3, tint: "blue" },
              { title: "Active cases", value: metrics.active, icon: Clock3, tint: "blue" },
              { title: citizen ? "Awaiting verification" : "Needs attention", value: metrics.attention, icon: CircleAlert, tint: "amber" },
              { title: citizen ? "Closed" : "SLA breached", value: citizen ? metrics.closed : metrics.breached, icon: citizen ? CheckCircle2 : CircleAlert, tint: citizen ? "teal" : "red" }]
              .map(({ title: metric, value, icon: Icon, tint }) => <div className={`metric metric-${tint}`} key={metric}>
                <div><span>{metric}</span><strong>{records ? value : "—"}</strong></div><div className={`account-icon ${tint}`}><Icon size={19} /></div>
              </div>)}
          </div>}
          <section className="panel queue">
            <div className="queue-top"><div className="queue-heading"><h2>{citizen ? "Your submissions" : "Case list"}</h2>
              <p className="queue-connection"><i data-online={lastSync && online} />{lastSync && online ? "Live updates" : "Waiting for updates"}</p></div>
              <div className="filters">
                <form className="control-row" onSubmit={event => {
                  event.preventDefault();
                  const reference = grievanceReference(search);
                  if (reference) navigate(tab, department || undefined, reference);
                }}><label className="search"><Search size={17} /><input aria-label="Search cases by reference or location" placeholder="Search by reference or location"
                  value={search} onChange={event => setSearch(event.target.value)} /></label>
                  {grievanceReference(search) && <button className="secondary" type="submit">Open by reference</button>}
                </form>
                {!routingInbox && <label className="filter"><select aria-label="Filter cases by status" value={status} onChange={event => setStatus(event.target.value)}>
                  <option value="">All statuses</option>{statuses.map(item => <option value={item} key={item}>{label(item)}</option>)}</select></label>}
                <label className="filter"><select aria-label="Filter cases by priority" value={priority} onChange={event => setPriority(event.target.value)}>
                  <option value="">All priorities</option>{priorities.map((item, index) => <option value={index} key={item}>{item}</option>)}
                </select></label>
                {oversight && <label className="filter"><select aria-label="Filter cases by SLA risk" value={risk} onChange={event => setRisk(event.target.value)}>
                  <option value="">All SLA levels</option><option value="AT_RISK">At risk</option><option value="BREACHED">Breached</option>
                </select></label>}
                {!routingInbox && actor.role !== "worker" && <label className="check">
                  <input type="checkbox" checked={pendingReview} onChange={event => setPendingReview(event.target.checked)} />
                  {oversight ? "My higher reviews" : "Pending higher review"}
                </label>}
                {hasFilters && <button className="text-button" onClick={clearFilters}>Clear filters</button>}
              </div>
              {catalog?.regional && catalog.can_filter_region !== false && <details className="queue-region">
                <summary><MapPin size={15} /> Filter by region{queueArea.length ? ` · ${geographyLabel(queueArea)}` : ""}</summary>
                <div className="subpanel stack">
                  <GeographyPicker value={queueArea} context="filter" legend="Grievance location" onChange={setQueueArea} />
                  {queueArea.length > 0 && <button className="text-button" onClick={() => setQueueArea([])}>Clear region filter</button>}
                </div>
              </details>}
            </div>
            {records && records.length > 0 ? <div className="table-wrap"><table className="case-table" role="table" aria-label="Grievances">
              <thead role="rowgroup"><tr role="row"><th scope="col">Reference</th><th scope="col">Issue</th><th scope="col">Location</th>
                <th scope="col">Priority</th><th scope="col">Status</th><th scope="col">SLA deadline</th></tr></thead>
              <tbody role="rowgroup">{records.slice(0, pageSize).map(record => <tr role="row" key={record.id}>
                <td role="cell"><a className="link-button reference" href={workspaceUrl({ tab, department: department || undefined, reference: record.reference })}
                  onClick={event => {
                    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
                    event.preventDefault(); navigate(tab, department || undefined, record.reference);
                  }}>{record.reference}</a></td>
                <td role="cell"><strong>{record.category ?? "Pending classification"}</strong><small>{record.department ?? "Awaiting routing"}</small></td>
                <td role="cell">{record.location}{record.geography.length > 0 && <small>{record.geography.filter(item => item.kind !== "subdistrict").map(item => item.name).join(" › ")}</small>}</td>
                <td role="cell"><Priority value={record.priority} /></td>
                <td role="cell"><Status value={record.status} />{record.risk === "BREACHED" && <small className="error-text">SLA breached</small>}
                  {record.pending_review && <small>Higher review pending</small>}</td>
                <td role="cell" data-label="SLA deadline">{date(record.deadline)}</td>
              </tr>)}</tbody>
            </table></div> : <div className="empty">
              <span className="account-icon"><FileText size={24} /></span>
              <h3>{records ? (hasFilters ? "No matching grievances" : routingInbox ? "No cases awaiting routing review" :
                actor.role === "worker" ? "No assigned work" : "No grievances yet") : "Loading grievances…"}</h3>
              {records && <p>{hasFilters ? "Try a different reference or filter." : citizen ? "Submit a report to start tracking a civic issue." :
                actor.role === "worker" ? "Cases appear here after assignment to this worker. Check the department and division shown in your workspace." :
                  "This queue shows cases in your department and jurisdiction. Check the department and division if an expected case is missing."}</p>}
              {records && citizen && !hasFilters && <button className="secondary" onClick={() => report(department)}>Report an issue <ArrowRight size={16} /></button>}
            </div>}
            {(page > 0 || (records?.length ?? 0) > pageSize) && <nav className="case-pages control-row" aria-label="Grievance pages">
              <button className="secondary" disabled={page === 0} onClick={() => setPaging({ key: queryKey, page: page - 1 })}>Previous</button>
              <span className="small muted">Page {page + 1}</span>
              <button className="secondary" disabled={(records?.length ?? 0) <= pageSize}
                onClick={() => setPaging({ key: queryKey, page: page + 1 })}>Next</button>
            </nav>}
          </section>
          {oversight && !routingInbox && <section className="panel stack"><h2>Department workload</h2>
            {workload.length ? <div className="table-wrap"><table>
              <thead><tr><th scope="col">Department</th><th scope="col">Division</th><th scope="col">Active</th><th scope="col">At risk</th>
                <th scope="col">Overdue</th><th scope="col">Repeated disputes</th></tr></thead>
              <tbody>{workload.map(row => <tr key={`${row.department}|${row.division}`}>
                <td>{row.department ?? "Pending routing"}</td><td>{row.division ?? "Unassigned"}</td><td>{row.active}</td>
                <td>{row.at_risk}</td><td>{row.overdue}</td><td>{row.repeated_disputes}</td>
              </tr>)}</tbody>
            </table></div> : <p className="muted">No active grievances in your scope.</p>}
          </section>}
        </>}
        {tab === "report" && <>
          <header className="page-title"><div><h1>Report an issue</h1><p>{reportDepartment
            ? catalog?.departments.find(item => item.id === reportDepartment)?.name
            : "Describe what happened and where. Review the details before you submit."}</p></div>
            {reportDepartment && <button type="button" className="secondary" onClick={() => report()}>Show all categories</button>}
          </header>
          {drafts.length > 0 && <details className="panel drafts"><summary>Saved drafts ({drafts.length})</summary>
            {drafts.map(item => <button key={item.id} className="text-button" onClick={() => setResume(item)}>
              {item.fields.description.slice(0, 80)} <ArrowRight size={15} /></button>)}
            {resume && <button className="text-button" onClick={() => setResume(undefined)}>Start a new draft</button>}
          </details>}
          {catalog ? <IntakeForm key={resume?.id ?? "new"} initial={resume} department={resume ? "" : reportDepartment} demo={config.demo}
            catalog={catalog} voice={config.speech} onSubmitted={record => open(record, true)} /> :
            <p role="status" className="muted">Loading the incident directory…</p>}
        </>}
        {tab === "departments" && catalog && <DepartmentSections catalog={catalog} citizen={citizen} admin={actor.role === "admin"}
          onRouting={() => { clearFilters(); navigate("routing"); }}
          onQueue={dept => { clearFilters(); navigate("grievances", dept); }}
          onReport={report} />}
        {tab === "notifications" && <>
          <header className="page-title"><div><h1>Notifications</h1><p>Assignment, progress, and verification updates for your workspace.</p></div></header>
          <section className="panel stack">{notifications?.length ? notifications.map(item => <div className="notification" key={item.id}>
            <span className={`account-icon ${item.read ? "" : "teal"}`}><Bell size={17} /></span>
            <div><strong>{item.message}</strong><small>{date(item.created)}</small></div>
            {(item.reference || !item.read) && <div className="notification-actions">
              {item.reference && <button className="secondary" onClick={() => {
                navigate("grievances", undefined, item.reference ?? undefined); void markRead(item);
              }}>Open grievance <ArrowRight size={15} /></button>}
              {!item.read && <button className="text-button" onClick={() => void markRead(item)}>Mark read</button>}
            </div>}
          </div>) : <p className="muted" role="status">{notifications ? "No notifications yet." :
            syncError ? "Notifications are temporarily unavailable." : "Loading notifications…"}</p>}</section>
        </>}
        {tab === "directory" && <Directory departments={departments} catalog={catalog} demo={config.demo}
          onUpdated={() => setResourceAttempt(value => value + 1)} />}
        {tab === "traces" && <>
          <header className="page-title"><div><h1>Workflow traces</h1>
            <p>Inspect the system’s recent classification, routing, and escalation decisions.</p></div>
            <button className="secondary" onClick={() => setResourceAttempt(value => value + 1)}><RefreshCw size={16} /> Refresh traces</button>
          </header>
          <section className="panel stack">
            {traces?.map(trace => <details key={`${trace.reference}-${trace.correlation}`} className="directory-item">
              <summary>{trace.reference} · {date(trace.created)} · {trace.steps.length} system steps</summary>
              <div className="subpanel stack">
                <div className="control-row"><button className="secondary" onClick={() => navigate("grievances", undefined, trace.reference)}>
                  Open grievance <ArrowRight size={15} /></button><code className="small preserve">{trace.correlation}</code></div>
                <ol className="timeline">{trace.steps.map((step, index) => <li key={`${step.action}-${index}`}>
                  <div><strong>{label(step.action)}</strong>{step.status && <span>{label(step.status)}</span>}</div>
                  <dl className="data-pairs">{Object.entries(step.details).map(([key, value]) => <div key={key}>
                    <dt>{label(key)}</dt><dd>{key === "confidence" && typeof value === "number" ? `${Math.round(value * 100)}%` : value}</dd>
                  </div>)}</dl>
                </li>)}</ol>
              </div>
            </details>)}
            {!traces && !resourceErrors.traces && <p role="status" className="muted">Loading workflow traces…</p>}
            {traces?.length === 0 && <p className="muted">Submit a grievance to see its system decisions here.</p>}
          </section>
        </>}
        <footer className="workspace-footer">{catalog ? `${catalog.name} · ${catalog.provenance}` : "CivicSetu AI"}<span>All times shown in IST</span></footer>
      </main>
    </div>
  </div>;
}

function DepartmentSections({ catalog, citizen, admin, onQueue, onReport, onRouting }: {
  catalog: Catalog; citizen: boolean; admin: boolean; onQueue: (id: string) => void; onReport: (id: string) => void; onRouting: () => void;
}) {
  const [search, setSearch] = useState("");
  const options = catalog.departments.filter(item => item.name.toLowerCase().includes(search.trim().toLowerCase()));
  const main = options.filter(item => item.pilot_order != null).sort((a, b) => a.pilot_order! - b.pilot_order!);
  const other = options.filter(item => item.pilot_order == null);
  const departmentCard = (item: DepartmentLink) => <article className="panel department-card stack" key={item.id}>
    <div className="account-icon"><Building2 size={20} /></div><h2>{item.name}</h2>
    {item.common_issues?.length ? <div className="department-issues">
      <p className="small muted">{item.common_issues.some(issue => issue.count > 0)
        ? "Common issues in sample reports" : "Issues you can report"}</p>
      <ul>{item.common_issues.map(issue => <li key={issue.label}>{issue.label}</li>)}</ul>
    </div> : <p className="small muted">{catalog.categories.filter(category => category.department === item.id).length} grievance categories</p>}
    <div className="control-row">
      <button className="secondary" onClick={() => onQueue(item.id)}>{citizen ? "View my cases" : "Open queue"} <ArrowRight size={15} /></button>
      {citizen && <button className="text-button" onClick={() => onReport(item.id)}>Report an issue</button>}
    </div>
  </article>;
  return <>
    <header className="page-title"><div><h1>Department sections</h1>
      <p>Open a department to work with its grievances and services.</p></div></header>
    <label className="search section-search"><Search size={17} /><input aria-label="Find a department"
      placeholder="Find a department" value={search} onChange={event => setSearch(event.target.value)} /></label>
    <div className="department-grid">
      {admin && !search && <article className="panel department-card stack">
        <div className="account-icon amber"><ClipboardList size={20} /></div><h2>Routing review</h2>
        <p className="small muted">Reports that still need routing approval, including cases with a suggested department.</p>
        <button className="secondary" onClick={onRouting}>Open review queue <ArrowRight size={16} /></button>
      </article>}
      {(search || !main.length ? options : main).map(departmentCard)}
    </div>
    {!search && main.length > 0 && other.length > 0 && <details className="panel">
      <summary>Other departments</summary>
      <div className="department-grid subpanel">{other.map(departmentCard)}</div>
    </details>}
    {search && !options.length && <p className="muted">No departments match your search.</p>}
  </>;
}

function Directory({ departments, catalog, demo, onUpdated }: { departments?: Department[]; catalog?: Catalog; demo: boolean; onUpdated: () => void }) {
  const [files, setFiles] = useState<File[]>([]);
  const [result, setResult] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function assessCases() {
    setBusy(true); setResult(""); setError("");
    try {
      const assessment = await api<{ assessed: number; simulated_deliveries: number }>("/admin/simulate/assess", { method: "POST" });
      setResult(`Assessed ${assessment.assessed} grievances and recorded ${assessment.simulated_deliveries} simulated deliveries.`);
    } catch (problem) { setError((problem as Error).message); }
    finally { setBusy(false); }
  }

  async function importPack() {
    const body = new FormData();
    files.forEach(file => body.append("files", file));
    setBusy(true); setResult(""); setError("");
    try {
      const counts = await api<{ departments: number; categories: number; history: number }>("/admin/import", { method: "POST", body });
      setResult(`Imported ${counts.departments} departments, ${counts.categories} categories and ${counts.history} historical records.`);
      onUpdated();
    } catch (problem) { setError((problem as Error).message); }
    finally { setBusy(false); }
  }

  return <><header className="page-title"><div><h1>Department directory</h1><p>Review the organization, divisions, and active staff scopes.</p></div></header>
    <div className="case-columns">
        <section className="panel stack"><h2>{catalog?.name ?? "Organization"}</h2>
        {departments ? departments.map(item => <details key={item.id} className="directory-item">
          <summary>{item.name} · {item.divisions.length} divisions</summary><p className="small muted">{item.id} · {item.active_memberships} active staff</p>
          {item.divisions.map(division => <details key={division.id}>
            <summary>{division.name}</summary>
            <p className="small muted">{division.subdivisions} subdivisions</p>
            <p className="small">{division.jurisdictions.join(", ")}</p>
          </details>)}
        </details>) : <p className="muted" role="status">Loading department directory…</p>}</section>
      <div className="stack"><section className="panel stack"><h2>Import dataset</h2>
          <p className="small muted">Select the category master, mock history, and department directory CSVs.</p>
          <label className="file-control"><FileText size={17} /> {files.length ? `${files.length} CSV files selected` : "Choose CSV files"}
            <input type="file" multiple accept=".csv,text/csv" onChange={event => setFiles(Array.from(event.target.files ?? []))} /></label>
          <button className="primary" disabled={busy || files.length !== 3} onClick={() => void importPack()}>Validate and import</button>
          {demo && <button className="secondary" disabled={busy} onClick={() => void assessCases()}>Run demo accountability check</button>}
          {result && <p className="alert success" role="status">{result}</p>}{error && <p className="alert danger" role="alert">{error}</p>}
        </section>
        {departments && <StaffForm departments={departments} onUpdated={onUpdated} />}
        {departments && catalog?.regional && <RegionalRouting departments={departments} onUpdated={onUpdated} />}
        {catalog && <PolicyForm catalog={catalog} />}
      </div>
    </div></>;
}

function StaffForm({ departments, onUpdated }: { departments: Department[]; onUpdated: () => void }) {
  const [department, setDepartment] = useState("");
  const [role, setRole] = useState("officer");
  const [state, setState] = useState("");
  const [feedback, setFeedback] = useState<{ message: string; success: boolean }>();
  const [saving, setSaving] = useState(false);
  const districtRole = role === "district_authority";
  const authority = ["department_head", "state_authority", "district_authority"].includes(role);
  const needsDepartment = !["state_authority", "district_authority"].includes(role);
  const states = useRegionOptions(authority ? null : undefined);
  const districts = useRegionOptions(districtRole && state ? state : undefined);
  return <form className="panel stack" onSubmit={async event => {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    setSaving(true); setFeedback(undefined);
    try {
      await api("/admin/staff", { method: "POST", body: JSON.stringify({
        email: fields.get("email"), department: needsDepartment ? department : null, division: fields.get("division") || null, role,
        region: authority ? districtRole ? fields.get("district") : state : null,
        ...(fields.get("supervisor") ? { supervisor_email: fields.get("supervisor") } : {}),
        active: fields.get("active") === "on", sensitive: fields.get("sensitive") === "on",
      }) });
      onUpdated(); setFeedback({ message: "Staff membership saved.", success: true });
    } catch (problem) { setFeedback({ message: (problem as Error).message, success: false }); }
    finally { setSaving(false); }
  }}>
    <h2>Staff membership</h2>
    <label>Account email<input name="email" type="email" required /></label>
    <label>Role<select value={role} onChange={event => setRole(event.target.value)}>
      <option value="officer">Officer</option><option value="worker">Field worker</option><option value="supervisor">Supervisor</option>
      <option value="department_head">Department head</option><option value="district_authority">Deputy Commissioner</option>
      <option value="state_authority">State authority</option>
    </select></label>
    {needsDepartment && <label>Department<select required value={department} onChange={event => setDepartment(event.target.value)}>
      <option value="">Select a department</option>{departments.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
    </select></label>}
    {!authority && <label>Division<select name="division" required={role !== "supervisor"} key={department}>
      <option value="">{role === "supervisor" ? "Entire department" : "Select a division"}</option>{departments.find(item => item.id === department)?.divisions.map(item =>
        <option key={item.id} value={item.id}>{item.name}</option>)}
    </select></label>}
    {role === "worker" && <label>Field supervisor email<input name="supervisor" type="email" /></label>}
    {authority && <label>Authority state or union territory<select required value={state} onChange={event => setState(event.target.value)}>
      <option value="">Select a state or union territory</option>{states.rows.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
    </select></label>}
    {districtRole && <label>Authority district<select name="district" required key={state}>
      <option value="">Select a district</option>{districts.rows.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
    </select></label>}
    {(states.error || districts.error) && <p role="alert" className="alert danger">{states.error || districts.error}</p>}
    <label className="check"><input type="checkbox" name="active" defaultChecked />Active membership</label>
    <label className="check"><input type="checkbox" name="sensitive" />Authorized for protected cases</label>
    <button className="primary" disabled={saving}>Save membership</button>
    {feedback && <p role={feedback.success ? "status" : "alert"} className={`alert ${feedback.success ? "success" : "danger"}`}>{feedback.message}</p>}
  </form>;
}

const policyLabels: Record<string, string> = {
  sla_hours: "Hours allowed for service resolution",
  acknowledgement_hours: "Hours allowed for acknowledgement",
  progress_hours: "Hours allowed between work updates",
  review_hours: "Hours allowed for higher review",
  reminder_fraction: "Reminder fraction of the SLA",
  risk_fraction: "Risk alert fraction of the SLA",
  level_2_hours: "Hours overdue before level two",
  level_3_hours: "Hours overdue before administrative intervention",
  rejection_threshold: "Rejections before supervisor review",
  verification_hours: "Hours before verification reminder",
};

function PolicyForm({ catalog }: { catalog: Catalog }) {
  const [selected, setSelected] = useState("");
  const [policy, setPolicy] = useState<Record<string, number | boolean>>();
  const [feedback, setFeedback] = useState<{ message: string; success: boolean }>();
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    if (!selected) return;
    const controller = new AbortController();
    void api<Record<string, number | boolean>>(`/admin/policies/${encodeURIComponent(selected)}`, { signal: controller.signal })
      .then(setPolicy).catch(problem => {
        if (!controller.signal.aborted) setFeedback({ message: (problem as Error).message, success: false });
      });
    return () => controller.abort();
  }, [selected]);

  return <form className="panel stack" onSubmit={async event => {
    event.preventDefault();
    setSaving(true); setFeedback(undefined);
    try {
      await api(`/admin/policies/${encodeURIComponent(selected)}`, { method: "PUT", body: JSON.stringify(policy) });
      setFeedback({ message: "Escalation policy saved for future grievances.", success: true });
    } catch (problem) { setFeedback({ message: (problem as Error).message, success: false }); }
    finally { setSaving(false); }
  }}>
    <h2>Escalation policy</h2>
    <label>Category<select value={selected} onChange={event => { setSelected(event.target.value); setPolicy(undefined); setFeedback(undefined); }}>
      <option value="">Select a category</option>{catalog.categories.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
    </select></label>
    {policy && Object.keys(policyLabels).map(key => <label key={key}>{policyLabels[key]}
      <input type="number" required min={key.includes("fraction") ? ".01" : "1"}
        step={key.includes("fraction") ? ".01" : "1"} max={key.includes("fraction") ? ".99" : undefined}
        value={Number(policy[key])} onChange={event => setPolicy({ ...policy, [key]: event.target.valueAsNumber })} />
    </label>)}
    {policy && <label className="check"><input type="checkbox" checked={policy.photo_required === true}
      onChange={event => setPolicy({ ...policy, photo_required: event.target.checked })} />
      Require a GPS camera photo for completion</label>}
    <button className="primary" disabled={saving || !policy}>Save escalation policy</button>
    {feedback && <p role={feedback.success ? "status" : "alert"} className={`alert ${feedback.success ? "success" : "danger"}`}>{feedback.message}</p>}
  </form>;
}

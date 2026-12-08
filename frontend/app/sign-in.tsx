"use client";

import { ArrowRight, ArrowUpRight, BellRing, Building2, ClipboardCheck, ClipboardList, HardHat, Landmark, MapPin, Search, ShieldCheck, UsersRound } from "lucide-react";
import Image from "next/image";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, type Actor, type Config, type DepartmentLink } from "./api-client";
import { useRegionOptions } from "./geography-picker";
import { grievanceReference, type WorkspaceRoute } from "./workspace-route";

export function Brand({ descriptor = false }: { descriptor?: boolean } = {}) {
  return <div className="brand"><span className="brand-icon"><Landmark size={23} strokeWidth={1.8} /></span>
    <span>CivicSetu <strong>AI</strong>{descriptor && <small>Public grievance services</small>}</span></div>;
}

const accounts = [
  { id: "officer", title: "Department officer", text: "Review and assign cases", icon: Building2 },
  { id: "worker", title: "Field worker", text: "Update assigned work", icon: HardHat },
  { id: "supervisor", title: "Supervisor", text: "Monitor SLA and escalations", icon: BellRing },
  { id: "admin", title: "Platform admin", text: "Manage the directory", icon: ShieldCheck },
  { id: "other_officer", title: "Electricity officer", text: "Review protected cases", icon: ClipboardCheck },
  { id: "power_worker", title: "Electricity worker", text: "Record protected case work", icon: HardHat },
  { id: "power_supervisor", title: "Electricity supervisor", text: "Monitor protected case SLA", icon: BellRing },
  { id: "neighbor", title: "Second citizen", text: "File a separate report", icon: UsersRound },
];

const reportSteps = [
  { title: "Describe the issue", text: "Tell us what happened and choose the incident location so the report can reach the right department.", icon: MapPin },
  { title: "Follow the response", text: "Use your grievance reference to see who is handling the issue, the deadline, and any escalation.", icon: ClipboardList },
  { title: "Verify the work", text: "Review the department’s response and proof. You can reopen the issue if it is still unresolved.", icon: ClipboardCheck },
];

type SignInSection = "report" | "department" | "track" | "staff";

export default function SignIn({ config, onLogin }: { config: Config; onLogin: (actor: Actor, entry?: WorkspaceRoute) => void }) {
  const [pending, setPending] = useState("");
  const signingIn = useRef(false);
  const [error, setError] = useState<{ message: string; section: SignInSection }>();
  const [entry, setEntry] = useState<WorkspaceRoute>();
  const [departments, setDepartments] = useState<DepartmentLink[]>([]);
  const [departmentError, setDepartmentError] = useState("");
  const [departmentAttempt, setDepartmentAttempt] = useState(0);
  const pilot = departments.filter(item => item.pilot_order != null).sort((a, b) => a.pilot_order! - b.pilot_order!);

  useEffect(() => {
    if (!config.demo) return;
    const controller = new AbortController();
    void api<DepartmentLink[]>("/demo/departments", { signal: controller.signal }).then(setDepartments).catch(problem => {
      if (!controller.signal.aborted) setDepartmentError((problem as Error).message);
    });
    return () => controller.abort();
  }, [config.demo, departmentAttempt]);

  function retryDepartments() { setDepartmentError(""); setDepartmentAttempt(previous => previous + 1); }

  async function signIn(account: string, path: string, section: SignInSection, start?: WorkspaceRoute,
    credentials?: { email: string; password: string }) {
    if (signingIn.current) return;
    signingIn.current = true;
    setPending(account);
    setError(undefined);
    try {
      const actor = await api<Actor>(path, { method: "POST", body: credentials ? JSON.stringify(credentials) : undefined });
      onLogin(actor, start);
    } catch (problem) {
      setError({ message: (problem as Error).message, section });
    } finally { signingIn.current = false; setPending(""); }
  }

  function demoSignIn(account: string, section: SignInSection, start: WorkspaceRoute) {
    void signIn(account, `/auth/demo/${account}`, section, start);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    void signIn("password", "/auth/login", "staff", entry,
      { email: String(fields.get("email")), password: String(fields.get("password")) });
  }

  function track(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const reference = grievanceReference(String(new FormData(event.currentTarget).get("reference")));
    if (!reference) {
      setError({ message: "Enter the grievance reference from your submission, beginning with GRV-.", section: "track" });
      return;
    }
    const destination: WorkspaceRoute = { tab: "grievances", reference };
    if (config.demo) demoSignIn("citizen", "track", destination);
    else {
      setEntry(destination);
      setError(undefined);
      document.getElementById("workspace-access")?.scrollIntoView();
      document.getElementById("signin-email")?.focus({ preventScroll: true });
    }
  }

  return <div className="portal">
    <a className="skip" href="#public-services">Skip to public services</a>
    <header className="portal-header">
      <div className="portal-wrap portal-header-inner">
        <Brand descriptor />
        <nav aria-label="Public navigation">
          <a className="portal-help" href="#how-it-works">How it works</a>
          <a className="secondary" href="#workspace-access" onClick={() => setEntry({ tab: "grievances" })}>Staff access <ArrowUpRight size={15} /></a>
        </nav>
      </div>
    </header>
    <main id="public-services">
      <section className="portal-hero">
        <div className="portal-wrap portal-hero-grid">
          <div className="portal-intro">
            {config.demo && <p className="portal-demo"><i /> Demonstration portal</p>}
            <h1>Report a civic issue</h1>
            <p className="portal-lead">Report problems with roads, water, waste collection, and other local services. Follow the response from the responsible department.</p>
            <div className="portal-actions">
              {config.demo ? <button className="primary" type="button" disabled={!!pending}
                onClick={() => demoSignIn("citizen", "report", { tab: "report" })}>Report an issue <ArrowRight size={18} /></button> :
                <a className="primary" href="#workspace-access" onClick={() => setEntry({ tab: "report" })}>Report an issue <ArrowRight size={18} /></a>}
              <a className="secondary" href="#track-grievance"><Search size={17} /> Track a grievance</a>
            </div>
            {pending === "citizen" && <p className="small muted" role="status">Opening the citizen portal…</p>}
            {error?.section === "report" && <p role="alert" className="alert danger">{error.message}</p>}
          </div>
          <div className="portal-photo">
            <Image src="/civic-street.png" alt="Field inspector discussing a road issue with a resident"
              fill sizes="(max-width: 720px) 100vw, (max-width: 1300px) 52vw, 660px" preload />
          </div>
        </div>
      </section>
      <div className="portal-wrap portal-services">
        <section className="portal-tracking" id="track-grievance" aria-labelledby="track-heading">
          <div className="portal-service-heading"><span className="account-icon"><Search size={20} /></span>
            <div><h2 id="track-heading">Track a grievance</h2><p>Use the reference from your submission.</p></div></div>
          <form className="portal-tracking-form" onSubmit={track}>
            <label htmlFor="tracking-reference">Grievance reference</label>
            <div><input id="tracking-reference" name="reference" placeholder="GRV-…" maxLength={56} required
              autoCapitalize="characters" autoComplete="off" spellCheck={false} />
            <button className="primary" disabled={!!pending}>Find grievance <ArrowRight size={16} /></button></div>
          </form>
          {error?.section === "track" && <p role="alert" className="alert danger">{error.message}</p>}
          {config.demo ? <button className="text-button" disabled={!!pending} onClick={() => demoSignIn("citizen", "track", { tab: "grievances" })}>
            View my grievances <ArrowRight size={15} /></button> :
            <a className="text-button" href="#workspace-access" onClick={() => setEntry({ tab: "grievances" })}>Sign in to view my grievances <ArrowRight size={15} /></a>}
        </section>
        {config.demo && <section className="portal-departments" aria-labelledby="services-heading">
          <div className="portal-service-heading"><span className="account-icon"><Building2 size={20} /></span>
            <div><h2 id="services-heading">Report by department</h2><p>Choose a service to start a report.</p></div></div>
          <div className="portal-department-links">
            {pilot.map(item => <button key={item.id} className="secondary" disabled={!!pending}
              onClick={() => demoSignIn("citizen", "department", { tab: "report", department: item.id })}>{item.name} <ArrowUpRight size={15} /></button>)}
          </div>
          {departmentError && <p role="alert" className="alert danger">{departmentError} <button type="button" className="text-button"
            onClick={retryDepartments}>Retry loading departments</button></p>}
          {!departments.length && !departmentError && <p role="status" className="muted small">Loading departments…</p>}
          {error?.section === "department" && <p role="alert" className="alert danger">{error.message}</p>}
        </section>}
      </div>
      <section className="portal-wrap portal-process" id="how-it-works">
        <h2>What happens after you report</h2>
        <div className="portal-steps">
          {reportSteps.map(({ title, text, icon: Icon }) => <article className="portal-step" key={title}>
            <span className="account-icon"><Icon size={20} strokeWidth={1.7} /></span>
            <div><h3>{title}</h3><p>{text}</p></div>
          </article>)}
        </div>
      </section>
      <section className="portal-access" id="workspace-access">
        <div className="portal-wrap portal-access-grid">
          <div className="stack">
            <span className="account-icon"><Building2 size={21} /></span>
            <h2>{config.demo ? "Staff workspaces" : "Sign in to CivicSetu"}</h2>
            <p className="muted">{config.demo
              ? "Choose your staff role and area to review cases, coordinate field work, or handle escalations."
              : "Use your account to view your grievances or enter your assigned department workspace."}</p>
          </div>
          <div className="portal-access-options">
            {entry?.reference && <p role="status" className="alert">Sign in to open {entry.reference}.</p>}
            {error?.section === "staff" && <p role="alert" className="alert danger">{error.message}</p>}
            {config.demo && <>
              <RegionalSignIn disabled={!!pending} busy={pending === "regional"} onOpen={path =>
                void signIn("regional", `/auth/demo/${path}`, "staff", { tab: "grievances" })}
                departments={departments} departmentError={departmentError} retryDepartments={retryDepartments} />
              <details className="portal-disclosure">
                <summary>Other demo accounts</summary>
                <div className="account-grid subpanel">
                  {accounts.map(({ id, title, text, icon: Icon }) =>
                    <button key={id} className="account" onClick={() => demoSignIn(id, "staff", { tab: "grievances" })} disabled={!!pending}>
                      <span className="account-icon"><Icon size={18} /></span>
                      <span><strong>{pending === id ? "Opening…" : title}</strong><small>{text}</small></span>
                      <ArrowRight className="account-arrow" size={16} />
                    </button>)}
                </div>
              </details>
            </>}
            <details className="portal-disclosure" open={config.demo ? undefined : true}>
              <summary>Sign in with email</summary>
              <form onSubmit={submit} className="stack subpanel">
                <label>Email<input id="signin-email" name="email" type="email" autoComplete="username" required /></label>
                <label>Password<input name="password" type="password" autoComplete="current-password" required minLength={8} /></label>
                <button className="primary" disabled={!!pending}>{pending ? "Signing in…" : "Sign in"}</button>
              </form>
            </details>
          </div>
        </div>
      </section>
    </main>
    <footer className="portal-wrap portal-footer">
      <Brand />{config.demo && <span>Simulated departments and case data</span>}
    </footer>
  </div>;
}

type RegionalSignInProps = { onOpen: (path: string) => void; departments: DepartmentLink[];
  departmentError: string; retryDepartments: () => void; disabled: boolean; busy: boolean };

function RegionalSignIn(props: RegionalSignInProps) {
  const [open, setOpen] = useState(false);
  return <details className="portal-disclosure state-signin" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Open a state department workspace</summary>
    {open && <RegionalAccountForm {...props} />}
  </details>;
}

function RegionalAccountForm({ onOpen, departments, departmentError, retryDepartments, disabled, busy }: RegionalSignInProps) {
  const states = useRegionOptions(null);
  const [state, setState] = useState("");
  const [district, setDistrict] = useState("");
  const [department, setDepartment] = useState("");
  const [role, setRole] = useState("officer");
  const districtRole = role === "district_authority";
  const oversight = districtRole || role === "state_authority";
  const departmentsForRole = departments.filter(item => role !== "department_head" || item.pilot_order != null);
  const districts = useRegionOptions(districtRole && state ? state : undefined);
  const ready = state && (districtRole ? district : oversight || departmentsForRole.some(item => item.id === department));
  return <form className="stack subpanel" onSubmit={event => {
    event.preventDefault();
    if (!ready || disabled) return;
    const path = oversight ? ["oversight", districtRole ? district : state, role] : ["region", state, department, role];
    onOpen(path.map(encodeURIComponent).join("/"));
  }}>
    <label>Staff role<select value={role} onChange={event => setRole(event.target.value)}>
      <option value="officer">Department officer</option><option value="worker">Field worker</option><option value="supervisor">Supervisor</option>
      <option value="department_head">Department head</option><option value="district_authority">Deputy Commissioner</option>
      <option value="state_authority">State authority</option>
    </select></label>
    <label>Staff state or union territory<select value={state} required disabled={states.loading} onChange={event => { setState(event.target.value); setDistrict(""); }}>
      <option value="">{states.loading ? "Loading…" : "Select state or union territory"}</option>
      {states.rows.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
    </select></label>
    {!oversight && <label>Staff department<select value={department} required disabled={!departments.length} onChange={event => setDepartment(event.target.value)}>
      <option value="">{!departments.length && !departmentError ? "Loading departments…" : "Select a department"}</option>
      {departmentsForRole.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
    </select></label>}
    {districtRole && <label>Staff district<select value={district} required disabled={!state || districts.loading} onChange={event => setDistrict(event.target.value)}>
      <option value="">{districts.loading ? "Loading…" : "Select a district"}</option>
      {districts.rows.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
    </select></label>}
    <button className="primary" disabled={disabled || !ready}>{busy ? "Opening…" : "Open workspace"} <ArrowRight size={17} /></button>
    {states.error && <p className="alert danger" role="alert">{states.error} <button type="button" className="text-button" onClick={states.retry}>Retry loading states</button></p>}
    {districts.error && <p className="alert danger" role="alert">{districts.error} <button type="button" className="text-button" onClick={districts.retry}>Retry loading districts</button></p>}
    {!oversight && departmentError && <p className="alert danger" role="alert">{departmentError} <button type="button" className="text-button" onClick={retryDepartments}>Retry loading departments</button></p>}
  </form>;
}

"use client";

import { ArrowRight, ArrowUpRight, BellRing, Building2, ChevronDown, ClipboardCheck, ClipboardList, Droplets, HardHat,
  HeartPulse, Landmark, MapPin, Route, Search, ShieldCheck, Trash2, UsersRound } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, type Actor, type Config, type DepartmentLink, type Role } from "./api-client";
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
  { title: "Report and confirm", text: "Describe the issue, choose its location, and review the draft before submitting.", icon: MapPin },
  { title: "Track the response", text: "Use your reference to see the department, deadline, and next step. Sensitive reports go to an authorized reviewer.", icon: ClipboardList },
  { title: "Review the work", text: "Check the completion response and any GPS evidence. Accept the result or ask the department to do more work.", icon: ClipboardCheck },
  { title: "Request higher review", text: "Report inaction or appeal a resolution from your grievance page. Follow the review and its decision there.", icon: ShieldCheck },
];

const featuredServices = [
  { icon: Droplets, description: "Pipeline leaks, water quality, and supply interruptions", tone: "water" },
  { icon: Trash2, description: "Missed waste collection, dumping, and blocked drains", tone: "sanitation" },
  { icon: HeartPulse, description: "Public health centre facilities and sanitation concerns", tone: "health" },
  { icon: Route, description: "Potholes, damaged roads, and broken footpaths", tone: "roads" },
];

const citizenQuestions = [
  { question: "What should I include in a report?", answer: "Describe what happened and who is affected. Choose the incident location and include a nearby landmark or facility so the department can find the site." },
  { question: "What if I lose my tracking reference?", answer: "Sign in to the account that filed the report. Open My grievances to find its reference and latest status." },
  { question: "How do I provide photo evidence?", answer: "Use the in-app camera and grant camera and precise-location access. When a photo is required, the case shows who needs to capture it and at which stage." },
  { question: "What if the work is delayed or incomplete?", answer: "Open the grievance and look under Higher-authority review to report lack of action. When asked to verify completed work, you can reject it with a reason to request corrective work." },
];

type SignInSection = "report" | "department" | "track" | "staff";
type StaffRole = Exclude<Role, "citizen" | "admin">;
export type StaffWorkspaceHint = { state: string; district?: string; department?: string; role?: StaffRole };

export default function SignIn({ config, requestedCase, staffHint, returningToStaff, onLogin }: { config: Config; requestedCase?: string;
  staffHint?: StaffWorkspaceHint; returningToStaff?: boolean;
  onLogin: (actor: Actor, entry?: WorkspaceRoute) => void }) {
  const [pending, setPending] = useState("");
  const signingIn = useRef(false);
  const [error, setError] = useState<{ message: string; section: SignInSection }>();
  const [entry, setEntry] = useState<WorkspaceRoute | undefined>(() => requestedCase ? { tab: "grievances", reference: requestedCase } : undefined);
  const [departments, setDepartments] = useState<DepartmentLink[]>([]);
  const [departmentError, setDepartmentError] = useState("");
  const [departmentAttempt, setDepartmentAttempt] = useState(0);
  const pilot = departments.filter(item => item.pilot_order != null).sort((a, b) => a.pilot_order! - b.pilot_order!);
  const staffDestination: WorkspaceRoute = { tab: "grievances", reference: entry?.reference };

  useEffect(() => {
    if (returningToStaff) document.getElementById("workspace-access")?.scrollIntoView();
  }, [returningToStaff]);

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
    <header className="portal-header" id="portal-top">
      <div className="portal-wrap portal-header-inner">
        <Brand descriptor />
        <nav aria-label="Public navigation">
          {config.demo && <a className="portal-help" href="#report-departments">Departments</a>}
          <a className="portal-help" href="#how-it-works">How it works</a>
          <a className="portal-help" href="#citizen-help">Help</a>
        </nav>
        <a className="secondary portal-staff-link" href="#workspace-access" onClick={() => setEntry(staffDestination)}>Staff access <ArrowUpRight size={15} /></a>
      </div>
    </header>
    <main id="public-services">
      <section className="portal-hero">
        <div className="portal-wrap portal-hero-grid">
          <div className="portal-intro">
            {config.demo && <p className="portal-demo"><i /> Demonstration portal</p>}
            <h1>Report a <span>civic issue</span></h1>
            <p className="portal-lead">Tell us what needs attention in your area. Track the department’s response and check the work before your case closes.</p>
            <div className="portal-actions">
              {config.demo ? <button className="primary" type="button" disabled={!!pending}
                onClick={() => demoSignIn("citizen", "report", { tab: "report" })}>Report an issue <ArrowRight size={18} /></button> :
                <a className="primary" href="#workspace-access" onClick={() => setEntry({ tab: "report" })}>Report an issue <ArrowRight size={18} /></a>}
              <a className="secondary" href="#track-grievance"><Search size={17} /> Track a grievance</a>
              {!config.demo && <Link className="secondary" href="/demo"><UsersRound size={17} /> Try demo</Link>}
            </div>
            {pending === "citizen" && <p className="small muted" role="status">Opening the citizen portal…</p>}
            {error?.section === "report" && <p role="alert" className="alert danger">{error.message}</p>}
          </div>
          <figure className="portal-photo">
            <Image src="/civic-street-hero.webp" alt="Field inspectors discussing a damaged road with a resident"
              fill sizes="(max-width: 760px) 92vw, (max-width: 1400px) 46vw, 640px" preload />
            <figcaption><span className="portal-photo-icon"><MapPin size={17} /></span>
              <span>Field inspection <small>Illustrative image</small></span></figcaption>
          </figure>
        </div>
      </section>
      <div className="portal-wrap portal-services">
        <section className="portal-tracking" id="track-grievance" aria-labelledby="track-heading">
          <div className="portal-tracking-title"><span className="account-icon"><Search size={23} /></span>
            <div><h2 id="track-heading">Track a grievance</h2><p>Use the reference from your submission.</p></div></div>
          <form className="portal-tracking-form" onSubmit={track}>
            <label htmlFor="tracking-reference">Grievance reference</label>
            <div><input id="tracking-reference" name="reference" placeholder="GRV-…" maxLength={56} required
              autoCapitalize="characters" autoComplete="off" spellCheck={false} />
            <button className="primary" disabled={!!pending}>Find grievance <ArrowRight size={16} /></button></div>
          </form>
          {config.demo ? <button className="text-button" disabled={!!pending} onClick={() => demoSignIn("citizen", "track", { tab: "grievances" })}>
            View my grievances <ArrowRight size={15} /></button> :
            <a className="text-button" href="#workspace-access" onClick={() => setEntry({ tab: "grievances" })}>Sign in to view my grievances <ArrowRight size={15} /></a>}
          {error?.section === "track" && <p role="alert" className="alert danger">{error.message}</p>}
        </section>
        {config.demo && <section className="portal-departments" id="report-departments" aria-labelledby="services-heading">
          <div className="portal-section-heading">
            <div><h2 id="services-heading">Report by department</h2><p>Choose a service to start with its reporting form.</p></div>
            {departments.length > 0 && <button className="secondary" type="button" disabled={!!pending}
              onClick={() => demoSignIn("citizen", "department", { tab: "departments" })}>
              Browse all {departments.length} departments <ArrowRight size={15} />
            </button>}
          </div>
          <div className="portal-department-links">
            {pilot.map(item => {
              const { icon: Icon, description, tone } = featuredServices[item.pilot_order ?? -1] ??
                { icon: Building2, description: "Open the reporting form for this department", tone: "roads" };
              return <button type="button" key={item.id} className="portal-department-card" data-tone={tone} disabled={!!pending}
                aria-labelledby={`featured-${item.id}`} aria-describedby={`service-${item.id}`}
                onClick={() => demoSignIn("citizen", "department", { tab: "report", department: item.id })}>
                <span className="portal-department-icon"><Icon size={24} strokeWidth={1.8} /></span>
                <ArrowUpRight size={17} className="portal-department-arrow" />
                <strong id={`featured-${item.id}`}>{item.name}</strong>
                <span className="portal-department-description" id={`service-${item.id}`}>{description}</span>
              </button>;
            })}
          </div>
          {departmentError && <p role="alert" className="alert danger">{departmentError} <button type="button" className="text-button"
            onClick={retryDepartments}>Retry loading departments</button></p>}
          {!departments.length && !departmentError && <p role="status" className="muted small">Loading departments…</p>}
          {error?.section === "department" && <p role="alert" className="alert danger">{error.message}</p>}
        </section>}
      </div>
      <section className="portal-process" id="how-it-works" aria-labelledby="process-heading">
        <div className="portal-wrap">
          <div className="portal-section-heading"><h2 id="process-heading">How the grievance process works</h2></div>
          <ol className="portal-steps">
            {reportSteps.map(({ title, text, icon: Icon }) => <li className="portal-step" key={title}>
              <span className="account-icon"><Icon size={22} strokeWidth={1.7} /></span>
              <div><h3>{title}</h3><p>{text}</p></div>
            </li>)}
          </ol>
        </div>
      </section>
      <section className="portal-wrap portal-faq" id="citizen-help" aria-labelledby="help-heading">
        <div className="portal-section-heading"><h2 id="help-heading">Help with your grievance</h2></div>
        <div className="portal-questions">
          {citizenQuestions.map(({ question, answer }) => <details className="portal-disclosure" key={question}>
            <summary>{question}<ChevronDown size={19} aria-hidden="true" /></summary>
            <p>{answer}</p>
          </details>)}
        </div>
      </section>
      <section className="portal-access" id="workspace-access">
        <div className="portal-wrap portal-access-grid">
          <div className="stack">
            <span className="account-icon"><Building2 size={21} /></span>
            <h2>{config.demo ? "Staff workspaces" : "Sign in to CivicSetu"}</h2>
            <p className="muted">{config.demo
              ? "For a regional report, choose the role, state, and department shown on the case. District oversight uses the incident district."
              : "Use your account to view your grievances or enter your assigned department workspace."}</p>
          </div>
          <div className="portal-access-options">
            {entry?.reference && <p role="status" className="alert">Sign in with an account that can open {entry.reference}.</p>}
            {error?.section === "staff" && <p role="alert" className="alert danger">{error.message}</p>}
            {config.demo && <>
              <RegionalSignIn disabled={!!pending} busy={pending === "regional"} onOpen={path =>
                void signIn("regional", `/auth/demo/${path}`, "staff", staffDestination)}
                departments={departments} departmentError={departmentError} retryDepartments={retryDepartments}
                hint={staffHint} initiallyOpen={returningToStaff} />
              {entry?.reference && <button className="text-button" disabled={!!pending}
                onClick={() => demoSignIn("citizen", "staff", staffDestination)}>Open as demo citizen</button>}
              <details className="portal-disclosure">
                <summary>Other demo accounts</summary>
                <p className="small muted subpanel">Platform admin sees the full organization queue. The named department accounts below cover the legacy Nanded division.</p>
                <div className="account-grid subpanel">
                  {accounts.map(({ id, title, text, icon: Icon }) =>
                    <button key={id} className="account" onClick={() => demoSignIn(id, "staff", staffDestination)} disabled={!!pending}>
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
      <Brand />
      {config.demo && <span>Simulated departments and case data</span>}
      <a className="text-button" href="#portal-top">Back to top</a>
    </footer>
  </div>;
}

type RegionalSignInProps = { onOpen: (path: string) => void; departments: DepartmentLink[];
  departmentError: string; retryDepartments: () => void; disabled: boolean; busy: boolean;
  hint?: StaffWorkspaceHint; initiallyOpen?: boolean };

function RegionalSignIn(props: RegionalSignInProps) {
  const [open, setOpen] = useState(props.initiallyOpen ?? false);
  return <details className="portal-disclosure state-signin" open={open} onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Open a state department workspace</summary>
    {open && <RegionalAccountForm {...props} />}
  </details>;
}

function RegionalAccountForm({ onOpen, departments, departmentError, retryDepartments, disabled, busy, hint }: RegionalSignInProps) {
  const states = useRegionOptions(null);
  const [state, setState] = useState(hint?.state ?? "");
  const [district, setDistrict] = useState(hint?.district ?? "");
  const [department, setDepartment] = useState(hint?.department ?? "");
  const [role, setRole] = useState(hint?.role ?? "officer");
  const districtRole = role === "district_authority";
  const oversight = districtRole || role === "state_authority";
  const canUseLegacy = !oversight && role !== "department_head";
  const departmentsForRole = departments.filter(item => role !== "department_head" || item.pilot_order != null);
  const districts = useRegionOptions(districtRole && state ? state : undefined);
  const ready = state && (districtRole ? district : oversight || departmentsForRole.some(item => item.id === department));
  return <form className="stack subpanel" onSubmit={event => {
    event.preventDefault();
    if (!ready || disabled) return;
    const path = oversight ? ["oversight", districtRole ? district : state, role]
      : state === "legacy" ? ["legacy", department, role] : ["region", state, department, role];
    onOpen(path.map(encodeURIComponent).join("/"));
  }}>
    <label>Staff role<select value={role} onChange={event => {
      setRole(event.target.value as StaffRole);
      if (state === "legacy" && !["officer", "worker", "supervisor"].includes(event.target.value)) setState("");
    }}>
      <option value="officer">Department officer</option><option value="worker">Field worker</option><option value="supervisor">Supervisor</option>
      <option value="department_head">Department head</option><option value="district_authority">Deputy Commissioner</option>
      <option value="state_authority">State authority</option>
    </select></label>
    <label>Staff state or union territory<select value={state} required disabled={states.loading} onChange={event => { setState(event.target.value); setDistrict(""); }}>
      <option value="">{states.loading ? "Loading…" : "Select state or union territory"}</option>
      {states.rows.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      {canUseLegacy && <option value="legacy">Legacy demo division</option>}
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

"use client";

import { ArrowRight, Building2, Check, ClipboardCheck, HardHat, UsersRound } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Brand } from "../sign-in";

const accounts = {
  citizen: { name: "Citizen", description: "File a report and verify the result", icon: UsersRound },
  officer: { name: "Department officer", description: "Review and assign the grievance", icon: Building2 },
  supervisor: { name: "Supervisor", description: "Record sample evidence and verify work", icon: ClipboardCheck },
  worker: { name: "Field worker", description: "Start the repair and report completion", icon: HardHat },
};

type DemoRole = keyof typeof accounts;
type DemoSession = { role: DemoRole | null; completed: number };

const steps = [
  { role: "citizen", action: "Submit sample grievance", status: "Awaiting routing review", event: "Citizen submitted and confirmed the pothole report." },
  { role: "officer", action: "Approve route and assign team", status: "Assigned to Public Works", event: "The officer routed the case to Public Works and assigned a supervisor and field worker." },
  { role: "supervisor", action: "Record sample before photo", status: "Ready for field work", event: "The supervisor recorded simulated GPS before evidence." },
  { role: "worker", action: "Start repair", status: "Work in progress", event: "The field worker started the pothole repair." },
  { role: "worker", action: "Report repair completed", status: "Awaiting supervisor inspection", event: "The field worker reported that the pothole had been filled and the lane reopened." },
  { role: "supervisor", action: "Record sample after photo and verify", status: "Awaiting citizen verification", event: "The supervisor recorded simulated GPS after evidence and verified the repair." },
  { role: "citizen", action: "Accept repair and close case", status: "Closed", event: "The citizen accepted the repair and closed the grievance." },
] satisfies { role: DemoRole; action: string; status: string; event: string }[];

const initialSession: DemoSession = { role: null, completed: 0 };
const storageKey = "civicsetu-walkthrough-v1";

export default function DemoPage() {
  const [session, setSession] = useState(initialSession);

  useEffect(() => {
    try {
      const stored = sessionStorage.getItem(storageKey);
      if (!stored) return;
      const saved = JSON.parse(stored) as Partial<DemoSession> | null;
      if (saved && typeof saved.completed === "number" && Number.isInteger(saved.completed) &&
        saved.completed >= 0 && saved.completed <= steps.length &&
        (saved.role === null || typeof saved.role === "string" && Object.hasOwn(accounts, saved.role))) {
        setSession({ role: saved.role, completed: saved.completed });
      }
    } catch {
      // The walkthrough also works in a browser with storage disabled.
    }
  }, []);

  function update(next: DemoSession) {
    setSession(next);
    try {
      sessionStorage.setItem(storageKey, JSON.stringify(next));
    } catch {
      // Retain in-page progress if session storage is unavailable.
    }
  }

  const next = steps[session.completed];
  const latest = steps[session.completed - 1];

  return <div className="portal">
    <header className="portal-header">
      <div className="portal-wrap portal-header-inner">
        <Brand descriptor />
        <Link className="secondary portal-staff-link" href="/">Live portal</Link>
      </div>
    </header>
    <main className="portal-wrap demo-workspace">
      <header className="page-title">
        <div>
          <h1>Demo sign-in</h1>
          <p>Choose a role and take a sample grievance from reporting through verified closure. Progress stays in this browser tab.</p>
        </div>
        {session.completed > 0 && <button className="secondary" onClick={() => update(initialSession)}>Restart demo</button>}
      </header>
      <section className="panel stack" aria-labelledby="demo-accounts">
        <h2 id="demo-accounts">Choose a demo account</h2>
        <div className="account-grid">
          {(Object.entries(accounts) as [DemoRole, typeof accounts[DemoRole]][]).map(([role, { name, description, icon: Icon }]) =>
            <button key={role} type="button" className="account" aria-pressed={session.role === role}
              onClick={() => update({ ...session, role })}>
              <span className="account-icon"><Icon size={18} /></span>
              <span><strong>{name}</strong><small>{description}</small></span>
              {session.role === role ? <Check className="account-arrow" size={16} /> : <ArrowRight className="account-arrow" size={16} />}
            </button>)}
        </div>
      </section>
      <div className="demo-case-grid">
        <section className="panel stack" aria-labelledby="demo-grievance">
          <div>
            <p className="small muted">Sample grievance · GRV-DEMO-0001</p>
            <h2 id="demo-grievance">Pothole near a school entrance</h2>
          </div>
          <p>Davangere, Karnataka · Public Works Department</p>
          <p className="muted">A pothole beside a school entrance is forcing vehicles into the oncoming lane.</p>
          <p className={`alert ${next ? "demo-status" : "success"}`} role="status"><strong>Status</strong> {latest?.status ?? "Draft"}
            {next && <> · Next action for {accounts[next.role].name.toLowerCase()}</>}</p>
          {session.role && <p className="small muted">Viewing as {accounts[session.role].name.toLowerCase()}</p>}
          {next && session.role === next.role &&
            <button className="primary demo-action" onClick={() => update({ ...session, completed: session.completed + 1 })}>
              {next.action} <ArrowRight size={17} />
            </button>}
        </section>
        <section className="panel stack" aria-labelledby="demo-history">
          <h2 id="demo-history">Case timeline</h2>
          {session.completed ? <ol className="demo-timeline">
            {steps.slice(0, session.completed).map(step => <li key={step.action}>{step.event}</li>)}
          </ol> : <p className="muted">The timeline starts when the citizen submits the sample report.</p>}
        </section>
      </div>
    </main>
  </div>;
}

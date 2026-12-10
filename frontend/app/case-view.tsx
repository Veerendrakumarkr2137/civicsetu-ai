"use client";

import { ArrowLeft, Camera, Check, CheckCircle2, Clock3, Copy, FileSearch, GitMerge, History, MapPin, ShieldCheck } from "lucide-react";
import { useEffect, useId, useState } from "react";
import { geographyLabel } from "./geography-picker";
import { api, date, impacts, label, priorities, type Actor, type CaseDetail, type Catalog } from "./api-client";
import CameraProof, { attachPhoto, type CapturedPhoto } from "./camera-proof";
import HigherReviewPanel from "./higher-review";

export function Status({ value }: { value: string }) {
  const tint = ["CLOSED", "ACCEPTED"].includes(value) ? "teal" :
    ["HUMAN_REVIEW_REQUIRED", "AWAITING_CITIZEN_VERIFICATION", "AWAITING_SUPERVISOR_VERIFICATION", "CORRECTIVE_ACTION", "AT_RISK"].includes(value) ? "amber" :
      value === "BREACHED" ? "red" : "blue";
  return <span className={`status ${tint}`}><i />{label(value)}</span>;
}

export function Priority({ value }: { value: number }) {
  return <span className={`status ${["red", "amber", "blue", "teal"][value]}`}>{priorities[value]}</span>;
}

const stages = ["Submitted", "Department review", "Field work", "Citizen verification", "Closed"];
const stageByStatus: Record<string, number> = {
  SUBMITTED: 0, UNDER_ANALYSIS: 0, HUMAN_REVIEW_REQUIRED: 1, ASSIGNED: 1,
  IN_PROGRESS: 2, CORRECTIVE_ACTION: 2, WORK_COMPLETED: 3, AWAITING_CITIZEN_VERIFICATION: 3,
  ACCEPTED: 3, CLOSED: 4,
};
const factLabels: Record<string, string> = {
  anchor: "Landmark or facility", segment: "Affected road section", incident_time: "Incident time", asset: "Asset identifier",
};

function nextStep(record: CaseDetail, actor: Actor, beforePhoto: boolean) {
  if (record.status === "HUMAN_REVIEW_REQUIRED") return "An authorized officer checks the report and approves its route.";
  if (record.assignment_needs_staff) return "Assignment is on hold until an eligible worker and supervisor are available.";
  if (["ASSIGNED", "CORRECTIVE_ACTION"].includes(record.status)) {
    if (!record.work_order?.worker) return "The department assigns a field worker.";
    if (record.supervised && !beforePhoto) return "The assigned supervisor captures the GPS before photo.";
    return "The assigned field worker starts work and records progress.";
  }
  if (record.status === "IN_PROGRESS") return record.supervised ? "The assigned worker sends completed work to the supervisor for inspection."
    : "The assigned worker records the completion evidence and submits it for verification.";
  if (record.status === "AWAITING_SUPERVISOR_VERIFICATION") return "The assigned supervisor captures the GPS after photo, then verifies or returns the work.";
  if (record.status === "AWAITING_CITIZEN_VERIFICATION") return actor.role === "citizen"
    ? "Review the completion evidence and accept the work or explain what is still unresolved."
    : "The citizen reviews the completion evidence and confirms whether the issue is resolved.";
  if (record.status === "ACCEPTED") return "An authorized officer records the closure decision after citizen acceptance.";
  if (record.status === "CLOSED") return "This grievance is closed. Its decisions and evidence remain available below.";
  return "Track the department’s response here.";
}

function GrievanceProgress({ status, supervised }: { status: string; supervised: boolean }) {
  const base = stageByStatus[status] ?? 0;
  const active = status === "AWAITING_SUPERVISOR_VERIFICATION" ? 3 : base + Number(supervised && base >= 3);
  const steps = supervised ? [...stages.slice(0, 3), "Supervisor verification", ...stages.slice(3)] : stages;
  return <ol aria-label="Grievance progress" className="case-progress" data-supervised={supervised}>
    {steps.map((name, index) => <li key={name} aria-current={active === index ? "step" : undefined}
      data-completed={index < active || status === "CLOSED"}>
      <span className="progress-indicator" aria-hidden="true">
        {index < active || status === "CLOSED" ? <Check size={13} strokeWidth={2.5} /> : <i />}
      </span>
      <span>{name}</span>
    </li>)}
  </ol>;
}

const evidenceLabels: Record<string, string> = { SITE_BEFORE: "Supervisor before", SITE_AFTER: "Supervisor after" };

type ReceivingRoute = { category: string; officers: { id: string; name: string }[]; blocked: string | null };

function RoutingOfficers({ identifier, category, transfer, selected, onChange, onResult }: {
  identifier: string; category: string; transfer?: boolean; selected: string; onChange: (id: string) => void;
  onResult: (result: ReceivingRoute) => void;
}) {
  const [result, setResult] = useState<ReceivingRoute>();
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const params = new URLSearchParams({ category, transfer: String(!!transfer), readiness: "true" });
    void api<Omit<ReceivingRoute, "category">>(`/cases/${identifier}/routing-officers?${params}`, { signal: controller.signal })
      .then(data => {
        if (controller.signal.aborted) return;
        const next = { ...data, category }; setResult(next); onResult(next);
      }).catch(problem => { if (!controller.signal.aborted) setError((problem as Error).message); });
    return () => controller.abort();
  }, [identifier, category, transfer, onResult, attempt]);
  if (error) return <p role="alert" className="small error-text">{error} <button type="button" className="link-button"
    onClick={() => { setError(""); setAttempt(value => value + 1); }}>Retry receiving officer lookup</button></p>;
  if (!result) return <p role="status" className="small muted">Checking eligible officers…</p>;
  if (result.blocked) return <p className="alert warning">{result.blocked}</p>;
  const options = result.officers;
  if (!options.length) return <p className="small muted">The receiving division uses automatic field-team assignment.</p>;
  return <label>Receiving officer<select value={selected} onChange={event => onChange(event.target.value)}>
    <option value="">{options.length === 1 ? options[0].name : "Select an officer"}</option>
    {options.length > 1 && options.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
  </select></label>;
}

function formatFact(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (Array.isArray(value)) return value.map(formatFact).join(", ");
  if (typeof value === "object") return Object.entries(value).map(([key, item]) => `${label(key)}: ${formatFact(item)}`).join(" · ");
  if (typeof value === "boolean") return value ? "Yes" : "No";
  return String(value);
}

function Deadline({ value }: { value: string }) {
  const [stamp, setStamp] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setStamp(Date.now()), 60_000);
    return () => clearInterval(timer);
  }, []);
  const minutes = Math.round((new Date(value).getTime() - stamp) / 60_000);
  const elapsed = Math.abs(minutes);
  const duration = elapsed >= 60 ? `${Math.floor(elapsed / 60)} h ${elapsed % 60} min` : `${elapsed} min`;
  return <p className={minutes < 0 ? "small error-text" : "small muted"}>
    {minutes === 0 ? "Deadline due now" : minutes < 0 ? `${duration} past deadline` : `${duration} remaining`}
  </p>;
}

export default function CaseView({ record, actor, catalog, onBack, onChanged, onSwitchWorkspace }: {
  record: CaseDetail; actor: Actor; catalog: Catalog; onBack: () => void; onChanged: (data: CaseDetail) => void;
  onSwitchWorkspace?: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [worker, setWorker] = useState("");
  const [route, setRoute] = useState(record.status === "HUMAN_REVIEW_REQUIRED" ? record.category_id ?? "" : "");
  const [routeOfficer, setRouteOfficer] = useState("");
  const [routeResult, setRouteResult] = useState<ReceivingRoute>();
  const [incidentCandidate, setIncidentCandidate] = useState("");
  const [newReference, setNewReference] = useState("");
  const [priority, setPriority] = useState<number>();
  const [priorityNote, setPriorityNote] = useState("");
  const [transferCategory, setTransferCategory] = useState("");
  const [transferOfficer, setTransferOfficer] = useState("");
  const [transferResult, setTransferResult] = useState<ReceivingRoute>();
  const [transferNote, setTransferNote] = useState("");
  const [copied, setCopied] = useState(false);
  const noteHelp = useId();
  const staff = actor.role === "officer" || actor.role === "supervisor";
  const reviewer = staff || actor.role === "admin";
  const assignedSupervisor = actor.role === "supervisor" && !record.assignment_needs_staff && record.work_order?.supervisor === actor.id;
  const waitingForInspection = record.status === "AWAITING_SUPERVISOR_VERIFICATION";
  const supervisorVerifying = assignedSupervisor && waitingForInspection;
  const hasSitePhoto = (kind: string) => record.evidence.some(item =>
    item.captured_at && item.kind === kind && item.cycle === record.rejections);
  const assignable = !record.supervised && reviewer && ["ASSIGNED", "CORRECTIVE_ACTION"].includes(record.status) &&
    (!record.work_order || record.work_order.status === "UNASSIGNED");
  const verifying = actor.role === "citizen" && record.status === "AWAITING_CITIZEN_VERIFICATION";
  const active = actor.role === "worker" && !record.assignment_needs_staff && record.status === "IN_PROGRESS";
  const startable = actor.role === "worker" && !record.assignment_needs_staff && record.work_order?.status === "ASSIGNED";
  const review = reviewer && record.status === "HUMAN_REVIEW_REQUIRED";
  const close = staff && record.status === "ACCEPTED";
  const canAcknowledge = staff && !record.acknowledged_at && (!record.supervised || assignedSupervisor || review) &&
    ["ASSIGNED", "CORRECTIVE_ACTION", "HUMAN_REVIEW_REQUIRED", "IN_PROGRESS"].includes(record.status);
  const transfer = actor.role === "admin" && ["ASSIGNED", "CORRECTIVE_ACTION", "HUMAN_REVIEW_REQUIRED"].includes(record.status) &&
    (!record.work_order || ["ASSIGNED", "UNASSIGNED"].includes(record.work_order.status));
  const needsPhoto = active && !record.supervised && !record.identity_hidden && record.policy.photo_required === true &&
    !record.evidence.some(item => item.captured_at && item.kind === "AFTER" && item.cycle === record.rejections);
  const canAddBefore = actor.role === "citizen" && ["ASSIGNED", "HUMAN_REVIEW_REQUIRED", "IN_PROGRESS"].includes(record.status);
  const canDisputePhoto = actor.role === "citizen" && ["AWAITING_CITIZEN_VERIFICATION", "CORRECTIVE_ACTION"].includes(record.status);
  const evidenceKind = assignedSupervisor && ["ASSIGNED", "CORRECTIVE_ACTION"].includes(record.status) ? "SITE_BEFORE"
    : supervisorVerifying ? "SITE_AFTER" : active && !record.supervised && !record.identity_hidden ? "AFTER"
      : canAddBefore ? "BEFORE" : canDisputePhoto ? "DISPUTE" : null;
  const waitingForBefore = startable && record.supervised && !hasSitePhoto("SITE_BEFORE");
  const canRoute = !!routeResult && routeResult.category === route && !routeResult.blocked &&
    (routeResult.officers.length < 2 || !!routeOfficer);
  const canTransfer = !!transferResult && transferResult.category === transferCategory && !transferResult.blocked &&
    (transferResult.officers.length < 2 || !!transferOfficer);
  const showActions = assignable || verifying || active || startable || review || close || canAcknowledge || supervisorVerifying;
  const base = `/cases/${record.id}`;

  async function mutate(path: string, body: FormData | object, clear = true) {
    setBusy(true); setError("");
    try {
      onChanged(await api<CaseDetail>(`${base}${path}`, { method: "POST", body: body instanceof FormData ? body : JSON.stringify(body) }));
      if (clear) setNote("");
      return true;
    } catch (problem) { setError((problem as Error).message); return false; }
    finally { setBusy(false); }
  }

  function savePhoto(proof: CapturedPhoto) {
    const body = new FormData();
    attachPhoto(body, proof);
    return mutate(`/evidence/${evidenceKind}`, body, false);
  }

  function action(name: string) { void mutate("/actions", { action: name, note, worker: worker || null }); }

  return <div className="case-layout">
    <div className="control-row case-tools"><button className="text-button backlink" onClick={onBack}><ArrowLeft size={17} /> Back to grievances</button>
      {onSwitchWorkspace && <button className="text-button" onClick={onSwitchWorkspace}>Switch demo workspace</button>}</div>
    <header className="page-title case-title">
      <div><div className="reference">{record.reference}</div><h1>{record.category ?? "Grievance under review"}</h1>
        <p><MapPin size={16} /> {geographyLabel(record.geography, record.location)}{record.department ? ` · ${record.department}` : ""}</p></div>
      <div className="control-row"><Priority value={record.priority} /><Status value={record.status} /></div>
    </header>
    {error && <p className="alert danger" role="alert">{error}</p>}
    <GrievanceProgress status={record.status} supervised={record.supervised} />
    {record.first_route && <section className="panel case-receipt" aria-label="Tracking receipt">
      <dl className="data-pairs split">
        <div><dt>Tracking reference</dt><dd><code>{record.reference}</code></dd></div>
        <div><dt>First received by</dt><dd>{record.first_route.queue}{record.first_route.department ? ` · ${record.first_route.department}` : ""}</dd></div>
        <div><dt>Current department</dt><dd>{record.department ?? "Awaiting routing review"}</dd></div>
        <div><dt>Received</dt><dd>{date(record.first_route.received_at)}</dd></div>
      </dl>
      <button className="secondary" onClick={async () => {
        try { await navigator.clipboard.writeText(record.reference); setCopied(true); }
        catch { setError("Select the tracking reference above to copy it."); }
      }}><Copy size={15} /> {copied ? "Reference copied" : "Copy reference"}</button>
    </section>}
    <p className={`alert ${record.assignment_needs_staff ? "warning" : "workflow-next"}`}><strong>Next step </strong>
      {nextStep(record, actor, hasSitePhoto("SITE_BEFORE"))}</p>
    <div className="case-columns">
      <div className="stack">
        <section className="panel stack">
          <div className="panel-heading"><FileSearch size={20} /><h2>Issue and routing</h2></div>
          {record.description ? <p className="preserve">{record.description}</p> :
            <p className="alert warning"><ShieldCheck size={18} /> The original narrative and evidence are protected.</p>}
          <dl className="data-pairs split">
            <div><dt>Division</dt><dd>{record.division ?? "Pending review"}</dd></div>
            {record.supervised ? <>
              <div><dt>Field supervisor</dt><dd>{record.work_order?.supervisor_name ?? "Awaiting an eligible team"}</dd></div>
              <div><dt>Assigned worker</dt><dd>{record.work_order?.worker_name ?? "Awaiting automatic assignment"}</dd></div>
            </> : <div><dt>Responsible officer</dt><dd>{record.responsible_officer ?? "Awaiting assignment"}</dd></div>}
            <div><dt>Reported impact</dt><dd>{impacts[record.impact]}</dd></div>
            <div><dt>Priority reason</dt><dd>{record.priority_reason}</dd></div>
            <div><dt>Reported</dt><dd>{date(record.created)}</dd></div>
            <div><dt>Work-order cycle</dt><dd>{record.work_order ? record.work_order.cycle + 1 : "Unassigned"}</dd></div>
            {Object.entries(record.facts).map(([key, value]) => <div key={key}><dt>{factLabels[key] ?? label(key)}</dt><dd>{value}</dd></div>)}
          </dl>
          {record.incident && <div className="small muted"><GitMerge size={16} /> Incident <code>INC-{record.incident.slice(0, 10).toUpperCase()}</code></div>}
          {record.work_order?.instructions && actor.role === "worker" &&
            <p className="alert warning"><strong>Work instructions </strong>{record.work_order.instructions}</p>}
        </section>
        {(record.evidence.length > 0 || evidenceKind) && <section className="panel stack">
          <div className="panel-heading"><Camera size={20} /><h2>Resolution evidence</h2></div>
          {record.evidence.length > 0 && <div className="evidence-grid">
            {record.evidence.map(item => <figure key={item.id}>
              {/* Evidence passes through the current user's authenticated session. */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={`/api${base}/evidence/${item.id}`} alt={`${evidenceLabels[item.kind] ?? label(item.kind)} evidence, work cycle ${item.cycle + 1}`} loading="lazy" />
              <figcaption>{evidenceLabels[item.kind] ?? label(item.kind)} · Cycle {item.cycle + 1}<br />
                {item.captured_at && item.accuracy !== null
                  ? `GPS within ${Math.ceil(item.accuracy)} m · ${date(item.captured_at)}`
                  : "Location unavailable"}</figcaption>
            </figure>)}
          </div>}
          {evidenceKind && <CameraProof key={`${record.id}-${record.rejections}-${evidenceKind}`}
            endpoint={`${base}/evidence/${evidenceKind}/capture`} disabled={busy}
            area={geographyLabel(record.geography, record.location)}
            title={`Open camera for ${(evidenceLabels[evidenceKind] ?? evidenceKind).toLowerCase()} photo`} onSave={savePhoto} />}
        </section>}
        <HigherReviewPanel record={record} actor={actor} busy={busy} mutate={mutate} />
        <section className="panel stack">
          <div className="panel-heading"><History size={20} /><h2>Decision passport</h2></div>
          {typeof record.policy.source_policy === "string" && <p className="small muted">{record.policy.source_policy}</p>}
          <ol className="timeline">
            {[...record.timeline].reverse().map((entry, index) => <li key={`${entry.correlation}-${index}`}>
              <div><strong>{label(entry.action)}</strong><span>{date(entry.created)}</span></div>
              <p>{entry.actor === "AI_SYSTEM" ? "AI system" : label(entry.actor)}
                {entry.details.reason ? ` · ${String(entry.details.reason)}` : ""}
                {entry.details.note ? ` · ${String(entry.details.note)}` : ""}</p>
              {Boolean(entry.details.history) && <p>Historical cases · {formatFact(entry.details.history)}</p>}
              <details><summary>Decision details</summary><dl className="data-pairs">
                <div><dt>Correlation</dt><dd><code>{entry.correlation}</code></dd></div>
                {Object.entries(entry.details).filter(([key]) => !["reason", "note", "history"].includes(key))
                  .map(([key, value]) => <div key={key}><dt>{label(key)}</dt><dd>{formatFact(value)}</dd></div>)}
              </dl></details>
            </li>)}
          </ol>
        </section>
      </div>
      <aside className="stack">
        {showActions && <section className="panel stack">
          <div className="panel-heading"><CheckCircle2 size={20} /><h2>{verifying ? "Verify resolution" :
            supervisorVerifying ? "Supervisor inspection" : "Next action"}</h2></div>
          {assignable && <label>Assigned worker<select value={worker} onChange={event => setWorker(event.target.value)}>
            <option value="">Select a worker</option>{record.workers.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select></label>}
          {assignable && record.workers.length === 0 && <p className="small muted">This division has no eligible field workers.</p>}
          {review && <label>Verified category<select disabled={busy} value={route} onChange={event => {
            const category = event.target.value;
            if (category === route) return;
            setRoute(category); setRouteOfficer(""); setRouteResult(undefined);
          }}>
            <option value="">Select category</option>{catalog.categories.filter(item => !record.department_id || item.department === record.department_id)
              .map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
          </select></label>}
          {review && route && <RoutingOfficers key={route} identifier={record.id} category={route}
            selected={routeOfficer} onChange={setRouteOfficer} onResult={setRouteResult} />}
          {(assignable || review || active || close || verifying || supervisorVerifying) &&
            <label>{verifying ? "Reason for rejection (required if rejecting)" : supervisorVerifying ? "Inspection notes" : "Decision or progress notes"}
            <textarea rows={4} value={note} maxLength={review ? 1200 : 2400} aria-describedby={review ? noteHelp : undefined}
              placeholder={review ? "Example: Confirmed the service and its coverage for the incident location." : undefined}
              onChange={event => setNote(event.target.value)} />
          </label>}
          {review && <p id={noteHelp} className="small muted">Enter at least 5 characters explaining why this route is correct.
            {(routeResult?.officers.length ?? 0) > 1 && !routeOfficer ? " Select a receiving officer as well." : ""}</p>}
          {!review && (active || supervisorVerifying || close) && !note.trim() && <p className="small muted">
            Add a note describing the work or your decision before continuing.</p>}
          <div className="control-row">
            {canAcknowledge && <button className="secondary" disabled={busy} onClick={() => action("acknowledge")}>Acknowledge grievance</button>}
            {assignable && <button className="primary" disabled={busy || !worker} onClick={() => action("assign")}>Assign worker</button>}
            {startable && <button className="primary" disabled={busy || waitingForBefore} onClick={() => action("start")}>Start work</button>}
            {active && <><button className="primary" disabled={busy || !note.trim() || needsPhoto}
              onClick={() => action("complete")}>{record.supervised ? "Send to supervisor for inspection" : "Submit completion"}</button>
              <button className="secondary" disabled={busy || !note.trim()} onClick={() => action("progress")}>Post progress</button></>}
            {supervisorVerifying && <>
              <button className="primary" disabled={busy || !note.trim() || !hasSitePhoto("SITE_BEFORE") || !hasSitePhoto("SITE_AFTER")}
                onClick={() => action("verify_work")}>Verify work and notify citizen</button>
              <button className="secondary destructive" disabled={busy || !note.trim()} onClick={() => action("return_work")}>Return for corrective work</button>
            </>}
            {verifying && <><button className="primary" disabled={busy} onClick={() => action("accept")}>Accept work</button>
              <button className="secondary destructive" disabled={busy || !note.trim()} onClick={() => action("reject")}>Reject work</button></>}
            {review && <button className="primary" disabled={busy || !canRoute || note.trim().length < 5} aria-describedby={noteHelp}
              onClick={() => void mutate("/review", { category: route, note, officer: routeOfficer || null })}>Approve routing</button>}
            {close && <button className="primary" disabled={busy || !note.trim()} onClick={() => action("close")}>Close after review</button>}
          </div>
          {needsPhoto && <p className="small muted">Save an after photo with precise location before submitting completion.</p>}
          {waitingForBefore && <p className="small muted">You can start after your supervisor saves the GPS before photo.</p>}
          {supervisorVerifying && !hasSitePhoto("SITE_AFTER") && <p className="small muted">Save the GPS after photo before verifying the work.</p>}
        </section>}
        {reviewer && record.status !== "CLOSED" && <details className="panel">
          <summary>Review priority</summary>
          <form className="subpanel stack" onSubmit={async event => {
            event.preventDefault();
            if (await mutate("/priority", { priority: priority ?? record.priority, note: priorityNote }, false)) {
              setPriority(undefined);
              setPriorityNote("");
            }
          }}>
            <label>Priority<select value={priority ?? record.priority} onChange={event => setPriority(Number(event.target.value))}>
              {priorities.map((name, index) => <option key={name} value={index}>{name}</option>)}
            </select></label>
            <label>Priority review reason<textarea rows={2} required minLength={5} maxLength={1200} value={priorityNote}
              onChange={event => setPriorityNote(event.target.value)} /></label>
            <button className="secondary" disabled={busy || priorityNote.trim().length < 5}>Save priority decision</button>
          </form>
        </details>}
        {transfer && <details className="panel">
          <summary>Transfer to another department</summary>
          <form className="subpanel stack" onSubmit={async event => {
            event.preventDefault();
            if (await mutate("/transfer", { category: transferCategory, note: transferNote, officer: transferOfficer || null }, false)) {
              setTransferCategory("");
              setTransferNote("");
              setTransferOfficer("");
            }
          }}>
            <label>Receiving service<select value={transferCategory} required disabled={busy}
              onChange={event => {
                const category = event.target.value;
                if (category === transferCategory) return;
                setTransferCategory(category); setTransferOfficer(""); setTransferResult(undefined);
              }}>
              <option value="">Select a receiving service</option>
              {catalog.categories.filter(item => item.department !== record.department_id)
                .map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
            </select></label>
            {transferCategory && <RoutingOfficers key={transferCategory} identifier={record.id} category={transferCategory} transfer
              selected={transferOfficer} onChange={setTransferOfficer} onResult={setTransferResult} />}
            <label>Transfer reason<textarea rows={2} required minLength={5} maxLength={1200} value={transferNote}
              onChange={event => setTransferNote(event.target.value)} /></label>
            {transferNote.trim().length < 5 && <p className="small muted">Enter at least 5 characters explaining the transfer.</p>}
            <button className="secondary" disabled={busy || !canTransfer || transferNote.trim().length < 5}>Transfer grievance</button>
          </form>
        </details>}
        {staff && !record.sensitive && !record.identity_hidden && <section className="panel stack">
          <div className="panel-heading"><GitMerge size={20} /><h2>Incident grouping</h2></div>
          {record.incident ? <button className="secondary" disabled={busy} onClick={() => void mutate("/incident", { action: "unlink" }, false)}>Unlink this grievance</button>
            : <p className="small muted">Review matching evidence before linking another grievance.</p>}
          <label>Related grievance reference<input placeholder="GRV-…" value={newReference}
            onChange={event => { setNewReference(event.target.value); setIncidentCandidate(""); }} /></label>
          <label className="check"><input type="checkbox" checked={incidentCandidate === newReference && !!newReference}
            onChange={event => setIncidentCandidate(event.target.checked ? newReference : "")} /> I reviewed the location, issue and timing.</label>
          <button className="secondary" disabled={busy || !newReference || incidentCandidate !== newReference}
            onClick={() => void mutate("/incident", { action: "link", target: newReference }, false)}>Link incident</button>
        </section>}
        <section className="panel stack">
          <div className="panel-heading"><Clock3 size={20} /><h2>SLA and accountability</h2></div>
          {record.risk && <Status value={record.risk} />}
          {record.deadline && !["CLOSED", "ACCEPTED", "AWAITING_CITIZEN_VERIFICATION"].includes(record.status)
            && <Deadline value={record.deadline} />}
          <dl className="data-pairs">
            {record.original_deadline && <div><dt>Original resolution target</dt><dd>{date(record.original_deadline)}</dd></div>}
            {record.deadline !== record.original_deadline && <div><dt>Current resolution target</dt><dd>{date(record.deadline)}</dd></div>}
            {record.acknowledgement_due && <div><dt>Acknowledgement due</dt><dd>{date(record.acknowledgement_due)}</dd></div>}
            <div><dt>Acknowledged</dt><dd>{record.acknowledged_at ? date(record.acknowledged_at) : "Awaiting response"}</dd></div>
            {record.progress_due && <div><dt>Next progress update due</dt><dd>{date(record.progress_due)}</dd></div>}
            {record.last_progress_at && <div><dt>Last work update</dt><dd>{date(record.last_progress_at)}</dd></div>}
          </dl>
          {record.risk_factors ? <dl className="data-pairs">{Object.entries(record.risk_factors).map(([key, value]) =>
            <div key={key}><dt>{label(key)}</dt><dd>{formatFact(value)}</dd></div>)}</dl>
            : <p className="small muted">Risk factors appear after the first assessment.</p>}
          {record.escalations.map(item => <p key={item.trigger} className="small"><strong>{label(item.trigger)}</strong><br />
            {date(item.created)} · Level {item.level}{item.delivery ? ` · ${label(item.delivery)}` : ""}</p>)}
        </section>
      </aside>
    </div>
  </div>;
}

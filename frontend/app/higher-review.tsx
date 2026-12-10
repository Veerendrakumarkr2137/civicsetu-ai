"use client";

import { ShieldCheck } from "lucide-react";
import { useState } from "react";
import { date, label, type Actor, type CaseDetail, type HigherReview } from "./api-client";

type Mutation = (path: string, body: object) => Promise<boolean>;

const names: Record<string, string> = {
  APPEAL: "Citizen appeal",
  INACTION: "Reported lack of action",
  MISSED_ACKNOWLEDGEMENT: "Missed acknowledgement",
  STALLED_WORK: "Missed progress update",
  MISSED_RESOLUTION: "Missed resolution target",
  REPEATED_DISPUTES: "Repeated disputes",
  OVERSIGHT_REFERRAL: "Department referral",
};

const decisions: Record<string, string> = {
  corrective: "Corrective work ordered",
  set_target: "Service target revised",
  record_decision: "Review decision recorded",
  work_verified: "Citizen verified the work",
};
const findings: Record<string, string> = {
  inaction_confirmed: "Inaction confirmed",
  action_documented: "Action documented",
  service_blocked: "Work blocked",
  insufficient_evidence: "Insufficient evidence",
};

function ReviewCard({ review, caseStatus, busy, mutate }: {
  review: HigherReview; caseStatus: string; busy: boolean; mutate: Mutation;
}) {
  const [note, setNote] = useState("");
  const [decision, setDecision] = useState("record_decision");
  const [finding, setFinding] = useState("");
  const [hours, setHours] = useState(24);
  const base = `/higher-review/${review.id}`;
  const fieldWork = ["ASSIGNED", "IN_PROGRESS", "CORRECTIVE_ACTION", "AWAITING_SUPERVISOR_VERIFICATION"].includes(caseStatus);
  const canForward = review.level === 1 || (review.level >= 3 && review.level < 6);
  return <article className="review-card stack">
    <div className="control-row"><strong>{names[review.kind] ?? label(review.kind)}</strong>
      <span className={`status ${review.status === "DECIDED" ? "teal" : "amber"}`}>{label(review.status)}</span></div>
    <p className="small muted">{review.assigned ? review.authority_name
      : `Awaiting assignment · ${review.authority_name}`} · Work cycle {review.cycle + 1}</p>
    {review.status !== "DECIDED" && <p className="small">Review due {date(review.due)}</p>}
    {review.reason && <p className="preserve">{review.reason}</p>}
    {review.decision && <p><strong>{decisions[review.decision]}</strong>{review.decided && <><br />{date(review.decided)}</>}</p>}
    {review.finding && <p><strong>{findings[review.finding]}</strong></p>}
    {review.response && <p className="preserve">{review.response}</p>}
    {review.can_act && review.status === "OPEN" &&
      <button type="button" className="secondary" disabled={busy}
        onClick={() => void mutate(base, { action: "acknowledge" })}>Acknowledge review</button>}
    {review.can_act && review.status === "ACKNOWLEDGED" && <form className="stack" onSubmit={event => {
      event.preventDefault();
      void mutate(base, { action: decision, note, hours: decision === "set_target" ? hours : null,
        finding: decision === "escalate" ? null : finding || null });
    }}>
      <label>Review outcome<select value={decision} onChange={event => setDecision(event.target.value)}>
        <option value="record_decision">Record findings and decision</option>
        {caseStatus !== "HUMAN_REVIEW_REQUIRED" && <option value="corrective">Order corrective work</option>}
        {fieldWork && <option value="set_target">Set a revised service target</option>}
        {canForward && <option value="escalate">{review.level === 3 ? "Refer to the Deputy Commissioner" :
          review.level === 4 ? "Refer to state authority" : "Forward to higher authority"}</option>}
      </select></label>
      {decision === "set_target" && <label>Hours until revised target<input type="number" min={1} max={720} value={hours}
        onChange={event => setHours(event.target.valueAsNumber)} required /></label>}
      {review.kind !== "APPEAL" && decision !== "escalate" && <label>Review finding<select value={finding} onChange={event => setFinding(event.target.value)}>
        <option value="">No finding recorded</option>
        {Object.entries(findings).map(([value, title]) => <option key={value} value={value}>{title}</option>)}
      </select></label>}
      <label>Decision and reasons<textarea value={note} rows={3} minLength={10} maxLength={2400} required
        onChange={event => setNote(event.target.value)} /></label>
      {note.trim().length < 10 && <p className="small muted">Describe the decision and its reason in at least 10 characters.</p>}
      <button className="primary" disabled={busy || note.trim().length < 10}>Record review decision</button>
    </form>}
  </article>;
}

export default function HigherReviewPanel({ record, actor, busy, mutate }: {
  record: CaseDetail; actor: Actor; busy: boolean; mutate: Mutation;
}) {
  const [reason, setReason] = useState("");
  const [selection, setSelection] = useState("");
  const filed = new Set(record.reviews.filter(review => review.cycle === record.rejections).map(review => review.kind));
  const kinds = [
    { value: "INACTION", title: "Report lack of action", available: !["CLOSED", "ACCEPTED"].includes(record.status) },
    { value: "APPEAL", title: "Appeal a resolution decision",
      available: ["AWAITING_CITIZEN_VERIFICATION", "CORRECTIVE_ACTION", "ACCEPTED", "CLOSED"].includes(record.status) },
  ].filter(item => item.available && !filed.has(item.value));
  const kind = kinds.find(item => item.value === selection)?.value ?? kinds[0]?.value;
  const canRequest = actor.role === "citizen" && !!kind;
  const canRefer = ["state_authority", "admin"].includes(actor.role) && record.policy.department_flow === true &&
    !!record.department && record.status !== "CLOSED" && !filed.has("OVERSIGHT_REFERRAL");
  if (!record.reviews.length && !canRequest && !canRefer) return null;
  return <section className="panel stack">
    <div className="panel-heading"><ShieldCheck size={20} /><h2>Higher-authority review</h2></div>
    {record.reviews.map(review => <ReviewCard key={`${review.id}-${review.level}-${record.status}`} review={review} caseStatus={record.status}
      busy={busy} mutate={mutate} />)}
    {canRequest && <details>
      <summary>Request higher review</summary>
      <form className="stack subpanel" onSubmit={async event => {
        event.preventDefault();
        if (await mutate("/higher-review", { kind, reason })) setReason("");
      }}>
        <label>Reason for review<select value={kind} onChange={event => setSelection(event.target.value)}>
          {kinds.map(item => <option key={item.value} value={item.value}>{item.title}</option>)}
        </select></label>
        <label>What should the reviewer examine?<textarea rows={3} minLength={10} maxLength={2400} required
          value={reason} onChange={event => setReason(event.target.value)} /></label>
        {reason.trim().length < 10 && <p className="small muted">Describe the concern in at least 10 characters.</p>}
        <button className="primary" disabled={busy || reason.trim().length < 10}>Send review request</button>
      </form>
    </details>}
    {canRefer && <details>
      <summary>Refer to the department head</summary>
      <form className="stack subpanel" onSubmit={async event => {
        event.preventDefault();
        if (await mutate("/department-referral", { reason })) setReason("");
      }}>
        <label>Referral reason<textarea rows={3} minLength={10} maxLength={2400} required
          value={reason} onChange={event => setReason(event.target.value)} /></label>
        {reason.trim().length < 10 && <p className="small muted">Enter at least 10 characters explaining why you are referring this case.</p>}
        <button className="primary" disabled={busy || reason.trim().length < 10}>Send to department head</button>
      </form>
    </details>}
  </section>;
}

"use client";

import { useEffect, useState, type FormEvent } from "react";
import { api, type Department, type Region } from "./api-client";
import GeographyPicker from "./geography-picker";

type Route = { exact: { division: string; active: boolean } | null; effective: { division: string } | null };

export default function RegionalRouting({ departments, onUpdated }: { departments: Department[]; onUpdated: () => void }) {
  const [department, setDepartment] = useState("");
  const [area, setArea] = useState<Region[]>([]);
  const [division, setDivision] = useState("");
  const [active, setActive] = useState(true);
  const [newDivision, setNewDivision] = useState("");
  const [route, setRoute] = useState<Route>();
  const [lookupError, setLookupError] = useState("");
  const [lookupAttempt, setLookupAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ error: boolean; text: string }>();
  const region = area.at(-1)?.id;
  const params = region && department ? new URLSearchParams({ department, region }).toString() : "";
  const selected = departments.find(item => item.id === department);

  useEffect(() => {
    if (!params) return;
    const controller = new AbortController();
    void api<Route>(`/admin/regional-routes?${params}`, { signal: controller.signal }).then(result => {
      if (controller.signal.aborted) return;
      setRoute(result);
      setDivision(result.exact?.division ?? "");
      setActive(result.exact?.active ?? true);
    }).catch(problem => {
      if (!controller.signal.aborted) setLookupError((problem as Error).message);
    });
    return () => controller.abort();
  }, [params, lookupAttempt]);

  function resetRoute() { setRoute(undefined); setDivision(""); setFeedback(undefined); setLookupError(""); }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setFeedback(undefined);
    try {
      await api("/admin/regional-routes", { method: "PUT", body: JSON.stringify({ department, region, division, active }) });
      setRoute(await api<Route>(`/admin/regional-routes?${params}`));
      setFeedback({ error: false, text: "Coverage saved for future routing decisions." });
    } catch (problem) { setFeedback({ error: true, text: (problem as Error).message }); }
    finally { setBusy(false); }
  }

  async function addDivision() {
    setBusy(true); setFeedback(undefined);
    try {
      await api("/admin/divisions", { method: "POST", body: JSON.stringify({ department, name: newDivision }) });
      setNewDivision(""); onUpdated();
      setFeedback({ error: false, text: "Division created. You can assign coverage and staff to it." });
    } catch (problem) { setFeedback({ error: true, text: (problem as Error).message }); }
    finally { setBusy(false); }
  }

  return <section className="panel stack">
    <h2>Regional coverage</h2>
    <p className="small muted">Manage routing for a state, district, subdistrict, or hobli. More specific rules take priority.</p>
    <label>Coverage department<select value={department} disabled={busy} onChange={event => { setDepartment(event.target.value); resetRoute(); }}>
      <option value="">Select a department</option>
      {departments.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
    </select></label>
    {selected && <>
      <form className="stack" onSubmit={save}>
        <fieldset disabled={busy} className="stack intake-fields">
          <GeographyPicker legend="Coverage area" context="filter" value={area} onChange={next => { setArea(next); resetRoute(); }} />
        </fieldset>
        {region && !lookupError && <p className="small muted">{route ? route.effective ? `Current route: ${route.effective.division}` :
          "This area has no active route." : "Looking up current coverage…"}</p>}
        {lookupError && <p className="alert danger" role="alert">{lookupError} <button type="button" className="link-button"
          onClick={() => { setLookupError(""); setLookupAttempt(value => value + 1); }}>Retry coverage lookup</button></p>}
        <label>Receiving division<select value={division} disabled={busy || !route} onChange={event => setDivision(event.target.value)}>
          <option value="">Select a division</option>
          {selected.divisions.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select></label>
        <label className="check"><input type="checkbox" checked={active} disabled={busy || !route}
          onChange={event => setActive(event.target.checked)} />Route new reports in this area</label>
        {!active && <p className="small muted">An inactive rule sends new reports to human review unless a more specific active rule applies.</p>}
        <button className="primary" disabled={busy || !region || !route || !division}>Save coverage</button>
      </form>
      <details><summary>Create a division</summary><div className="stack subpanel">
        <label>New division name<input value={newDivision} maxLength={120} disabled={busy} onChange={event => setNewDivision(event.target.value)} /></label>
        <button className="secondary" type="button" disabled={busy || newDivision.trim().length < 2}
          onClick={() => void addDivision()}>Create division</button>
      </div></details>
    </>}
    {feedback && <p className={`alert ${feedback.error ? "danger" : "success"}`} role={feedback.error ? "alert" : "status"}>{feedback.text}</p>}
  </section>;
}

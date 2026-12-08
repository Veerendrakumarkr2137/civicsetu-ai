"use client";

import { MapPin } from "lucide-react";
import { useEffect, useId, useState } from "react";
import { api, type Region } from "./api-client";

export function useRegionOptions(parent: string | null | undefined) {
  const [result, setResult] = useState<{ parent: string | null; rows: Region[]; error: string }>();
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (parent === undefined) return;
    const controller = new AbortController();
    const suffix = parent ? `?parent=${encodeURIComponent(parent)}` : "";
    void api<Region[]>(`/regions${suffix}`, { signal: controller.signal }).then(rows => {
      if (!controller.signal.aborted) setResult({ parent, rows, error: "" });
    }).catch(problem => {
      if (!controller.signal.aborted) setResult({ parent, rows: [], error: (problem as Error).message });
    });
    return () => controller.abort();
  }, [parent, attempt]);
  const latest = result?.parent === parent ? result : undefined;
  return { rows: latest?.rows ?? [], error: latest?.error ?? "", loading: parent !== undefined && !latest,
    retry: () => { setResult(undefined); setAttempt(previous => previous + 1); } };
}

function RegionSelect({ title, options, selected, onChange }: {
  title: string; options: ReturnType<typeof useRegionOptions>; selected?: Region; onChange: (region?: Region) => void;
}) {
  const identifier = useId();
  return <div className="region-selector">
    <label htmlFor={identifier}>{title}</label>
    <select id={identifier} value={selected?.id ?? ""} disabled={options.loading || options.rows.length === 0}
      onChange={event => onChange(options.rows.find(row => row.id === event.target.value))}>
      <option value="">{options.loading ? "Loading…" : `Select ${title.toLowerCase()}`}</option>
      {options.rows.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
    </select>
    {options.error && <p className="small error-text" role="alert">{options.error} <button className="link-button"
      type="button" onClick={options.retry}>Retry</button></p>}
  </div>;
}

export function geographyLabel(path: Region[] | undefined, fallback = "") {
  return path?.length ? path.map(row => row.name).join(" › ") : fallback;
}

export default function GeographyPicker({ value, onChange, legend, context = "incident" }: {
  value: Region[]; onChange: (value: Region[]) => void; legend: string; context?: "incident" | "filter";
}) {
  const states = useRegionOptions(null);
  const districts = useRegionOptions(value[0]?.id);
  const subdistricts = useRegionOptions(value[1]?.id);
  const hoblis = useRegionOptions(value[2]?.id);
  const select = (level: number, next?: Region) => onChange(next ? [...value.slice(0, level), next] : value.slice(0, level));
  const subdistrictLabel = value[0]?.id === "S-29" ? "Taluk" : value[0]?.id === "S-27" ? "Taluka" : "Subdistrict";
  return <fieldset className="geography-picker">
    <legend><MapPin size={15} />{legend}</legend>
    <div className="form-grid">
      <RegionSelect title="State or union territory" options={states} selected={value[0]} onChange={next => select(0, next)} />
      {value[0] && <RegionSelect title="District" options={districts} selected={value[1]} onChange={next => select(1, next)} />}
      {value[1] && value[1].has_children !== false && <RegionSelect title={context === "incident" ? `Incident ${subdistrictLabel.toLowerCase()}` : subdistrictLabel}
        options={subdistricts} selected={value[2]} onChange={next => select(2, next)} />}
      {value[2] && (hoblis.loading || hoblis.error || hoblis.rows.length > 0) &&
        <RegionSelect title="Hobli (optional)" options={hoblis} selected={value[3]} onChange={next => select(3, next)} />}
    </div>
    {value.length > 0 && <p className="small muted region-path">{geographyLabel(value)}</p>}
    {context === "incident" && value[1]?.has_children === false &&
      <p className="small muted">The national directory supports district-level reporting for this location.</p>}
    {value[2] && value[0]?.id === "S-29" && !hoblis.loading && !hoblis.error && !hoblis.rows.length &&
      <p className="small muted">Hobli data is unavailable for this taluk. You can continue with the taluk.</p>}
  </fieldset>;
}

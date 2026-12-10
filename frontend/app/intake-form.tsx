"use client";

import { ArrowRight, CheckCircle2, ClipboardList, Mic, Square, Upload } from "lucide-react";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { api, impacts, priorities, type Catalog, type Draft, type Grievance, type Impact, type Language, type Region } from "./api-client";
import GeographyPicker, { geographyLabel } from "./geography-picker";
import CameraProof, { attachPhoto, type CapturedPhoto } from "./camera-proof";

const copy = {
  en: { issue: "Describe the issue", placeholder: "Example: There is a pothole in the left lane near Market Junction.", next: "Review details", additional: "Details needed", review: "Grievance preview", consent: "I confirm that these details describe the incident.", submit: "Submit grievance", location: "Incident taluka", category: "Category (optional)", choose: "Select a taluka", infer: "Suggest a category" },
  hi: { issue: "समस्या का वर्णन करें", placeholder: "उदाहरण: बाजार चौराहे के पास सड़क पर गड्ढा है।", next: "विवरण देखें", additional: "ज़रूरी जानकारी", review: "शिकायत का पूर्वावलोकन", consent: "मैं पुष्टि करता हूँ कि ये विवरण घटना का वर्णन करते हैं।", submit: "शिकायत दर्ज करें", location: "घटना का तालुका", category: "श्रेणी (वैकल्पिक)", choose: "तालुका चुनें", infer: "श्रेणी सुझाएँ" },
  mr: { issue: "समस्येचे वर्णन करा", placeholder: "उदाहरण: बाजार चौकाजवळ रस्त्यावर खड्डा आहे.", next: "तपशील तपासा", additional: "आवश्यक माहिती", review: "तक्रारीचे पूर्वावलोकन", consent: "हे तपशील घटनेचे वर्णन करतात याची मी पुष्टी करतो.", submit: "तक्रार नोंदवा", location: "घटनेचा तालुका", category: "श्रेणी (ऐच्छिक)", choose: "तालुका निवडा", infer: "श्रेणी सुचवा" },
};

const confirmationCopy = {
  en: {
    missing: "Complete these details before confirming your report.",
    updated: "Review your updated details to enable confirmation.",
    review: "Review updated details",
  },
  hi: {
    missing: "शिकायत की पुष्टि करने से पहले ये जानकारी भरें।",
    updated: "पुष्टि करने के लिए बदली हुई जानकारी की फिर से समीक्षा करें।",
    review: "बदली हुई जानकारी देखें",
  },
  mr: {
    missing: "तक्रारीची पुष्टी करण्यापूर्वी ही माहिती भरा.",
    updated: "पुष्टी करण्यासाठी बदललेले तपशील पुन्हा तपासा.",
    review: "बदललेले तपशील तपासा",
  },
};

const demoExamples = [
  { label: "Routine pothole report", impact: "community",
    description: "There is a deep pothole in the left lane near Market Junction. Drivers are swerving around it.",
    answers: { anchor: "Market Junction", segment: "Left lane" } },
  { label: "Exposed live wire", impact: "immediate",
    description: "An exposed live wire is hanging beside the east gate of the public market.",
    answers: { anchor: "Public market east gate", incident_time: "This morning" } },
  { label: "Related pothole report", impact: "individual",
    description: "A pothole in the left lane near Market Junction is forcing vehicles to swerve.",
    answers: { anchor: "Market Junction", segment: "Left lane" } },
] satisfies { label: string; impact: Impact; description: string; answers: Record<string, string> }[];

export default function IntakeForm({ catalog, voice, demo, initial, department, onSubmitted }: {
  catalog: Catalog; voice: boolean; demo: boolean; initial?: Draft; department?: string; onSubmitted: (grievance: Grievance) => void;
}) {
  const [language, setLanguage] = useState<Language>(initial?.fields.language ?? "en");
  const [description, setDescription] = useState(initial?.fields.description ?? "");
  const [location, setLocation] = useState(initial?.fields.location ?? "");
  const [geography, setGeography] = useState<Region[]>(initial?.fields.geography ?? []);
  const [category, setCategory] = useState(initial?.fields.selected_category ?? "");
  const [impact, setImpact] = useState<Impact>(initial?.fields.impact ?? "unspecified");
  const [answers, setAnswers] = useState<Record<string, string>>(initial?.fields.answers ?? {});
  const [draft, setDraft] = useState(initial);
  const [questions, setQuestions] = useState(initial?.fields.questions ?? []);
  const [photo, setPhoto] = useState<CapturedPhoto>();
  const [confirmed, setConfirmed] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [working, setWorking] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [recording, setRecording] = useState(false);
  const [error, setError] = useState("");
  const formId = useId();
  const editRevision = useRef(0);
  const recorder = useRef<MediaRecorder | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const mounted = useRef(true);
  const t = copy[language];
  const confirmation = confirmationCopy[language];
  const useRegional = catalog.regional && !(initial?.fields.location && !initial.fields.geography?.length);
  const areaReady = geography.length >= 3 || (geography.length === 2 && geography[1].has_children === false);
  const categories = catalog.categories.filter(item => !department || item.department === department);
  const busy = working || recording || transcribing;
  const readyToConfirm = Boolean(draft?.fields.ready && !dirty && !busy);
  const missing = draft?.fields.questions.filter(({ field }) =>
    field === "location" ? !(useRegional ? areaReady : location) : !answers[field]?.trim()) ?? [];
  const showConfirmationHelp = missing.length > 0 || dirty;
  const fieldId = (field: string) => `${formId}-${field}`;

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      if (timer.current) clearTimeout(timer.current);
      recorder.current?.stream.getTracks().forEach(track => track.stop());
    };
  }, []);

  function change() { editRevision.current += 1; setDirty(true); setConfirmed(false); setPhoto(undefined); }

  async function loadExample(example: typeof demoExamples[number]) {
    if (busy || draft || description.trim()) return;
    setWorking(true); setError("");
    try {
      const next = await api<Draft>(`/drafts?organization=${encodeURIComponent(catalog.org)}`, {
        method: "POST",
        body: JSON.stringify({ description: example.description, impact: example.impact,
          answers: example.answers, region: "H-KA-200102" }),
      });
      setLanguage(next.fields.language); setDescription(next.fields.description); setImpact(example.impact);
      setGeography(next.fields.geography ?? []); setAnswers(next.fields.answers); setQuestions(next.fields.questions);
      setDraft(next); setDirty(false); setConfirmed(false); setPhoto(undefined);
    } catch (problem) { setError((problem as Error).message); }
    finally { setWorking(false); }
  }

  async function transcribe(audio: Blob, name: string) {
    const body = new FormData();
    body.append("audio", audio, name);
    body.append("language", language);
    setTranscribing(true); setError("");
    try {
      const response = await api<{ text: string }>("/transcribe", { method: "POST", body });
      setDescription(previous => (previous ? `${previous}\n${response.text}` : response.text).slice(0, 3000));
      change();
    } catch (problem) { setError((problem as Error).message); }
    finally { setTranscribing(false); }
  }

  function stop() {
    if (timer.current) clearTimeout(timer.current);
    if (recorder.current?.state === "recording") recorder.current.stop();
  }

  async function record() {
    if (recording) { stop(); return; }
    setError("");
    let stream: MediaStream | undefined;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!mounted.current) { stream.getTracks().forEach(track => track.stop()); return; }
      const device = new MediaRecorder(stream);
      const chunks: Blob[] = [];
      device.ondataavailable = event => chunks.push(event.data);
      device.onstop = () => {
        device.stream.getTracks().forEach(track => track.stop());
        if (!mounted.current) return;
        setRecording(false);
        const blob = new Blob(chunks, { type: device.mimeType });
        if (blob.size) void transcribe(blob, "recording");
      };
      recorder.current = device;
      device.start();
      timer.current = setTimeout(stop, 90_000);
      setRecording(true);
    } catch {
      stream?.getTracks().forEach(track => track.stop());
      setError("Microphone access is unavailable. You can upload audio or type your complaint.");
    }
  }

  async function review(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const reviewedRevision = editRevision.current;
    setWorking(true); setError("");
    try {
      const next = await api<Draft>(draft ? `/drafts/${draft.id}` : `/drafts?organization=${encodeURIComponent(catalog.org)}`, {
        method: draft ? "PATCH" : "POST",
        body: JSON.stringify({ description, language, location: useRegional ? "" : location,
          region: useRegional && areaReady ? geography.at(-1)?.id : null, category: category || null, impact, answers }),
      });
      setDraft(next);
      setPhoto(undefined);
      setQuestions(previous => {
        const kept = previous.filter(question => next.fields.answers[question.field] && question.field !== "location");
        return [...kept, ...next.fields.questions.filter(question => !kept.some(item => item.field === question.field))];
      });
      setDirty(editRevision.current !== reviewedRevision); setConfirmed(false);
    } catch (problem) { setError((problem as Error).message); }
    finally { setWorking(false); }
  }

  async function submit() {
    if (!draft || !confirmed || !readyToConfirm) return;
    setWorking(true); setError("");
    const body = new FormData();
    body.append("confirmed", "true");
    body.append("version", String(draft.version));
    if (photo) attachPhoto(body, photo);
    try { onSubmitted(await api<Grievance>(`/drafts/${draft.id}/confirm`, { method: "POST", body })); }
    catch (problem) { setError((problem as Error).message); }
    finally { setWorking(false); }
  }

  const followups = questions.filter(question => question.field !== "location");
  return <div className="intake-columns">
    <form id={formId} className="panel stack" onSubmit={review}>
      <div className="panel-heading"><span className="account-icon"><ClipboardList size={20} /></span><h2>Complaint details</h2></div>
      {demo && catalog.regional && !department && !draft && !description && <details>
        <summary>Try a sample grievance</summary>
        <p className="small muted subpanel">Load a synthetic draft for Karnataka and review it before filing.</p>
        <div className="control-row subpanel">{demoExamples.map(example => <button key={example.label}
          type="button" className="secondary" disabled={busy} onClick={() => void loadExample(example)}>{example.label}</button>)}</div>
      </details>}
      <fieldset className="stack intake-fields" disabled={working}>
      <label>Intake language <select value={language} onChange={event => { setLanguage(event.target.value as Language); change(); }}>
        <option value="en">English</option><option value="hi">हिन्दी</option><option value="mr">मराठी</option>
      </select></label>
      <div lang={language} className="stack">
        <label>{t.issue}<textarea rows={5} value={description} minLength={8} maxLength={3000} placeholder={t.placeholder} required
          onChange={event => { setDescription(event.target.value); change(); }} /></label>
        {voice ? <div className="control-row">
          <button type="button" className="secondary" disabled={working || transcribing} onClick={() => void record()}>
            {recording ? <Square size={16} /> : <Mic size={16} />} {recording ? "Stop recording" : "Record audio"}
          </button>
          <label className="file-control"><Upload size={16} /> Upload audio<input type="file" accept="audio/*" disabled={transcribing || recording}
            onChange={event => { const file = event.currentTarget.files?.[0]; if (file) void transcribe(file, file.name); event.currentTarget.value = ""; }} /></label>
        </div> : <p className="small muted"><Mic size={14} /> Voice is available when a speech provider is configured.</p>}
        {transcribing && <p role="status" className="small muted">Transcribing audio. You can edit the transcript before review.</p>}
        <label>Impact of this issue<select value={impact} onChange={event => { setImpact(event.target.value as Impact); change(); }}>
          {Object.entries(impacts).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
        </select></label>
        {useRegional && <div id={fieldId("location")} tabIndex={-1}>
          <GeographyPicker legend="Incident location" value={geography}
            onChange={next => { setGeography(next); change(); }} />
        </div>}
        <div className="form-grid">
          {!useRegional && <label>{t.location}<select id={fieldId("location")} value={location} onChange={event => { setLocation(event.target.value); change(); }}>
            <option value="">{t.choose}</option>
            {catalog.locations.map(item => <option key={item}>{item}</option>)}
          </select></label>}
          <label>{t.category}<select value={category} onChange={event => { setCategory(event.target.value); change(); }}>
            <option value="">{t.infer}</option>
            {categories.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
          </select></label>
        </div>
        {followups.length > 0 && <fieldset className="stack"><legend>{t.additional}</legend>
          {followups.map(question => <label key={question.field}>{question.text}
            <input id={fieldId(question.field)} value={answers[question.field] ?? ""} maxLength={180} onChange={event => {
              setAnswers(previous => ({ ...previous, [question.field]: event.target.value })); change();
            }} /></label>)}
        </fieldset>}
        <button className="primary" disabled={busy}>{working ? "Saving…" : t.next}<ArrowRight size={17} /></button>
      </div>
      </fieldset>
    </form>
    <section className="panel stack preview" aria-live="polite">
      <div className="panel-heading"><span className="account-icon teal"><CheckCircle2 size={20} /></span><h2>{t.review}</h2></div>
      {error && <p className="alert danger" role="alert">{error}</p>}
      {draft?.fields.urgent && <p className="alert danger">If anyone is in immediate danger in India, call <a href="tel:112">112</a>. A grievance does not dispatch emergency help.</p>}
      {draft ? <>
        <dl className="data-pairs">
          <div><dt>Category suggestion</dt><dd>{draft.fields.category_label ?? "Human review needed"}</dd></div>
          <div><dt>Incident location</dt><dd>{geographyLabel(draft.fields.geography, draft.fields.location || "Required")}</dd></div>
          {draft.fields.priority !== undefined && <div><dt>Suggested priority</dt>
            <dd>{priorities[draft.fields.priority]} · {draft.fields.priority_reason}</dd></div>}
          <div><dt>Complaint</dt><dd className="preserve">{draft.fields.description}</dd></div>
        </dl>
        {draft.fields.review && <p className="alert warning">An authorized reviewer will verify the routing.</p>}
        {draft.fields.location && draft.fields.category_label && !draft.fields.coverage &&
          <p className="alert warning">No routing coverage is configured for this category and location. Your report will go to routing review.</p>}
        {draft.fields.ready && !dirty && <CameraProof key={`${draft.id}-${draft.version}`}
          endpoint={`/drafts/${draft.id}/capture`} version={draft.version}
          area={geographyLabel(draft.fields.geography, draft.fields.location)}
          title="Open camera for before photo (optional)" disabled={working} onCaptured={setPhoto} />}
        {showConfirmationHelp && <div className="alert warning confirmation-help" id={fieldId("confirmation-help")} lang={language}>
          <p>{missing.length > 0 ? confirmation.missing : confirmation.updated}</p>
          {missing.length > 0 && <ul>{missing.map(({ field, text }) =>
            <li key={field}><a href={`#${fieldId(field)}`}>{text}</a></li>)}</ul>}
          {dirty && <button className="secondary" type="submit" form={formId} disabled={busy}>{confirmation.review}</button>}
        </div>}
        <label lang={language} className="check"><input type="checkbox" checked={confirmed} disabled={!readyToConfirm}
          aria-describedby={showConfirmationHelp ? fieldId("confirmation-help") : undefined}
          onChange={event => setConfirmed(event.target.checked)} />{t.consent}</label>
        <button className="primary" type="button" disabled={!confirmed || !readyToConfirm}
          onClick={() => void submit()}>{t.submit}<ArrowRight size={17} /></button>
      </> : <p className="muted">Review your complaint to see the category, incident location, and any follow-up questions.</p>}
    </section>
  </div>;
}

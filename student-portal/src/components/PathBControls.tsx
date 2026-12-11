import { useCallback, useEffect, useState } from "react";
import { useWebSocket } from "../contexts/ClientContextProvider";

// Instructor controls for Path B (server: PathBInstructor.py, guide P2-FR-13).
// PathBSettings: per-assignment settings (Assignment Setup tab).
// ReviewPanel:   one student's Path B review with timeline, comment, override, close/reopen (Student Progress).
// ExportButtons: JSON / CSV export of an assignment's Path B record.
// Every action is logged on the server with the teacher as the actor.

type Msg = { ok: boolean; text: string } | null;
const Note = ({ msg }: { msg: Msg }) => (msg ? <div className={"note " + (msg.ok ? "ok" : "bad")} role="status">{msg.text}</div> : null);

type Field = { NAME: string; MIN: number; MAX: number; DEFAULT: number; HELP: string; TYPE: "int" | "float" };
type SettingsReply = { SAVED: Record<string, number>; EFFECTIVE: Record<string, number>; CONFIGPOLICY: Record<string, number>;
  HASCONFIG: boolean; FIELDS: Field[] };
const LABELS: Record<string, string> = {
  max_tier: "Hint levels before escalation",
  max_questions_per_level: "Questions per hint level",
  confidence_threshold: "AI confidence threshold",
};

export function PathBSettings({ assignmentId }: { assignmentId: number }) {
  const { request } = useWebSocket();
  const [data, setData] = useState<SettingsReply | null>(null);
  const [form, setForm] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<Msg>(null);
  const [saving, setSaving] = useState(false);

  const call = useCallback(async (SETTINGS?: Record<string, string>) => {
    const res = await request<SettingsReply>({ MESSAGE: { METHOD: "POST", INFO: "pathbSettings",
      PARAMS: { ASSIGNMENTID: assignmentId, ...(SETTINGS ? { SETTINGS } : {}) } } });
    setData(res);
    setForm(Object.fromEntries(res.FIELDS.map((f) => [f.NAME, res.SAVED[f.NAME] != null ? String(res.SAVED[f.NAME]) : ""])));
    return res;
  }, [request, assignmentId]);

  useEffect(() => { call().catch((e) => setMsg({ ok: false, text: (e as Error).message })); }, [call]);

  async function save() {
    setSaving(true);
    setMsg(null);
    try {
      await call(form);
      setMsg({ ok: true, text: "Saved. New uploads and chats use these settings; existing hint levels aren't changed." });
    } catch (e) {
      setMsg({ ok: false, text: `Not saved: ${(e as Error).message}` });
    } finally {
      setSaving(false);
    }
  }

  if (!data) return <div style={{ padding: "8px 0" }}><Note msg={msg} />{!msg && <span className="muted">Loading settings…</span>}</div>;
  return (
    <div style={{ padding: "8px 0" }}>
      {!data.HASCONFIG && <div className="note warn">This assignment has no test suite (config), so uploads go to you for review and these settings have no effect yet.</div>}
      <div className="two">
        {data.FIELDS.map((f) => (
          <div key={f.NAME}>
            <label htmlFor={`pb-${assignmentId}-${f.NAME}`}>{LABELS[f.NAME] ?? f.NAME}</label>
            <input id={`pb-${assignmentId}-${f.NAME}`} type="number" min={f.MIN} max={f.MAX} step={f.TYPE === "int" ? 1 : 0.05}
              value={form[f.NAME] ?? ""} placeholder={`${data.CONFIGPOLICY[f.NAME] ?? f.DEFAULT} (${data.CONFIGPOLICY[f.NAME] != null ? "from config" : "default"})`}
              onChange={(e) => setForm((x) => ({ ...x, [f.NAME]: e.target.value }))} />
            <div className="muted" style={{ fontSize: ".78rem" }}>{f.HELP}. {f.MIN}–{f.MAX}; now {data.EFFECTIVE[f.NAME]}.</div>
          </div>
        ))}
      </div>
      <div className="row" style={{ marginTop: 10 }}>
        <button className="btn sm" onClick={save} disabled={saving}>{saving ? "Saving…" : "Save settings"}</button>
        <span className="muted" style={{ fontSize: ".8rem" }}>Leave a box empty to use the config's value or the default.</span>
      </div>
      <Note msg={msg} />
    </div>
  );
}

type Event = { AT: string; TYPE: string; ACTOR: string; SUBMISSIONID: number | null; PAYLOAD: Record<string, unknown> };
type Answer = { AT: string; ISSUE: string; TIER: number; KIND: string; SCORE: number | null; RUBRIC_ROW: string; MISCONCEPTION: string; RATIONALE: string };
type Review = { VERSIONS: number[]; SUBMISSIONID: number | null;
  SUMMARY: { PATH: string; STATUS?: string; TIER?: number; MAXTIER?: number; CLOSED?: boolean; NOTES?: { TEXT: string; AT: string }[] } | null;
  ISSUES: { KEY: string; REQUIREMENT: string; CONCEPT: string; SYMPTOM: string; CATEGORY: string; CONFIDENCE: number | null; UNCERTAIN: boolean }[];
  ANSWERS: Answer[]; TIMELINE: Event[] };

const EVENT_TEXT: Record<string, (p: Record<string, unknown>) => string> = {
  evaluation: (p) => `Checked: ${p.route ?? ""}${p.tests_total ? ` (${p.tests_passed}/${p.tests_total} tests)` : ""}${p.reason_code ? ` · ${p.reason_code}` : ""}`,
  classification: (p) => `Category: ${p.category ?? ""}`,
  path_state: (p) => `${p.event}: path ${p.path}${p.tier ? `, hint level ${p.tier}` : ""}${p.issue ? ` on ${p.issue}` : ""}`,
  question_answered: (p) => p.kind === "answer" ? `Answer scored ${p.score ?? "—"}/2${p.rationale ? `: ${p.rationale}` : ""}` : `Message (${p.kind}), not scored`,
  instructor_comment: (p) => `Your comment: ${p.text}`,
  instructor_override: (p) => {
    const b = p.before as { tier: number; status: string }, a = p.after as { tier: number; status: string };
    return `Override: level ${b?.tier}→${a?.tier}, ${b?.status}→${a?.status}. Reason: ${p.reason}`;
  },
  session_closed: (p) => `Session closed${p.reason ? `: ${p.reason}` : ""}`,
  session_reopened: (p) => `Session reopened${p.reason ? `: ${p.reason}` : ""}`,
};

export function ReviewPanel({ assignmentId, studentId, onChanged }: { assignmentId: number; studentId: number; onChanged: () => void }) {
  const { request } = useWebSocket();
  const [data, setData] = useState<Review | null>(null);
  const [msg, setMsg] = useState<Msg>(null);
  const [busy, setBusy] = useState(false);
  const [comment, setComment] = useState("");
  const [tier, setTier] = useState("");
  const [status, setStatus] = useState("");
  const [reason, setReason] = useState("");

  const load = useCallback(async () => {
    const res = await request<Review>({ MESSAGE: { METHOD: "POST", INFO: "pathbReview", PARAMS: { ASSIGNMENTID: assignmentId, STUDENTID: studentId } } });
    setData(res);
  }, [request, assignmentId, studentId]);

  useEffect(() => { load().catch((e) => setMsg({ ok: false, text: (e as Error).message })); }, [load]);

  async function act(INFO: string, PARAMS: Record<string, unknown>, done: string) {
    setBusy(true);
    setMsg(null);
    try {
      await request({ MESSAGE: { METHOD: "POST", INFO, PARAMS: { ASSIGNMENTID: assignmentId, STUDENTID: studentId, ...PARAMS } } });
      setMsg({ ok: true, text: done });
      await load();
      onChanged();
      return true;
    } catch (e) {
      setMsg({ ok: false, text: (e as Error).message });
      return false;
    } finally {
      setBusy(false);
    }
  }

  if (!data) return <div style={{ padding: "8px 0" }}><Note msg={msg} />{!msg && <span className="muted">Loading review…</span>}</div>;
  const s = data.SUMMARY;
  const isB = s?.PATH === "B";
  const levels = Array.from({ length: s?.MAXTIER ?? 3 }, (_, i) => i + 1);
  return (
    <div style={{ padding: "8px 0" }}>
      {!data.SUBMISSIONID && <div className="note warn">The student hasn't opened the tutor for this assignment yet, so there is nothing to change.</div>}
      <div className="two">
        <div>
          <h3 style={{ fontSize: ".88rem" }}>Issues (latest version)</h3>
          {data.ISSUES.length ? <ol style={{ margin: 0, paddingLeft: 18, fontSize: ".85rem" }}>{data.ISSUES.map((i) => (
            <li key={i.KEY}><strong>{i.CONCEPT}</strong> <span className="mono">[{i.REQUIREMENT || i.KEY}]</span> · {i.CATEGORY}
              {i.CONFIDENCE != null && <> · AI {Math.round(i.CONFIDENCE * 100)}%</>}{i.UNCERTAIN && <> · <span className="pill p-warn">uncertain</span></>}
              {i.SYMPTOM && <div className="muted">{i.SYMPTOM}</div>}</li>))}</ol> : <p className="muted">No open issues.</p>}
          <h3 style={{ fontSize: ".88rem", marginTop: 10 }}>Scored answers</h3>
          {data.ANSWERS.filter((a) => a.KIND === "answer").length ? <ul className="tl">{data.ANSWERS.filter((a) => a.KIND === "answer").map((a, n) => (
            <li key={n}><div className="t">{a.AT} · {a.ISSUE} · level {a.TIER}</div>
              {a.SCORE != null ? `${a.SCORE}/2 (${a.RUBRIC_ROW})` : "unscored"}{a.MISCONCEPTION && ` · misconception: ${a.MISCONCEPTION}`}
              {a.RATIONALE && <div className="muted" style={{ fontSize: ".8rem" }}>{a.RATIONALE}</div>}</li>))}</ul>
            : <p className="muted">None yet.</p>}
        </div>
        <div>
          <h3 style={{ fontSize: ".88rem" }}>Timeline ({data.VERSIONS.length} version{data.VERSIONS.length === 1 ? "" : "s"})</h3>
          <ul className="tl" style={{ maxHeight: 280, overflowY: "auto" }}>{data.TIMELINE.map((e, n) => (
            <li key={n}><div className="t">{(e.AT || "").replace("T", " ").slice(0, 19)} · v{e.SUBMISSIONID} · {e.ACTOR}</div>
              <span style={{ fontSize: ".85rem" }}>{(EVENT_TEXT[e.TYPE] ?? (() => e.TYPE))(e.PAYLOAD || {})}</span></li>))}</ul>
        </div>
      </div>

      {data.SUBMISSIONID && <div className="two" style={{ marginTop: 10 }}>
        <div>
          <label htmlFor={`c-${assignmentId}-${studentId}`}>Comment to the student (shown in their chat)</label>
          <textarea id={`c-${assignmentId}-${studentId}`} rows={2} maxLength={1000} value={comment} onChange={(e) => setComment(e.target.value)} style={{ fontFamily: "inherit" }} />
          <button className="btn sm" style={{ marginTop: 6 }} disabled={busy || !comment.trim()}
            onClick={async () => { if (await act("pathbComment", { TEXT: comment }, "Comment sent.")) setComment(""); }}>Send comment</button>
          {!!s?.NOTES?.length && <div className="muted" style={{ fontSize: ".8rem", marginTop: 6 }}>{s.NOTES.length} comment(s) sent so far.</div>}
        </div>
        <div>
          <label htmlFor={`r-${assignmentId}-${studentId}`}>Reason (required for an override)</label>
          <input id={`r-${assignmentId}-${studentId}`} style={{ width: "100%" }} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
          {isB && <div className="row" style={{ marginTop: 6 }}>
            <select aria-label="Hint level" value={tier} onChange={(e) => setTier(e.target.value)}>
              <option value="">level {s?.TIER} (keep)</option>{levels.map((l) => <option key={l} value={l}>level {l}</option>)}</select>
            <select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="">{s?.STATUS} (keep)</option><option value="active">active (hints continue)</option><option value="escalated">escalated (no new hints)</option></select>
            <button className="btn sm sec" disabled={busy || reason.trim().length < 5 || (!tier && !status)}
              onClick={async () => { if (await act("pathbOverride", { TIER: tier ? Number(tier) : null, STATUS: status || null, REASON: reason }, "Override saved.")) { setTier(""); setStatus(""); setReason(""); } }}>Override</button>
          </div>}
          <div className="row" style={{ marginTop: 6 }}>
            {s?.CLOSED
              ? <button className="btn sm sec" disabled={busy} onClick={() => act("pathbReopen", { REASON: reason }, "Session reopened.")}>Reopen session</button>
              : <button className="btn sm sec" disabled={busy} onClick={() => act("pathbTerminate", { REASON: reason }, "Session closed. The student can't chat with the tutor until you reopen it.")}>Close session</button>}
            {s?.CLOSED && <span className="pill p-bad">closed</span>}
          </div>
        </div>
      </div>}
      <Note msg={msg} />
    </div>
  );
}

function download(name: string, text: string, type: string) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function ExportButtons({ assignmentId }: { assignmentId: number }) {
  const { request } = useWebSocket();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function run(kind: "json" | "csv") {
    setBusy(true);
    setError(null);
    try {
      const res = await request<{ JSON: unknown; CSV: string; FILENAME: string }>(
        { MESSAGE: { METHOD: "POST", INFO: "pathbExport", PARAMS: { ASSIGNMENTID: assignmentId } } }, 120_000);
      if (kind === "json") download(`${res.FILENAME}.json`, JSON.stringify(res.JSON, null, 2), "application/json");
      else download(`${res.FILENAME}.csv`, res.CSV, "text/csv");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return <span className="row" style={{ display: "inline-flex" }}>
    <button className="btn sec sm" disabled={busy} onClick={() => run("json")}>Export JSON</button>
    <button className="btn sec sm" disabled={busy} onClick={() => run("csv")}>Export CSV (events)</button>
    {error && <span className="pill p-bad" title={error}>export failed</span>}
  </span>;
}

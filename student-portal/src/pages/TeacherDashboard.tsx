import { Fragment, type FormEvent, type ReactNode, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useAuth } from "../contexts/AuthContext";
import { useWebSocket } from "../contexts/ClientContextProvider";
import { type Assignment, type PathInfo, type UploadKind, fileToBase64, toAssignment } from "../api/assignments";
import FileLinks from "../components/FileLinks";
import { ExportButtons, PathBSettings, ReviewPanel } from "../components/PathBControls";

// Teacher dashboard, laid out like the instructor dashboard redesign (instructor-dashboard-redesign
// branch: UMES topbar, pill tabs, stat cards, tables) but filled with real data from the server.
// Tabs: Overview (stats + roster), Classes and Students, Assignment Setup.
// "Add students" lets the teacher pick students (accounts that signed up as Student) to enroll.
// "New assignment" uploads a problem statement and rubric (PDF or DOCX) that students can open and
// the AI tutor reads, plus optional instructor instructions that only the teacher can open (the AI
// uses them only in the private Path B check, never in the student's chat).
// "Student Progress" shows where each student is: Path A (understanding review) or Path B (guided
// correction: hint level, current issue) and who has been escalated to the teacher.
type Row = Record<string, unknown>;
type Student = { id: number; NAME: string };
// One student's latest checked version of one assignment (server: AIService.course_progress)
type Progress = PathInfo & { STUDENTID: number; NAME: string; UPLOADS: number; ISSUES?: number; CONCEPT?: string;
  SYMPTOM?: string; DEFECT?: string; REQUIREMENT?: string; REASON?: string; CHECKEDAT?: string; BLOCKEDHINTS?: number;
  CATEGORY?: string | null; ISSUECATEGORY?: string; CONFIDENCE?: number | null; UNCERTAIN?: boolean; INCONCLUSIVE?: boolean;
  ANSWERS?: { SCORED: number; LAST: number | null; BEST: number | null; MAX: number } };
type Course = { id: number; name: string; assignments: Assignment[]; roster: number[]; progress: Record<number, Progress[]> };
type ProgressReply = { ASSIGNMENTS: { ASSIGNMENTID: number; HASINSTRUCTIONS: boolean; STUDENTS: Progress[] }[] };

type Tab = "overview" | "classes" | "setup" | "progress";
const TABS: [Tab, string][] = [["overview", "Overview"], ["classes", "Classes and Students"], ["setup", "Assignment Setup"], ["progress", "Student Progress"]];
const KINDS: UploadKind[] = ["assignment", "rubric", "instructions", "config"];

const Head = ({ title, sub }: { title: ReactNode; sub?: ReactNode }) => (
  <div className="head"><div><h1>{title}</h1>{sub != null && <p className="muted">{sub}</p>}</div></div>
);

const MAX_FILE_MB = 10; // same as the server's AssignmentService.MAX_FILE_BYTES
const DOC_TYPES = ".pdf,.docx";

// The "New assignment" form inside one class card
function NewAssignment({ course, onCreated }: { course: Course; onCreated: (a: Assignment) => void }) {
  const { request } = useWebSocket();
  const [open, setOpen] = useState(false);
  const [description, setDescription] = useState("");
  const [files, setFiles] = useState<Partial<Record<UploadKind, File>>>({});
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [formKey, setFormKey] = useState(0); // remounts the file inputs to clear them

  function pick(kind: UploadKind, f: File | undefined) {
    setMsg(null);
    if (f && kind === "config" && !/\.json$/i.test(f.name)) { setMsg({ ok: false, text: `${f.name} must be a .json assignment config.` }); return; }
    if (f && kind !== "config" && !/\.(pdf|docx)$/i.test(f.name)) { setMsg({ ok: false, text: `${f.name} must be a PDF or DOCX.` }); return; }
    if (f && f.size > MAX_FILE_MB * 1024 * 1024) { setMsg({ ok: false, text: `${f.name} is larger than ${MAX_FILE_MB} MB.` }); return; }
    setFiles((x) => ({ ...x, [kind]: f }));
  }

  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!description.trim() || saving) return;
    setSaving(true);
    setMsg(null);
    try {
      const FILES: Record<string, { NAME: string; DATA: string }> = {};
      for (const kind of KINDS) {
        const f = files[kind];
        if (f) FILES[kind] = { NAME: f.name, DATA: await fileToBase64(f) };
      }
      const res = await request<{ ASSIGNMENTID: number; DESCRIPTION: string; HASFILE: boolean; HASRUBRIC: boolean; HASINSTRUCTIONS: boolean; HASCONFIG: boolean; NOTEXT: string[] }>(
        { MESSAGE: { METHOD: "POST", INFO: "createAssignment", PARAMS: { COURSEID: course.id, DESCRIPTION: description.trim(), FILES } } },
        180_000);
      onCreated({ id: res.ASSIGNMENTID, courseName: course.name, description: res.DESCRIPTION, hasFile: res.HASFILE, hasRubric: res.HASRUBRIC, hasInstructions: res.HASINSTRUCTIONS });
      setDescription("");
      setFiles({});
      setFormKey((k) => k + 1);
      setOpen(false);
      setMsg({ ok: true, text: "Assignment created. Students in this class can see it now." + (res.HASCONFIG ? ""
        : " It has no test suite (config), so uploads will be sent to you for review instead of being checked automatically.") + (res.NOTEXT.length
        ? ` The text of the ${res.NOTEXT.join(" and ")} file couldn't be read (a scanned PDF?), so the AI won't see it.` : "") });
    } catch (err) {
      setMsg({ ok: false, text: `The assignment couldn't be created: ${(err as Error).message}` });
    } finally {
      setSaving(false);
    }
  }

  if (!open) {
    return <>
      <button className="btn sec sm" style={{ marginTop: 8 }} onClick={() => { setOpen(true); setMsg(null); }}>New assignment</button>
      {msg && <div className={"note " + (msg.ok ? "ok" : "bad")} role="status">{msg.text}</div>}
    </>;
  }
  return (
    <form className="new-asg" onSubmit={save} key={formKey}>
      <label htmlFor={`desc-${course.id}`}>Title and short description</label>
      <textarea id={`desc-${course.id}`} rows={3} maxLength={4000} required value={description}
        onChange={(e) => setDescription(e.target.value)} placeholder="e.g. Homework 2: Loops. Write sum_even(nums)…" />
      <label htmlFor={`asg-${course.id}`}>Assignment Document (PDF or DOCX, optional)</label>
      <input id={`asg-${course.id}`} type="file" accept={DOC_TYPES} onChange={(e) => pick("assignment", e.target.files?.[0])} />
      <label htmlFor={`rub-${course.id}`}>Rubric (PDF or DOCX, optional)</label>
      <input id={`rub-${course.id}`} type="file" accept={DOC_TYPES} onChange={(e) => pick("rubric", e.target.files?.[0])} />
      <label htmlFor={`ins-${course.id}`}>Instructor instructions (PDF or DOCX, optional, private)</label>
      <input id={`ins-${course.id}`} type="file" accept={DOC_TYPES} onChange={(e) => pick("instructions", e.target.files?.[0])} />
      <label htmlFor={`cfg-${course.id}`}>Test suite and Path B setup (config.json, optional, private)</label>
      <input id={`cfg-${course.id}`} type="file" accept=".json,application/json" onChange={(e) => pick("config", e.target.files?.[0])}
        aria-describedby={`cfg-help-${course.id}`} />
      <p className="muted" style={{ fontSize: ".8rem", margin: "6px 0 0" }}>
        Students can open the assignment document and the rubric, and the AI tutor reads both. The instructor
        instructions (for example your reference solution, defect key and hint ladder) are private: only you
        can open them, and the AI uses them only to check submissions, never in the student's chat. The AI
        never gives a grade.</p>
      <p className="muted" id={`cfg-help-${course.id}`} style={{ fontSize: ".8rem", margin: "6px 0 0" }}>
        The config holds your tests (with hidden expected outputs), the requirements and learning outcomes they
        check, and your hint ladder. Uploads are checked against it without the AI, and only failing work goes to
        guided correction. Without a config, uploads are sent to you for review. Examples are in the
        repository's Datasets folder.</p>
      {msg && <div className={"note " + (msg.ok ? "ok" : "bad")} role="status">{msg.text}</div>}
      <div className="row" style={{ marginTop: 10 }}>
        <button className="btn" type="submit" disabled={!description.trim() || saving}>{saving ? "Uploading…" : "Create assignment"}</button>
        <button className="btn sec" type="button" disabled={saving} onClick={() => { setOpen(false); setMsg(null); }}>Cancel</button>
      </div>
    </form>
  );
}

export default function TeacherDashboard() {
  const { request, isConnected } = useWebSocket();
  const { serverUser, serverError } = useAuth();
  const [courses, setCourses] = useState<Course[] | null>(null); // null = still loading
  const [students, setStudents] = useState<Student[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [picked, setPicked] = useState<Record<number, number[]>>({}); // course id -> student ids ticked
  const [busy, setBusy] = useState<number | null>(null); // course id being changed
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [newName, setNewName] = useState("");
  const [creating, setCreating] = useState(false);
  const [createMsg, setCreateMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [settingsOpen, setSettingsOpen] = useState<number | null>(null); // assignment id (Path B settings)
  const [reviewOpen, setReviewOpen] = useState<string | null>(null);     // "<assignment>:<student>" (Review panel)
  const [params, setParams] = useSearchParams();
  const tab: Tab = TABS.some(([t]) => t === params.get("tab")) ? params.get("tab") as Tab : "overview";
  const go = (t: Tab) => setParams(t === "overview" ? {} : { tab: t }, { replace: true });

  const get = useCallback((INFO: string, BY: string | null, PARAMS: Row) =>
    request<Row[]>({ MESSAGE: { METHOD: "GET", INFO, ...(BY ? { BY } : {}), PARAMS } }), [request]);

  const rosterOf = useCallback(async (courseId: number) =>
    (await get("Enrollement", "Course", { CourseID: courseId })).map((e) => Number(e.Student_id)), [get]);

  // Path A / Path B progress per assignment, and which assignments have private instructions
  const progressOf = useCallback(async (courseId: number) => {
    const res = await request<ProgressReply>({ MESSAGE: { METHOD: "POST", INFO: "assignmentProgress", PARAMS: { COURSEID: courseId } } })
      .catch(() => ({ ASSIGNMENTS: [] } as ProgressReply));
    return {
      byAssignment: Object.fromEntries(res.ASSIGNMENTS.map((a) => [a.ASSIGNMENTID, a.STUDENTS])) as Record<number, Progress[]>,
      private: new Set(res.ASSIGNMENTS.filter((a) => a.HASINSTRUCTIONS).map((a) => a.ASSIGNMENTID)),
    };
  }, [request]);
  const [refreshing, setRefreshing] = useState(false);
  async function refreshProgress() {
    if (!courses?.length || refreshing) return;
    setRefreshing(true);
    const fresh = await Promise.all(courses.map((c) => progressOf(c.id)));
    setCourses((cs) => cs && cs.map((c) => {
      const i = courses.findIndex((x) => x.id === c.id);
      return i < 0 ? c : { ...c, progress: fresh[i].byAssignment };
    }));
    setRefreshing(false);
  }

  useEffect(() => {
    if (!serverUser) { setCourses(null); return; }
    let alive = true;
    setLoadError(null);
    (async () => {
      const [rows, list] = await Promise.all([
        get("getCourseInfo", "teacherID", { teacherID: serverUser.id }),
        request<Student[]>({ MESSAGE: { METHOD: "GET", INFO: "StudentList", PARAMS: {} } }),
      ]);
      const found: Course[] = [];
      for (const c of rows) {
        const id = Number(c.id);
        const name = String(c.Course_Name ?? `Course ${id}`);
        const [asgs, roster, progress] = await Promise.all([get("AssignmentInfo", "CourseID", { COURSEID: id }), rosterOf(id), progressOf(id)]);
        found.push({ id, name, roster, progress: progress.byAssignment,
          assignments: asgs.map((a) => ({ ...toAssignment(a, name), hasInstructions: progress.private.has(Number(a.id)) })) });
      }
      if (!alive) return;
      setStudents(list);
      setCourses(found);
    })().catch((e: Error) => { if (alive) { setCourses([]); setLoadError(e.message); } });
    return () => { alive = false; };
  }, [serverUser, get, request, rosterOf, progressOf]);

  function toggle(courseId: number, studentId: number) {
    setPicked((p) => {
      const cur = p[courseId] ?? [];
      return { ...p, [courseId]: cur.includes(studentId) ? cur.filter((x) => x !== studentId) : [...cur, studentId] };
    });
  }

  // enrollStudent / unenrollStudent for each student, then reload the class list from the server
  async function change(course: Course, studentIds: number[], add: boolean) {
    if (!studentIds.length) return;
    setBusy(course.id);
    setNotes((n) => ({ ...n, [course.id]: "" }));
    const failed: string[] = [];
    for (const sid of studentIds) {
      try {
        await request({ MESSAGE: { METHOD: "POST", INFO: add ? "enrollStudent" : "unenrollStudent",
          PARAMS: { COURSEID: course.id, STUDENTID: sid } } });
      } catch (e) {
        failed.push(`${nameOf(sid)}: ${(e as Error).message}`);
      }
    }
    try {
      const roster = await rosterOf(course.id);
      setCourses((cs) => cs && cs.map((c) => (c.id === course.id ? { ...c, roster } : c)));
    } catch { /* keep the old list */ }
    if (add) setPicked((p) => ({ ...p, [course.id]: [] }));
    const done = studentIds.length - failed.length;
    setNotes((n) => ({ ...n, [course.id]: failed.length
      ? `Some changes failed. ${failed.join(" ")}`
      : add ? `Added ${done} student${done === 1 ? "" : "s"}.` : "Student removed." }));
    setBusy(null);
  }

  async function createClass(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const name = newName.trim();
    if (!name || creating) return;
    setCreating(true);
    setCreateMsg(null);
    try {
      const res = await request<{ COURSEID: number; NAME: string }>({ MESSAGE: { METHOD: "POST", INFO: "createCourse", PARAMS: { NAME: name } } });
      setCourses((cs) => [{ id: res.COURSEID, name: res.NAME, assignments: [], roster: [], progress: {} }, ...(cs ?? [])]);
      setNewName("");
      setCreateMsg({ ok: true, text: `Created ${res.NAME}. Add students to it below.` });
    } catch (err) {
      setCreateMsg({ ok: false, text: `The class couldn't be created: ${(err as Error).message}` });
    } finally {
      setCreating(false);
    }
  }

  const nameOf = (id: number) => students.find((s) => s.id === id)?.NAME ?? `Student ${id}`;

  let status: string | null = null;
  if (!isConnected) status = "The dashboard needs the server. Start Server/SocketServer.py.";
  else if (serverError) status = `The server couldn't verify your sign in: ${serverError}`;
  else if (!serverUser || courses === null) status = "Loading your classes…";
  else if (loadError) status = `Your classes couldn't be loaded: ${loadError}`;

  const firstName = serverUser?.NAME?.split(" ")[0];
  const list = courses ?? [];
  const enrolled = new Set(list.flatMap((c) => c.roster));
  const allAssignments = list.flatMap((c) => c.assignments);
  const allProgress = list.flatMap((c) => Object.values(c.progress).flat());
  const escalated = allProgress.filter((p) => p.STATUS === "escalated").length;
  const noClass = <div className="note">You don't have a class yet. Create one under <button className="btn sec sm" onClick={() => go("classes")}>Classes and Students</button></div>;

  /* ---------- Overview: stat cards + roster (like the redesign's Overview) ---------- */
  function Overview() {
    const stats: [string, number][] = [
      ["Classes", list.length],
      ["Students enrolled", enrolled.size],
      ["Assignments", allAssignments.length],
      ["Assignments with a rubric", allAssignments.filter((a) => a.hasRubric).length],
      ["Escalated to you", escalated],
    ];
    return <>
      <Head title="Overview" sub={(firstName ? `Welcome back, ${firstName}. ` : "") + "Your classes at a glance."} />
      <div className="grid">
        {stats.map(([label, n]) => <div className="card" key={label}><div className="muted">{label}</div><div className="stat">{n}</div></div>)}
      </div>
      {!list.length ? noClass : <>
        <div className="card">
          <h3>Classes</h3>
          <div className="scroll"><table>
            <thead><tr><th>Class</th><th>Students</th><th>Assignments</th><th>Files</th></tr></thead>
            <tbody>{list.map((c) => (
              <tr key={c.id} className="click" onClick={() => go("classes")}>
                <td>{c.name}</td>
                <td className="mono">{c.roster.length}</td>
                <td className="mono">{c.assignments.length}</td>
                <td>{c.assignments.some((a) => a.hasFile || a.hasRubric)
                  ? <span className="pill p-ok">uploaded</span> : <span className="pill p-mute">none yet</span>}</td>
              </tr>
            ))}</tbody>
          </table></div>
        </div>
        <div className="card">
          <h3>Roster</h3>
          {enrolled.size ? <div className="scroll"><table>
            <thead><tr><th>Student</th><th>Classes</th></tr></thead>
            <tbody>{[...enrolled].sort((a, b) => nameOf(a).localeCompare(nameOf(b))).map((sid) => (
              <tr key={sid}>
                <td>{nameOf(sid)}</td>
                <td><span className="row" style={{ gap: 4 }}>{list.filter((c) => c.roster.includes(sid)).map((c) =>
                  <span key={c.id} className="pill p-info">{c.name}</span>)}</span></td>
              </tr>
            ))}</tbody>
          </table></div> : <p className="muted">No students enrolled yet. Add them under Classes and Students.</p>}
        </div>
      </>}
    </>;
  }

  /* ---------- Classes and Students: create a class, manage each roster ---------- */
  function Classes() {
    return <>
      <Head title="Classes and Students" sub="Create a class, then choose the students who belong in it. They'll see its assignments on their dashboard." />
      <form className="card" onSubmit={createClass}>
        <h3>Create a class</h3>
        <div className="row">
          <input aria-label="Class name" placeholder="e.g. CSDP 222: Intro to Programming" maxLength={120}
            value={newName} onChange={(e) => setNewName(e.target.value)} style={{ flex: "1 1 260px" }} />
          <button className="btn" type="submit" disabled={!newName.trim() || creating}>{creating ? "Creating…" : "Create class"}</button>
        </div>
        {createMsg && <div className={"note " + (createMsg.ok ? "ok" : "bad")} role="status">{createMsg.text}</div>}
      </form>
      {list.map((c) => {
        const available = students.filter((st) => !c.roster.includes(st.id));
        const ticked = picked[c.id] ?? [];
        const isBusy = busy === c.id;
        return (
          <div className="card" key={c.id}>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <h3>{c.name}</h3>
              <span className="muted">{c.roster.length} student{c.roster.length === 1 ? "" : "s"} · {c.assignments.length} assignment{c.assignments.length === 1 ? "" : "s"}</span>
            </div>
            <div className="two" style={{ marginTop: 6 }}>
              <div>
                <h3 style={{ fontSize: ".9rem" }}>Students in this class</h3>
                {c.roster.length ? (
                  <ul className="roster">
                    {c.roster.map((sid) => (
                      <li key={sid}>
                        <span>{nameOf(sid)}</span>
                        <button className="btn sec sm" disabled={isBusy} onClick={() => change(c, [sid], false)}>Remove</button>
                      </li>
                    ))}
                  </ul>
                ) : <p className="muted">No students yet. Add some from the list.</p>}
              </div>
              <div>
                <h3 style={{ fontSize: ".9rem" }}>Add students</h3>
                {available.length ? (
                  <ul className="picker">
                    {available.map((st) => (
                      <li key={st.id}>
                        <label>
                          <input type="checkbox" checked={ticked.includes(st.id)} disabled={isBusy} onChange={() => toggle(c.id, st.id)} />
                          {st.NAME}
                        </label>
                      </li>
                    ))}
                  </ul>
                ) : <p className="muted">{students.length ? "Every student is already in this class." : "No student accounts yet. Students appear here after they sign up and sign in once."}</p>}
                <button className="btn" style={{ marginTop: 8 }} disabled={!ticked.length || isBusy} onClick={() => change(c, ticked, true)}>
                  {isBusy ? "Saving…" : ticked.length ? `Add ${ticked.length} selected` : "Add selected"}
                </button>
              </div>
            </div>
            {notes[c.id] && <div className={"note" + (notes[c.id].startsWith("Some") ? " bad" : " ok")} role="status">{notes[c.id]}</div>}
          </div>
        );
      })}
    </>;
  }

  /* ---------- Assignment Setup: assignments + their files, per class ---------- */
  function Setup() {
    return <>
      <Head title="Assignment Setup" sub="Add assignments with a problem statement, a rubric and private instructor instructions (PDF or DOCX). Students can open the problem statement and rubric only." />
      {!list.length ? noClass : list.map((c) => (
        <div className="card" key={c.id}>
          <h3>{c.name}</h3>
          {c.assignments.length ? (
            <div className="scroll"><table>
              <thead><tr><th>Assignment</th><th>Problem statement</th><th>Rubric</th><th>Instructions</th><th></th><th>Path B</th></tr></thead>
              <tbody>{c.assignments.map((a) => (<Fragment key={a.id}>
                <tr>
                  <td>{a.description || `Assignment ${a.id}`}</td>
                  <td>{a.hasFile ? <span className="pill p-ok">uploaded</span> : <span className="pill p-mute">none</span>}</td>
                  <td>{a.hasRubric ? <span className="pill p-ok">uploaded</span> : <span className="pill p-mute">none</span>}</td>
                  <td>{a.hasInstructions ? <span className="pill p-info">private</span> : <span className="pill p-mute">none</span>}</td>
                  <td><FileLinks a={a} /></td>
                  <td><button className="btn sec sm" aria-expanded={settingsOpen === a.id}
                    onClick={() => setSettingsOpen(settingsOpen === a.id ? null : a.id)}>{settingsOpen === a.id ? "Hide settings" : "Settings"}</button></td>
                </tr>
                {settingsOpen === a.id && <tr><td colSpan={6}><PathBSettings assignmentId={a.id} /></td></tr>}
              </Fragment>))}</tbody>
            </table></div>
          ) : <p className="muted">No assignments yet.</p>}
          <NewAssignment course={c} onCreated={(a) =>
            setCourses((cs) => cs && cs.map((x) => (x.id === c.id ? { ...x, assignments: [...x.assignments, a] } : x)))} />
        </div>
      ))}
    </>;
  }

  /* ---------- Student Progress: Path A / Path B per student, escalations ---------- */
  function StudentProgress() {
    const pathCell = (p: Progress) => {
      if (p.PATH === "B" && p.STATUS === "escalated") return <span className="pill p-bad">Escalated to you</span>;
      if (p.PATH === "B") return <span className="pill p-warn">Guided correction · hint {p.TIER} of {p.MAXTIER}</span>;
      if (p.PATH === "A") return <span className="pill p-ok">{p.STATUS === "resolved" ? "Fixed · understanding review" : "Understanding review"}</span>;
      if (p.PATH === "MANUAL") return <span className="pill p-bad" title={p.REASON}>Needs your review</span>;
      return <span className="pill p-mute">not checked yet</span>;
    };
    return <>
      <Head title="Student Progress" sub="Each upload is checked against your test suite (config), without the AI. Work that fails the tests gets guided correction (Path B): one failing requirement at a time, with hints that get more focused each time they re-upload and it still fails. After the last hint level it is escalated to you. If an assignment has no test suite (or the checks have no result for a file), the AI judges the work instead and the row says so. Work that does something prohibited, or that the AI can't judge, needs your review. In Path B the student's answers to the tutor's questions are scored 0–2 (only you see the scores); they guide the tutor, not the grade." />
      <div className="row"><button className="btn sec sm" onClick={refreshProgress} disabled={refreshing}>{refreshing ? "Refreshing…" : "Refresh"}</button></div>
      {!list.length ? noClass : list.map((c) => (
        <div className="card" key={c.id}>
          <h3>{c.name}</h3>
          {!c.assignments.length ? <p className="muted">No assignments yet.</p> : c.assignments.map((a) => {
            const rows = c.progress[a.id] ?? [];
            return (
              <div key={a.id} style={{ marginTop: 10 }}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <h3 style={{ fontSize: ".9rem", margin: 0 }}>{a.description || `Assignment ${a.id}`}</h3>
                  {rows.length > 0 && <ExportButtons assignmentId={a.id} />}
                </div>
                {rows.length ? <div className="scroll"><table>
                  <thead><tr><th>Student</th><th>Uploads</th><th>Where they are</th><th>Current issue (only you see this)</th><th>Fixed</th><th></th></tr></thead>
                  <tbody>{rows.map((p) => { const key = `${a.id}:${p.STUDENTID}`; return (<Fragment key={p.STUDENTID}>
                    <tr>
                      <td>{p.NAME}</td>
                      <td className="mono">{p.UPLOADS}</td>
                      <td>{pathCell(p)}{p.TESTS && <div className="muted mono" style={{ fontSize: ".8rem" }}>tests {p.TESTS.PASSED}/{p.TESTS.TOTAL}</div>}
                        {p.JUDGEDBY === "AI" && <div className="muted" style={{ fontSize: ".8rem" }}>judged by the AI (no test results)</div>}
                        {p.PATH === "MANUAL" && p.REASON && <div className="muted" style={{ fontSize: ".8rem" }}>{p.REASON}</div>}</td>
                      <td>{p.PATH === "B" ? <>
                        <strong>{p.CONCEPT}</strong>{p.REQUIREMENT ? <span className="mono"> [{p.REQUIREMENT}]</span> : null}{p.DEFECT ? <span className="mono"> ({p.DEFECT})</span> : null}
                        {p.SYMPTOM && <div className="muted" style={{ fontSize: ".8rem" }}>{p.SYMPTOM}</div>}
                        <div className="muted" style={{ fontSize: ".8rem" }}>type: {p.ISSUECATEGORY ?? p.CATEGORY}
                          {p.JUDGEDBY === "AI" ? " · found by the AI check" : p.CONFIDENCE != null ? ` · AI confidence ${Math.round(p.CONFIDENCE * 100)}%` : " · worded from your requirement text"}</div>
                        {p.INCONCLUSIVE && <span className="pill p-bad">Contradictory evidence: please review</span>}
                        {!p.INCONCLUSIVE && p.UNCERTAIN && <span className="pill p-warn">Uncertain diagnosis</span>}
                        {p.ANSWERS && p.ANSWERS.SCORED > 0 && <div className="muted" style={{ fontSize: ".8rem" }}
                          title="The student's replies to the tutor's questions, scored 0-2 against the answer rubric (only you see this)">
                          answers: last {p.ANSWERS.LAST}/{p.ANSWERS.MAX}, best {p.ANSWERS.BEST}/{p.ANSWERS.MAX} ({p.ANSWERS.SCORED} scored)</div>}
                        {(p.ISSUES ?? 0) > 1 && <div className="muted" style={{ fontSize: ".8rem" }}>{(p.ISSUES ?? 0) - 1} more after this one</div>}
                      </> : <span className="muted">—</span>}</td>
                      <td className="mono">{p.FIXED ?? 0}</td>
                      <td><button className="btn sec sm" aria-expanded={reviewOpen === key}
                        onClick={() => setReviewOpen(reviewOpen === key ? null : key)}>{reviewOpen === key ? "Close" : "Review"}</button>
                        {p.CLOSED && <div><span className="pill p-bad" style={{ marginTop: 4 }}>chat closed</span></div>}</td>
                    </tr>
                    {reviewOpen === key && <tr><td colSpan={6}><ReviewPanel assignmentId={a.id} studentId={p.STUDENTID} onChanged={refreshProgress} /></td></tr>}
                  </Fragment>); })}</tbody>
                </table></div> : <p className="muted">No uploads yet.</p>}
              </div>
            );
          })}
        </div>
      ))}
    </>;
  }

  // Called as plain functions (not <Overview />) so typing in a form doesn't remount it and lose focus
  const view = { overview: Overview, classes: Classes, setup: Setup, progress: StudentProgress }[tab];

  return (
    <>
      <div className="topbar">
        <div className="brand">Understanding Review</div>
        <div className="who">
          <span>{serverUser?.NAME}</span>
          <span className="pill p-info">teacher</span>
        </div>
      </div>
      <div className="shell">
        <nav className="rail" aria-label="Sections">
          {TABS.map(([id, label]) => <button key={id} className={tab === id ? "on" : ""} aria-current={tab === id ? "page" : undefined} onClick={() => go(id)}>{label}</button>)}
        </nav>
        <main className="main">
          {status ? <div className="note">{status}</div> : view()}
        </main>
      </div>
    </>
  );
}

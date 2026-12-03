import { useState } from "react";
import { useWebSocket } from "../contexts/ClientContextProvider";
import { type Assignment, type FileKind, openAssignmentFile } from "../api/assignments";

// "View assignment" (problem statement) / "View rubric" buttons for an assignment (teacher and student dashboards),
// plus "View instructions" on the teacher's dashboard (the server refuses that file to students)
export default function FileLinks({ a }: { a: Assignment }) {
  const { request } = useWebSocket();
  const [error, setError] = useState("");
  if (!a.hasFile && !a.hasRubric && !a.hasInstructions) return null;
  const view = (kind: FileKind) => { setError(""); openAssignmentFile(request, a.id, kind).catch((e: Error) => setError(e.message)); };
  return (
    <span className="row" style={{ gap: 6 }}>
      {a.hasFile && <button type="button" className="btn sec sm" onClick={() => view("assignment")}>View assignment</button>}
      {a.hasRubric && <button type="button" className="btn sec sm" onClick={() => view("rubric")}>View rubric</button>}
      {a.hasInstructions && <button type="button" className="btn sec sm" onClick={() => view("instructions")}
        title="Only you can open this file">View instructions (private)</button>}
      {error && <span className="muted" role="alert">{error}</span>}
    </span>
  );
}

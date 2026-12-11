"""
Instructor controls for Path B (guide P2-FR-13, Docs/PathB_Conformance_Plan.md Step 4).

Teacher-only, own course only (TeacherService._own_course). Every action is written to PathB_Events
with actor "teacher:<USER id>", so the event log is the audit trail.

  pathbSettings   read / save the assignment's Path B settings (max hint level, questions per level,
                  confidence threshold). Saved next to the config; they override its policy block
                  without changing the config itself.
  pathbReview     one student's Path B view for an assignment: latest state (issues, evidence, scored
                  answers, hint-validator log, notes) and the event timeline across all their versions.
  pathbComment    a note the student sees in their chat (latest checked version; carried to new uploads).
  pathbOverride   set the hint level and/or status (active / escalated) of the latest Path B state.
                  A reason is required.
  pathbTerminate  close the student's tutoring session for this assignment (carried to new uploads).
  pathbReopen     open it again.
  pathbExport     JSON + CSV of every event, evaluation record, state and chat message of an assignment.

Changes to a conversation's state go through AIService's per-conversation lock, like the chat does.
"""
import csv
import io
import json
import time
import traceback

import PathB
from AgentInterface import dump_conversation, load_conversation, visible

MAX_NOTE_CHARS = 1000
MAX_NOTES = 20
MIN_REASON_CHARS = 5
MAX_REASON_CHARS = 500

# name -> (type, min, max, default, help)
SETTINGS = {
    "max_tier": (int, 1, 3, PathB.MAX_TIER,
                 "Hint levels before a still-failing issue is sent to you"),
    "max_questions_per_level": (int, 1, 10, PathB.MAX_QUESTIONS_PER_LEVEL,
                                "Answered tutor questions per hint level before the student is asked to re-upload"),
    "confidence_threshold": (float, 0.0, 1.0, PathB.CONFIDENCE_THRESHOLD,
                             "AI diagnoses below this confidence are flagged uncertain"),
}


def ok(message):
    return {"Response Code": "200", "MESSAGE": message}


def err(code, text):
    return {"Response Code": code, "MESSAGE": {"ERROR": text}}


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def validate_settings(raw):
    """(settings, problems). Only known keys; None or "" removes a key (back to the config/default)."""
    if not isinstance(raw, dict):
        return None, ["SETTINGS must be an object"]
    out, problems = {}, []
    for key, value in raw.items():
        if key not in SETTINGS:
            problems.append(f"unknown setting {key!r}")
            continue
        if value is None or value == "":
            continue
        kind, lo, hi, _, _ = SETTINGS[key]
        try:
            if isinstance(value, bool) or (kind is int and float(value) != int(float(value))):
                raise ValueError
            value = kind(value)
        except (TypeError, ValueError):
            problems.append(f"{key} must be a {'whole number' if kind is int else 'number'}")
            continue
        if not lo <= value <= hi:
            problems.append(f"{key} must be from {lo} to {hi}")
            continue
        out[key] = value
    return out, problems


def effective_policy(config, settings):
    """The policy AIService uses: defaults < config.policy < instructor settings."""
    policy = {k: v[3] for k, v in SETTINGS.items()}
    policy.update({k: v for k, v in ((config or {}).get("policy") or {}).items() if v is not None})
    policy.update(settings or {})
    return policy


def _reason(text):
    return text.strip()[:MAX_REASON_CHARS] if isinstance(text, str) else ""


def _history_entry(state, event, actor, **extra):
    return {"version": state.get("version", 1), "submission": state.get("submission"), "event": event,
            "path": state.get("path"), "tier": state.get("tier", 0), "issues": len(state.get("issues", [])),
            "at": now(), "actor": actor, **extra}


class PathBInstructor:
    def __init__(self, database, ai, assignments, teachers):
        self.db = database
        self.ai = ai                    # AIService: its per-conversation lock
        self.assignments = assignments  # AssignmentService: config + settings storage
        self.teachers = teachers        # TeacherService: own-course check

    # ---------------------------------------------------------------- helpers
    def _own_assignment(self, user_id, assignment_id):
        assignment = self.db.one(self.db.getAssignment(assignment_id))
        if assignment is None:
            return None, err("404", f"Assignment {assignment_id} not found")
        problem = self.teachers._own_course(user_id, assignment["Course_id"])
        return (None, problem) if problem else (assignment, None)

    def _enrolled(self, assignment, student_id):
        return any(e.get("Student_id") == student_id for e in self.db.getEnrollmentByCourse(assignment["Course_id"]))

    def _latest_conversation(self, assignment, student_id):
        """(submission id, conversation row) of the student's newest version that has a chat, or (None, None)."""
        versions = [s["id"] for s in self.db.getSubmissionsFor(assignment["id"], student_id)]
        rows = {r["id"]: r for r in self.db.getAiConversationsByIds(versions)} if versions else {}
        sid = next((v for v in versions if v in rows), None)
        return sid, (self.db.one(self.db.getAiConversation(sid)) if sid else None)

    def _change_state(self, user_id, assignment_id, student_id, change, path_b_only=False):
        """Loads the latest state, applies change(state) -> (event type, payload) or an error response,
        saves it and logs the event. Returns the response."""
        assignment, problem = self._own_assignment(user_id, assignment_id)
        if problem:
            return problem
        if not self._enrolled(assignment, student_id):
            return err("404", "That student isn't in this class")
        sid, _ = self._latest_conversation(assignment, student_id)
        if sid is None:
            return err("409", "The student hasn't opened the tutor for this assignment yet")
        with self.ai._lock_for(sid):
            convo = self.db.one(self.db.getAiConversation(sid))
            history, state = load_conversation(convo.get("Responses"))
            if not state:
                return err("409", "This chat has no Path A/B state (general tutor only)")
            if path_b_only and state.get("path") != PathB.PATH_B:
                return err("409", "Only a Path B session's level or status can be changed")
            result = change(state)
            if "Response Code" in result:
                return result
            etype, payload = result["event"], result["payload"]
            state["history"] = (state.get("history") or []) + [_history_entry(state, etype, f"teacher:{user_id}")]
            self.db.updateAIConversation(sid, dump_conversation(history, state), convo.get("Tokens_used") or 0)
        self.db.logEvent(sid, student_id, assignment_id, etype, payload, actor=f"teacher:{user_id}")
        return ok({"SUBMISSIONID": sid, **PathB.summary(state)})

    # --------------------------------------------------------------- settings
    def settings(self, user_id, assignment_id, new=None):
        assignment, problem = self._own_assignment(user_id, assignment_id)
        if problem:
            return problem
        config = self.assignments.config(assignment)
        if new is not None:
            cleaned, problems = validate_settings(new)
            if problems:
                return err("400", "; ".join(problems))
            before = self.assignments.settings(assignment)
            try:
                self.assignments.save_settings(assignment, cleaned)
            except Exception as e:
                traceback.print_exc()
                return err("500", f"Could not save the settings: {e}")
            self.db.logEvent(None, None, assignment_id, "instructor_settings",
                             {"before": before, "after": cleaned}, actor=f"teacher:{user_id}")
        saved = self.assignments.settings(assignment)
        return ok({"ASSIGNMENTID": assignment_id, "SAVED": saved, "HASCONFIG": config is not None,
                   "CONFIGPOLICY": (config or {}).get("policy") or {},
                   "EFFECTIVE": effective_policy(config, saved),
                   "FIELDS": [{"NAME": k, "MIN": v[1], "MAX": v[2], "DEFAULT": v[3], "HELP": v[4],
                               "TYPE": v[0].__name__} for k, v in SETTINGS.items()]})

    # ----------------------------------------------------------------- review
    def review(self, user_id, assignment_id, student_id):
        assignment, problem = self._own_assignment(user_id, assignment_id)
        if problem:
            return problem
        versions = [s["id"] for s in self.db.getSubmissionsFor(assignment_id, student_id)]
        sid, convo = self._latest_conversation(assignment, student_id)
        state = load_conversation(convo.get("Responses"))[1] if convo else None
        events = self.db.eventsFor(versions) if versions else []
        return ok({
            "ASSIGNMENTID": assignment_id, "STUDENTID": student_id, "VERSIONS": versions, "SUBMISSIONID": sid,
            "SUMMARY": PathB.summary(state) if state else None,
            "ISSUES": [{"KEY": i.get("key"), "REQUIREMENT": i.get("requirement"), "CONCEPT": i.get("concept"),
                        "SYMPTOM": i.get("symptom"), "CATEGORY": i.get("category"),
                        "CONFIDENCE": (i.get("diagnosis") or {}).get("confidence"),
                        "UNCERTAIN": bool((i.get("diagnosis") or {}).get("uncertain"))}
                       for i in (state or {}).get("issues", [])],
            "ANSWERS": [{k.upper(): a.get(k) for k in ("at", "issue", "tier", "kind", "score", "rubric_row",
                                                       "misconception", "rationale")}
                        for a in (state or {}).get("answers", [])],
            "BLOCKEDHINTS": [e for e in (state or {}).get("log", []) if not e.get("ok")],
            "TIMELINE": [{"AT": e.get("created_at"), "TYPE": e.get("type"), "ACTOR": e.get("actor"),
                          "SUBMISSIONID": e.get("submission_id"), "PAYLOAD": e.get("payload")} for e in events],
        })

    # ------------------------------------------------------- notes, overrides
    def comment(self, user_id, assignment_id, student_id, text):
        text = text.strip() if isinstance(text, str) else ""
        if not text:
            return err("400", "The comment is empty")
        if len(text) > MAX_NOTE_CHARS:
            return err("400", f"The comment is too long (max {MAX_NOTE_CHARS} characters)")

        def change(state):
            state["notes"] = ((state.get("notes") or []) + [{"text": text, "by": user_id, "at": now()}])[-MAX_NOTES:]
            return {"event": "instructor_comment", "payload": {"text": text}}
        return self._change_state(user_id, assignment_id, student_id, change)

    def override(self, user_id, assignment_id, student_id, tier, status, reason):
        reason = _reason(reason)
        if len(reason) < MIN_REASON_CHARS:
            return err("400", "A reason is required for an override")

        def change(state):
            max_tier = state.get("max_tier", PathB.MAX_TIER)
            new_tier = state.get("tier", 1) if tier in (None, "") else tier
            new_status = state.get("status") if status in (None, "") else status
            if isinstance(new_tier, bool) or not isinstance(new_tier, int) or not 1 <= new_tier <= max_tier:
                return err("400", f"TIER must be from 1 to {max_tier}")
            if new_status not in (PathB.ACTIVE, PathB.ESCALATED):
                return err("400", 'STATUS must be "active" or "escalated"')
            if not state.get("issues"):
                return err("409", "This Path B state has no open issue")
            before = {"tier": state.get("tier"), "status": state.get("status")}
            state["tier"], state["status"] = new_tier, new_status
            return {"event": "instructor_override",
                    "payload": {"before": before, "after": {"tier": new_tier, "status": new_status},
                                "reason": reason, "issue": state["issues"][0].get("key")}}
        return self._change_state(user_id, assignment_id, student_id, change, path_b_only=True)

    def terminate(self, user_id, assignment_id, student_id, reason):
        reason = _reason(reason)

        def change(state):
            if state.get("closed"):
                return err("409", "The session is already closed")
            state["closed"] = {"by": user_id, "at": now(), "reason": reason}
            return {"event": "session_closed", "payload": {"reason": reason}}
        return self._change_state(user_id, assignment_id, student_id, change)

    def reopen(self, user_id, assignment_id, student_id, reason):
        reason = _reason(reason)

        def change(state):
            if not state.get("closed"):
                return err("409", "The session is not closed")
            closed = state.pop("closed")
            return {"event": "session_reopened", "payload": {"reason": reason, "closed": closed}}
        return self._change_state(user_id, assignment_id, student_id, change)

    # ----------------------------------------------------------------- export
    def export(self, user_id, assignment_id):
        assignment, problem = self._own_assignment(user_id, assignment_id)
        if problem:
            return problem
        db = self.db
        subs = sorted(db.getSubmissionsByAssignments([assignment_id]), key=lambda s: s["id"])
        ids = [s["id"] for s in subs]
        names = {u["id"]: u["NAME"] for u in db.getUsersByIds({s["Student_id"] for s in subs})}
        convos = {r["id"]: load_conversation(r.get("Responses")) for r in db.getAiConversationsByIds(ids)} if ids else {}
        sessions = {r["submission_id"]: r for r in db.getSessionsByIds(ids)} if ids else {}
        events = db.eventsForAssignment(assignment_id)
        versions = []
        for s in subs:
            history, state = convos.get(s["id"], ([], None))
            session = sessions.get(s["id"]) or {}
            versions.append({"submission_id": s["id"], "student_id": s["Student_id"],
                             "student": names.get(s["Student_id"]), "file": (s.get("Submission_link") or "").rsplit("/", 1)[-1],
                             "evaluation": session.get("evaluation"), "route": session.get("route"),
                             "state": state, "messages": visible(history)})
        data = {"assignment": {"id": assignment_id, "description": assignment.get("Description")},
                "exported_at": now(), "exported_by": f"teacher:{user_id}",
                "settings": self.settings(user_id, assignment_id)["MESSAGE"],
                "versions": versions, "events": events}

        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["event_id", "at", "submission_id", "student_id", "student", "type", "actor", "payload"])
        student_of = {s["id"]: s["Student_id"] for s in subs}
        for e in events:
            student = e.get("student_id") or student_of.get(e.get("submission_id"))
            w.writerow([e.get("id"), e.get("created_at"), e.get("submission_id"), student, names.get(student, ""),
                        e.get("type"), e.get("actor"), json.dumps(e.get("payload"), sort_keys=True)])
        db.logEvent(None, None, assignment_id, "instructor_export", {"versions": len(versions), "events": len(events)},
                    actor=f"teacher:{user_id}")
        return ok({"ASSIGNMENTID": assignment_id, "JSON": data, "CSV": out.getvalue(),
                   "FILENAME": f"pathb-assignment-{assignment_id}-{time.strftime('%Y%m%d-%H%M%S')}"})

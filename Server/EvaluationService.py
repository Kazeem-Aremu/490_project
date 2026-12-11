"""Deterministic evaluation of every upload, and the evaluation record's storage.

    upload -> MockEvaluator (Evaluator/, static checks + frozen replay, NO code execution)
           -> router.route_decision -> eval-record/1.0 saved on the submission's Review_Sessions row

The route in the record (PASS / FAIL / MANUAL_REVIEW) is what sends a student to Path A or Path B.
The AI never decides it (guide P2-FR-09, router contract rule "the AI never decides correctness").

Team 1's real evaluator plugs in through submitEvaluation (TCP only, accept_external): it posts its
own eval-record/1.0, which is validated and stored the same way.
"""
import paths  # noqa: F401  (Router/ and Evaluator/ on the import path)
import threading
import traceback

import assignment_config as ac
from eval_record import source_hash, validate
from mock_evaluator import MockEvaluator
from DataBaseHandler import (SESSION_ASSIGN_VERSION, SESSION_EVALUATION, SESSION_SOURCE_HASH)

# router route -> (Review_Sessions path, starting status); same as SocketServer.SESSION_START
SESSION_START = {"PASS": ("A", "active"), "FAIL": ("B", "active"), "MANUAL_REVIEW": ("instructor", "escalated")}


def ok(message):
    return {"Response Code": "200", "MESSAGE": message}


def err(code, text):
    return {"Response Code": code, "MESSAGE": {"ERROR": text}}


class EvaluationService:
    def __init__(self, database, config_for, evaluator=None):
        self.db = database
        self.config_for = config_for          # (assignment row) -> assignment-config dict or None
        self.evaluator = evaluator or MockEvaluator()
        self._locks, self._guard = {}, threading.Lock()

    def _lock(self, key):
        with self._guard:
            return self._locks.setdefault(key, threading.Lock())

    def config(self, assignment):
        try:
            cfg = self.config_for(assignment) if self.config_for else None
        except Exception:
            traceback.print_exc()
            return None
        return cfg if cfg is not None and not ac.validate_config(cfg) else None

    def assignment_version(self, assignment):
        return ac.assignment_version(assignment["id"], self.config(assignment))

    # ----------------------------------------------------------- evaluate
    def evaluate(self, submission, assignment, code):
        """Evaluate one stored submission and save the record. Returns the record."""
        cfg = self.config(assignment)
        record = self.evaluator.evaluate(
            submission_id=submission["id"], assignment_id=assignment["id"], user_id=submission["Student_id"],
            code=code, config=cfg, source_ref=f"submissions:{submission['id']}")
        self.save(record, submission)
        return record

    def save(self, record, submission):
        """Store the record on the submission's session (not for REJECTED: not an attempt)."""
        db = self.db
        db.logEvent(submission["id"], submission["Student_id"], submission["Assign_id"], "evaluation", {
            k: record[k] for k in ("evaluation_id", "route", "reason_code", "tests_passed", "tests_total",
                                   "diagnostic_codes", "evaluator_version", "test_suite_version")})
        if record["route"] not in SESSION_START:
            return
        path, status = SESSION_START[record["route"]]
        row = {"submission_id": submission["id"], "user_id": submission["Student_id"],
               "assignment_id": submission["Assign_id"], "route": record["route"],
               "reason_code": record["reason_code"], "path": path, "status": status,
               "evaluator_version": record["evaluator_version"], SESSION_EVALUATION: record,
               SESSION_SOURCE_HASH: record["source_hash"], SESSION_ASSIGN_VERSION: record["assignment_version"]}
        try:
            with self._lock(submission["id"]):
                if db.one(db.getSession(submission["id"])) is None:
                    row["attempt_number"] = db.countAttempts(row["user_id"], row["assignment_id"]) + 1
                db.saveSession(row)
        except Exception as e:
            # Evaluation is deterministic, so a missing row is re-created on demand (record_for -> None).
            print(f"Could not save the evaluation for submission {submission['id']} "
                  f"(has Server/setup_pathb.sql been run?): {e}")

    def record_for(self, submission_id):
        """The stored record for a submission, or None."""
        try:
            session = self.db.one(self.db.getSession(submission_id))
        except Exception:
            traceback.print_exc()
            return None
        record = (session or {}).get(SESSION_EVALUATION)
        return record if isinstance(record, dict) else None

    def current_record(self, submission, assignment, code):
        """The stored record if it was made against the assignment's current tests, else a fresh one."""
        record = self.record_for(submission["id"])
        if record is None or record.get("assignment_version") != self.assignment_version(assignment) \
                or record.get("source_hash") != source_hash(code or ""):
            record = self.evaluate(submission, assignment, code)
        return record

    def latest_hash(self, assignment_id, student_id):
        """Source hash of the student's most recent stored version of this assignment, or None."""
        try:
            subs = self.db.getSubmissionsFor(assignment_id, student_id)
            if not subs:
                return None
            sessions = {s["submission_id"]: s for s in self.db.getSessionsByIds([subs[0]["id"]])}
        except Exception:
            traceback.print_exc()
            return None
        return (sessions.get(subs[0]["id"]) or {}).get(SESSION_SOURCE_HASH)

    # ------------------------------------------------- Team 1 integration
    def accept_external(self, record, fetch_code):
        """submitEvaluation: a record from Team 1's evaluator. Idempotent per evaluation_id."""
        problems = validate(record)
        if problems:
            return err("400", "Invalid evaluation record: " + "; ".join(problems))
        db = self.db
        submission = db.one(db.getSubmission(record["submission_id"]))
        if submission is None:
            return err("404", f"Submission {record['submission_id']} not found")
        if record["assignment_id"] != submission["Assign_id"]:
            return err("409", "The record's assignment does not match the submission")
        code = fetch_code(submission.get("Submission_link"))
        if code is None or source_hash(code) != record["source_hash"]:
            return err("409", "The record's source_hash does not match the stored file")
        existing = self.record_for(submission["id"])
        if existing and existing.get("evaluation_id") == record["evaluation_id"]:
            return ok({"STORED": False, "DUPLICATE": True, "EVALUATIONID": record["evaluation_id"]})
        convo = db.one(db.getAiConversation(submission["id"]))
        if convo is not None:
            return err("409", "Path B already started from another evaluation of this submission")
        self.save(record, submission)
        return ok({"STORED": True, "EVALUATIONID": record["evaluation_id"], "ROUTE": record["route"]})

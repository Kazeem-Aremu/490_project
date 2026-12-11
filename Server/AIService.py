import json
import threading
import time
import traceback
import urllib.request
from urllib.parse import urlparse
from DataBaseHandler import DataBaseHandler
from AgentInterface import (KICKOFF, Teacher, build_kickoff, build_system_prompt, dump_conversation,
                            load_conversation, submission_in, visible)
import PathB
import PathBIntake
import AnswerScorer
from PathBInstructor import effective_policy
from Classifier import classify
from HintValidator import ESCALATED_FALLBACK, FALLBACK_HINTS, MAX_RETRIES, validate

MAX_USER_CHARS = 4000
MAX_FILE_CHARS = 20000
MAX_FILE_BYTES = 200_000
MAX_TOKENS_PER_CONVO = 50_000
PREVIOUS_VERSIONS_SEARCHED = 20

def ok(message):
    return {"Response Code":"200", "MESSAGE":message}

def err(code, text):
    return {"Response Code": code, "MESSAGE":{"ERROR":text}}

def make_submission_fetcher(allowed_host, headers=None):
    ##returns fetch link/file text or nothing if it cant be read.
    ##headers (e.g. the Supabase key for private Storage files) are only ever sent to allowed_host
    def fetch (link):
        parsed = urlparse(link or "")
        if parsed.scheme != "https" or not allowed_host or parsed.hostname != allowed_host:
            return None

        try:
            request = urllib.request.Request(link, headers=headers or {})
            with urllib.request.urlopen(request, timeout=10) as resp:
                raw = resp.read(MAX_FILE_BYTES + 1)
        except Exception:
            traceback.print_exc()
            return None
        return raw[:MAX_FILE_BYTES].decode("utf-8", errors="replace")
    return fetch


class AIService:
    """The AI tutor. Each submission's route comes from its DETERMINISTIC evaluation record
    (EvaluationService): PASS -> Path A (understanding questions), FAIL -> Path B intake and guided
    correction with the hint ladder, MANUAL_REVIEW -> sent to the instructor (general tutor only).
    The AI never overrides the tests. Exception: when there are NO test results (no config, or no
    recorded result for the file), the private AI check judges the program (PathB.CHECK_RULES). If the file can't be read or there is no evaluation service,
    the student gets the general tutor and is never marked wrong because of our problem."""

    def __init__(self,database,fetch_text = None, assignment_texts = None, instructions_text = None,
                 evaluations = None, settings = None):
        self.db:DataBaseHandler = database
        ## (assignment) -> the instructor's saved Path B settings (AssignmentService.settings, Step 4)
        self.settings = settings
        self.fetch_text = fetch_text
        ## (assignment) -> (assignment sheet text, rubric text); AssignmentService.assignment_texts
        self.assignment_texts = assignment_texts
        ## (assignment) -> private instructor instructions text; AssignmentService.instructions_text.
        ## Only used by the private Path B check, never put in the student's chat.
        self.instructions_text = instructions_text
        ## EvaluationService: the evaluation record (route, failing tests) and the assignment config
        self.evaluations = evaluations
        self._locks = {}
        self._locks_guard = threading.Lock()

    def _policy(self, assignment, config):
        """defaults < config.policy < the instructor's saved settings (PathBInstructor)."""
        saved = {}
        if self.settings is not None:
            try:
                saved = self.settings(assignment) or {}
            except Exception:
                traceback.print_exc()
        return effective_policy(config, saved)

    def _lock_for(self, key):
        with self._locks_guard:
            return self._locks.setdefault(key, threading.Lock())

    def _authorize(self, user_id, submission_id):
        db = self.db
        submission = db.one(db.getSubmission(submission_id))

        if submission is None:
            return None, None, err("404", f"Submission {submission_id} not found")
        if int(submission["Student_id"]) != user_id:
            return None, None, err("403", "this submission belongs to a different student ")
        assignment = db.one(db.getAssignment(submission["Assign_id"]))
        if assignment is None:
            return None, None, err("404", "Assignment for this submission not found")
        enrollments = db.getEnrollmentByUser(user_id)
        if not any(e["Course_id"] == assignment["Course_id"] for e in enrollments):
            return None, None, err("403", "Student is not enrolled in this course")

        return submission, assignment, None

    def _texts(self, assignment):
        if self.assignment_texts is None:
            return None, None
        try:
            return self.assignment_texts(assignment)
        except Exception:
            traceback.print_exc()
            return None, None

    def _system_prompt(self, assignment, state=None, texts=None):
        texts = texts if texts is not None else self._texts(assignment)
        return build_system_prompt(assignment, *texts) + PathB.path_rules(state)

    def _read_submission(self, submission):
        if self.fetch_text is None:
            return None
        try:
            text = self.fetch_text(submission.get("Submission_link"))
        except Exception:
            traceback.print_exc()
            return None

        if text is not None and len(text) > MAX_FILE_CHARS:
            text = text[:MAX_FILE_CHARS] + "\n..[file truncated]"

        return text

    # ------------------------------------------------------------- Path B
    def _previous_state(self, submission, any_path=False):
        """Path A/B state of the student's most recent EARLIER version of this assignment that was
        checked, so a re-upload continues the hint ladder (a re-test). None for a first version."""
        try:
            earlier = [s["id"] for s in self.db.getSubmissionsFor(submission["Assign_id"], submission["Student_id"])
                       if s["id"] < submission["id"]][:PREVIOUS_VERSIONS_SEARCHED]
            if not earlier:
                return None
            states = {row["id"]: load_conversation(row.get("Responses"))[1]
                      for row in self.db.getAiConversationsByIds(earlier)}
        except Exception:
            traceback.print_exc()
            return None
        # a version sent for manual review doesn't reset the hint ladder
        return next((states[i] for i in earlier if states.get(i)
                     and (any_path or states[i].get("path") != PathB.PATH_MANUAL)), None)

    def _instructions(self, assignment):
        """The private instructor instructions (only for the private AI calls, never the chat)."""
        if self.instructions_text is None:
            return None
        try:
            return self.instructions_text(assignment)
        except Exception:
            traceback.print_exc()
            return None

    def _check(self, assignment, texts, code, previous):
        """The private AI check (PathB.CHECK_RULES), used only when there are no test results:
        ({"issues", "warnings"} or None, tokens)."""
        message = PathB.build_check_message(assignment.get("Description"), texts[0], texts[1],
                                            self._instructions(assignment), code, previous)
        try:
            reply, tokens = Teacher(PathB.CHECK_RULES).complete(
                PathB.CHECK_RULES, [{"role": "user", "content": message}])
        except Exception:
            traceback.print_exc()
            return None, 0
        result = PathB.parse_check(reply, previous)
        if result is None:
            print(f"AI check: unreadable reply, sending to manual review: {str(reply)[:300]!r}")
        return result, tokens

    def _diagnose(self, assignment, texts, code, issues, config):
        """Words the deterministic issues (PathB.DIAGNOSE_RULES): (issues, tokens). Never changes them."""
        message = PathB.build_diagnose_message(assignment.get("Description"), texts[0], texts[1],
                                               self._instructions(assignment), issues, code)
        reply, tokens = None, 0
        try:
            reply, tokens = Teacher(PathB.DIAGNOSE_RULES).complete(
                PathB.DIAGNOSE_RULES, [{"role": "user", "content": message}])
        except Exception:
            traceback.print_exc()
        worded, used_ai = PathB.parse_diagnosis(reply, issues, (config or {}).get("hints"))
        if not used_ai:
            print(f"Path B diagnosis: unreadable or missing reply, using the requirement text: {str(reply)[:200]!r}")
        return worded, tokens

    def _score_answer(self, user_id, submission_id, assignment, state, history, text):
        """Scores the student's reply to the tutor's last question (AnswerScorer, guide P2-FR-07) and
        returns (directive for the tutor's next reply, tokens). Never changes the path or level."""
        if not PathB.should_score(state, history):
            return "", 0
        config = self.evaluations.config(assignment) if self.evaluations is not None else None
        issue = state["issues"][0]
        requirement = next((r for r in (config or {}).get("requirements", []) if r.get("id") == issue.get("requirement")), {})
        message = AnswerScorer.build_score_message(issue, PathB.last_tutor_message(history), text, requirement)
        reply, tokens = None, 0
        try:
            reply, tokens = Teacher(AnswerScorer.SCORE_RULES).complete(
                AnswerScorer.SCORE_RULES, [{"role": "user", "content": message}])
        except Exception:
            traceback.print_exc()
        result = AnswerScorer.parse_score(reply, requirement)
        if not result["scored"] and result["kind"] == "answer":
            print(f"Answer scorer: {result['reason']}, answer left unscored: {str(reply)[:200]!r}")
        policy = self._policy(assignment, config)
        directive = PathB.apply_score(state, result, policy.get("max_questions_per_level"))
        entry = state["answers"][-1]
        self.db.logEvent(submission_id, user_id, assignment.get("id"), "question_answered",
                         {**entry, "question": PathB.last_tutor_message(history)[:500], "directive": directive[:40]},
                         promptVersion=AnswerScorer.SCORER, policyVersion=AnswerScorer.RUBRIC["version"])
        return directive, tokens

    def _route(self, user_id, submission, assignment, texts, code):
        """(state, event, tokens) for a new conversation, from the submission's evaluation record."""
        previous = self._previous_state(submission)
        sid = submission["id"]
        record = self.evaluations.current_record(submission, assignment, code)
        config = self.evaluations.config(assignment)
        policy = self._policy(assignment, config)
        max_tier = policy.get("max_tier") or PathB.MAX_TIER
        classification = classify(record)
        tokens = 0
        if record["route"] == "PASS":
            state, event = PathB.next_state(previous, [], sid, record, record.get("warnings", []), max_tier=max_tier)
        elif record["route"] == "FAIL":
            problem = PathBIntake.accept(record, submission=submission, user_id=user_id, code=code,
                                         assignment_version=self.evaluations.assignment_version(assignment))
            if problem:
                state, event = PathB.manual_state(previous, sid, record, f"{problem[0]}: {problem[1]}")
            else:
                issues = PathBIntake.issues_from_record(record, config)
                worded, tokens = self._diagnose(assignment, texts, code, issues, config)
                PathB.mark_uncertainty(worded, policy.get("confidence_threshold"))
                state, event = PathB.next_state(previous, worded, sid, record, max_tier=max_tier)
        else:
            checked = None
            if PathB.needs_ai_check(record):  # no test results: the AI check judges (original behaviour)
                checked, tokens = self._check(assignment, texts, code, previous)
            if checked is not None:
                state, event = PathB.next_state(previous, checked["issues"], sid, record, checked["warnings"],
                                                max_tier=max_tier)
                state["judged_by"] = PathB.JUDGED_BY_AI
                classification = {**classification, "category": "logical_test" if checked["issues"] else None}
                self._sync_session(sid, state)
            else:
                state, event = PathB.manual_state(previous, sid, record, record.get("reason_code") or record["route"])
        state["category"] = classification["category"]
        state["taxonomy"] = classification["taxonomy_version"]
        issue = state["issues"][0] if state["issues"] else {}
        self.db.logEvent(sid, submission["Student_id"], submission["Assign_id"], "classification", {
            **classification, "evaluation_id": record.get("evaluation_id"), "judged_by": state.get("judged_by"),
            "issues": [{"key": i["key"], "category": i["category"], "diagnosis": i.get("diagnosis")}
                       for i in state["issues"]]})
        self.db.logEvent(sid, submission["Student_id"], submission["Assign_id"], "path_state", {
            "event": event, "path": state["path"], "status": state["status"], "tier": state["tier"],
            "issue": issue.get("key"), "issues": [i["key"] for i in state["issues"]],
            "evaluation_id": record.get("evaluation_id"), "reason": state.get("reason"),
            "judged_by": state.get("judged_by")})
        return state, event, tokens

    def _sync_session(self, submission_id, state):
        """The evaluation saved the session as MANUAL_REVIEW (instructor); the AI check decided the
        path instead, so the session row follows it. The route column stays MANUAL_REVIEW (no tests ran)."""
        status = "escalated" if state["status"] == PathB.ESCALATED else "active"
        try:
            self.db.updateSession(submission_id, {"path": state["path"], "status": status})
        except Exception as e:
            print(f"Could not update the session for submission {submission_id}: {e}")

    @staticmethod
    def _reply(teacher, state, code):
        """The tutor's next reply. Path B replies go through the hint validator first."""
        if not state or state["path"] != PathB.PATH_B:
            return teacher.respond()
        escalated = state["status"] == PathB.ESCALATED
        fallback = ESCALATED_FALLBACK if escalated else FALLBACK_HINTS[state.get("tier", 1)]
        text, events = teacher.respond_checked(lambda reply: validate(reply, code), fallback, MAX_RETRIES)
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
        PathB.log_hint_checks(state, [{**e, "tier": state.get("tier"), "at": stamp} for e in events])
        return text

    # ------------------------------------------------------- conversation
    def start_conversation(self, user_id, submission_id):
        submission, assignment, problem = self._authorize(user_id, submission_id)
        if problem:
            return problem

        with self._lock_for(submission_id):
            existing = self.db.one(self.db.getAiConversation(submission_id))
            if existing is not None:
                history, state = load_conversation(existing.get("Responses"))
                return ok({"CONVOID":submission_id, "RESUMED": True, "MESSAGES":visible(history), **PathB.summary(state)})

            code = self._read_submission(submission)
            texts = self._texts(assignment)
            state, intro, tokens = None, KICKOFF, 0
            if code is not None and self.evaluations is not None:
                state, event, tokens = self._route(user_id, submission, assignment, texts, code)
                intro = PathB.kickoff_intro(state, event)
                PathB.carry_instructor(self._previous_state(submission, any_path=True), state)

            kickoff = {"role":"user", "hidden":True, "content":build_kickoff(code, intro)}
            teacher = Teacher(self._system_prompt(assignment, state, texts), [kickoff])
            try:
                if state and state.get("closed"):   # closed by the instructor: no tutor reply
                    teacher.history.append({"role": "assistant", "content": PathB.CLOSED_MESSAGE})
                else:
                    self._reply(teacher, state, code)
            except Exception:
                traceback.print_exc()
                return err("502", "The AI service is unavailable right now. Please try again.")

            self.db.createAIConversation(submission_id, dump_conversation(teacher.history, state), tokens + teacher.tokens_used)
            return ok({"CONVOID":submission_id, "RESUMED":False, "MESSAGES":visible(teacher.history), **PathB.summary(state)})


    def send_message(self, user_id, convo_id, text):
        text = text.strip() if isinstance(text,str) else ""
        if not text:
            return err("400", "Message is empty")
        if len(text) > MAX_USER_CHARS:
            return err("400", f"Message is too long (max {MAX_USER_CHARS} characters)")

        _, assignment, problem = self._authorize(user_id, convo_id)
        if problem:
            return problem

        with self._lock_for(convo_id):
            convo = self.db.one(self.db.getAiConversation(convo_id))
            if convo is None:
                return err("404", "No conversation yet. Start one first.")
            used = convo.get("Tokens_used") or 0
            if used >= MAX_TOKENS_PER_CONVO:
                return err("429", "This conversation has reached its limit")

            history, state = load_conversation(convo.get("Responses"))
            if state and state.get("closed"):
                return err("409", "Your instructor has closed this tutoring session.")
            directive, score_tokens = self._score_answer(user_id, convo_id, assignment, state, history, text)
            system = self._system_prompt(assignment, state) + ("\n\n" + directive if directive else "")
            teacher = Teacher(system, history)
            teacher.history.append({"role":"user", "content":text})

            try:
                reply = self._reply(teacher, state, submission_in(history))

            except Exception:
                traceback.print_exc()
                return err("502", "The Ai service is unavailable right now. Please try again.")

            self.db.updateAIConversation(convo_id, dump_conversation(teacher.history, state),
                                         used + score_tokens + teacher.tokens_used)

            return ok({"CONVOID":convo_id, "REPLY":reply, **PathB.summary(state)})

    # -------------------------------------------------- teacher: progress
    def course_progress(self, course_id, with_instructions=()):
        """Per assignment in the course: each student's latest Path A/B state (the instructor's view
        of guided correction and escalations). The caller checks that the teacher owns the course."""
        db = self.db
        assignments = db.getAssignmentByCourse(course_id)
        submissions = db.getSubmissionsByAssignments([a["id"] for a in assignments])
        states = {row["id"]: load_conversation(row.get("Responses"))[1]
                  for row in db.getAiConversationsByIds([s["id"] for s in submissions])}
        names = {u["id"]: u["NAME"] for u in db.getUsersByIds({s["Student_id"] for s in submissions})}

        out = []
        for a in sorted(assignments, key=lambda x: x["id"]):
            mine = [s for s in submissions if s["Assign_id"] == a["id"]]
            students = []
            for sid in sorted({s["Student_id"] for s in mine}, key=lambda i: names.get(i, "")):
                versions = sorted((s["id"] for s in mine if s["Student_id"] == sid), reverse=True)
                state = next((states[v] for v in versions if states.get(v)), None)
                row = {"STUDENTID": sid, "NAME": names.get(sid, f"Student {sid}"), "UPLOADS": len(versions)}
                if state:
                    issue = state["issues"][0] if state.get("issues") else {}
                    row.update(PathB.summary(state))
                    row.update({"ISSUES": len(state.get("issues", [])), "CONCEPT": issue.get("concept", ""),
                                "SYMPTOM": issue.get("symptom", ""), "DEFECT": issue.get("defect", ""),
                                "REQUIREMENT": issue.get("requirement", ""), "REASON": state.get("reason", ""),
                                "CATEGORY": state.get("category"), "ISSUECATEGORY": issue.get("category"),
                                "CONFIDENCE": (issue.get("diagnosis") or {}).get("confidence"),
                                "UNCERTAIN": bool((issue.get("diagnosis") or {}).get("uncertain")),
                                "INCONCLUSIVE": bool((issue.get("diagnosis") or {}).get("inconclusive")),
                                "ANSWERS": PathB.answer_summary(state),
                                "CHECKEDAT": state.get("checked_at", ""),
                                "BLOCKEDHINTS": sum(1 for e in state.get("log", []) if not e.get("ok"))})
                else:
                    row["PATH"] = None  # uploaded but no checked chat yet (or a general-tutor chat)
                students.append(row)
            out.append({"ASSIGNMENTID": a["id"], "HASINSTRUCTIONS": a["id"] in with_instructions, "STUDENTS": students})
        return ok({"COURSEID": course_id, "ASSIGNMENTS": out})

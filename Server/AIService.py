import json
import os
import sys
import threading
import time
import traceback
import urllib.request
from urllib.parse import urlparse
from DataBaseHandler import DataBaseHandler
from AgentInterface import (KICKOFF, Teacher, build_kickoff, build_system_prompt, dump_conversation,
                            load_conversation, submission_in, visible)
import PathB
from HintValidator import ESCALATED_FALLBACK, FALLBACK_HINTS, MAX_RETRIES, validate

# WS2's evaluator and router live in the Router/ folder next to Server/
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Router"))
from evaluator_check import check as ws2_check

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
    """The AI tutor. Each new submission is first CHECKED (PathB.py) and then routed:
    Path A (understanding questions), Path B (guided correction with the hint ladder), or, if the
    check can't run, the general tutor (the original behaviour; the student is never marked wrong
    because of our problem)."""

    def __init__(self,database,fetch_text = None, assignment_texts = None, instructions_text = None):
        self.db:DataBaseHandler = database
        self.fetch_text = fetch_text
        ## (assignment) -> (assignment sheet text, rubric text); AssignmentService.assignment_texts
        self.assignment_texts = assignment_texts
        ## (assignment) -> private instructor instructions text; AssignmentService.instructions_text.
        ## Only used by the private Path B check, never put in the student's chat.
        self.instructions_text = instructions_text
        self._locks = {}
        self._locks_guard = threading.Lock()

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
    def _previous_state(self, submission):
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
        return next((states[i] for i in earlier if states.get(i)), None)

    def _check(self, assignment, texts, code, previous):
        """The check: (issues dict, tokens) or (None, tokens).

        When the instructor has configured tests for this assignment, WS2's
        evaluator runs the code and the router decides, and the AI is never
        asked whether the work is correct. That is what the router contract
        requires. For an assignment with no configured tests the AI check
        below stands in, and the student is told which one they got.
        """
        try:
            result, decided = ws2_check(assignment, code, previous)
        except Exception:
            traceback.print_exc()
            result, decided = None, False
        if decided:
            return result, 0

        instructions = None
        if self.instructions_text is not None:
            try:
                instructions = self.instructions_text(assignment)
            except Exception:
                traceback.print_exc()
        message = PathB.build_check_message(assignment.get("Description"), texts[0], texts[1],
                                            instructions, code, previous)
        checker = Teacher(PathB.CHECK_RULES)
        try:
            reply, tokens = checker.complete(PathB.CHECK_RULES, [{"role": "user", "content": message}])
        except Exception:
            traceback.print_exc()
            return None, 0
        result = PathB.parse_check(reply)
        if result is None:
            print(f"Path B check: unreadable reply: {reply[:300]!r}")
        return result, tokens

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
            if code is not None:
                previous = self._previous_state(submission)
                result, tokens = self._check(assignment, texts, code, previous)
                if result is not None:
                    state, event = PathB.next_state(previous, result, submission_id)
                    intro = PathB.kickoff_intro(state, event)

            kickoff = {"role":"user", "hidden":True, "content":build_kickoff(code, intro)}
            teacher = Teacher(self._system_prompt(assignment, state, texts), [kickoff])
            try:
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
            teacher = Teacher(self._system_prompt(assignment, state), history)
            teacher.history.append({"role":"user", "content":text})

            try:
                reply = self._reply(teacher, state, submission_in(history))

            except Exception:
                traceback.print_exc()
                return err("502", "The Ai service is unavailable right now. Please try again.")

            self.db.updateAIConversation(convo_id, dump_conversation(teacher.history, state), used + teacher.tokens_used)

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
                                "CHECKEDAT": state.get("checked_at", ""),
                                "BLOCKEDHINTS": sum(1 for e in state.get("log", []) if not e.get("ok"))})
                else:
                    row["PATH"] = None  # uploaded but no checked chat yet (or a general-tutor chat)
                students.append(row)
            out.append({"ASSIGNMENTID": a["id"], "HASINSTRUCTIONS": a["id"] in with_instructions, "STUDENTS": students})
        return ok({"COURSEID": course_id, "ASSIGNMENTS": out})

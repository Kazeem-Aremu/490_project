"""
Offline tests for Path B (no Supabase, no Claude, no student code run): the hint validator, the
hint-ladder state machine, and AIService's start/send flow with the real mock evaluator on the
frozen dataset (Datasets/), a fake model and a fake database.

    cd Server
    py -m unittest test_pathB -v
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")  # Teacher() builds a client; it is never called

import paths  # noqa: F401
import PathB
import AnswerScorer
from HintValidator import FALLBACK_HINTS, validate
from AgentInterface import Teacher, dump_conversation, load_conversation, submission_in

# The Test 2 specimen from Docs/Test (three seeded defects)
QUIZ = open(os.path.join(os.path.dirname(__file__), "..", "Docs", "Test", "Test 2", "quiz_summary.py"),
            encoding="utf-8").read()
DATASET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Datasets", "rep-02-quiz-summary")
QUIZ_CFG = json.load(open(os.path.join(DATASET, "config.json"), encoding="utf-8"))


def specimen(name):
    with open(os.path.join(DATASET, "specimens", name), encoding="utf-8") as f:
        return f.read()


def rules(reply, code=QUIZ):
    return {rule for rule, _ in validate(reply, code)}


class ValidatorTests(unittest.TestCase):
    # the samples from Docs/Hint Validator, plus the teacher's own hints from the Docs/Test rubrics
    def test_good_hints_pass(self):
        for hint in [
            "What happens when the number is neither greater than nor less than zero?",
            "Should a rejected score change the number of valid scores?",
            "Trace count and total before and after reading 110 in R06; compare where each is updated.",
            "Which group contains the stated passing boundary?",
            "Substitute exactly 60 into the pass condition and predict which counter changes.",
            "Can a mean be a non-whole number?",
            "For score 85 and hours 0, evaluate each Boolean part and then the whole condition.",
            "The expected output ends with lines like Passed: 1 and Average: 60.00. What does yours print?",
            FALLBACK_HINTS[1], FALLBACK_HINTS[2], FALLBACK_HINTS[3],
            # refusals Claude wrote in the Dec 2 e2e run that the first version wrongly blocked
            "I can't hand over the fixed code, but this can be quick. You're close, and the fix is small.",
            "I can't give you the fixed code, but we can keep this quick.",
        ]:
            self.assertEqual(rules(hint), set(), hint)

    def test_code_is_blocked(self):
        self.assertIn("V1 NO_CODE", rules("Try this:\n```python\nif score >= 60:\n    passed += 1\n```"))
        self.assertIn("V1 NO_CODE", rules("The condition should look like `score >= 60`."))
        self.assertIn("V1 NO_CODE", rules("Then do:\naverage = total / count"))
        self.assertIn("V1 NO_CODE", rules('return "Student " + name + " scored " + str(score) + "%"'))

    def test_location_is_blocked(self):
        self.assertIn("V2 NO_LOCATION", rules("Look at line 27 again."))
        self.assertIn("V2 NO_LOCATION", rules("Your line if score > 60: is the problem."))
        self.assertIn("V2 NO_LOCATION", rules("Check average = total // count carefully."))

    def test_fix_is_blocked(self):
        self.assertIn("V3 NO_FIX", rules("Change the > to >= and it will work."))
        self.assertIn("V3 NO_FIX", rules("Add an `elif` for zero."))
        self.assertIn("V3 NO_FIX", rules("Wrap it in `str()`."))
        self.assertIn("V3 NO_FIX", rules("The fix is to move the counter into the valid branch."))
        self.assertIn("V3 NO_FIX", rules("Here's the corrected version of your loop."))

    def test_private_key_is_blocked(self):
        self.assertIn("V5 NO_PRIVATE", rules("This is defect R-E2: think about the boundary."))


def issue(key, defect="", hints=()):
    return {"key": key, "requirement": key, "requirement_text": f"text of {key}", "category": "logical_test",
            "tests": [], "evidence": {}, "concept": f"concept {key}", "criterion": "", "defect": defect,
            "symptom": f"symptom {key}", "hints": list(hints)}


E1 = issue("REP-R2", "R-E1", ["Should a rejected score change the number of valid scores?", "Trace count and total..."])
E2 = issue("REP-R3", "R-E2")


class LadderTests(unittest.TestCase):
    def test_diagnosis_words_but_never_changes_issues(self):
        base = [dict(E1, concept="", symptom=""), dict(E2, concept="", symptom="")]
        reply = ('Here: {"issues": [{"key": "REP-R3", "concept": "passing boundary", "symptom": "60 fails"},'
                 ' {"key": "MADE-UP", "concept": "an extra issue"}]}')
        out, used = PathB.parse_diagnosis(reply, base, {"REP-R2": ["teacher hint 1"]})
        self.assertTrue(used)
        self.assertEqual([i["key"] for i in out], ["REP-R2", "REP-R3"])        # same issues, same order
        self.assertEqual(out[1]["concept"], "passing boundary")
        self.assertEqual(out[0]["concept"], "text of REP-R2")                  # not worded -> requirement text
        self.assertEqual(out[0]["hints"], ["teacher hint 1"])                  # the config's hints win
        out, used = PathB.parse_diagnosis("sorry, I can't", base)
        self.assertFalse(used)
        self.assertEqual(len(out), 2)                                          # an AI failure never drops Path B

    def test_pass_goes_to_path_a(self):
        state, event = PathB.next_state(None, [], 10)
        self.assertEqual((state["path"], state["status"], event), ("A", "active", "pass"))

    def test_full_ladder(self):
        s, e = PathB.next_state(None, [E1, E2], 10)
        self.assertEqual((s["path"], s["tier"], e, s["version"]), ("B", 1, "fail", 1))
        self.assertEqual(s["issues"][0]["defect"], "R-E1")
        # re-test: same issue still there (by requirement key, whatever order) -> tier 2, then 3, then escalated
        s, e = PathB.next_state(s, [E2, E1], 11)
        self.assertEqual((s["tier"], e, s["issues"][0]["defect"]), (2, "same_issue", "R-E1"))
        s, e = PathB.next_state(s, [E1, E2], 12)
        self.assertEqual((s["tier"], e), (3, "same_issue"))
        s, e = PathB.next_state(s, [E1, E2], 13)
        self.assertEqual((s["status"], s["tier"], e), ("escalated", 3, "escalated"))
        s, e = PathB.next_state(s, [E1, E2], 14)
        self.assertEqual((s["status"], e), ("escalated", "still_escalated"))
        # the escalated issue is finally fixed -> next issue starts at tier 1
        s, e = PathB.next_state(s, [E2], 15)
        self.assertEqual((s["status"], s["tier"], e, s["fixed"], s["issues"][0]["defect"]), ("active", 1, "issue_fixed", 1, "R-E2"))
        # everything fixed -> Path A, resolved
        s, e = PathB.next_state(s, [], 16)
        self.assertEqual((s["path"], s["status"], e, s["fixed"], s["version"]), ("A", "resolved", "resolved", 2, 7))
        self.assertEqual([h["event"] for h in s["history"]],
                         ["fail", "same_issue", "same_issue", "escalated", "still_escalated", "issue_fixed", "resolved"])

    def test_instructor_max_tier(self):
        s, _ = PathB.next_state(None, [E1], 10, max_tier=2)
        s, _ = PathB.next_state(s, [E1], 11)
        s, e = PathB.next_state(s, [E1], 12)
        self.assertEqual((s["status"], e, s["max_tier"]), ("escalated", "escalated", 2))

    def test_manual_review_state(self):
        s, e = PathB.manual_state(None, 10, {"evaluation_id": "ev-1", "route": "MANUAL_REVIEW"}, "TEST_SUITE_MISSING")
        self.assertEqual((s["path"], s["status"], e), ("MANUAL", "manual_review", "manual_review"))
        self.assertIn("Do NOT say whether the program is correct", PathB.path_rules(s))

    def test_uncertainty_flags(self):
        low = dict(E1, worded_by="ai", diagnosis={"confidence": 0.3, "consistent": True})
        high = dict(E2, worded_by="ai", diagnosis={"confidence": 0.9, "consistent": True})
        fallback = dict(E2, key="REP-R5", worded_by="fallback", diagnosis={"confidence": None, "consistent": None})
        PathB.mark_uncertainty([low, high, fallback])
        self.assertEqual([i["diagnosis"]["uncertain"] for i in (low, high, fallback)], [True, False, True])
        PathB.mark_uncertainty([high], threshold=0.95)                         # instructor's threshold
        self.assertTrue(high["diagnosis"]["uncertain"])
        s, e = PathB.next_state(None, [low], 10)
        self.assertEqual((s["status"], e), ("active", "fail"))                # uncertain: flagged, not stopped

    def test_contradictory_evidence_escalates(self):
        bad = dict(E1, worded_by="ai", diagnosis={"confidence": 0.8, "consistent": False})
        PathB.mark_uncertainty([bad])
        s, e = PathB.next_state(None, [bad], 10)
        self.assertEqual((s["path"], s["status"], e), ("B", "escalated", "inconclusive"))
        self.assertIn("SENT TO THE INSTRUCTOR", PathB.path_rules(s))         # no new hints

    def test_teacher_hint_used_at_its_tier_only(self):
        s, _ = PathB.next_state(None, [E1], 10)
        self.assertIn("Should a rejected score", PathB.path_rules(s))
        s["tier"] = 3
        self.assertNotIn("teacher's own hint", PathB.path_rules(s))

    def test_storage_round_trip_and_old_format(self):
        history = [{"role": "user", "hidden": True, "content": "x\n<<<BEGIN SUBMISSION>>>\nprint(1)\n<<<END SUBMISSION>>>"}]
        self.assertEqual(load_conversation(dump_conversation(history, {"path": "B"})), (history, {"path": "B"}))
        self.assertEqual(load_conversation(json.dumps(history)), (history, None))  # chats saved before Path B
        self.assertEqual(submission_in(history), "print(1)")


# ----------------------------------------------------------- AIService flow
class FakeDB:
    def __init__(self):
        self.subs, self.convos, self.sessions, self.events, self.event_rows = {}, {}, {}, [], []

    @staticmethod
    def one(rows):
        return rows[0] if rows else None

    def getSubmission(self, i):
        return [self.subs[i]] if i in self.subs else []

    def getAssignment(self, i):
        return [{"id": 1, "Course_id": 5, "Description": "Quiz Score Summary", "resource_link": "", "rubrik_link": ""}]

    def getEnrollmentByUser(self, u):
        return [{"Course_id": 5, "Student_id": u}]

    def getAiConversation(self, i):
        return [self.convos[i]] if i in self.convos else []

    def getSubmissionsFor(self, a, s):
        return sorted((x for x in self.subs.values() if x["Assign_id"] == a and x["Student_id"] == s), key=lambda x: -x["id"])

    def getAiConversationsByIds(self, ids):
        return [self.convos[i] for i in ids if i in self.convos]

    def createAIConversation(self, i, responses, tokens):
        self.convos[i] = {"id": i, "Responses": responses, "Tokens_used": tokens}

    def updateAIConversation(self, i, responses, tokens):
        self.convos[i].update({"Responses": responses, "Tokens_used": tokens})

    # Review_Sessions + PathB_Events
    def getSession(self, sid):
        return [self.sessions[sid]] if sid in self.sessions else []

    def getSessionsByIds(self, ids):
        return [self.sessions[i] for i in ids if i in self.sessions]

    def countAttempts(self, u, a):
        return sum(1 for x in self.sessions.values() if x["user_id"] == u and x["assignment_id"] == a)

    def saveSession(self, row):
        self.sessions[row["submission_id"]] = {**self.sessions.get(row["submission_id"], {}), **row}
        return [self.sessions[row["submission_id"]]]

    def updateSession(self, sid, changes):
        self.sessions[sid].update(changes)
        return [self.sessions[sid]]

    def logEvent(self, sid, student, assignment, etype, payload, **kw):
        self.events.append((sid, etype, payload))
        self.event_rows.append({"id": len(self.event_rows) + 1, "submission_id": sid, "student_id": student,
                                "assignment_id": assignment, "type": etype, "payload": payload,
                                "actor": kw.get("actor", "system"), "created_at": "2026-12-10T10:00:00"})

    # instructor controls (PathBInstructor)
    def getEnrollmentByCourse(self, c):
        return [{"Course_id": 5, "Student_id": 7}]

    def getSubmissionsByAssignments(self, ids):
        return [x for x in self.subs.values() if x["Assign_id"] in ids]

    def getUsersByIds(self, ids):
        return [{"id": i, "NAME": f"Student {i}"} for i in ids]

    def eventsFor(self, sids):
        return [e for e in self.event_rows if e["submission_id"] in sids]

    def eventsForAssignment(self, aid):
        return [e for e in self.event_rows if e["assignment_id"] == aid]


class FlowTests(unittest.TestCase):
    def setUp(self):
        from AIService import AIService
        from EvaluationService import EvaluationService
        self.db = FakeDB()
        self.code = {}
        self.config = QUIZ_CFG
        self.evaluations = EvaluationService(self.db, lambda a: self.config)
        self.ai = AIService(self.db, fetch_text=lambda link: self.code[link], assignment_texts=lambda a: ("PROBLEM", "RUBRIC"),
                            instructions_text=lambda a: "REFERENCE SOLUTION: secret_reference_code()",
                            evaluations=self.evaluations)
        self.calls, self.replies = [], []
        test = self

        def fake_complete(self_, system, messages):
            test.calls.append((system, messages))
            return test.replies.pop(0), 10
        self._orig = Teacher.complete
        Teacher.complete = fake_complete

    def tearDown(self):
        Teacher.complete = self._orig

    def upload(self, sid, code):
        self.db.subs[sid] = {"id": sid, "Assign_id": 1, "Student_id": 7, "Submission_link": f"link{sid}"}
        self.code[f"link{sid}"] = code
        return self.evaluations.evaluate(self.db.subs[sid], self.db.getAssignment(1)[0], code)

    def test_fail_then_retest_then_pass(self):
        record = self.upload(100, specimen("q01_initial.py"))
        self.assertEqual(record["route"], "FAIL")
        self.replies = ['{"issues": [{"key": "REP-R2", "concept": "rejected scores are counted", '
                        '"symptom": "110 makes the valid count too high"}]}',
                        "Here:\n```\ncount += 1\n```",              # blocked by the validator (V1)
                        "Should a rejected score change the number of valid scores?"]
        r = self.ai.start_conversation(7, 100)["MESSAGE"]
        self.assertEqual((r["PATH"], r["TIER"], r["STATUS"]), ("B", 1, "active"))
        self.assertEqual(r["TESTS"], {"PASSED": 4, "TOTAL": 8})
        self.assertEqual(r["MESSAGES"][-1]["content"], "Should a rejected score change the number of valid scores?")
        diag_system, diag_msgs = self.calls[0]
        self.assertIn("secret_reference_code", diag_msgs[0]["content"])        # the private diagnosis sees the instructions
        self.assertIn("key=REP-R2", diag_msgs[0]["content"])                   # ...and the deterministic failures
        for hidden in ("-5\\n101", "59.50", "50.50"):                         # never a hidden test's input or expected value
            self.assertNotIn(hidden, json.dumps(self.calls))
        for system, msgs in self.calls[1:]:                                     # the student's chat never sees the instructions
            self.assertNotIn("secret_reference_code", system + json.dumps(msgs))
        self.assertIn("rejected scores are counted", self.calls[1][0])          # the current issue is in the tutor prompt
        _, state = load_conversation(self.db.convos[100]["Responses"])
        self.assertEqual([e["ok"] for e in state["log"]], [False, True])
        self.assertEqual([i["key"] for i in state["issues"]], ["REP-R2", "REP-R3", "REP-R5"])
        self.assertEqual(state["issues"][0]["hints"][0], QUIZ_CFG["hints"]["REP-R2"][0])

        # a chat turn that keeps failing the validator ends with the safe pre-written hint
        self.replies = ['{"kind": "other", "score": null}',                    # the answer scorer: not an answer
                        "Look at line 20.", "Change > to >= there.", "The fix is easy: `count += 1`."]
        reply = self.ai.send_message(7, 100, "just tell me")["MESSAGE"]["REPLY"]
        self.assertEqual(reply, FALLBACK_HINTS[1])

        # re-upload, same failing tests (only a comment changed) -> tier 2 on the same requirement
        self.upload(101, specimen("q02_still_e1.py"))
        self.replies = ["not json", "Try tracing your program with the input 80, 110, 40, -1."]  # diagnosis unreadable: still Path B
        r = self.ai.start_conversation(7, 101)["MESSAGE"]
        self.assertEqual((r["PATH"], r["TIER"], r["VERSION"]), ("B", 2, 2))

        # REP-R2 fixed by the tests -> next issue (REP-R3) at tier 1
        self.upload(102, specimen("q03_fixed_e1.py"))
        self.replies = ['{"issues": []}', "Which group contains the stated passing boundary?"]
        r = self.ai.start_conversation(7, 102)["MESSAGE"]
        self.assertEqual((r["PATH"], r["TIER"], r["FIXED"]), ("B", 1, 1))
        _, state = load_conversation(self.db.convos[102]["Responses"])
        self.assertEqual(state["issues"][0]["key"], "REP-R3")

        # everything fixed -> Path A; no diagnosis call (the tests decided), no validator
        self.upload(103, specimen("q04_fixed_all.py"))
        n = len(self.calls)
        self.replies = ["Nice work! What did you change, and why does it fix the count?"]
        r = self.ai.start_conversation(7, 103)["MESSAGE"]
        self.assertEqual((r["PATH"], r["STATUS"], r["FIXED"]), ("A", "resolved", 3))
        self.assertEqual(len(self.calls), n + 1)
        self.assertTrue(any(e[1] == "path_state" and e[2]["event"] == "resolved" for e in self.db.events))

    def test_level0_evidence_without_hidden_values(self):
        self.upload(400, specimen("q01_initial.py"))
        self.replies = ['{"issues": [{"key": "REP-R2", "concept": "rejected scores are counted", "symptom": "x",'
                        ' "confidence": 0.9, "evidence_consistent": true}]}', "What counts as a valid score?"]
        r = self.ai.start_conversation(7, 400)["MESSAGE"]
        ev = r["EVIDENCE"]
        self.assertEqual((ev["CATEGORY"], ev["REQUIREMENT"], ev["PASSED"], ev["TOTAL"]), ("logical_test", "REP-R2", 4, 8))
        self.assertEqual(ev["VISIBLE"][0]["TEST_ID"], "T1")                    # visible test: input, expected, output
        self.assertIn("Valid scores: 3", ev["VISIBLE"][0]["OBSERVED"])
        self.assertEqual((ev["HIDDENFAILED"], ev["UNCERTAIN"], ev["REMAINING"]), (1, False, 2))
        shown = json.dumps(r)
        public = " ".join(t["stdin"] + t["expected"] for t in QUIZ_CFG["tests"] if t["visible"])
        for t in QUIZ_CFG["tests"]:
            if not t["visible"]:                                                # never a hidden input or expected value
                self.assertNotIn(json.dumps(t["expected"])[1:-1], shown, t["id"])
                if t["stdin"] not in public:                                    # e.g. "-1" is also in the public example
                    self.assertNotIn(json.dumps(t["stdin"])[1:-1], shown, t["id"])
        for secret in ("R-E1", "defect", "LO-REP", "secret_reference_code"):
            self.assertNotIn(secret, shown)

    def test_syntax_evidence_and_no_ai_guessing(self):
        self.upload(401, specimen("q05_syntax.py"))
        self.replies = ['{"issues": []}', "Python couldn't read your program. What does the error message say?"]
        r = self.ai.start_conversation(7, 401)["MESSAGE"]
        ev = r["EVIDENCE"]
        self.assertEqual((ev["CATEGORY"], ev["SYNTAX"]["TYPE"], ev["UNCERTAIN"]), ("syntax_compile", "SyntaxError", False))
        self.assertIsInstance(ev["SYNTAX"]["LINE"], int)

    def test_low_confidence_is_visible(self):
        self.upload(402, specimen("q01_initial.py"))
        self.replies = ['{"issues": [{"key": "REP-R2", "concept": "c", "symptom": "s", "confidence": 0.2}]}', "Hint."]
        r = self.ai.start_conversation(7, 402)["MESSAGE"]
        self.assertTrue(r["EVIDENCE"]["UNCERTAIN"])
        self.assertTrue(any(e[1] == "classification" for e in self.db.events))

    def test_ai_cannot_pass_a_failing_program(self):
        self.upload(300, specimen("q01_initial.py"))
        self.replies = ['{"issues": [], "verdict": "the program is correct"}', "Let's look at one thing."]
        r = self.ai.start_conversation(7, 300)["MESSAGE"]
        self.assertEqual(r["PATH"], "B")                                        # the tests failed, so Path B

    def test_no_test_suite_is_judged_by_the_ai(self):
        self.config = None
        record = self.upload(200, specimen("q01_initial.py"))
        self.assertEqual((record["route"], record["reason_code"]), ("MANUAL_REVIEW", "TEST_SUITE_MISSING"))
        self.replies = ['{"issues": [{"concept": "rejected scores are counted", "symptom": "110 is counted as valid",'
                        ' "hints": ["Which scores should be counted?"]}], "warnings": []}',
                        "Which scores should count as valid?"]
        r = self.ai.start_conversation(7, 200)["MESSAGE"]
        self.assertEqual((r["PATH"], r["STATUS"], r["TIER"], r["JUDGEDBY"]), ("B", "active", 1, "AI"))
        self.assertNotIn("TESTS", r)                                            # no tests ran: no test counts shown
        check_system, check_msgs = self.calls[0]
        self.assertEqual(check_system, PathB.CHECK_RULES)
        self.assertIn("secret_reference_code", check_msgs[0]["content"])        # the private check sees the instructions
        self.assertNotIn("secret_reference_code", self.calls[1][0] + json.dumps(self.calls[1][1]))
        self.assertIn("rejected scores are counted", self.calls[1][0])          # the current issue is in the tutor prompt
        self.assertEqual((self.db.sessions[200]["path"], self.db.sessions[200]["route"]), ("B", "MANUAL_REVIEW"))

        # re-upload with the same problem (same_as) -> same issue, hint level 2
        self.upload(203, specimen("q02_still_e1.py"))
        self.replies = ['{"issues": [{"concept": "rejected scores are counted", "symptom": "s", "same_as": 1}]}',
                        "Try 80, 110, 40, -1 by hand."]
        r = self.ai.start_conversation(7, 203)["MESSAGE"]
        self.assertEqual((r["PATH"], r["TIER"], r["VERSION"]), ("B", 2, 2))
        self.assertIn("PREVIOUS ISSUES", self.calls[2][1][0]["content"])

        # no issues -> Path A (resolved)
        self.upload(204, specimen("q04_fixed_all.py"))
        self.replies = ['{"issues": []}', "Nice! What did you change?"]
        r = self.ai.start_conversation(7, 204)["MESSAGE"]
        self.assertEqual((r["PATH"], r["STATUS"], r["JUDGEDBY"]), ("A", "resolved", "AI"))

    def test_unrecorded_file_is_judged_by_the_ai(self):
        self.upload(201, "score = int(input())\nprint(score)\n")
        self.replies = ['{"issues": [], "warnings": []}', "How does your program read the scores?"]
        r = self.ai.start_conversation(7, 201)["MESSAGE"]
        self.assertEqual((r["PATH"], r["JUDGEDBY"]), ("A", "AI"))

    def test_unreadable_ai_check_goes_to_manual_review(self):
        self.config = None
        self.upload(205, specimen("q04_fixed_all.py"))
        self.replies = ["not json", "Hi! Your instructor will review this version."]
        r = self.ai.start_conversation(7, 205)["MESSAGE"]
        self.assertEqual((r["PATH"], r["STATUS"]), ("MANUAL", "manual_review"))

    def test_only_missing_test_results_use_the_ai_check(self):
        self.assertFalse(PathB.needs_ai_check({"route": "MANUAL_REVIEW", "reason_code": "PROHIBITED_ACTION",
                                               "error_status": "PROHIBITED_ACTION"}))
        self.assertFalse(PathB.needs_ai_check({"route": "MANUAL_REVIEW", "reason_code": "EVALUATOR_ERROR",
                                               "error_status": "CRASH", "diagnostic_codes": []}))
        self.assertTrue(PathB.needs_ai_check({"route": "MANUAL_REVIEW", "reason_code": "EVALUATOR_ERROR",
                                              "error_status": "SANDBOX_ERROR", "diagnostic_codes": ["NO_RECORDED_RESULT"]}))
        self.assertTrue(PathB.needs_ai_check({"route": "MANUAL_REVIEW", "reason_code": "TEST_SUITE_MISSING"}))
        self.assertFalse(PathB.needs_ai_check({"route": "FAIL", "reason_code": "WRONG_OUTPUT"}))

    def test_parse_check_keys(self):
        prev = {"path": "B", "version": 1, "issues": [{"key": "ai-1-1"}, {"key": "ai-1-2"}]}
        out = PathB.parse_check('{"issues": [{"concept": "a", "same_as": 2}, {"concept": "b", "same_as": 2},'
                                ' {"concept": "c"}, {"x": 1}], "warnings": ["no comments"]}', prev)
        self.assertEqual([i["key"] for i in out["issues"]], ["ai-1-2", "ai-2-2", "ai-2-3"])
        self.assertEqual(out["warnings"], ["no comments"])
        self.assertIsNone(PathB.parse_check("no json here"))

    def test_stored_file_changed_after_evaluation_is_reevaluated(self):
        self.upload(202, specimen("q01_initial.py"))
        self.code["link202"] = specimen("q04_fixed_all.py")                    # storage now holds a different file
        self.replies = ["Great, what does your loop do?"]
        r = self.ai.start_conversation(7, 202)["MESSAGE"]
        self.assertEqual(r["PATH"], "A")                                        # evaluated again, never a stale record


    # ------------------------------------------------ scored answers (FR-07)
    def start_b(self, sid, config=None):
        if config is not None:
            self.config = config
        self.upload(sid, specimen("q01_initial.py"))
        self.replies = ['{"issues": [{"key": "REP-R2", "concept": "rejected scores are counted", "symptom": "s"}]}',
                        "Should a rejected score change the number of valid scores?"]
        self.ai.start_conversation(7, sid)
        self.calls.clear()

    def score(self, score, kind="answer", misconception=""):
        return json.dumps({"kind": kind, "score": score, "rubric_row": "", "misconception": misconception,
                           "rationale": "Explains that the counter runs for every input."})

    def test_answer_is_scored_logged_and_directs_the_tutor(self):
        cfg = json.loads(json.dumps(QUIZ_CFG))
        cfg["requirements"][1]["key_ideas"] = ["only accepted scores are counted"]
        cfg["requirements"][1]["misconceptions"] = ["the -1 sentinel is counted"]
        self.start_b(500, cfg)
        self.replies = [self.score(2), "Exactly right. Make that change and upload the new version."]
        r = self.ai.send_message(7, 500, "No, the count goes up even for 110 because it's outside the if.")["MESSAGE"]
        self.assertEqual((r["PATH"], r["TIER"]), ("B", 1))                      # a score never moves the ladder
        self.assertNotIn("ANSWERS", r)                                          # the student never sees scores
        self.assertNotIn("counter runs for every input", json.dumps(r))         # ...or the rationale
        scorer_system, scorer_msgs = self.calls[0]
        self.assertEqual(scorer_system, AnswerScorer.SCORE_RULES)
        self.assertIn("only accepted scores are counted", scorer_msgs[0]["content"])   # key ideas from the config
        self.assertNotIn("count += 1", scorer_msgs[0]["content"])               # the code isn't sent
        self.assertNotIn("secret_reference_code", json.dumps(self.calls))
        self.assertIn(PathB.ANSWER_DIRECTIVES[2], self.calls[1][0])             # the tutor gets the directive
        _, state = load_conversation(self.db.convos[500]["Responses"])
        self.assertEqual((state["answers"][-1]["score"], state["answers"][-1]["rubric_row"]), (2, "explains_cause"))
        event = [e for e in self.db.events if e[1] == "question_answered"][-1][2]
        self.assertEqual((event["score"], event["issue"], event["tier"]), (2, "REP-R2", 1))

    def test_low_scores_ask_again_until_the_limit(self):
        cfg = json.loads(json.dumps(QUIZ_CFG))
        cfg["policy"]["max_questions_per_level"] = 2
        cfg["requirements"][1]["misconceptions"] = ["the -1 sentinel is counted"]
        self.start_b(501, cfg)
        self.replies = [self.score(0, misconception="the -1 sentinel is counted"), "Interesting. What happens with 110?"]
        self.ai.send_message(7, 501, "the -1 gets counted")
        self.assertIn(PathB.ANSWER_DIRECTIVES[0], self.calls[1][0])
        self.assertIn("the -1 sentinel is counted", self.calls[1][0])
        self.calls.clear()
        self.replies = [self.score(1), "Try changing it and upload it."]
        self.ai.send_message(7, 501, "maybe the count is in the wrong place")
        self.assertIn("answered 2 questions", self.calls[1][0])                 # limit reached: ask for a re-upload

    def test_own_question_and_bad_scorer_reply_are_not_scored(self):
        self.start_b(502)
        self.replies = [self.score(None, kind="question"), "Good question! A sentinel is a stop value. What does yours do?"]
        self.ai.send_message(7, 502, "what is a sentinel?")
        self.assertNotIn("SCORED ANSWER", self.calls[1][0])
        self.calls.clear()
        self.replies = ["I think it's a 2", "What does your loop do with 110?"]      # scorer reply unreadable
        self.ai.send_message(7, 502, "the count is wrong")
        self.assertNotIn("SCORED ANSWER", self.calls[1][0])
        _, state = load_conversation(self.db.convos[502]["Responses"])
        self.assertEqual([(a["kind"], a["scored"]) for a in state["answers"]], [("question", False), ("answer", False)])
        self.assertEqual(PathB.answer_summary(state), {"SCORED": 0, "LAST": None, "BEST": None, "MAX": 2})

    def test_no_scoring_outside_active_path_b(self):
        self.upload(503, specimen("q04_fixed_all.py"))
        self.replies = ["Nice! How does your loop decide what to count?"]
        self.ai.start_conversation(7, 503)
        self.calls.clear()
        self.replies = ["Answer."]
        self.ai.send_message(7, 503, "It checks the range first.")
        self.assertEqual(len(self.calls), 1)                                     # Path A: no scorer call


    # ------------------------------------------------ instructor controls (FR-13)
    def instructor(self):
        from PathBInstructor import PathBInstructor
        test = self

        class Teachers:
            def _own_course(self, user_id, course_id):
                return None if user_id == 50 else {"Response Code": "403", "MESSAGE": "not yours"}

        class Assignments:
            saved = {}

            def config(self, a):
                return test.config

            def settings(self, a):
                return self.saved

            def save_settings(self, a, settings):
                self.saved = dict(settings)
        assignments = Assignments()
        self.ai.settings = assignments.settings
        return PathBInstructor(self.db, self.ai, assignments, Teachers())

    def test_instructor_settings(self):
        ins = self.instructor()
        self.assertEqual(ins.settings(99, 1)["Response Code"], "403")                      # not their course
        self.assertEqual(ins.settings(50, 1, {"max_tier": 5})["Response Code"], "400")
        self.assertEqual(ins.settings(50, 1, {"grade": 100})["Response Code"], "400")
        r = ins.settings(50, 1, {"max_tier": 2, "max_questions_per_level": "1", "confidence_threshold": ""})["MESSAGE"]
        self.assertEqual(r["SAVED"], {"max_tier": 2, "max_questions_per_level": 1})
        self.assertEqual((r["EFFECTIVE"]["max_tier"], r["EFFECTIVE"]["confidence_threshold"]), (2, 0.6))
        self.assertTrue(any(e["type"] == "instructor_settings" and e["actor"] == "teacher:50" for e in self.db.event_rows))
        self.start_b(610)
        _, state = load_conversation(self.db.convos[610]["Responses"])
        self.assertEqual(state["max_tier"], 2)                                               # the tutor uses the settings

    def test_instructor_comment_override_close_reopen_export(self):
        ins = self.instructor()
        self.assertEqual(ins.comment(50, 1, 7, "hi")["Response Code"], "409")               # no chat yet
        self.start_b(600)
        r = ins.comment(50, 1, 7, "Try tracing 110 by hand before you change anything.")
        self.assertEqual(r["MESSAGE"]["NOTES"][0]["TEXT"], "Try tracing 110 by hand before you change anything.")
        resumed = self.ai.start_conversation(7, 600)["MESSAGE"]
        self.assertEqual(len(resumed["NOTES"]), 1)                                           # the student sees it
        self.assertEqual(ins.override(50, 1, 7, 2, None, "")["Response Code"], "400")         # reason required
        self.assertEqual(ins.override(50, 1, 7, 9, None, "testing levels")["Response Code"], "400")
        r = ins.override(50, 1, 7, 3, "active", "Student showed the trace in office hours")["MESSAGE"]
        self.assertEqual((r["TIER"], r["STATUS"]), (3, "active"))
        ev = [e for e in self.db.event_rows if e["type"] == "instructor_override"][-1]
        self.assertEqual((ev["payload"]["before"]["tier"], ev["payload"]["after"]["tier"], ev["actor"]), (1, 3, "teacher:50"))

        self.assertTrue(ins.terminate(50, 1, 7, "Reviewing in person")["MESSAGE"]["CLOSED"])
        self.assertEqual(self.ai.send_message(7, 600, "hello?")["Response Code"], "409")
        # a new upload while closed: still evaluated, no tutor reply, notes + closure carried over
        self.upload(601, specimen("q02_still_e1.py"))
        self.replies = ['{"issues": []}']                                                     # the diagnosis only
        r = self.ai.start_conversation(7, 601)["MESSAGE"]
        self.assertTrue(r["CLOSED"])
        self.assertEqual(r["MESSAGES"][-1]["content"], PathB.CLOSED_MESSAGE)
        self.assertEqual(len(r["NOTES"]), 1)
        self.assertEqual(ins.terminate(50, 1, 7, "")["Response Code"], "409")                 # already closed
        self.assertNotIn("CLOSED", ins.reopen(50, 1, 7, "done")["MESSAGE"])
        self.replies = ['{"kind": "other", "score": null}', "Welcome back! What happens with 110?"]
        self.assertEqual(self.ai.send_message(7, 601, "I'm back")["Response Code"], "200")

        review = ins.review(50, 1, 7)["MESSAGE"]
        self.assertEqual(review["VERSIONS"], [601, 600])
        types = [e["TYPE"] for e in review["TIMELINE"]]
        for t in ("evaluation", "path_state", "instructor_comment", "instructor_override", "session_closed", "session_reopened"):
            self.assertIn(t, types)
        out = ins.export(50, 1)["MESSAGE"]
        self.assertEqual([v["submission_id"] for v in out["JSON"]["versions"]], [600, 601])
        self.assertIn("instructor_override", out["CSV"])
        self.assertTrue(out["CSV"].startswith("event_id,at,submission_id"))
        self.assertEqual(ins.export(99, 1)["Response Code"], "403")


class AnswerScorerTests(unittest.TestCase):
    def test_parse(self):
        req = {"misconceptions": ["off by one"]}
        ok = AnswerScorer.parse_score('x {"kind":"answer","score":1,"misconception":"off by one","rationale":"r"} y', req)
        self.assertEqual((ok["score"], ok["rubric_row"], ok["misconception"], ok["scored"]), (1, "partial", "off by one", True))
        made_up = AnswerScorer.parse_score('{"kind":"answer","score":0,"misconception":"invented"}', req)
        self.assertEqual(made_up["misconception"], "")                          # only the instructor's listed ones
        for bad in (None, "no json", '{"kind":"answer","score":3}', '{"kind":"answer","score":true}',
                    '{"kind":"answer"}', '{"kind":"maybe","score":1}', "[1]"):
            self.assertFalse(AnswerScorer.parse_score(bad)["scored"], bad)

    def test_rubric_and_config_fields(self):
        self.assertEqual([r["score"] for r in AnswerScorer.RUBRIC["rows"]], [0, 1, 2])
        from assignment_config import validate_config
        cfg = json.loads(json.dumps(QUIZ_CFG))
        cfg["requirements"][0]["key_ideas"] = "not a list"
        cfg["policy"]["max_questions_per_level"] = 0
        problems = " ".join(validate_config(cfg))
        self.assertIn("key_ideas", problems)
        self.assertIn("max_questions_per_level", problems)


if __name__ == "__main__":
    unittest.main()

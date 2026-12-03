"""
Offline tests for Path B (no Supabase, no Claude): the hint validator, the hint-ladder state
machine, and AIService's start/send flow with a fake model and a fake database.

    cd Server
    py -m unittest test_pathB -v
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")  # Teacher() builds a client; it is never called

import PathB
from HintValidator import FALLBACK_HINTS, validate
from AgentInterface import Teacher, dump_conversation, load_conversation, submission_in

# The Test 2 specimen from Docs/Test (three seeded defects)
QUIZ = open(os.path.join(os.path.dirname(__file__), "..", "Docs", "Test", "Test 2", "quiz_summary.py"),
            encoding="utf-8").read()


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


def check(*issues, warnings=()):
    return {"issues": [{"concept": c, "criterion": "", "defect": d, "symptom": s, "hints": h, "same_as": same}
                       for c, d, s, h, same in issues], "warnings": list(warnings)}


E1 = ("rejected scores are counted", "R-E1", "110 makes the valid count too high", ["Should a rejected score change the number of valid scores?", "Trace count and total..."], 0)
E2 = ("passing boundary", "R-E2", "a score of exactly 60 is counted as failing", [], 0)


def same(issue, n):
    return issue[:4] + (n,)


class LadderTests(unittest.TestCase):
    def test_parse_check(self):
        parsed = PathB.parse_check('Here you go: {"issues": [{"concept": "x", "symptom": "y", "same_as": "2", "hints": ["a", ""]}], "warnings": ["no PIPO"]}')
        self.assertEqual(parsed["issues"][0]["same_as"], 2)
        self.assertEqual(parsed["issues"][0]["hints"], ["a"])
        self.assertEqual(parsed["warnings"], ["no PIPO"])
        self.assertIsNone(PathB.parse_check("sorry, I can't"))

    def test_pass_goes_to_path_a(self):
        state, event = PathB.next_state(None, check(), 10)
        self.assertEqual((state["path"], state["status"], event), ("A", "active", "pass"))

    def test_full_ladder(self):
        s, e = PathB.next_state(None, check(E1, E2), 10)
        self.assertEqual((s["path"], s["tier"], e, s["version"]), ("B", 1, "fail", 1))
        self.assertEqual(s["issues"][0]["defect"], "R-E1")
        # re-test: same issue still there -> tier 2, then 3, then escalated
        s, e = PathB.next_state(s, check(same(E2, 2), same(E1, 1)), 11)
        self.assertEqual((s["tier"], e, s["issues"][0]["defect"]), (2, "same_issue", "R-E1"))
        s, e = PathB.next_state(s, check(same(E1, 1), same(E2, 2)), 12)
        self.assertEqual((s["tier"], e), (3, "same_issue"))
        s, e = PathB.next_state(s, check(same(E1, 1), same(E2, 2)), 13)
        self.assertEqual((s["status"], s["tier"], e), ("escalated", 3, "escalated"))
        s, e = PathB.next_state(s, check(same(E1, 1), same(E2, 2)), 14)
        self.assertEqual((s["status"], e), ("escalated", "still_escalated"))
        # the escalated issue is finally fixed -> next issue starts at tier 1
        s, e = PathB.next_state(s, check(same(E2, 2)), 15)
        self.assertEqual((s["status"], s["tier"], e, s["fixed"], s["issues"][0]["defect"]), ("active", 1, "issue_fixed", 1, "R-E2"))
        # everything fixed -> Path A, resolved
        s, e = PathB.next_state(s, check(), 16)
        self.assertEqual((s["path"], s["status"], e, s["fixed"], s["version"]), ("A", "resolved", "resolved", 2, 7))
        self.assertEqual([h["event"] for h in s["history"]],
                         ["fail", "same_issue", "same_issue", "escalated", "still_escalated", "issue_fixed", "resolved"])

    def test_teacher_hint_used_at_its_tier_only(self):
        s, _ = PathB.next_state(None, check(E1), 10)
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
        self.subs, self.convos = {}, {}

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


class FlowTests(unittest.TestCase):
    def setUp(self):
        from AIService import AIService
        self.db = FakeDB()
        self.code = {}
        self.ai = AIService(self.db, fetch_text=lambda link: self.code[link], assignment_texts=lambda a: ("PROBLEM", "RUBRIC"),
                            instructions_text=lambda a: "REFERENCE SOLUTION: secret_reference_code()")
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

    def test_fail_then_retest_then_pass(self):
        self.upload(100, QUIZ)
        self.replies = [json.dumps(check(E1, E2)),
                        "Here:\n```\ncount += 1\n```",              # blocked by the validator (V1)
                        "Should a rejected score change the number of valid scores?"]
        r = self.ai.start_conversation(7, 100)["MESSAGE"]
        self.assertEqual((r["PATH"], r["TIER"], r["STATUS"]), ("B", 1, "active"))
        self.assertEqual(r["MESSAGES"][-1]["content"], "Should a rejected score change the number of valid scores?")
        check_system, check_msgs = self.calls[0]
        self.assertIn("secret_reference_code", check_msgs[0]["content"])       # the private check sees the instructions
        for system, msgs in self.calls[1:]:                                     # the student's chat never does
            self.assertNotIn("secret_reference_code", system + json.dumps(msgs))
        self.assertIn("rejected scores are counted", self.calls[1][0])          # the current issue is in the tutor prompt
        _, state = load_conversation(self.db.convos[100]["Responses"])
        self.assertEqual([e["ok"] for e in state["log"]], [False, True])

        # a chat turn that keeps failing the validator ends with the safe pre-written hint
        self.replies = ["Look at line 20.", "Change > to >= there.", "The fix is easy: `count += 1`."]
        reply = self.ai.send_message(7, 100, "just tell me")["MESSAGE"]["REPLY"]
        self.assertEqual(reply, FALLBACK_HINTS[1])

        # re-upload, same issue still there -> tier 2 in a new conversation for the new submission
        self.upload(101, QUIZ + "\n# tried something")
        self.replies = [json.dumps(check(same(E1, 1), same(E2, 2))), "Try tracing your program with the input 80, 110, 40, -1."]
        r = self.ai.start_conversation(7, 101)["MESSAGE"]
        self.assertEqual((r["PATH"], r["TIER"], r["VERSION"]), ("B", 2, 2))
        self.assertIn("PREVIOUS ISSUES", self.calls[-2][1][0]["content"])

        # fixed everything -> Path A (no validator, no issue in the prompt)
        self.upload(102, "fixed")
        self.replies = [json.dumps(check()), "Nice work! What did you change, and why does it fix the count?"]
        r = self.ai.start_conversation(7, 102)["MESSAGE"]
        self.assertEqual((r["PATH"], r["STATUS"], r["FIXED"]), ("A", "resolved", 2))

    def test_check_failure_falls_back_to_general_tutor(self):
        self.upload(200, QUIZ)
        self.replies = ["not json at all", "Hi! Let's look at your code."]
        r = self.ai.start_conversation(7, 200)["MESSAGE"]
        self.assertEqual(r["PATH"], "TUTOR")
        self.assertIsInstance(json.loads(self.db.convos[200]["Responses"]), list)  # original storage format


if __name__ == "__main__":
    unittest.main()

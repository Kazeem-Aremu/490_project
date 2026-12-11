"""
Offline contract tests for the shared evaluation record and Path B intake (guide P2-FR-01, P2-FR-16,
PDR exit criteria 4 and 8). No Supabase, no Claude, and no student code is run.

    cd Server
    py -m unittest test_contract -v
"""
import copy
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths  # noqa: F401,E402

import assignment_config as ac  # noqa: E402
import PathBIntake  # noqa: E402
from Classifier import CATEGORIES, classify  # noqa: E402
from eval_record import pseudonym, source_hash, validate  # noqa: E402
from freeze_dataset import check as frozen_changes  # noqa: E402
from mock_evaluator import MockEvaluator  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Datasets")
LABELS = json.load(open(os.path.join(ROOT, "labels.json"), encoding="utf-8"))
EVALUATOR = MockEvaluator()


def config(packet):
    if packet is None:
        return None
    with open(os.path.join(ROOT, packet, "config.json"), encoding="utf-8") as f:
        return json.load(f)


def code_of(case):
    if "inline" in case:
        return case["inline"]
    with open(os.path.join(ROOT, case["packet"], "specimens", case["file"]), encoding="utf-8") as f:
        return f.read()


def evaluate(case, submission_id=50, user_id=7, assignment_id=3):
    return EVALUATOR.evaluate(submission_id=submission_id, assignment_id=assignment_id, user_id=user_id,
                              code=code_of(case), config=config(case["packet"]))


def case(file):
    return next(c for c in LABELS["cases"] if c.get("file") == file)


class FrozenDatasetTests(unittest.TestCase):
    def test_dataset_is_frozen(self):
        self.assertEqual(frozen_changes(), [], "Datasets/ changed: re-freeze only after an approved change")

    def test_at_least_three_assignments_and_every_category(self):
        packets = {c["packet"] for c in LABELS["cases"] if c["packet"]}
        self.assertGreaterEqual(len(packets), 3)
        for cat in ("file_format", "syntax_compile", "runtime", "logical_test", "requirement",
                    "quality_style", "security", "uncertain"):
            self.assertTrue(any(c["category"] == cat for c in LABELS["cases"]), cat)

    def test_configs_are_valid(self):
        for packet in {c["packet"] for c in LABELS["cases"] if c["packet"]}:
            self.assertEqual(ac.validate_config(config(packet)), [], packet)

    def test_every_case_routes_as_labeled(self):
        for c in LABELS["cases"]:
            with self.subTest(c.get("file") or c.get("case")):
                r = evaluate(c)
                self.assertEqual(validate(r), [])
                self.assertEqual((r["route"], r["reason_code"]), (c["route"], c["reason"]))
                self.assertEqual(r["warnings"], c.get("warnings", []))
                if r["route"] == "FAIL":
                    issues = PathBIntake.issues_from_record(r, config(c["packet"]))
                    keys = [i["key"] for i in issues if i["key"] != PathBIntake.SYNTAX_KEY]
                    self.assertEqual(keys, c["requirements"])

    def test_classification_accuracy(self):
        """P2-FR-03 acceptance: >= 80% primary classification on the frozen labeled set (target from
        guide section 8). It is deterministic, so anything below 100% is a bug in the rules."""
        right, wrong = 0, []
        for c in LABELS["cases"]:
            got = classify(evaluate(c))["category"]
            if got == c["category"]:
                right += 1
            else:
                wrong.append((c.get("file") or c.get("case"), c["category"], got))
        accuracy = right / len(LABELS["cases"])
        print(f"\n  classification accuracy on the frozen set: {right}/{len(LABELS['cases'])} = {accuracy:.0%}")
        self.assertEqual(wrong, [])
        self.assertGreaterEqual(accuracy, 0.8)

    def test_taxonomy_covers_every_label(self):
        for c in LABELS["cases"]:
            self.assertTrue(c["category"] is None or c["category"] in CATEGORIES, c["category"])

    def test_evaluation_is_deterministic(self):
        c = case("q01_initial.py")
        a, b = evaluate(c), evaluate(c)
        a.pop("created_at"), b.pop("created_at")
        self.assertEqual(a, b)


class RecordContractTests(unittest.TestCase):
    def setUp(self):
        self.record = evaluate(case("q01_initial.py"))

    def test_valid_record(self):
        self.assertEqual(validate(self.record), [])

    def test_incomplete_and_wrong_types_are_rejected(self):
        for field in ("submission_id", "source_hash", "route", "failed_tests", "evaluator_version"):
            bad = copy.deepcopy(self.record)
            del bad[field]
            self.assertTrue(validate(bad), field)
        bad = copy.deepcopy(self.record)
        bad["tests_passed"] = "4"
        self.assertTrue(validate(bad))
        bad = copy.deepcopy(self.record)
        bad["route"] = "MAYBE"
        self.assertTrue(validate(bad))

    def test_incompatible_schema_is_rejected(self):
        bad = dict(self.record, schema_version="eval-record/2.0")
        self.assertTrue(validate(bad))

    def test_hidden_tests_never_carry_protected_content(self):
        hidden = [f for f in self.record["failed_tests"] if not f["visible"]]
        self.assertTrue(hidden)
        for f in hidden:
            self.assertEqual(set(f) - PathBIntake_hidden_keys(), set())
        bad = copy.deepcopy(self.record)
        next(f for f in bad["failed_tests"] if not f["visible"])["expected"] = "Valid scores: 2"
        self.assertTrue(any("protected" in p for p in validate(bad)))
        text = json.dumps(self.record)
        for test in config("rep-02-quiz-summary")["tests"]:
            if not test["visible"]:
                self.assertNotIn(json.dumps(test["expected"])[1:-1], text, test["id"])

    def test_no_personal_data(self):
        self.assertEqual(self.record["user_ref"], pseudonym(7))
        self.assertNotIn('"user_id"', json.dumps(self.record))


def PathBIntake_hidden_keys():
    from eval_record import HIDDEN_KEYS
    return HIDDEN_KEYS


class IntakeTests(unittest.TestCase):
    def setUp(self):
        self.code = code_of(case("q01_initial.py"))
        self.record = evaluate(case("q01_initial.py"), submission_id=50, user_id=7, assignment_id=3)
        self.submission = {"id": 50, "Student_id": 7, "Assign_id": 3}
        self.version = ac.assignment_version(3, config("rep-02-quiz-summary"))

    def accept(self, record=None, **kw):
        args = dict(submission=self.submission, user_id=7, code=self.code, assignment_version=self.version)
        args.update(kw)
        problem = PathBIntake.accept(record if record is not None else self.record, **args)
        return problem[0] if problem else None

    def test_valid_fail_record_is_accepted(self):
        self.assertIsNone(self.accept())
        self.assertIsNone(self.accept(consumed_evaluation=self.record["evaluation_id"]))  # idempotent

    def test_refusals(self):
        incomplete = {k: v for k, v in self.record.items() if k != "source_hash"}
        passing = evaluate(case("q04_fixed_all.py"), submission_id=50, user_id=7, assignment_id=3)
        self.assertEqual(self.accept(incomplete), PathBIntake.INCOMPLETE)
        self.assertEqual(self.accept(passing, code=code_of(case("q04_fixed_all.py"))), PathBIntake.NOT_FAIL)
        self.assertEqual(self.accept(submission={**self.submission, "id": 51}), PathBIntake.WRONG_SUBMISSION)
        self.assertEqual(self.accept(user_id=8), PathBIntake.UNAUTHORIZED)                       # another student
        self.assertEqual(self.accept(submission={**self.submission, "Student_id": 8}, user_id=8),
                         PathBIntake.UNAUTHORIZED)                                                # record's pseudonym differs
        self.assertEqual(self.accept(submission={**self.submission, "Assign_id": 4}), PathBIntake.WRONG_ASSIGNMENT)
        self.assertEqual(self.accept(assignment_version="A3-00000000"), PathBIntake.STALE_VERSION)
        self.assertEqual(self.accept(code=self.code + "\nprint('changed')\n"), PathBIntake.HASH_MISMATCH)
        self.assertEqual(self.accept(code=None), PathBIntake.HASH_MISMATCH)
        self.assertEqual(self.accept(consumed_evaluation="ev-other"), PathBIntake.DUPLICATE)

    def test_hash_ignores_line_endings_and_trailing_spaces(self):
        self.assertEqual(source_hash(self.code), source_hash(self.code.replace("\n", "\r\n")))
        self.assertIsNone(self.accept(code=self.code.replace("\n", "  \r\n")))

    def test_issues_keep_hidden_tests_hidden(self):
        issues = PathBIntake.issues_from_record(self.record, config("rep-02-quiz-summary"))
        self.assertEqual(issues[0]["key"], "REP-R2")
        self.assertEqual(issues[0]["evidence"]["hidden_failed"], 1)
        self.assertEqual([v["test_id"] for v in issues[0]["evidence"]["visible"]], ["T1"])
        self.assertEqual(issues[0]["outcomes"], ["LO-REP-2"])

    def test_syntax_error_issue(self):
        r = evaluate(case("q05_syntax.py"))
        issues = PathBIntake.issues_from_record(r, config("rep-02-quiz-summary"))
        self.assertEqual((issues[0]["key"], issues[0]["category"]), ("syntax", "syntax_compile"))
        self.assertEqual(issues[0]["evidence"]["error"], "SyntaxError")


class NoExecutionTests(unittest.TestCase):
    def test_evaluator_never_runs_code(self):
        # a program that would create a file and print if it were ever run
        marker = os.path.join(ROOT, "..", "SHOULD_NOT_EXIST.txt")
        code = f"print('ran')\nf = 1\nopen({marker!r}, 'w').write('ran')\n"
        r = EVALUATOR.evaluate(submission_id=1, assignment_id=1, user_id=1, code=code,
                               config=config("rep-02-quiz-summary"))
        self.assertEqual(r["route"], "MANUAL_REVIEW")      # open() is a prohibited action
        self.assertFalse(os.path.exists(marker))
        code2 = f"import builtins\nprint('x')\n"
        self.assertEqual(EVALUATOR.evaluate(submission_id=1, assignment_id=1, user_id=1, code=code2,
                                            config=config("rep-02-quiz-summary"))["reason_code"], "PROHIBITED_ACTION")


if __name__ == "__main__":
    unittest.main()

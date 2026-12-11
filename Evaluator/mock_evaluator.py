"""Mock evaluator: produces eval-record/1.0 records WITHOUT RUNNING STUDENT CODE.

Stand-in for Team 1's sandboxed evaluator (guide section 7: "Team 2 shall not wait ... develop a
mock evaluator/router and frozen failed-submission dataset"). Steps:

  1. upload check       empty / binary / non-text      -> REJECTED (not an attempt)
  2. test suite         no assignment config            -> MANUAL_REVIEW (TEST_SUITE_MISSING)
  3. static checks      ast.parse (never executes)      -> SYNTAX_ERROR (FAIL), PROHIBITED_ACTION (MANUAL_REVIEW),
                        static requirement rules, comment count
  4. I/O tests          replayed from the frozen dataset; a file with no recorded result
                        -> MANUAL_REVIEW (SANDBOX_ERROR, diagnostic NO_RECORDED_RESULT)
  5. route              Router/router.py route_decision (the AI is never involved)
"""
import time

import assignment_config as ac
import static_check
from eval_record import SCHEMA_VERSION, pseudonym, source_hash
from replay import ReplayStore
from router import route_decision

EVALUATOR_VERSION = "mock-evaluator-1.0 (static + replay, no execution)"
MAX_OBSERVED = 600


def _invalid_upload(code):
    return not isinstance(code, str) or not code.strip() or "\x00" in code


class MockEvaluator:
    def __init__(self, replay=None):
        self.replay = replay if replay is not None else ReplayStore()

    def evaluate(self, *, submission_id, assignment_id, user_id, code, config, source_ref=""):
        cfg_ok = config is not None and not ac.validate_config(config)
        cfg = config if cfg_ok else None
        record = {
            "schema_version": SCHEMA_VERSION,
            "submission_id": int(submission_id), "user_ref": pseudonym(user_id),
            "assignment_id": int(assignment_id), "assignment_version": ac.assignment_version(assignment_id, cfg),
            "source_hash": source_hash(code if isinstance(code, str) else ""), "source_ref": source_ref or "",
            "language": "python3", "compile_status": "NOT_RUN", "error_status": None,
            "tests_passed": 0, "tests_total": ac.tests_total(cfg) if cfg else 0,
            "threshold": ac.threshold(cfg) if cfg else 0,
            "failed_tests": [], "diagnostic_codes": [], "warnings": [],
            "evaluator_version": EVALUATOR_VERSION,
            "test_suite_version": ac.suite_version(cfg) if cfg else "none",
            "manual_review": False,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        upload_valid = not _invalid_upload(code)
        test_suite_ok = cfg is not None
        comments = static_check.comment_lines(code) if upload_valid else 0
        min_comments = int(cfg.get("min_comments", 0)) if cfg else 0

        if upload_valid and cfg:
            self._run_checks(record, code, cfg)
        elif upload_valid:
            record["diagnostic_codes"].append("NO_TEST_SUITE")
        else:
            record["diagnostic_codes"].append("INVALID_UPLOAD")

        route, reason, warnings = route_decision(
            upload_valid=upload_valid, compile_status=record["compile_status"], error_status=record["error_status"],
            tests_passed=record["tests_passed"], tests_total=record["tests_total"] or None,
            threshold=record["threshold"], test_suite_ok=test_suite_ok,
            comment_lines=comments, min_comments=min_comments)
        record.update({"route": route, "reason_code": reason, "warnings": warnings,
                       "manual_review": route == "MANUAL_REVIEW"})
        record["evaluation_id"] = (f"ev-{record['submission_id']}-{record['source_hash'][:12]}-"
                                   f"{record['test_suite_version'][-8:]}")
        return record

    # ------------------------------------------------------------------
    def _run_checks(self, record, code, cfg):
        tree, syntax = static_check.parse(code)
        if syntax is not None:
            record["compile_status"] = "SYNTAX_ERROR"
            record["diagnostic_codes"].append(syntax["type"])
            record["compile_error"] = syntax  # type, message, line: what Python itself reports
            return
        record["compile_status"] = "SUCCESS"

        bad = static_check.prohibited(tree, cfg.get("allowed_imports"))
        if bad:
            record["error_status"] = "PROHIBITED_ACTION"
            record["diagnostic_codes"].append("PROHIBITED_ACTION")
            return  # never "tested": an instructor looks at it

        passed = 0
        for rule in cfg.get("static_rules") or []:
            found = static_check.rule_violations(tree, rule.get("forbid") or [])
            if not found:
                passed += 1
                continue
            entry = {"test_id": rule["id"], "requirement_id": rule["requirement"], "kind": "static",
                     "visible": bool(rule.get("visible", True)), "error": None}
            if entry["visible"]:
                entry.update({"rule": rule.get("message", ""), "observed": "uses " + ", ".join(found)})
            record["failed_tests"].append(entry)
            record["diagnostic_codes"].append("STATIC_RULE")

        results = self.replay.lookup(record["source_hash"], record["test_suite_version"])
        if results is None:
            record["error_status"] = "SANDBOX_ERROR"
            record["diagnostic_codes"].append("NO_RECORDED_RESULT")
            record["tests_passed"] = passed
            return

        errors = []
        for test in cfg["tests"]:
            res = results.get(test["id"]) or {"passed": False, "error": "NOT_RECORDED"}
            if res.get("passed"):
                passed += 1
                continue
            entry = {"test_id": test["id"], "requirement_id": test["requirement"], "kind": "io",
                     "visible": bool(test["visible"]), "error": res.get("error")}
            if res.get("error"):
                errors.append(res["error"])
            if test["visible"]:
                entry.update({"stdin": test["stdin"], "expected": test["expected"],
                              "observed": str(res.get("observed", ""))[:MAX_OBSERVED]})
            record["failed_tests"].append(entry)
        record["tests_passed"] = passed
        if "TIMEOUT" in errors:
            record["error_status"] = "TIMEOUT"
        elif "NOT_RECORDED" in errors:
            record["error_status"] = "SANDBOX_ERROR"
            record["diagnostic_codes"].append("NO_RECORDED_RESULT")
        elif errors:
            record["error_status"] = "RUNTIME_EXCEPTION"
        record["diagnostic_codes"] += sorted(set(e for e in errors if e != "NOT_RECORDED"))
        if any(f["kind"] == "io" and not f["error"] for f in record["failed_tests"]):
            record["diagnostic_codes"].append("WRONG_OUTPUT")

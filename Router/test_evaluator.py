"""Tests for the WS2 evaluator. Each case produces a record, and that record is fed
to the real router so we check the whole evaluator -> router path, not just one half."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from evaluator import evaluate
from router import route_decision

CASES = [
    {"name": "adds two",   "function": "add", "args": [2, 3], "expect": 5},
    {"name": "adds zero",  "function": "add", "args": [0, 0], "expect": 0},
    {"name": "negatives",  "function": "add", "args": [-2, -3], "expect": -5},
    {"name": "mixed",      "function": "add", "args": [-2, 5], "expect": 3},
]

SUBMISSIONS = {
    "correct":   "# adds two numbers\ndef add(a, b):\n    return a + b\n",
    "wrong":     "def add(a, b):\n    return a - b\n",
    "partial":   "def add(a, b):\n    return a + b if a > 0 else 0\n",
    "syntax":    "def add(a, b)\n    return a + b\n",
    "crashes":   "def add(a, b):\n    raise ValueError('boom')\n",
    "infinite":  "def add(a, b):\n    while True:\n        pass\n",
    "hungry":    "def add(a, b):\n    x = [0] * (10 ** 9)\n    return a + b\n",
    "prohibited":"import os\ndef add(a, b):\n    os.system('ls')\n    return a + b\n",
    "no_func":   "def subtract(a, b):\n    return a - b\n",
}


def write(tmp, name, source, ext=".py"):
    path = os.path.join(tmp, name + ext)
    with open(path, "w") as fh:
        fh.write(source)
    return path


def main():
    expected = [
        # label,        threshold, expected route,  expected diagnostic
        ("correct",     4, "PASS",          None),
        ("wrong",       4, "FAIL",          "WRONG_OUTPUT"),
        ("partial",     4, "FAIL",          "WRONG_OUTPUT"),
        ("partial",     2, "PASS",          None),
        ("syntax",      4, "FAIL",          "SYNTAX_ERROR"),
        ("crashes",     4, "FAIL",          "RUNTIME_EXCEPTION"),
        ("infinite",    4, "FAIL",          "TIMEOUT"),
        ("hungry",      4, "FAIL",          ("MEMORY_LIMIT", "TIMEOUT")),
        ("prohibited",  4, "MANUAL_REVIEW", "PROHIBITED_ACTION"),
        ("no_func",     4, "FAIL",          "WRONG_OUTPUT"),
    ]

    passed = 0
    with tempfile.TemporaryDirectory() as tmp:
        for label, threshold, want_route, want_diag in expected:
            path = write(tmp, label, SUBMISSIONS[label])
            rec = evaluate(path, CASES, threshold=threshold, min_comments=0, time_limit=3)
            route, diag, _warn = route_decision(
                rec["upload_valid"], rec["compile_status"], rec["error_status"],
                rec["tests_passed"], rec["tests_total"], rec["threshold"],
                rec["test_suite_ok"], rec["comment_lines"], rec["min_comments"])
            wanted = want_diag if isinstance(want_diag, tuple) else (want_diag,)
            ok = route == want_route and diag in wanted
            passed += ok
            print(("PASS " if ok else "FAIL ") +
                  f"{label:11} threshold {threshold}  -> {route:14} {str(diag):20}"
                  f" ({rec['tests_passed']}/{rec['tests_total']} tests)")
            # When something unexpected happens, show why. A sandbox problem on
            # one machine should not look like a problem with the student code.
            if not ok:
                print(f"            expected {want_route} {wanted}")
                for result in rec["results"]:
                    print(f"            {result['name']}: {result['got']}")

        # upload gate: wrong extension never reaches execution
        bad = write(tmp, "notes", "hello", ext=".txt")
        rec = evaluate(bad, CASES, threshold=4)
        route, diag, _ = route_decision(
            rec["upload_valid"], rec["compile_status"], rec["error_status"],
            rec["tests_passed"], rec["tests_total"], rec["threshold"])
        ok = route == "REJECTED" and diag == "INVALID_UPLOAD"
        passed += ok
        print(("PASS " if ok else "FAIL ") +
              f"{'.txt upload':11} threshold 4  -> {route:14} {str(diag):20}")

        # missing test suite is our fault, not the student's
        good = write(tmp, "ok2", SUBMISSIONS["correct"])
        rec = evaluate(good, [], threshold=4)
        route, diag, _ = route_decision(
            rec["upload_valid"], rec["compile_status"], rec["error_status"],
            rec["tests_passed"], rec["tests_total"], rec["threshold"],
            rec["test_suite_ok"])
        ok = route == "MANUAL_REVIEW" and diag == "TEST_SUITE_MISSING"
        passed += ok
        print(("PASS " if ok else "FAIL ") +
              f"{'no tests':11} threshold 4  -> {route:14} {str(diag):20}")

    total = len(expected) + 2
    print(f"\n{passed}/{total} evaluator cases produced the correct route")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())

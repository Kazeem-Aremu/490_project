# WS2 evaluator as the Path B check
#
# AIService._check asks Claude whether a submission meets the assignment. The
# router contract says the AI never decides correctness, so this does that job
# instead when the instructor has configured tests for the assignment.
#
# Returns the same shape PathB.parse_check returns, so the hint ladder, the
# Path A / Path B routing and the teacher's progress tab keep working.

import json
import os
import tempfile

from evaluator import evaluate
from router import route_decision

CONFIG_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "assignment_configs")

# Plain words for the ways a submission can fail before any test runs.
WHOLE_FILE_PROBLEMS = {
    "SYNTAX_ERROR": ("the code has to run", "SYNTAX",
                     "The file does not compile, so none of the tests could run."),
    "TIMEOUT": ("the code has to finish", "TIMEOUT",
                "The code was still running when time ran out, which usually means a loop never ends."),
    "MEMORY_LIMIT": ("the code has to finish", "MEMORY",
                     "The code used more memory than the limit allows."),
    "RUNTIME_EXCEPTION": ("the code has to run", "CRASH",
                          "The code stopped with an error every time it was called."),
}

# These are our problem or a person's call, not the student's.
SEND_TO_A_PERSON = ("CRASH", "SANDBOX_ERROR", "PROHIBITED_ACTION")


def config_path(assignment):
    for key in ("id", "ID", "assignmentID"):
        value = assignment.get(key) if hasattr(assignment, "get") else None
        if value in (None, ""):
            continue
        path = os.path.join(CONFIG_FOLDER, str(value) + ".json")
        if os.path.isfile(path):
            return path
    return None


def load_config(assignment):
    path = config_path(assignment)
    if path is None:
        return None
    try:
        config = json.loads(open(path).read())
    except (ValueError, OSError):
        return None
    if not config.get("tests"):
        return None
    return config


def match_previous(concept, previous):
    # PathB uses same_as as a 1-based position in the previous version's issue
    # list, and issue 1 is the one the student is being hinted on. Test names do
    # not change between versions, so matching on the name is exact.
    if not previous:
        return 0
    for position, issue in enumerate(previous.get("issues") or [], start=1):
        if issue.get("concept") == concept:
            return position
    return 0


def show(text):
    # Put a printed block on its own lines so the student can read it.
    text = str(text)
    return "\n" + text + "\n" if "\n" in text else text


def issue_for_test(test, result, previous):
    if result["errored"]:
        symptom = "This case stopped with " + result["got"] + "."
    elif result["got"] == "function not defined":
        symptom = "The function this case calls is not defined in the file."
    elif "expect_stdout" in test:
        # An input/output case: show what was fed in and what came back.
        given = (test.get("stdin") or "").strip().replace("\n", ", ")
        symptom = ("For input " + given + " the required output was:" +
                   show(test["expect_stdout"]) + " and the code printed:" +
                   show(result["got"]))
    else:
        symptom = ("This case expected " + repr(test.get("expect")) +
                   " but the code returned " + result["got"] + ".")
    return {
        "concept": result["name"],
        "criterion": test.get("criterion", "") or result["name"],
        "defect": test.get("defect", "") or "WRONG",
        "symptom": symptom,
        "hints": [h for h in (test.get("hints") or [])[:4] if h],
        "same_as": match_previous(result["name"], previous),
    }


def check(assignment, code, previous=None):
    """(result, used). used is False when the assignment has no configured
    tests, so the caller falls back to its own check. result is None when a
    person needs to look at the submission; the student is never marked wrong
    on that."""
    config = load_config(assignment)
    if config is None:
        return None, False

    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "submission.py")
        open(path, "w").write(code or "")
        record = evaluate(path, config["tests"],
                          threshold=config["threshold"],
                          min_comments=config.get("minComments", 0),
                          time_limit=config.get("timeLimitSeconds", 5),
                          memory_limit_mb=config.get("memoryLimitMB", 256))

    route, reason_code, warning_codes = route_decision(
        upload_valid=record["upload_valid"],
        compile_status=record["compile_status"],
        error_status=record["error_status"] or None,
        tests_passed=record["tests_passed"],
        tests_total=record["tests_total"],
        threshold=record["threshold"],
        test_suite_ok=record["test_suite_ok"],
        comment_lines=record["comment_lines"],
        min_comments=record["min_comments"],
    )

    if route == "MANUAL_REVIEW" or reason_code in SEND_TO_A_PERSON:
        print("WS2 check: " + str(reason_code) + ", sending this one to a person")
        return None, True

    warnings = []
    if "MISSING_COMMENTS" in warning_codes:
        warnings.append("Add a few comments explaining your logic. "
                        "This does not affect whether your work passes.")

    if route == "PASS":
        return {"issues": [], "warnings": warnings}, True

    # One problem stopped the whole file, so there is nothing per-test to say.
    whole_file = WHOLE_FILE_PROBLEMS.get(reason_code)
    if whole_file:
        concept, defect, symptom = whole_file
        return {"issues": [{
            "concept": concept,
            "criterion": concept,
            "defect": defect,
            "symptom": symptom,
            "hints": [h for h in (config.get("runHints") or [])[:4] if h],
            "same_as": match_previous(concept, previous),
        }], "warnings": warnings}, True

    # Tests ran, so report the ones that failed, in the instructor's order.
    by_name = {}
    for result in record["results"]:
        by_name[result["name"]] = result

    issues = []
    for test in config["tests"]:
        result = by_name.get(test.get("name"))
        if result is not None and not result["passed"]:
            issues.append(issue_for_test(test, result, previous))

    # The student is being hinted on one issue at a time, so the one they are
    # already working on goes first.
    issues.sort(key=lambda i: 0 if i["same_as"] == 1 else 1)
    return {"issues": issues, "warnings": warnings}, True

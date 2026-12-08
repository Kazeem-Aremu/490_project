# WS2 evaluateSubmission endpoint
# The student's code comes in as text, the evaluator runs it, the router
# decides, and the reply has everything the interface needs to show the student.
# This replaces the check the portal was doing in the browser.

import os
import tempfile

from evaluator import evaluate
from evaluator_check import load_config
from router import route_decision
from router_endpoint import NEXT_PATH, REASONS, _error

def load_assignment(assignment_id):
    # One configuration file per assignment under assignment_configs/, so the
    # tests and the passing mark belong to the instructor instead of being
    # written into the evaluator. Same lookup evaluator_check uses.
    return load_config({"id": assignment_id})


def handle_evaluate_submission(data):
    try:
        params = data["MESSAGE"]["PARAMS"]
        if not isinstance(params, dict):
            raise TypeError
    except (KeyError, TypeError):
        return _error("Invalid evaluateSubmission request", data)

    code = params.get("code")
    submission_id = params.get("submissionID")
    if not code or not submission_id:
        return _error("PARAMS needs submissionID and code", data)

    # Never guess which assignment this is. Running one assignment's tests
    # against another's submission fails every case for the wrong reason.
    assignment_id = params.get("assignmentID")
    if assignment_id in (None, ""):
        return _error("PARAMS needs assignmentID", data)

    config = load_assignment(assignment_id)
    if config is None:
        return _error("No configured tests for assignment " + str(assignment_id),
                      data)

    # The code arrives as text, so write it to a file before running it. The
    # file is deleted when the block ends.
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "submission.py")
        open(path, "w").write(code)
        record = evaluate(path, config["tests"],
                          threshold=config["threshold"],
                          min_comments=config.get("minComments", 0),
                          time_limit=config.get("timeLimitSeconds", 5),
                          memory_limit_mb=config.get("memoryLimitMB", 256))

    route, reason_code, warnings = route_decision(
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

    return {"Response Code": "200", "MESSAGE": {
        "METHOD": "POST",
        "INFO": "evaluateSubmission",
        "submissionID": str(submission_id),
        "assignmentID": config["assignmentID"],
        "route": route,
        "reasonCode": reason_code,
        "reason": REASONS[reason_code],
        "nextPath": NEXT_PATH[route],
        "compileStatus": record["compile_status"],
        "errorStatus": record["error_status"],
        "testsPassed": record["tests_passed"],
        "testsTotal": record["tests_total"],
        "threshold": record["threshold"],
        "testResults": record["results"],
        "warnings": warnings,
        "countsAsAttempt": "false" if route == "REJECTED" else "true",
        "decidedBy": "evaluator and router, no AI involved",
    }}

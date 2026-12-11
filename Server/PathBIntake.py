"""Path B intake (P2-FR-01): check an evaluation record before any support starts, and turn its
deterministic failures into Path B issues.

accept() refuses a record that is incomplete, not a FAIL, for a different submission, student or
assignment, made against an older version of the assignment's tests, or for a different file than
the one stored (source hash). Each refusal has a code, so tests and the instructor can see why.

issues_from_record() builds the issue list from the record alone. Each issue's "key" is its
requirement id (or "syntax" for a program Python can't read), so after a re-upload the TESTS
decide whether the same issue is still there. The AI only words the issue (PathB.DIAGNOSE_RULES);
it can't add, remove or reorder issues.

Pure functions, no network: see test_contract.py.
"""
import paths  # noqa: F401  (Router/ and Evaluator/ on the import path)
from Classifier import issue_category
from eval_record import pseudonym, source_hash, validate

# intake refusal codes
INCOMPLETE = "INTAKE_INCOMPLETE"          # missing fields / wrong types / unsupported schema
NOT_FAIL = "INTAKE_NOT_FAIL"              # only FAIL records start Path B
WRONG_SUBMISSION = "INTAKE_WRONG_SUBMISSION"
UNAUTHORIZED = "INTAKE_UNAUTHORIZED"      # record or submission belongs to another student
WRONG_ASSIGNMENT = "INTAKE_WRONG_ASSIGNMENT"
STALE_VERSION = "INTAKE_STALE_VERSION"    # the instructor changed the tests since this evaluation
HASH_MISMATCH = "INTAKE_HASH_MISMATCH"    # the stored file isn't the file that was evaluated
DUPLICATE = "INTAKE_DUPLICATE"            # a different evaluation was already used for this submission

SYNTAX_KEY = "syntax"


def accept(record, *, submission, user_id, code, assignment_version, consumed_evaluation=None):
    """None if Path B may start from this record, else (code, explanation)."""
    problems = validate(record)
    if problems:
        return INCOMPLETE, "; ".join(problems)
    if record["route"] != "FAIL":
        return NOT_FAIL, f"route is {record['route']}"
    if record["submission_id"] != int(submission["id"]):
        return WRONG_SUBMISSION, f"record is for submission {record['submission_id']}"
    if int(submission["Student_id"]) != int(user_id) or record["user_ref"] != pseudonym(user_id):
        return UNAUTHORIZED, "record or submission belongs to a different student"
    if record["assignment_id"] != int(submission["Assign_id"]):
        return WRONG_ASSIGNMENT, f"record is for assignment {record['assignment_id']}"
    if record["assignment_version"] != assignment_version:
        return STALE_VERSION, f"record {record['assignment_version']} vs current {assignment_version}"
    if code is None or record["source_hash"] != source_hash(code):
        return HASH_MISMATCH, "the stored file does not match the evaluated file"
    if consumed_evaluation and consumed_evaluation != record["evaluation_id"]:
        return DUPLICATE, f"submission already used evaluation {consumed_evaluation}"
    return None


def issues_from_record(record, config):
    """Deterministic Path B issues, most failing tests first (ties in the config's requirement order)."""
    if record["compile_status"] == "SYNTAX_ERROR":
        err = record.get("compile_error") or {}
        return [{"key": SYNTAX_KEY, "requirement": "", "requirement_text": "", "category": "syntax_compile",
                 "tests": [], "evidence": {"error": err.get("type", "SyntaxError"), "message": err.get("message", ""),
                                           "line": err.get("line")}}]
    reqs = {r["id"]: r for r in (config or {}).get("requirements", [])}
    order = list(reqs)
    groups = {}
    for f in record["failed_tests"]:
        groups.setdefault(f.get("requirement_id") or "", []).append(f)
    keys = sorted(groups, key=lambda k: (-len(groups[k]), order.index(k) if k in order else len(order)))
    issues = []
    for key in keys:
        failures = groups[key]
        issues.append({
            "key": key,
            "requirement": key,
            "requirement_text": reqs.get(key, {}).get("text", ""),
            "outcomes": list(reqs.get(key, {}).get("outcomes", [])),
            "category": issue_category(record, failures),
            "tests": [f["test_id"] for f in failures],
            # what the tutor may know: visible evidence in full, hidden checks only as a count
            "evidence": {
                "visible": [{k: f[k] for k in ("test_id", "stdin", "expected", "observed", "rule") if k in f}
                            for f in failures if f.get("visible")],
                "hidden_failed": sum(1 for f in failures if not f.get("visible")),
                "errors": sorted({f["error"] for f in failures if f.get("error")}),
            },
        })
    return issues

"""Evaluation Record, contract eval-record/1.0: the shared Team 1 / Team 2 interface.

The evaluator (this folder's mock today, Team 1's sandboxed evaluator later) produces one record per
submission. Path B only starts from a record whose route is FAIL (Server/PathBIntake.py).
Field list: guide section 7, "minimum input record". JSON Schema: Docs/Contracts/eval-record-1.0.schema.json.

PROTECTED CONTENT RULE: a hidden test's entry in failed_tests carries only its id, requirement, kind
and error name. Its input, expected value and observed output never appear in a record.
"""
import hashlib
import json
import os

SCHEMA_VERSION = "eval-record/1.0"
SUPPORTED_MAJOR = "eval-record/1."

ROUTES = {"PASS", "FAIL", "MANUAL_REVIEW", "REJECTED"}
COMPILE = {"SUCCESS", "SYNTAX_ERROR", "NOT_RUN"}
ERRORS = {None, "TIMEOUT", "MEMORY_LIMIT", "RUNTIME_EXCEPTION", "CRASH", "SANDBOX_ERROR", "PROHIBITED_ACTION"}

# field -> allowed Python types
REQUIRED = {
    "schema_version": (str,), "evaluation_id": (str,), "submission_id": (int,), "user_ref": (str,),
    "assignment_id": (int,), "assignment_version": (str,), "source_hash": (str,), "source_ref": (str,),
    "language": (str,), "compile_status": (str,), "error_status": (str, type(None)),
    "tests_passed": (int,), "tests_total": (int,), "threshold": (int,), "failed_tests": (list,),
    "diagnostic_codes": (list,), "warnings": (list,), "evaluator_version": (str,),
    "test_suite_version": (str,), "route": (str,), "reason_code": (str, type(None)),
    "manual_review": (bool,), "created_at": (str,),
}
HIDDEN_KEYS = {"test_id", "requirement_id", "kind", "visible", "error"}
VISIBLE_KEYS = HIDDEN_KEYS | {"stdin", "expected", "observed", "rule"}

PSEUDONYM_SALT = os.environ.get("PSEUDONYM_SALT", "csdp490-pathb")


def normalize_source(text):
    """Line endings, BOM and trailing spaces don't change a program; the hash ignores them."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").lstrip("﻿")
    return "\n".join(line.rstrip() for line in text.split("\n")).strip("\n") + "\n"


def source_hash(text):
    return hashlib.sha256(normalize_source(text).encode("utf-8")).hexdigest()


def canonical_hash(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def pseudonym(user_id):
    """The record never carries a name, email or database id: only this stable pseudonym."""
    return "u-" + hashlib.sha256(f"{PSEUDONYM_SALT}:{user_id}".encode()).hexdigest()[:16]


def validate(record):
    """List of problems; empty means the record follows eval-record/1.x."""
    if not isinstance(record, dict):
        return ["record is not an object"]
    problems = []
    for field, types in REQUIRED.items():
        if field not in record:
            problems.append(f"missing {field}")
        elif isinstance(record[field], bool) and bool not in types:
            problems.append(f"{field} has the wrong type")
        elif not isinstance(record[field], types):
            problems.append(f"{field} has the wrong type")
    if problems:
        return problems
    if not record["schema_version"].startswith(SUPPORTED_MAJOR):
        problems.append(f"unsupported schema_version {record['schema_version']!r}")
    if record["route"] not in ROUTES:
        problems.append(f"unknown route {record['route']!r}")
    if record["compile_status"] not in COMPILE:
        problems.append(f"unknown compile_status {record['compile_status']!r}")
    if record["error_status"] not in ERRORS:
        problems.append(f"unknown error_status {record['error_status']!r}")
    if not 0 <= record["tests_passed"] <= record["tests_total"]:
        problems.append("tests_passed must be between 0 and tests_total")
    if len(record["source_hash"]) != 64:
        problems.append("source_hash must be a sha256 hex digest")
    for entry in record["failed_tests"]:
        if not isinstance(entry, dict) or "test_id" not in entry or "visible" not in entry:
            problems.append("failed_tests entries need test_id and visible")
            continue
        allowed = VISIBLE_KEYS if entry["visible"] is True else HIDDEN_KEYS
        extra = set(entry) - allowed
        if extra:
            problems.append(f"failed test {entry['test_id']} carries protected fields: {sorted(extra)}")
    return problems

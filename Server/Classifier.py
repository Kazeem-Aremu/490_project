"""Primary failure classification (guide P2-FR-03), DETERMINISTIC: the category comes from the
evaluation record only, by the rules in policy/taxonomy.json. The AI never assigns a category.

    classify(record)                -> {"category", "taxonomy_version", "rule"} for the whole submission
    issue_category(record, fails)   -> category of one Path B issue (one failing requirement)
    student_text(category)          -> the plain-words text for the Level 0 evidence panel

Measured on the frozen dataset by test_contract.py (Datasets/labels.json "category").
"""
import json
import os

_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "policy", "taxonomy.json")
with open(_PATH, encoding="utf-8") as _f:
    TAXONOMY = json.load(_f)
TAXONOMY_VERSION = f"{TAXONOMY['taxonomy']}/{TAXONOMY['version']}"
CATEGORIES = {c["id"]: c for c in TAXONOMY["categories"]}

RUNTIME_ERRORS = {"RUNTIME_EXCEPTION", "TIMEOUT", "MEMORY_LIMIT"}


def _result(category):
    return {"category": category, "taxonomy_version": TAXONOMY_VERSION,
            "rule": CATEGORIES[category]["rule"] if category else "PASS with no warnings"}


def classify(record):
    route = record.get("route")
    if route == "REJECTED":
        return _result("file_format")
    if route == "MANUAL_REVIEW":
        return _result("security" if record.get("error_status") == "PROHIBITED_ACTION" else "uncertain")
    if route == "PASS":
        return _result("quality_style" if record.get("warnings") else None)
    if record.get("compile_status") == "SYNTAX_ERROR":
        return _result("syntax_compile")
    if record.get("error_status") in RUNTIME_ERRORS:
        return _result("runtime")
    fails = record.get("failed_tests") or []
    if fails and all(f.get("kind") == "static" for f in fails):
        return _result("requirement")
    if fails:
        return _result("logical_test")
    return _result("uncertain")  # FAIL with no failing test listed: contradictory record


def issue_category(record, failures):
    if record.get("compile_status") == "SYNTAX_ERROR":
        return "syntax_compile"
    if any(f.get("error") for f in failures):
        return "runtime"
    if failures and all(f.get("kind") == "static" for f in failures):
        return "requirement"
    return "logical_test"


def student_text(category):
    return CATEGORIES.get(category, {}).get("student", "")

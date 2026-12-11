# WS2 evaluator
# Runs a student's submission against the instructor's tests and returns the
# numbers the router needs. No AI in here.

import ast
import json
import os
import subprocess
import sys
import tempfile

MAX_SIZE = 256 * 1024
TIME_LIMIT = 5
MEMORY_LIMIT_MB = 256

# Things a submission should not be doing in a graded exercise. Finding one of
# these does not fail the student, it sends the submission to the instructor.
PROHIBITED = [
    "os.system", "os.popen", "os.remove", "os.rmdir", "shutil.rmtree",
    "subprocess", "socket", "urllib", "requests", "ctypes", "__import__",
]


def check_upload(path):
    if not os.path.isfile(path):
        return False
    if not path.endswith(".py"):
        return False
    size = os.path.getsize(path)
    if size == 0 or size > MAX_SIZE:
        return False
    return True


def check_compiles(source):
    try:
        ast.parse(source)
        return "SUCCESS"
    except SyntaxError:
        return "SYNTAX_ERROR"


def count_comments(source):
    count = 0
    for line in source.splitlines():
        if line.strip().startswith("#"):
            count += 1
    return count


def find_prohibited(source):
    # Text search, because this runs before the code does.
    for item in PROHIBITED:
        if item in source:
            return item
    return None


# This runs in its own process so a bad submission cannot take the server with
# it. It prints one line of JSON and the evaluator reads that line.
HARNESS = '''
import importlib.util, json, resource, sys

limit = int(sys.argv[3]) * 1024 * 1024
try:
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
except (ValueError, OSError):
    try:
        resource.setrlimit(resource.RLIMIT_DATA, (limit, limit))
    except (ValueError, OSError):
        pass

spec = importlib.util.spec_from_file_location("submission", sys.argv[1])
module = importlib.util.module_from_spec(spec)
try:
    spec.loader.exec_module(module)
except MemoryError:
    print(json.dumps({"error_status": "MEMORY_LIMIT"}))
    sys.exit(0)
except Exception:
    print(json.dumps({"error_status": "RUNTIME_EXCEPTION"}))
    sys.exit(0)

cases = json.loads(open(sys.argv[2]).read())
results = []
for case in cases:
    name = case.get("name", "case")
    try:
        func = getattr(module, case["function"])
        got = func(*case.get("args", []))
        passed = got == case["expect"]
        results.append({"name": name, "passed": passed, "errored": False,
                        "got": repr(got)[:120]})
    except MemoryError:
        print(json.dumps({"error_status": "MEMORY_LIMIT"}))
        sys.exit(0)
    except AttributeError:
        # The file runs, it just does not have the function that was asked for.
        results.append({"name": name, "passed": False, "errored": False,
                        "got": "function not defined"})
    except Exception as exc:
        message = type(exc).__name__ + ": " + str(exc)[:90]
        results.append({"name": name, "passed": False, "errored": True,
                        "got": message})

print(json.dumps({"error_status": "", "results": results}))
'''


STDIO_RUNNER = '''
import resource, runpy, sys

limit = int(sys.argv[2]) * 1024 * 1024
try:
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
except (ValueError, OSError):
    try:
        resource.setrlimit(resource.RLIMIT_DATA, (limit, limit))
    except (ValueError, OSError):
        pass

runpy.run_path(sys.argv[1], run_name="__main__")
'''


def is_stdio(case):
    return "stdin" in case or "expect_stdout" in case


def tidy(text):
    # Compare what was printed, not how it was spaced. Trailing blank lines and
    # trailing spaces on a line should not fail a correct answer.
    lines = (text or "").replace("\r\n", "\n").split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(line.rstrip() for line in lines)


def run_stdio_tests(path, cases, time_limit, memory_limit_mb):
    with tempfile.TemporaryDirectory() as folder:
        runner_path = os.path.join(folder, "runner.py")
        open(runner_path, "w").write(STDIO_RUNNER)
        command = [sys.executable, "-I", runner_path, os.path.abspath(path),
                   str(memory_limit_mb)]

        results = []
        for case in cases:
            name = case.get("name", "case")
            wanted = tidy(case.get("expect_stdout", ""))
            try:
                run = subprocess.run(command, input=case.get("stdin", ""),
                                     capture_output=True, text=True,
                                     timeout=time_limit, cwd=folder)
            except subprocess.TimeoutExpired:
                return "TIMEOUT", results

            if run.returncode != 0:
                last = (run.stderr or "").strip().splitlines()
                detail = last[-1][:120] if last else "exited with an error"
                results.append({"name": name, "passed": False, "errored": True,
                                "got": detail})
                continue

            got = tidy(run.stdout)
            # Keep the real text. What the student printed is what they need
            # to see, not an escaped version of it.
            results.append({"name": name, "passed": got == wanted,
                            "errored": False, "got": got[:200]})
        return "", results


def run_tests(path, cases, time_limit, memory_limit_mb):
    if cases and all(is_stdio(c) for c in cases):
        return run_stdio_tests(path, cases, time_limit, memory_limit_mb)
    with tempfile.TemporaryDirectory() as folder:
        harness_path = os.path.join(folder, "harness.py")
        cases_path = os.path.join(folder, "cases.json")
        open(harness_path, "w").write(HARNESS)
        open(cases_path, "w").write(json.dumps(cases))

        command = [sys.executable, "-I", harness_path, os.path.abspath(path),
                   cases_path, str(memory_limit_mb)]
        try:
            run = subprocess.run(command, capture_output=True, text=True,
                                 timeout=time_limit, cwd=folder)
        except subprocess.TimeoutExpired:
            return "TIMEOUT", []

        if run.returncode != 0:
            return "CRASH", [sandbox_note(run.stderr, run.returncode)]
        try:
            output = json.loads(run.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            return "SANDBOX_ERROR", [sandbox_note(run.stdout or run.stderr)]
        return output.get("error_status", ""), output.get("results", [])


def sandbox_note(text, code=None):
    # Shows why our own sandbox failed, so it does not look like the student's
    # code was the problem.
    lines = (text or "").strip().splitlines()
    if lines:
        detail = lines[-1][:200]
    elif code is not None:
        detail = "exit code " + str(code)
    else:
        detail = "no output"
    return {"name": "evaluator did not run", "passed": False, "errored": True,
            "got": detail}


def evaluate(submission_path, test_cases, threshold, min_comments=0,
             time_limit=TIME_LIMIT, memory_limit_mb=MEMORY_LIMIT_MB):
    record = {
        "upload_valid": False,
        "compile_status": "",
        "error_status": "",
        "tests_passed": 0,
        "tests_total": len(test_cases),
        "threshold": threshold,
        "test_suite_ok": len(test_cases) > 0,
        "comment_lines": 0,
        "min_comments": min_comments,
        "results": [],
    }

    record["upload_valid"] = check_upload(submission_path)
    if not record["upload_valid"]:
        return record

    source = open(submission_path, errors="replace").read()
    record["comment_lines"] = count_comments(source)
    record["compile_status"] = check_compiles(source)
    if record["compile_status"] != "SUCCESS":
        return record

    if find_prohibited(source):
        record["error_status"] = "PROHIBITED_ACTION"
        return record

    if not test_cases:
        return record

    error_status, results = run_tests(submission_path, test_cases,
                                      time_limit, memory_limit_mb)
    record["error_status"] = error_status
    record["results"] = results

    passed = 0
    for result in results:
        if result["passed"]:
            passed += 1
    record["tests_passed"] = passed

    # Our sandbox failing is not the student failing tests.
    if error_status in ("CRASH", "SANDBOX_ERROR"):
        return record

    # Every case blew up instead of returning a wrong value, so the code is
    # broken rather than incorrect. Team 2 needs to know the difference.
    all_errored = len(results) > 0
    for result in results:
        if not result["errored"]:
            all_errored = False
    if all_errored:
        record["error_status"] = "RUNTIME_EXCEPTION"

    return record

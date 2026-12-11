"""WS2 demo: the instructor's assignment configuration and a student submission
go in, the routing decision comes out.

    python3 demo_ws2.py

The tests are the instructor's 16 private acceptance cases for SEL-01, taken
from CSDP490_Team1_Example1_Selection.docx. No AI anywhere in this path. The
evaluator runs the student's code, the router applies the rules, and the
instructor decides anything the rules will not.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from evaluator import evaluate
from router import route_decision
from router_endpoint import NEXT_PATH, REASONS

SUBMISSIONS = os.path.join(HERE, "demo_submissions")
CONFIGS = os.path.join(HERE, "assignment_configs")
LINE = "=" * 72

GOES_TO = {
    "A": "Team 1 asks the student to explain their own solution",
    "B": "Team 2 helps the student find and fix the errors",
    "instructor": "held for the instructor, no automatic decision",
    "none": "returned to the student, does not count as an attempt",
}

# The instructor's two fixtures, and the submissions to run against each.
FIXTURES = {
    "SEL-01": [
        ("workshop_placement.py", "the instructor's correct specimen"),
        ("workshop_placement_buggy.py", "uses or where the rule says and"),
        ("workshop_placement_syntax.py", "missing a colon"),
        ("workshop_placement_loop.py", "a loop that never ends"),
    ],
    "REP-02": [
        ("quiz_summary.py", "the instructor's correct specimen"),
        ("quiz_summary_buggy.py", "passes on over 60 and divides without checking"),
    ],
}
REPEATED = {"SEL-01": "workshop_placement_buggy.py",
            "REP-02": "quiz_summary_buggy.py"}


def decide(filename, config):
    record = evaluate(
        os.path.join(SUBMISSIONS, filename), config["tests"],
        threshold=config["threshold"],
        min_comments=config.get("minComments", 0),
        time_limit=config.get("timeLimitSeconds", 5),
        memory_limit_mb=config.get("memoryLimitMB", 256),
    )
    route, reason, warnings = route_decision(
        record["upload_valid"], record["compile_status"],
        record["error_status"] or None, record["tests_passed"],
        record["tests_total"], record["threshold"], record["test_suite_ok"],
        record["comment_lines"], record["min_comments"])
    return record, route, reason, warnings


def show(filename, note, config):
    record, route, reason, warnings = decide(filename, config)
    print(LINE)
    print("  SUBMISSION   " + filename)
    print("  " + note)
    print("-" * 72)
    if record["compile_status"] != "SUCCESS":
        print("  compiles     no, " + record["compile_status"])
    else:
        print("  compiles     yes")
        print("  run status   " + (record["error_status"] or "ran to completion"))
    print("  cases        " + str(record["tests_passed"]) + " of "
          + str(record["tests_total"]) + " passed, passing mark "
          + str(config["threshold"]))
    failed = [r for r in record["results"] if not r["passed"]]
    for result in failed[:6]:
        # Printed output can run to several lines; keep each case on one.
        got = result["got"].replace("\n", " / ")
        print("     failed    " + result["name"] + "  ->  got " + got)
    if len(failed) > 6:
        print("     failed    and " + str(len(failed) - 6) + " more")
    print("-" * 72)
    print("  DECISION     " + route + (("   (" + reason + ")") if reason else ""))
    print("  because      " + REASONS[reason])
    print("  goes to      " + GOES_TO[NEXT_PATH[route]])
    if warnings:
        print("  noted        " + ", ".join(warnings)
              + "  (a warning never blocks Path A)")
    print()
    return route, reason


def main():
    wanted = sys.argv[1] if len(sys.argv) > 1 else "SEL-01"
    if wanted not in FIXTURES:
        print("\nUsage: python3 demo_ws2.py [" + " | ".join(FIXTURES) + "]\n")
        return
    with open(os.path.join(CONFIGS, wanted + ".json")) as fh:
        config = json.load(fh)

    print()
    print("WS2 evaluator and router, CSDP 490 Team 1, Ayo Omotola")
    print("assignment " + config["assignmentID"] + ": " + config["title"])
    print(str(len(config["tests"])) + " instructor acceptance cases, "
          "every one must pass to reach Path A")
    print("source: " + config["source"])
    print()

    decisions = []
    for filename, note in FIXTURES[wanted]:
        decisions.append((filename,) + show(filename, note, config))

    print(LINE)
    print("  SUMMARY")
    print("-" * 72)
    for filename, route, reason in decisions:
        print("  " + filename.ljust(34) + route.ljust(15) + (reason or ""))
    print()

    print(LINE)
    print("  THE SAME SUBMISSION, RUN THREE TIMES")
    print("-" * 72)
    repeated = [decide(REPEATED[wanted], config)[1:3] for _ in range(3)]
    for number, (route, reason) in enumerate(repeated, start=1):
        print("  run " + str(number) + "        " + route + "  " + str(reason))
    print("  identical    " + str(len(set(repeated)) == 1))
    print(LINE)
    print()


if __name__ == "__main__":
    main()

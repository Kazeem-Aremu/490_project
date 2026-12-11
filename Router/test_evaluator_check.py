"""Runs the evaluator through PathB's real state machine, so the whole path is
checked: submission -> evaluator -> router -> issues -> Path A / Path B ladder.

No database and no AI, so this runs anywhere.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "Server"))

import PathB
from evaluator_check import check

ASSIGNMENT = {"id": "SEL-01", "Description": "Campus Workshop Placement"}
GOOD = os.path.join(HERE, "demo_submissions", "workshop_placement.py")
BUGGY = os.path.join(HERE, "demo_submissions", "workshop_placement_buggy.py")


def read(path):
    return open(path).read()


def step(previous, path, submission_id, label):
    result, used = check(ASSIGNMENT, read(path), previous)
    assert used, "the config for this assignment was not found"
    assert result is not None, "this submission went to a person"
    state, event = PathB.next_state(previous, result, submission_id)
    summary = PathB.summary(state)
    issue = (state["issues"] or [{}])[0]
    print(f"  {label:34} {str(summary.get('PATH')):6} "
          f"tier {state['tier']}/{state['max_tier']}  {state['status']:9} "
          f"{event:16} issues {len(state['issues'])}")
    if state["issues"]:
        print(f"  {'':34} working on: {issue.get('concept')}")
        if issue.get("hints"):
            print(f"  {'':34} hint {state['tier']}: "
                  f"{issue['hints'][min(state['tier'], len(issue['hints'])) - 1][:78]}")
    return state


def main():
    print("\nThe instructor's fixture SEL-01, 16 private acceptance cases\n")

    print("A correct submission:")
    state = step(None, GOOD, 9001, "passes every case")
    assert state["path"] == PathB.PATH_A, "a correct submission must enter Path A"
    assert not state["issues"]

    print("\nA submission that uses or where the rule says and:")
    state = step(None, BUGGY, 9002, "first upload")
    assert state["path"] == PathB.PATH_B
    assert state["tier"] == 1

    first_issue = state["issues"][0]["concept"]
    for n, label in ((9003, "same code again"), (9004, "same code again")):
        state = step(state, BUGGY, n, label)
        assert state["issues"][0]["concept"] == first_issue, \
            "the ladder must stay on the same issue"
    state = step(state, BUGGY, 9005, "still not fixed")
    assert state["status"] == PathB.ESCALATED, \
        "after the last tier it must go to the instructor"

    print("\nThe student then fixes it:")
    state = step(state, GOOD, 9006, "corrected upload")
    assert state["path"] == PathB.PATH_A, "a fixed submission must reach Path A"
    assert state["status"] == PathB.RESOLVED

    print("\nThe second fixture REP-02, 14 private acceptance cases:")
    rep = {"id": "REP-02", "Description": "Quiz Score Summary"}
    good = os.path.join(HERE, "demo_submissions", "quiz_summary.py")
    buggy = os.path.join(HERE, "demo_submissions", "quiz_summary_buggy.py")

    global ASSIGNMENT
    ASSIGNMENT = rep
    state = step(None, good, 9101, "passes every case")
    assert state["path"] == PathB.PATH_A, "the correct specimen must enter Path A"
    state = step(None, buggy, 9102, "passes on over 60")
    assert state["path"] == PathB.PATH_B
    state = step(state, good, 9103, "corrected upload")
    assert state["path"] == PathB.PATH_A

    print("\nAll checks passed. Evaluator to router to Path B ladder to Path A,")
    print("on both of the instructor's fixtures.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

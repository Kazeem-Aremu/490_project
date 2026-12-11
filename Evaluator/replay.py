"""Replay store: recorded test results for the frozen dataset (Datasets/).

The team decided that NO STUDENT CODE RUNS ON OUR SERVER. The mock evaluator therefore can't run
tests; for files in the frozen dataset it replays results recorded in Datasets/<packet>/results.json
(found by the file's normalized sha256). Any other file gets "no recorded result" and goes to
MANUAL_REVIEW, so a student is never marked wrong because we couldn't test their work. Team 1's
sandboxed evaluator replaces this by posting real records (submitEvaluation).

results.json:
  {"suite_version": "suite-...",            written by Tools/freeze_dataset.py
   "specimens": {"q01_initial.py": {"T1": {"passed": false, "observed": "..."},
                                    "T5": {"passed": false, "error": "ZeroDivisionError"}, ...}}}
"observed" is only needed for visible tests. Static rules are not recorded: they are checked live.
"""
import json
import os

from eval_record import source_hash

DATASETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Datasets")


class ReplayStore:
    def __init__(self, root=DATASETS):
        self.by_hash = {}  # source hash -> (suite_version, {test id: result}, "packet/file")
        if not os.path.isdir(root):
            return
        for packet in sorted(os.listdir(root)):
            path = os.path.join(root, packet, "results.json")
            if not os.path.isfile(path):
                continue
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            for name, tests in data.get("specimens", {}).items():
                spec = os.path.join(root, packet, "specimens", name)
                if os.path.isfile(spec):
                    with open(spec, encoding="utf-8") as f:
                        self.by_hash[source_hash(f.read())] = (data.get("suite_version"), tests, f"{packet}/{name}")

    def lookup(self, code_hash, suite_version):
        """{test id: result} if this exact file was recorded against this exact test suite, else None."""
        hit = self.by_hash.get(code_hash)
        if hit is None or hit[0] != suite_version:
            return None
        return hit[1]

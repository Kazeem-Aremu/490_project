"""Freeze / verify the Path B evaluation dataset (Datasets/). Reads files only; runs nothing.

    py Evaluator/freeze_dataset.py           check: every file still matches Datasets/FROZEN.json
    py Evaluator/freeze_dataset.py --write   after an APPROVED dataset change: stamp each packet's
                                             results.json with its config's suite_version and
                                             rewrite FROZEN.json (sha256 of every file)

Any change to a frozen file must be a controlled change (guide section 8: "frozen baseline
datasets"); bump "version" in Datasets/labels.json and note it in Docs/System_Handoff.md.
"""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "Router"))
import assignment_config as ac  # noqa: E402

ROOT = os.path.normpath(os.path.join(HERE, "..", "Datasets"))
FROZEN = os.path.join(ROOT, "FROZEN.json")


def file_hashes():
    out = {}
    for folder, _, files in os.walk(ROOT):
        for name in files:
            path = os.path.join(folder, name)
            rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
            if rel == "FROZEN.json":
                continue
            with open(path, "rb") as f:
                out[rel] = hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()
    return dict(sorted(out.items()))


def stamp_suites():
    for packet in sorted(os.listdir(ROOT)):
        cfg_path, res_path = os.path.join(ROOT, packet, "config.json"), os.path.join(ROOT, packet, "results.json")
        if not (os.path.isfile(cfg_path) and os.path.isfile(res_path)):
            continue
        with open(cfg_path, encoding="utf-8") as f:
            cfg = json.load(f)
        problems = ac.validate_config(cfg)
        if problems:
            sys.exit(f"{packet}/config.json is invalid: {problems}")
        with open(res_path, encoding="utf-8") as f:
            res = json.load(f)
        res["suite_version"] = ac.suite_version(cfg)
        with open(res_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(res, f, indent=2)
            f.write("\n")
        print(f"{packet}: {res['suite_version']}")


def check():
    with open(FROZEN, encoding="utf-8") as f:
        frozen = json.load(f)["files"]
    now = file_hashes()
    changed = sorted(k for k in set(frozen) | set(now) if frozen.get(k) != now.get(k))
    return changed


if __name__ == "__main__":
    if "--write" in sys.argv:
        stamp_suites()
        with open(os.path.join(ROOT, "labels.json"), encoding="utf-8") as f:
            version = json.load(f)["version"]
        with open(FROZEN, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"version": version, "files": file_hashes()}, f, indent=2)
            f.write("\n")
        print(f"Wrote {FROZEN}")
    else:
        changed = check()
        print("Dataset matches FROZEN.json" if not changed else f"CHANGED since freezing: {changed}")
        sys.exit(1 if changed else 0)

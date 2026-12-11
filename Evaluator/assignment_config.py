"""Assignment configuration, assignment-config/1.0: the instructor's private test suite and Path B setup.

The teacher uploads it with the assignment (AssignmentService, kind "config"). Example files:
Datasets/*/config.json. Shape:

  schema         "assignment-config/1.0"
  language       "python3"
  threshold      "all" or an integer: how many tests (I/O + static) must pass
  min_comments   optional: fewer comment lines gives the router's MISSING_COMMENTS warning
  allowed_imports optional list (default: static_check.DEFAULT_ALLOWED_IMPORTS)
  outcomes       [{"id", "text"}]                        learning outcomes
  requirements   [{"id", "text", "outcomes": [ids]}]     the problem statement's rules
                 optional "key_ideas": [text], "misconceptions": [text] for scoring answers (AnswerScorer)
  tests          [{"id", "requirement", "stdin", "expected", "visible"}]   run by an evaluator
  static_rules   [{"id", "requirement", "forbid": [...], "message", "visible"}]  checked without running
  hints          {requirement id: [level-1, level-2, level-3 hint]}   the instructor's hint ladder
  level4         {requirement id: "approved partial scaffold"}       optional
  policy         {...}                                               Path B settings (Step 4)
"""
from eval_record import canonical_hash
from static_check import FORBID

SCHEMA = "assignment-config/1.0"
MAX_TESTS = 100


def _ids(items):
    return [i.get("id") for i in items if isinstance(i, dict)]


def validate_config(cfg):
    """List of problems; empty means the config can be used."""
    if not isinstance(cfg, dict):
        return ["the config must be a JSON object"]
    p = []
    if cfg.get("schema") != SCHEMA:
        p.append(f'schema must be "{SCHEMA}"')
    if cfg.get("language") != "python3":
        p.append('language must be "python3"')
    for key in ("outcomes", "requirements", "tests"):
        if not isinstance(cfg.get(key), list) or not cfg.get(key):
            p.append(f"{key} must be a non-empty list")
    if p:
        return p
    outcomes = set(_ids(cfg["outcomes"]))
    reqs = _ids(cfg["requirements"])
    if len(set(reqs)) != len(reqs) or None in reqs:
        p.append("every requirement needs a unique id")
    for r in cfg["requirements"]:
        if not str(r.get("text") or "").strip():
            p.append(f"requirement {r.get('id')} needs text")
        for o in r.get("outcomes") or []:
            if o not in outcomes:
                p.append(f"requirement {r.get('id')} names an unknown outcome {o}")
        for key in ("key_ideas", "misconceptions"):  # optional, for scoring answers (AnswerScorer)
            if key in r and not (isinstance(r[key], list) and all(isinstance(x, str) and x.strip() for x in r[key])):
                p.append(f"requirement {r.get('id')}: {key} must be a list of text")
    statics = cfg.get("static_rules") or []
    test_ids = _ids(cfg["tests"]) + _ids(statics)
    if len(set(test_ids)) != len(test_ids) or None in test_ids:
        p.append("every test and static rule needs a unique id")
    if len(test_ids) > MAX_TESTS:
        p.append(f"at most {MAX_TESTS} tests")
    for t in cfg["tests"]:
        if t.get("requirement") not in reqs:
            p.append(f"test {t.get('id')} names an unknown requirement")
        if not isinstance(t.get("stdin"), str) or not isinstance(t.get("expected"), str):
            p.append(f"test {t.get('id')} needs stdin and expected text")
        if not isinstance(t.get("visible"), bool):
            p.append(f"test {t.get('id')} needs visible: true or false")
    for s in statics:
        if s.get("requirement") not in reqs:
            p.append(f"static rule {s.get('id')} names an unknown requirement")
        for f in s.get("forbid") or []:
            if not (f in FORBID or (isinstance(f, str) and f.startswith("call:"))):
                p.append(f"static rule {s.get('id')}: unknown forbid {f!r}")
    threshold = cfg.get("threshold", "all")
    if threshold != "all" and not (isinstance(threshold, int) and 0 < threshold <= len(test_ids)):
        p.append('threshold must be "all" or a number of tests')
    policy = cfg.get("policy", {})
    if not isinstance(policy, dict):
        p.append("policy must be an object")
    else:
        for key, hi in (("max_tier", 3), ("max_questions_per_level", 10)):  # the tutor has wording for levels 1-3
            v = policy.get(key)
            if v is not None and (isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= hi):
                p.append(f"policy.{key} must be a whole number from 1 to {hi}")
        v = policy.get("confidence_threshold")
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 1):
            p.append("policy.confidence_threshold must be a number from 0 to 1")
    for key in ("hints", "level4"):
        if key in cfg and not isinstance(cfg[key], dict):
            p.append(f"{key} must be an object keyed by requirement id")
    return p


def tests_total(cfg):
    return len(cfg["tests"]) + len(cfg.get("static_rules") or [])


def threshold(cfg):
    t = cfg.get("threshold", "all")
    return tests_total(cfg) if t == "all" else int(t)


def suite_version(cfg):
    """Changes whenever anything that decides PASS/FAIL changes."""
    part = {k: cfg.get(k) for k in ("tests", "static_rules", "threshold", "min_comments", "allowed_imports")}
    return "suite-" + canonical_hash(part)[:12]


def assignment_version(assignment_id, cfg):
    return f"A{assignment_id}-" + (canonical_hash(cfg)[:8] if cfg is not None else "noconfig")


def requirement(cfg, rid):
    return next((r for r in cfg.get("requirements", []) if r.get("id") == rid), None)


def requirement_order(cfg):
    return [r["id"] for r in cfg.get("requirements", [])]

"""
Hint Validator (WS3, Docs/Hint Validator, REQ-WS3-03).

Every Path B tutor reply is checked here BEFORE the student sees it. A reply that breaks a
rule is blocked; AIService asks Claude for a new one with a note saying which rule was broken,
up to MAX_RETRIES times, and then falls back to a safe pre-written hint (FALLBACK_HINTS).

Rule checks (the design doc's "start with rules" option):
  V1 NO_CODE      a code block, or a line / `inline span` that is a Python statement or condition
  V2 NO_LOCATION  "line 7", or a line copied from the student's own code
  V3 NO_FIX       telling the student what to change ("change > to >=", "add an `elif`", "the fix is")
  V5 NO_PRIVATE   a defect code from the teacher's private key (e.g. R-E1, S-E2)
V4 (right tier: no more help than the current tier allows) can't be checked reliably with rules;
the tier is enforced in the prompt only. A second Claude call could judge it later.

Pure functions, no network: see test_pathB.py.
"""
import ast
import re

MAX_RETRIES = 2  # placeholder from Docs/Hint Validator ("we stop asking Claude after 2 tries")

FENCE = re.compile(r"```|~~~")
INLINE = re.compile(r"`([^`\n]+)`")
LINE_REF = re.compile(r"\blines?\s*(?:#|no\.?\s*|number\s*)?\d+\b", re.I)
DEFECT_CODE = re.compile(r"\b[A-Z]{1,4}-E\d+\b")
FIX_PATTERNS = [
    # change / replace X to / with <operator or code>
    re.compile(r"\b(change|replace|swap|switch|turn)\b[^.?!\n]{0,40}\b(to|with|into|for)\b\s*(`|[<>!=]=?|\band\b|\bor\b|\bnot\b|//|\+=|-=)", re.I),
    # add / insert / use / wrap / remove `code`
    re.compile(r"\b(add|insert|use|wrap|remove|delete|put|write|move)\b\s+(an?\s+|the\s+|it\s+in\s+)?`", re.I),
    # "the fix is to ...", "here's the corrected ..." (but not refusals such as "I can't give you the
    # fixed code" or "the fix is small", which Claude often writes; seen in the Dec 2 e2e run)
    re.compile(r"\bthe (fix|answer|solution) is\s*(to\b|:|`)|\bto fix (it|this),? (just )?(change|add|use|replace|remove|move)\b"
               r"|\bhere'?s the (answer|solution|fix|corrected|fixed)\b|\bhere is the (answer|solution|fix|corrected|fixed)\b", re.I),
    re.compile(r"\bshould (be|read|say)\s*:?\s*`", re.I),
]
# AST nodes that make a fragment "code" rather than a word or a number. (Not AnnAssign: an
# expected-output line such as "Passed: 1" parses as one.)
CODE_NODES = (ast.Assign, ast.AugAssign, ast.If, ast.While, ast.For, ast.FunctionDef,
              ast.Return, ast.Compare, ast.BinOp, ast.BoolOp, ast.Call, ast.Break, ast.Continue)

FALLBACK_HINTS = {
    1: ("Let's take this one step at a time. Pick the rule in the problem statement that this part of "
        "your program is meant to follow, and explain in your own words what it requires. "
        "Which values or cases does that rule include, and which does it leave out?"),
    2: ("Try tracing your program by hand on one small input that sits right at the edge of a rule in "
        "the problem statement. Write down what each variable holds after every step. "
        "Does the output you get match what the rule says it should be?"),
    3: ("Compare the rule in the problem statement with the decision your program makes for it. "
        "The kind of change needed is small: something your program includes or excludes, or a step "
        "that happens in a different place than the rule describes. Where do the two disagree?"),
}
ESCALATED_FALLBACK = ("Your instructor will look at your work and follow up with you. In the meantime, "
                      "you can re-read the problem statement and keep testing your program on small inputs.")


def _is_code(fragment):
    """True if the fragment parses as Python and contains a statement, comparison or operation."""
    text = fragment.strip().rstrip(".,;")
    if not text or not re.search(r"[=<>()+\-*/%:]", text):
        return False
    if text.endswith(":"):
        text += "\n    pass"
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return False
    return any(isinstance(node, CODE_NODES) for node in ast.walk(tree))


def _code_lines(submission):
    """Distinctive lines of the student's code (not comments), whitespace-normalized."""
    lines = set()
    for line in (submission or "").splitlines():
        s = " ".join(line.split())
        if len(s) >= 10 and not s.startswith("#"):
            lines.add(s)
    return lines


def validate(reply, submission=None):
    """List of (rule, reason) the reply breaks; empty means it may be shown to the student."""
    reply = reply or ""
    problems = []
    if FENCE.search(reply):
        problems.append(("V1 NO_CODE", "it contains a code block"))
    else:
        spans = [m.group(1) for m in INLINE.finditer(reply)]
        bare_lines = [line for line in INLINE.sub(" ", reply).splitlines() if line.strip()]
        if any(_is_code(s) for s in spans) or any(_is_code(line) for line in bare_lines):
            problems.append(("V1 NO_CODE", "it writes out code or a condition"))

    if LINE_REF.search(reply):
        problems.append(("V2 NO_LOCATION", "it names a line number"))
    flat = " ".join(reply.split())
    if any(line in flat for line in _code_lines(submission)):
        problems.append(("V2 NO_LOCATION", "it quotes a line of the student's code"))

    if any(p.search(reply) for p in FIX_PATTERNS):
        problems.append(("V3 NO_FIX", "it tells the student what to change"))

    if DEFECT_CODE.search(reply):
        problems.append(("V5 NO_PRIVATE", "it mentions a code from the teacher's private defect key"))
    return problems


def retry_note(problems):
    """The hidden note sent back to Claude after a blocked draft."""
    reasons = "; ".join(f"{rule}: {why}" for rule, why in problems)
    return ("[Hint checker] Your last draft was NOT shown to the student because it broke these rules: "
            f"{reasons}. Write the reply again for the student following every rule: no code or conditions "
            "written out, no line numbers or quoted lines from their code, no telling them what to change, "
            "no defect codes. Reply with the new message only.")

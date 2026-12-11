"""
Scores a student's answer to a Path B tutor question against a rubric (guide P2-FR-07,
Docs/PathB_Conformance_Plan.md Step 3).

The rubric is Server/policy/answer_rubric.json (0 = no reasoning, 1 = partial, 2 = explains the cause).
An assignment's config.json may add, per requirement, "key_ideas" (what a correct explanation contains)
and "misconceptions" (wrong ideas to watch for).

One private Claude call (SCORE_RULES) returns one JSON object; parse_score checks its shape. If the call
fails or the reply doesn't fit, the answer is "unscored" and doesn't count. The score only decides the
tutor's next move (PathB.apply_score); it never changes the route, the hint level or a grade.
The student's code is NOT sent: only the current issue, the tutor's question and the student's reply.

Pure apart from loading the rubric file, so test_pathB.py can test it offline.
"""
import json
import os

SCORER = "answer-scorer-1.0"   # recorded with every score
RUBRIC_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "policy", "answer_rubric.json")
KINDS = ("answer", "question", "other")


def load_rubric(path=RUBRIC_PATH):
    with open(path, encoding="utf-8") as f:
        rubric = json.load(f)
    scores = [r["score"] for r in rubric["rows"]]
    assert scores == list(range(len(scores))), "rubric rows must be scores 0, 1, 2, ... in order"
    return rubric


RUBRIC = load_rubric()

SCORE_RULES = """You score one reply from a student in a programming tutoring session. You are NOT talking to the
student: only the server reads your output. Reply with ONE JSON object and nothing else.

The tutor asked the student a question about ONE issue in their program (described under CURRENT ISSUE).
First decide what the student's reply is:
- "answer": an attempt to answer the tutor's question (even "I don't know" or a guess counts).
- "question": the student asks their own question instead of answering.
- "other": anything else (greetings, thanks, "ok", complaints, asking for the answer).
Only for "answer", score it with the RUBRIC: pick the single row that fits best. Judge the reasoning
about THIS issue only, not spelling, grammar or style. Under KEY IDEAS the instructor may list what a
correct explanation contains; under MISCONCEPTIONS, wrong ideas to watch for. If the reply shows one of
the listed misconceptions, copy it exactly into "misconception"; otherwise leave it "".

JSON shape:
{"kind": "answer", "score": 0, "rubric_row": "", "misconception": "", "rationale": ""}
- score and rubric_row: from the RUBRIC (null and "" when kind is not "answer").
- rationale: one or two sentences for the instructor saying why. Never include code."""


def _block(name, text):
    return f"<<<BEGIN {name}>>>\n{text}\n<<<END {name}>>>"


def build_score_message(issue, question, answer, requirement=None, rubric=RUBRIC):
    """issue: the current Path B issue; requirement: its config entry (key_ideas, misconceptions)."""
    requirement = requirement or {}
    lines = [f"- Requirement: {issue.get('requirement_text') or issue.get('concept') or issue.get('key')}",
             f"- Idea involved: {issue.get('concept') or ''}",
             f"- What goes wrong: {issue.get('symptom') or ''}"]
    parts = ["CURRENT ISSUE:\n" + "\n".join(lines),
             "RUBRIC:\n" + "\n".join(f"- score {r['score']} ({r['id']}): {r['description']}" for r in rubric["rows"])]
    if requirement.get("key_ideas"):
        parts.append("KEY IDEAS:\n" + "\n".join(f"- {k}" for k in requirement["key_ideas"]))
    if requirement.get("misconceptions"):
        parts.append("MISCONCEPTIONS:\n" + "\n".join(f"- {m}" for m in requirement["misconceptions"]))
    parts.append(_block("TUTOR QUESTION", question))
    parts.append(_block("STUDENT REPLY", answer))
    return "\n\n".join(parts)


def _text(value, limit):
    return value.strip()[:limit] if isinstance(value, str) else ""


def unscored(reason):
    return {"kind": "answer", "score": None, "rubric_row": "", "misconception": "", "rationale": "",
            "scored": False, "reason": reason}


def parse_score(reply, requirement=None, rubric=RUBRIC):
    """The scorer's reply as {kind, score, rubric_row, misconception, rationale, scored}, or an
    unscored result when it doesn't fit the shape. Never raises."""
    reply = reply or ""
    start, end = reply.find("{"), reply.rfind("}")
    if not 0 <= start < end:
        return unscored("no JSON in the reply")
    try:
        data = json.loads(reply[start:end + 1])
    except ValueError:
        return unscored("unreadable JSON")
    if not isinstance(data, dict) or data.get("kind") not in KINDS:
        return unscored("missing or unknown kind")
    if data["kind"] != "answer":
        return {"kind": data["kind"], "score": None, "rubric_row": "", "misconception": "",
                "rationale": _text(data.get("rationale"), 300), "scored": False, "reason": "not an answer"}
    rows = {r["score"]: r["id"] for r in rubric["rows"]}
    score = data.get("score")
    if isinstance(score, bool) or not isinstance(score, int) or score not in rows:
        return unscored("score outside the rubric")
    listed = (requirement or {}).get("misconceptions") or []
    misconception = _text(data.get("misconception"), 200)
    return {"kind": "answer", "score": score, "rubric_row": rows[score],
            "misconception": misconception if misconception in listed else "",
            "rationale": _text(data.get("rationale"), 300), "scored": True, "reason": ""}

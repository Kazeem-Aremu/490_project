# Path B Conformance Plan

**Purpose:** bring Path B in line with the *CSDP 490–495 Project 2 Guided Correction* guide.
**Written:** 2026-12-07 · **Branch:** `pathb-conformance` (off `portal-dashboard-ai-tutor`)
**Status:** Decisions made 2026-12-07 (section 6). **Step 1 done** (2026-12-07). **Step 2 done** (2026-12-09). **Step 3 done** (2026-12-09). **Step 4 done** (2026-12-10). Next: Step 5.

The requirement IDs (P2-FR-xx, P2-NFR-xx) are the guide's. ❌ means missing and 🟡 means partial, as in the conformance review.

---

## 1. The main change

Today an AI call (`AIService._check`) decides whether a submission passes. The guide does not allow that (FR-09, NFR-01). After this plan, the flow is:

```
upload ─► Mock Evaluator (runs the instructor's tests) ─► Router (router.py, unchanged rules)
            │                                              │
            └─► Evaluation Record (contract v1) ───────────┤
                                                            ├─ PASS          → Path A
                                                            ├─ FAIL          → Path B intake (validates the record)
                                                            ├─ MANUAL_REVIEW → instructor, general tutor only
                                                            └─ REJECTED      → message, not an attempt
Path B: deterministic category + failing requirements ─► AI *diagnosis* (concept, confidence; it can't change the route)
        ─► Level 0 evidence ─► Levels 1–3 (4 if the policy allows) ─► escalation
```

What stays the same: the hint-ladder state machine, the hint validator, the chat, Student Progress, the WebSocket/TCP envelope, Supabase, and Claude behind `Teacher.complete()`.

---

## 2. New data and contracts

### 2.1 Assignment configuration (`assignment-config/1.0`)
This is a private JSON file the teacher uploads with the assignment (a fourth optional file, next to the instructor instructions). It is stored at `assignments/<COURSEID>/private/<ASSIGNMENTID>/config.json`, the same place as the instructions, so the `ASSIGNMENT` table doesn't change.

```json
{
  "schema": "assignment-config/1.0",
  "language": "python3",
  "threshold": "all",
  "outcomes":     [{"id": "LO1", "text": "Validate input ranges"}],
  "requirements": [{"id": "R1", "text": "Scores outside 0-100 are rejected and not counted", "outcomes": ["LO1"]}],
  "tests": [{"id": "T1", "requirement": "R1", "stdin": "105\n50\n-1\n",
             "expected": "Invalid score\nValid scores: 1\n...", "visible": false}],
  "hints":  {"R1": ["level-1 hint", "level-2 question", "level-3 strategy"]},
  "level4": {"R1": "instructor-approved partial scaffold (pseudocode, not the answer)"},
  "policy": {"max_tier": 3, "allow_level4": false, "max_questions_per_level": 2,
             "confidence_threshold": 0.6, "prohibited_terms": [], "show_outcomes_to_student": true}
}
```
`assignment_version` is `A<id>-<first 8 characters of the config's sha256>`. Editing the tests changes the version.

### 2.2 Evaluation Record (`eval-record/1.0`). This is the shared Team 1 / Team 2 contract.
It is produced by the mock evaluator and, later, by Team 1's real one. Its fields are the guide's §7 "minimum input record":

| Field | Notes |
|---|---|
| `schema_version` | `"eval-record/1.0"` |
| `evaluation_id`, `submission_id`, `user_ref` | `user_ref` is a pseudonymous id (a hash), never the name or email |
| `assignment_id`, `assignment_version` | |
| `source_hash`, `source_ref` | sha256 of the uploaded text, plus the storage path |
| `language` | `python3` |
| `compile_status`, `error_status` | the router's existing values |
| `tests_passed`, `tests_total`, `threshold` | |
| `failed_tests[]` | `{test_id, requirement_id, visible, observed}`. `observed` is the actual output **only for visible tests**. Hidden tests carry only an id and a category. **Expected values are never included.** |
| `diagnostic_codes[]` | `SyntaxError`, `ZeroDivisionError`, `WRONG_OUTPUT`, `MISSING_COMMENTS`, … |
| `evaluator_version`, `test_suite_version` | |
| `route`, `reason_code`, `warnings` | from `router.route_decision` |
| `created_at`, `manual_review` | |

The JSON Schema goes in `Docs/Contracts/eval-record-1.0.schema.json`. Path B's output record (`pathb-session/1.0`) is defined alongside it.

### 2.3 Database (two SQL changes run in the Supabase editor; script in `Server/setup_pathb.sql`)
1. **`Review_Sessions`**: add `evaluation jsonb`, `source_hash text`, `assignment_version text`. The existing columns `route`, `reason_code`, `path` and `evaluator_version` are filled in from the record. This is the "result table" Team 1 asked for in Router Contract v0.2.
2. **New `PathB_Events`** (append-only): `id, submission_id, student_id, assignment_id, type, payload jsonb, actor, model, prompt_version, policy_version, created_at`. It holds every evaluation, hint, question, answer, score, level change, progress change and instructor action (FR-11). Exports and audits read from it. RLS is on, server key only.

The Path B conversation state stays in `AI_Conversations.Responses` as it does now.

---

## 3. Phase 1: Missing features (❌)

Each step ends with a **pause and a report**: what changed, test results, the decisions needed, and the handoff-doc update.

### Step 1: Mock evaluator, router wiring, intake contract, frozen dataset
*Closes FR-01, FR-09, PDR #4/#5/#8 (data side); groundwork for FR-02/FR-16.*

| File | Change |
|---|---|
| `Evaluator/runner.py` *(new)* | **Superseded by decision 1: no runner; see `mock_evaluator.py` (static + replay).** Mock evaluator. Screens the code first (AST): any `import` outside an allow-list (`math`, `random`, `string`, …), or `open`/`exec`/`eval`/`__import__`, gives `PROHIBITED_ACTION`. Each test runs in `python -I` in a temporary folder with an empty environment (no secrets), a 2 s timeout and a 64 KB output cap. Results are compared after normalizing whitespace. Returns an eval-record/1.0. **This is a stand-in for Team 1's sandbox. Path B itself never runs code (NFR-07).** |
| `Evaluator/record.py` *(new)* | Builds and validates the record (the schema checks are plain Python, no extra package). Removes expected values and hidden outputs. |
| `Evaluator/replay.py` *(new)* | Replay mode: returns the recorded results for frozen-dataset files by `source_hash`, so the contract and evaluation tests run without executing code. |
| `Router/router.py` | Unchanged. `router_endpoint.py` gets `route_record(record)`. |
| `Server/SubmissionService.py` | After an upload: compute the sha256, run the evaluator, then the router, and save `Review_Sessions` with the record. Re-uploads are checked **at upload time** (fixes the known issue "re-checked only when the chat opens"). An identical file (same hash as the last version) is a duplicate and doesn't count as an attempt. |
| `Server/AssignmentService.py` | Accept, validate and store `config.json`. Add `config(assignment)` and `assignment_version(assignment)`. |
| `Server/PathBIntake.py` *(new)* | `accept(record, submission, assignment, user)`. Checks the schema version, required fields, route == FAIL, that the user owns the submission, that `assignment_version` is current, and that `source_hash` matches the stored file. Repeat calls for the same `evaluation_id` resume the existing session (idempotent). Returns a precise error code such as `INTAKE_HASH_MISMATCH`. |
| `Server/AIService.py` | `start_conversation` reads the route from `Review_Sessions`. PASS goes to Path A, FAIL to intake and then Path B, MANUAL_REVIEW to the general tutor with "sent to your instructor", REJECTED gets a message. **`_check` no longer decides the route.** |
| `Server/SocketServer.py` / `WebSocketServer.py` | `routeSubmission` is removed from browser access (it stays on TCP for test clients). This closes the known "anyone can write a PASS" issue. |
| `Datasets/` *(new)* | **Frozen dataset v1.0:** 3 assignments: Campus Workshop Placement (Test 1), Quiz Score Summary (Test 2), and **Sum of Even Numbers** (new, finished into a full packet). For each: `config.json`, the reference solution kept out of prompts, and about 6 labeled specimens (syntax, runtime, logic, requirement, quality-only pass, prohibited import). Also invalid uploads (empty file, binary) and a service-failure case. `labels.json` gives each specimen's expected route, category and requirement ids. A `FROZEN` file records the sha256 of every file. |
| `Server/test_contract.py` *(new, offline)* | Contract tests: valid records are accepted. Unauthorized, incomplete, duplicate, wrong-version and hash-mismatch records are rejected. The runner gives the expected route for every frozen specimen. |

### Step 2: Failure taxonomy, Level 0 evidence, AI diagnosis demoted to an advisor
*Closes FR-02, FR-03; also starts FR-04 and NFR-01.*

| File | Change |
|---|---|
| `Server/policy/taxonomy.json` *(new, versioned)* | The categories from the guide: `file_format, syntax_compile, runtime, logical_test, requirement, quality_style, security, uncertain`. |
| `Server/Classifier.py` *(new)* | **Deterministic primary classification** from the record: REJECTED → file_format, SYNTAX_ERROR → syntax_compile, RUNTIME_EXCEPTION/TIMEOUT/MEMORY → runtime, PROHIBITED_ACTION → security, WRONG_OUTPUT → logical_test, or requirement when a failing test is tagged with a requirement-only check. A warning alone is quality_style. Anything contradictory is uncertain. |
| `Server/PathB.py` | `CHECK_RULES` becomes `DIAGNOSE_RULES`. The AI receives the **failing requirement ids, their text and the visible-test evidence** (never hidden expected values or the reference solution) and returns `{concept, requirement_id, outcome_ids, confidence, rationale}`. It cannot add or remove failures. **Issue identity becomes the requirement id**, so "still there after a re-test" is decided by the tests, not by the AI's `same_as`. Low confidence, or a disagreement with the record, sets `uncertain` → escalate/manual review. |
| `Server/PathB.py` `summary()` + `ChatBox.tsx` | **Level 0 evidence panel** (shown to the student): category in plain words, tests passed/total, the failing requirement's text, and for visible tests the input and the program's output. Hidden tests say "a hidden check for requirement R2 failed". |
| `Server/test_pathB.py` | Classifier table tests; leakage tests (no hidden expected value or reference-solution line in anything the student sees); uncertain cases escalate. |

### Step 3: Diagnostic questions scored with a rubric
*Closes FR-07.*

| File | Change |
|---|---|
| `Server/policy/answer_rubric.json` *(new)* | 0 = off-topic or no reasoning, 1 = partly locates or explains the concept, 2 = correctly explains the cause. Instructors can edit it. |
| `Server/AnswerScorer.py` *(new)* | A structured Claude call returns `{score, rubric_row, rationale}` and is schema-validated. If it fails, the score is "unscored" and the answer doesn't count. |
| Config *(optional fields)* | `requirements[].key_ideas`, `requirements[].misconceptions`, `policy.max_questions_per_level` (validated by `assignment_config.py`). |
| `Server/AIService.py` | Each Path B student reply is scored against the current question. The documented rules: a score of 2 prompts "fix and re-upload"; 0 or 1 asks another question at the same level, up to `max_questions_per_level`; after that the student is asked to re-upload. Scores feed the progress states (Step 7). Each answer is logged as a `question_answered` event. |

### Step 4: Instructor controls, event log, export
*Closes FR-13; gives FR-11 and NFR-12 their basis.*

| File | Change |
|---|---|
| `Server/setup_pathb.sql` + `DataBaseHandler.py` | `PathB_Events`, `logEvent()`, `eventsFor()` (done in Step 1), `eventsForAssignment()`. Settings are stored as a JSON file next to the config, so no SQL change. |
| `Server/PathBInstructor.py` *(new)* | `pathbSettings` (read and save the `policy` block), `pathbComment` (a note the student sees), `pathbOverride` (change the progress state or level, **reason required**), `pathbTerminate` / `pathbReopen`, `pathbExport` (JSON + CSV of every event, record and hint for an assignment). Teacher-only, own course only, and every action is logged with the actor. |
| `TeacherDashboard.tsx` | Assignment Setup: a **Path B settings** form plus the config.json upload. Student Progress: a **Review** drawer per student with the timeline, evidence, comment, override, terminate and export. |
| `ChatBox.tsx` | Shows the instructor's comments and "session closed by your instructor". |

### Step 5: Evaluation harness and fairness
*Closes NFR-05, PDR #8, and the §8 measures.*

| File | Change |
|---|---|
| `Evaluation/run_eval.py` *(new)* | Runs the frozen dataset through evaluator → classifier → diagnosis → each hint level. Reports: classification accuracy (target 80%), uncertain → escalated, leakage (0 allowed), validator blocks, latency and cost. Writes `Evaluation/results/<date>.md` + `.json`. |
| `Evaluation/fairness.py` *(new)* | **Comparable cases:** each frozen defect also appears as variants (renamed variables, other style, other comment language). Each runs N times. Reports the variation in category, level and validator outcome. |
| `Evaluation/rating_sheet.csv` | A sheet of sampled hints and mappings for the instructor to rate (the 85% relevance and 85% mapping targets need a human reviewer). |
| `Docs/Evaluation_Plan.md` *(new)* | Measures, frozen data, method, the **CSDP 495 baseline comparison**, and limits. |

---

## 4. Phase 2: Partial features (🟡) brought up to the guide

### Step 6: Feedback ladder complete and validation everywhere (FR-06, FR-05)
- `PathB.py`: an explicit **support plan** record per session (`evidence, level, target concept, question/hint sequence, max interactions, exit/escalation rules, rationale`), saved and changed through events.
- Level 4 (limited structured assistance) only if `allow_level4` is set and a `level4` scaffold exists; otherwise escalate.
- `HintValidator.py`: **V4 tier check.** A rule part (no specific input or variable at level 1) plus an optional Claude judge (`{level_used}`), configurable. Instructor `prohibited_terms`, a hidden-expected-value check, and a reference-solution n-gram check. Validation now covers **Path A and general-tutor replies too**.
- Escalation also fires on repeated requests for prohibited help (3 per session) and on invalid AI output after retries.

### Step 7: Outcome mapping, progress states, student progress view (FR-04, FR-12, baseline for FR-15)
- `Server/Progress.py` *(new)*: the five states from the guide, per (student, assignment, outcome), with **fixed baseline rules**. No evidence → Not assessed. The outcome's tests fail → Needs support. Fewer of them fail than before, or answer score ≥ 1 → Developing. All of them pass deterministically → Demonstrated *in this assignment*. MANUAL_REVIEW, low confidence or conflicting evidence → Inconclusive. Every change writes an event linked to the evaluation, test or answer behind it. Instructor overrides win and are logged.
- Mapping records keep `source` (config or AI) and `confidence`. Instructors approve or reject them in the review drawer (the 85% target).
- Student page: **"My progress"** shows attempts, support used (levels and questions), requirements met or not met (text only), and outcome states when `show_outcomes_to_student` is on, plus a note on what each state means.

### Step 8: Version history and comparison (FR-08)
- `submissionHistory` request (the student's own versions plus each evaluation summary) fixes upload history being kept only in local storage. `compareVersions` returns a `difflib` unified diff between two of the student's own versions. The original upload stays unchanged.
- Dashboard: version list and a "Compare" view.

### Step 9: Event completeness, AI controls and versions (FR-11, NFR-10, NFR-11, NFR-08)
- `AgentInterface.py`: an Anthropic client with `timeout` and `max_retries`. Every call logs the model, prompt version, policy version, tokens and latency. There is a per-student daily call limit, and the `refusal` stop reason is handled.
- Prompts move to `Server/policy/prompts.py` with `PROMPT_VERSION`. The policy defaults move to `Server/policy/pathb_policy.json` with a `version`.
- Recovery: an interrupted kickoff resumes without a second hint (idempotency key per evaluation). A backup/restore script (`Tools/backup_pathb.py`: export the tables and events to JSON, then restore into a test project) is tested once.

### Step 10: Security, transparency, accessibility (NFR-04, NFR-06, NFR-09)
- Permission checks on the GET lookups (`userInfo`, `getCourseInfo`, `AssignmentInfo`, `Enrollement`). Teacher sign-up needs `TEACHER_INVITE_CODE`. Only the pseudonymous `user_ref` goes into records, and no names go to Claude.
- Chat: a permanent note saying "AI-generated support. It can be wrong; your instructor can review it." It also shows what evidence the AI was given and the active level.
- Accessibility: `aria-live` on new messages, labels and focus order in the chat and drawers, a contrast check, a keyboard-only walkthrough recorded in the test evidence. Wording is checked so nothing reads as punitive.

### Step 11: Integration tests and documents (FR-16, PDR #2, #7)
- `e2eTest.py`: new checks for each step (upload → evaluator → route → intake → L0–L3 → re-test → PASS → Path A; instructor override and export; leakage; injection).
- `Docs/SRS_PathB.md`: "shall" requirements with source, priority, acceptance, verification, semester and owner, plus a **traceability matrix** (requirement → design → code → test).
- `Docs/UML/`: the §12 set in Mermaid (context, use cases, two activity diagrams, six sequence diagrams, two state machines, class/data, component, deployment, learning-map model).
- `Docs/Server_API_Documentation.md`, `Docs/System_Handoff.md` (+ changelog), and a Router Contract v0.3 note for Team 1.

---

## 5. Order and pauses

| Step | Phase | Pause report covers |
|---|---|---|
| 1 | Missing | Evaluator, router and intake working; contract tests; dataset list; the SQL to run |
| 2 | Missing | Classification accuracy on the frozen set; Level 0 screenshots; leakage tests |
| 3 | Missing | Scoring examples; the rules followed |
| 4 | Missing | Instructor actions demonstrated and audited; export sample |
| 5 | Missing | First evaluation report (accuracy, leakage, consistency) |
| 6–11 | Partial | One report per step |

Each step: offline tests (`test_pathB`, `test_contract`) must pass, `npm run typecheck` must pass, the handoff doc and changelog are updated, and e2e runs where it applies (it uses Claude, a few cents).

## 6. Decisions (made 2026-12-07)

**Outcome:** 1, **no code execution on the server**: the mock evaluator is static checks (`ast.parse`) + replay of recorded results only. 2, approved (`Server/setup_pathb.sql`). 3, approved, **then changed on 2026-12-10**: when there are no test results (no config.json, or no recorded result for the file) the old AI check judges the program as a fallback (Path A / Path B, marked `judged_by: "ai"`); prohibited actions and evaluator errors still go to manual review. 4, **keep sending the instructor instructions** to the private AI diagnosis.

The options as they were proposed:

1. **Running student code in the mock evaluator.** *Recommended:* yes, in the separate `Evaluator/` module with the limits in Step 1, labeled as a stand-in for Team 1's sandbox, and with replay mode for tests. *Alternative:* replay only (no code runs, but only frozen files can be checked live).
2. **Schema changes:** add the columns to `Review_Sessions` and create the new `PathB_Events` table (someone runs `setup_pathb.sql` in Supabase). *Recommended:* yes.
3. **Assignments without a config.json:** *Recommended:* MANUAL_REVIEW plus the general tutor, as the router contract says. *Alternative:* keep the old AI check as a fallback marked "inconclusive".
4. **Instructor instructions going to the AI:** *Recommended:* stop sending them. Hints and the defect key move into `config.json`, so the reference solution never reaches a prompt. This settles the open team decision in handoff §11.1.

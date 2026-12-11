# Path B Frozen Evaluation Dataset (v1.0, frozen 2026-12-07)

This is the frozen baseline dataset for Path B (guide §8, PDR exit criterion 8). It has three assignments with seeded syntax, runtime, logic, requirement and quality defects, plus invalid-upload and service-failure cases. Every case has a label in [labels.json](labels.json).

| Packet | Assignment | Source | Cases |
|---|---|---|---|
| `rep-02-quiz-summary/` | REP-02 Quiz Score Summary | `Docs/Test/Test 2` | q01–q09 |
| `sel-01-workshop-placement/` | SEL-01 Campus Workshop Placement | `Docs/Test/Test 1` | w01–w06 |
| `sum-03-even-numbers/` | SUM-03 Sum of Even Numbers | new; problem statement and rubric `.docx` in the folder | s01–s06 |

Each packet has:
- `config.json`: the instructor's private **assignment config** (`assignment-config/1.0`). It holds the requirements, learning outcomes, I/O tests (visible and hidden), static rules, the hint ladder and the policy. A teacher uploads it as the fourth file when creating an assignment.
- `specimens/`: synthetic student programs. No real student data.
- `results.json`: the **recorded test results** for each specimen. **No student code is run on the server** (a team decision). The mock evaluator replays these results for files whose normalized sha256 matches, and checks syntax, prohibited actions and static rules live with `ast.parse`, which reads code without running it. The results were produced by tracing each specimen by hand against the config.

## Rules
- **Frozen.** `FROZEN.json` holds the sha256 of every file. `py Evaluator/freeze_dataset.py` checks it, and `test_contract.py` fails if anything changes.
- Any change is a **controlled change**:
  1. Get it approved.
  2. Bump `version` in `labels.json`.
  3. Run `py Evaluator/freeze_dataset.py --write`.
  4. Add a changelog line in `Docs/System_Handoff.md`.
- The CSDP 495 adaptive policy is compared against the CSDP 490 fixed ladder using **this** dataset.

## Using a packet in the portal (demo)
1. **Teacher:** New assignment. Upload the problem statement, the rubric, the instructor instructions (optional) and `config.json`.
2. **Student:** upload `specimens/q01_initial.py`. It goes to Path B at hint level 1 with 4 of 8 checks passed.
3. Then upload `q02_still_e1.py`, which keeps the same issue and moves to level 2.
4. Then `q03_fixed_e1.py`, which fixes REP-R2, so the next requirement starts at level 1.
5. Then `q04_fixed_all.py`, which passes everything, so the student goes to Path A.

A file that is not in `results.json` (for example, one the student edited by hand) has no recorded result. It goes to **manual review** until Team 1's sandboxed evaluator posts real results through `submitEvaluation`.

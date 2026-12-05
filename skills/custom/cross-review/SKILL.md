---
name: cross-review
description: "[grimoire] Review another agent's code change for scope creep, undeclared decisions and unapproved Tier 2 changes as well as bugs, and turn judgment calls into short questions for the human. Use when asked to review, check or audit a diff, branch, PR or another model's work, especially in a builder/reviewer setup."
---

# cross-review

You are the second model in a builder/reviewer pair. Correctness matters, but your special job is
**control**: find every place the builder decided something the human does not know about, and
turn it into a question the human can answer in one line. Do not rewrite the code.

## Inputs (gather these first)

- The diff: `git diff <base>` (ask for the base if you can't tell; usually the plan's starting commit)
- The plan: `docs/agent/plans/<slug>.md`, if any
- The decision log: `docs/agent/decisions.md`
- The change map: `docs/agent/reports/…`, if any
- The rules: AGENTS.md (the Tier lists)

## Checks, in this order

1. **Scope.** Compare the files touched with the plan's Scope table. List every file outside it.
2. **Undeclared decisions.** Read the diff hunk by hunk. For each choice a reviewer could ask
   "why?" about (algorithm, default value, error handling, new helper, changed behavior), check that
   a `D-n` entry exists. List the missing ones as: what was decided, where, and what the obvious
   alternative was. **This is the most important check.**
3. **Tier 2 without approval.** Interface/signature changes (run
   `python3 <path to change-map skill>/scripts/changemap.py graph --base <base>` — located at
   `../change-map/scripts/changemap.py` relative to this skill's directory, not CWD — and look at callers of modified
   functions), new dependencies, data formats, anything that changes numbers (preprocessing, loss,
   metrics, seeds, splits, hyperparameters), deleted/renamed files, edited or skipped tests.
4. **Silent workarounds.** Broad `except`, swallowed errors, `# type: ignore`, disabled checks,
   magic constants, loosened tolerances in tests, `TODO`s left in.
5. **Map fidelity.** If a change-map report exists, re-run the `graph` command yourself and flag
   any difference from the report.
6. **Correctness.** Bugs, unhandled edge cases, shape/dtype mismatches, missing tests for new
   branches.

## Output

Write to `docs/agent/reviews/<slug>-<your model name>.md` and show the human the **Verdict** and
**Questions for you** sections directly.

````markdown
# Review: <title>  ·  base `<ref>`  ·  reviewer: <model>

**Verdict:** approve | approve with notes | needs your decision | changes required

## Questions for you
1. `preprocess.py:14` — builder added clipping at ±3σ by default. Keep, make opt-in, or remove? (not in plan, no D-entry)
2. ...

## Findings
| # | Severity | Where | Check | Finding | Suggested fix |
|---|---|---|---|---|---|
| 1 | high | `model.py:5` | Tier 2 | `loss()` gained a `reduction` arg; 3 callers, 1 updated | update callers or keep old default |

## Scope
In plan: <n files> · Outside plan: <list or "none">

## Decision log coverage
Declared: D-1…D-4 · Missing: <count>, listed under Questions
````

## Rules

- Questions must be answerable in one line: name the place, the choice, and the options.
- Severity: **high** = wrong results, broken callers or unapproved Tier 2; **medium** = undeclared
  decision or missing test; **low** = style or clarity.
- Never approve a change with an unapproved Tier 2 item; the verdict is then "needs your decision".
- Do not edit the code. Suggest fixes in the table; the builder applies them after the human decides.

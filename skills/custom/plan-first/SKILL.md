---
name: plan-first
description: "[grimoire] Write a one-screen plan with scope, an intended-change diagram and the decisions that need the user's approval, then stop and wait. Use before any task that touches more than one file or about 50 lines, adds a dependency, changes an interface or numerical results, or whenever the user says plan, design, propose or \"before you start\"."
---

# plan-first

The plan is where the user directs the work. It must be short enough to read in two minutes and
concrete enough that the user can say "yes, except D2 should be option B". After approval it is
the contract: going outside it is a Tier 2 decision (see AGENTS.md).

## Steps

1. **Read before planning.** Open the code you would change and its callers. If
   `docs/ARCHITECTURE.md` exists, use its stage map. For call relations in Python, use
   `python3 <path to change-map skill>/scripts/changemap.py calls <file>::<func>` (located at
   `../change-map/scripts/changemap.py` relative to this skill's directory, not CWD) rather than assuming.
2. **Write the plan** to `docs/agent/plans/<slug>.md` with the template below.
3. **Stop.** Show the user the plan (or its path plus the Decisions section) and wait for approval.
   Do not start editing code in the same turn.
4. **On approval**, record each approved decision in `docs/agent/decisions.md` as
   `Tier 2-approved`, then build in the planned increments. At each checkpoint, give a two-line
   status and continue unless the checkpoint says "pause".

## Template

````markdown
# Plan: <title>

**Goal:** <one sentence in your own words — if this differs from what the user asked, say so>
**Done when:** <a test passes / a metric is reproduced / a command runs — something checkable>

## Assumptions
- <things you believe but have not verified; the user can correct these cheaply now>

## Scope
| File | Action | What changes |
|---|---|---|
| `pipe/preprocess.py` | modify | add optional clipping step |
| `pipe/finetune.py` | create | finetune entry point |

Not touching: <files a reader might expect you to touch, and why not>

## Intended change
```mermaid
flowchart LR
    A[preprocess]:::modified --> B[dataloader] --> C[model] --> D[train]
    D --> E[finetune]:::added
    classDef added fill:#d9f2d9,stroke:#2e7d32,stroke-width:2px,color:#111
    classDef modified fill:#fff1c2,stroke:#b8860b,stroke-width:2px,color:#111
```
New / changed functions (signatures):
- `preprocess(rows, clip_k: float | None = None) -> np.ndarray` — adds `clip_k`
- `finetune(rows, base_epochs=1, ft_epochs=2) -> float` — new

## Decisions for you
**D1. <question>**
- A: <option> — <consequence>
- B: <option> — <consequence>
- Recommend **A** because <reason>.

## Out of scope (will not do)
- <ideas you had; they go in "Suggested next" at the end>

## Increments
1. <step> → checkpoint: <what will be runnable/testable>
2. <step> → checkpoint: … **(pause for review)**
````

## Rules

- One screen. If the plan is longer, the task is too big: propose splitting it.
- Every Tier 2 item from AGENTS.md that the task needs must appear under **Decisions for you**.
- Signatures are part of the plan. Changing a planned signature during the build is a deviation.
- If there are no real decisions, say "No decisions needed" — do not invent some.
- Small tasks (one file, obvious change, no Tier 2 items) skip this skill; state the scope in one line instead.

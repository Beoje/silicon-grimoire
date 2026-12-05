---
name: change-map
description: "[grimoire] Map what a code change did - pipeline stages, call graph and per-function control flow - as Mermaid plus an interactive, queryable HTML map, using a parser rather than guesses. Use after finishing a change, before handing work to a reviewer, when the user asks to see, visualize or diagram what changed or how code flows, or when the user pastes a question copied from the code map."
---

# change-map

The user is the architect. They did not watch you write the code, so they need a map before they
read it. Produce a report that shows **where** the change sits in the system, **what calls what**,
and **how the important functions branch**, then a reading order for the diff.

The helper script lives in `scripts/changemap.py` next to this file. It parses Python with `ast`,
so its edges are real calls. Use it for every Python call graph or flow chart; never hand-draw an
edge the script can compute.

```bash
S=<path to this skill>/scripts/changemap.py
python3 $S graph --base <ref>                 # changed functions + 1 hop of callers/callees
python3 $S graph --base <ref> --json          # same data as JSON, for your own reasoning
python3 $S flow  path/file.py::Class.method   # branches, loops, try/except, returns, calls
python3 $S calls path/file.py::func --depth 2 # what a function calls, N levels down
```

`--base` defaults to `HEAD` (uncommitted work). For a branch use `--base main` or the merge base;
for the last commit use `--base HEAD~1`.

## Interactive map (the user's main view)

```bash
python3 $S html --base <ref>                  # writes docs/agent/map.html (one file, works offline)
python3 $S note <module:Qual.name> --by "<your model>" --question "<q>" --text "<answer>"
```

`map.html` has the whole call graph, a flow chart and the source of every function, plus the
decision log (`docs/agent/decisions.md`), the pipeline stages (`docs/agent/stages.json`) and agent
notes (`docs/agent/notes.json`). The user explores it themselves: search, `callers X`, `callees X 2`,
`path A B`, `flow X`, and drill-down from a flow-chart step into the function it calls.

**Always regenerate `map.html` at the end of a change** and give the user its path.

**When the user pastes a prompt copied from the map** (it starts with ``About `module:function` in …``):
1. Read the function and whatever the question needs (callers, the diff, the decision log).
2. Answer in chat, plain language, at most 10 lines.
3. Save the same answer with the `note` command shown in the prompt (your real model name in
   `--by`), then run the `html` command from the prompt so the answer appears on that function.
Notes are the user's record of *why*; never put guesses in them. Say "not verified" where it applies.

## Steps

1. **Pick the base.** Usually the commit the task started from. State it in the report.
2. **L0 — pipeline view (hand-drawn, ≤ 10 boxes).** Take the stages from `docs/ARCHITECTURE.md` if
   it exists (written by the `codebase-map` skill); otherwise derive them from the entry point and
   say so. Draw `flowchart LR` with one box per stage (e.g. `preprocess → dataloader → model →
   train → finetune → eval`). Label edges with what flows between stages (data type, tensor
   shape, file on disk). Give changed stages `:::modified` / `:::added` (classDefs below). Under
   the diagram, map each stage to its module(s) so the user can check it.
3. **L1 — call graph.** Run `graph`. Paste its Mermaid and blast-radius table as is. If the graph
   has more than ~25 nodes, run it again per package with a narrower view, or split it into one
   diagram per stage. Read the table: a **modified** function with several callers is where a
   signature or behavior change can break other code. Call those out.
4. **L2 — control flow (max 3 functions).** Run `flow` on the changed functions that matter most:
   new branching logic, functions with many callers, or functions where you made a logged decision.
   Skip trivial ones.
5. **Link decisions.** For each entry you added to `docs/agent/decisions.md`, name the function it
   lives in (`D-3 → preprocess.clip`).
6. **Reading order.** List the files/functions in the order a human should read the diff:
   start at the entry point of the change, follow the data, end with tests.
7. **Write the report** to `docs/agent/reports/YYYY-MM-DD-<slug>.md` using the template below,
   regenerate `docs/agent/map.html`, and mention both paths in your final message.

## Report template

````markdown
# Change map: <task title>
Base: `<ref>` · Files: <n> · Functions: +<added> ~<modified> -<deleted>

## Summary
<3–5 lines: what changed and why>

## L0 — Where this sits in the pipeline
```mermaid
flowchart LR
    A[preprocess]:::modified -->|"np.ndarray (N, F)"| B[dataloader]
    B -->|"batches (B, F)"| C[model]
    ...
    classDef added fill:#d9f2d9,stroke:#2e7d32,stroke-width:2px,color:#111
    classDef modified fill:#fff1c2,stroke:#b8860b,stroke-width:2px,color:#111
```
Stage → modules: preprocess = `pipe/preprocess.py`, ...

## L1 — Call graph
<output of `graph`>

## L2 — Control flow
<output of `flow`, one per chosen function, each with one line on why it matters>

## Decisions in this change
- D-<n> → `<module>::<function>`: <title>

## Read the diff in this order
1. `<file>::<function>` — <why first>
2. ...

## Risks / worth a second look
- <e.g. Model.loss signature changed; 3 callers, only 1 updated>
````

## Rules

- Diagrams must match the code. If you hand-draw anything (L0, or call edges in a non-Python
  language), say it is hand-drawn, and use dotted arrows (`-.->`) for edges you did not verify.
- Dotted edges from the script are inferred from a unique method name. Check them before relying on them.
- The parser follows direct calls, imports, `self.method()`, `self(x)` → `forward`, and
  `self.attr(x)` when `__init__` did `self.attr = RepoClass(...)`. It does **not** follow calls
  through local variables (`model(x)` where `model` is a local), containers (`for block in
  self.blocks: block(x)` over `nn.ModuleList`), callbacks or registries. When such a link matters
  for the user's question, explain it in a note instead of pretending the graph shows it.
- Keep every diagram readable: ≤ ~25 nodes. Split rather than cram.
- Non-Python code: the script only parses Python. For other languages, build the call graph with
  the language's own tooling (LSP "find references", `go-callvis`, `madge`, ctags, `grep`), and mark
  the diagram "built from grep, not a parser".
- If Mermaid CLI (`mmdc`) is installed and the user wants images, render each block to PNG next to
  the report. Otherwise leave Mermaid in Markdown; GitHub renders it, and VS Code does with a
  Mermaid preview extension.

---
name: codebase-map
description: "[grimoire] Build or refresh docs/ARCHITECTURE.md, a verified map of how a repository works - pipeline stages, entry points, call trees, data shapes, config and where to make common changes. Use when starting work in an unfamiliar repo or area, when the user asks how the code works or for an overview or architecture diagram, or when ARCHITECTURE.md is missing or older than the code."
---

# codebase-map

Produce the document the user would have written if they had built the code themselves. Other
skills (`plan-first`, `change-map`) read its stage map, so keep stage names stable.

## Steps

1. **Check for an existing map.** If `docs/ARCHITECTURE.md` exists, read the commit hash at its
   top, run `git diff --stat <hash>`, and only update the sections the diff affects. Otherwise
   build it from scratch.
2. **Find entry points:** `if __name__ == "__main__"` blocks, CLI definitions (argparse, click,
   typer, hydra), `pyproject.toml` scripts, notebooks, Makefile / shell scripts.
3. **Trace each entry point** with the parser instead of reading every file:
   `python3 <path to change-map skill>/scripts/changemap.py calls <file>::<func> --depth 2`
   (located at `../change-map/scripts/changemap.py` relative to this skill's directory, not CWD;
   for a script's module-level code use `'<file>::<module>'`, quoted for the shell). This shows the real call tree.
4. **Name the stages.** Group modules into 4–10 pipeline stages (e.g. ingest → preprocess →
   dataset/dataloader → model → train → finetune → eval → export). For each stage, open the key
   function and record input and output types: for ML code, tensor shapes and dtypes, and files
   read/written.
5. **Find the config surface:** where each parameter comes from (CLI, YAML, env, defaults in
   code) and which wins.
6. **Write `docs/ARCHITECTURE.md`** with the template. If subagents are available and the repo is
   large, send them to survey stages in parallel, then write the document yourself.
7. **Write `docs/agent/stages.json`**, mapping each stage to module prefixes in pipeline order, e.g.
   `{"preprocess": ["pipe.preprocess"], "dataloader": ["pipe.data"], "model": ["pipe.model"]}`.
   Module names are dotted paths without a leading `src.`. The interactive map uses this file for
   its Overview. Then run `python3 <path to change-map skill>/scripts/changemap.py html --base none` and point
   the user to `docs/agent/map.html`.

## Template

````markdown
# Architecture
_Mapped at commit `<hash>` on <date>. Sections marked (inferred) were not traced in code._

## What this does
<one paragraph>

## Entry points
| Command | Runs | Purpose |
|---|---|---|
| `python train.py --config cfg/base.yaml` | `train:main` | full training run |

## Pipeline
```mermaid
flowchart LR
    A[preprocess] -->|"np.ndarray (N, F) float32"| B[dataloader]
    B -->|"Tensor (B, F)"| C[model]
    C -->|"logits (B, K)"| D[train loop]
    D -->|"ckpt.pt"| E[finetune]
```

## Stages
| Stage | Modules | Key functions | In → Out | Config keys |
|---|---|---|---|---|
| preprocess | `pipe/preprocess.py` | `preprocess`, `normalize` | raw rows → (N, F) array | `data.clip_k` |

## Call trees
<one `calls` diagram per entry point, depth 2>

## Configuration
<sources and precedence>

## Files on disk
<what is read/written, where, by which stage>

## Where to change…
- …the loss → `pipe/model.py::Model.loss`
- …the data split → …

## Invariants and gotchas
- <implicit assumptions: shape conventions, ordering, seeding, things that silently break>

## Unknowns
- <what you could not verify>
````

## Rules

- Trace before you write. Every claim about what calls what comes from the script or from reading
  the code; anything else is marked (inferred).
- Prefer concrete shapes and types over prose ("(B, T) int64 token ids", not "the input data").
- Keep each diagram ≤ ~25 nodes. Big repos get one pipeline diagram plus one diagram per stage.
- Do not refactor or "fix" code while mapping. Note problems under Invariants and gotchas or Unknowns.

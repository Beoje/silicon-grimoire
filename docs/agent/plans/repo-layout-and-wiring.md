# Plan: Repo layout and global agent wiring

**Goal:** Restructure `silicon-grimoire` into a clean top-level skill layout, fix relative `changemap.py` paths in the skills, and add `link.sh` to wire Antigravity, Claude Code, and Gemini CLI to this repo.
**Done when:** `.agents/skills.json` points at all 4 skills, every `SKILL.md` resolves `changemap.py` cleanly from any CWD, and `./link.sh --dry-run` prints the exact global changes with exit code 0.

## Assumptions
- Root `AGENTS.md` and `example-map.html` are exact duplicates of `agent-kit/` copies (verified via `diff -q`).
- `agent-kit.zip` stays untouched (already gitignored).
- Global files under `~/.gemini/` and `~/.claude/` are not modified until you run `link.sh` (or approve running it).

## Scope
| File | Action | What changes |
|---|---|---|
| `skills/` (per D1) | move | move 4 skills out of `agent-kit/skills/` |
| `skills/*/SKILL.md` (3 files) | modify | replace CWD-relative `../change-map/scripts/changemap.py` with skill-dir resolution |
| `.agents/skills.json` | create | register skill directory(ies) locally for Antigravity |
| `link.sh` | create | idempotent script to wire `~/.gemini/config/skills.json`, `~/.claude/skills/`, `~/.gemini/skills/` (supports `--dry-run`, `--rules`) |
| `.gitignore` | modify | add `.DS_Store` |
| `README.md`, `examples/`, `agent-kit/` | move/delete | per D2: promote docs/examples and drop duplicates |

Not touching: `agent-kit.zip`, `AGENTS.md` rules content, `changemap.py` Python logic, or anything outside this repo.

## Intended change
```mermaid
flowchart LR
    Repo["silicon-grimoire/skills/"]:::added --> AGY_Local[".agents/skills.json"]:::added
    Repo --> Link["link.sh"]:::added
    Link --> AGY["~/.gemini/config/skills.json"]
    Link --> Claude["~/.claude/skills/*"]
    Link --> GCLI["~/.gemini/skills/*"]
    classDef added fill:#d9f2d9,stroke:#2e7d32,stroke-width:2px,color:#111
    classDef modified fill:#fff1c2,stroke:#b8860b,stroke-width:2px,color:#111
```

New / changed interfaces:
- `link.sh [--dry-run] [--rules]` — CLI flags for previewing changes and opting into global rules symlinks.

## Decisions for you
**D1. Separate selfmade vs. premade skills now?**
- A: Flat `skills/<name>/` now; reorganize later.
- B: Two folders now: `skills/custom/` and `skills/imported/` (put these 4 in `skills/custom/` or `skills/imported/`). Both `skills.json` (`entries` array) and `link.sh` scan both dirs automatically.
- Recommend **B** because separating now costs nothing and avoids breaking paths later.

**D2. Clean up `agent-kit/` and root duplicates?**
- A: Move `agent-kit/README.md` → `README.md` and `agent-kit/examples/` → `examples/`; delete duplicate root `example-map.html`, `agent-kit/AGENTS.md`, and empty `agent-kit/`.
- B: Keep `agent-kit/README.md` and `agent-kit/examples/` in place; only move `skills/`.
- Recommend **A** because one top-level layout eliminates duplicate files.

**D3. Should `link.sh` wire global rules (`AGENTS.md`) by default?**
- A: Skills by default; global rules (`~/.claude/CLAUDE.md`, `~/.gemini/GEMINI.md`) only with `--rules`.
- B: Wire both skills and global rules by default (with `.bak` backups of existing files).
- Recommend **A** because strict Tier-2 rules can be noisy in unrelated repos unless you opt in.

## Out of scope (will not do)
- Packaging as an Antigravity plugin (`plugin.json`).
- Making an initial git commit (wait until layout is verified).
- Testing `changemap.py html` / `note` on a separate sample repo (can do right after).

## Increments
1. Move files per D1/D2, update `.gitignore`, fix `changemap.py` paths in the 3 `SKILL.md` files → checkpoint: `changemap.py` runs from repo root and `git status` shows clean layout.
2. Add `.agents/skills.json` and `link.sh` → checkpoint: `./link.sh --dry-run` exits 0 and prints exact targets **(pause for review before running `link.sh` for real)**.

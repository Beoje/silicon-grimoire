# silicon-grimoire

Personal repository of custom and imported agent skills plus shared control rules (`AGENTS.md`), wired into Antigravity, Claude Code, and Gemini CLI from one source of truth.

## Layout

```text
AGENTS.md            control rules: decision tiers (0/1/2), scope, decision log, output style
.agents/skills.json  local skill registration for Antigravity
link.sh              wires skills globally to Antigravity, Claude Code, and Gemini CLI (needs python3)
skills/
  custom/            selfmade skills
  imported/          third-party skills
examples/            sample change-map report and offline map (examples/example-map.html)
```

## Skills

### Custom (`skills/custom/`)

| Skill | What it does | When / how to use |
|---|---|---|
| `codebase-map` | Traces entry points and writes `docs/ARCHITECTURE.md` + `docs/agent/stages.json` + `map.html`. | Starting in a new repo or stale area: *"Use `codebase-map` to map this repo."* |
| `plan-first` | Writes a one-screen plan (`docs/agent/plans/`) with scope, diagram, and Tier 2 decisions, then stops. | Before multi-file, >50-line, interface, or numerical changes: *"Use `plan-first` for X."* |
| `change-map` | Uses Python `ast` (`scripts/changemap.py`, stdlib only) to build call graphs, control-flow charts, and offline `docs/agent/map.html`. | After finishing edits or to inspect code flow: *"Run `change-map` against `main`."* |
| `cross-review` | Audits another model's diff for scope creep, unlogged choices, unapproved Tier 2 edits, and bugs; outputs one-line questions. | In a fresh second-model session: *"Use `cross-review` on my diff against `main`."* |

### Imported (`skills/imported/`)

| Skill | Source | What it does | When / how to use |
|---|---|---|---|
| _(none yet)_ | — | — | — |

## How to use

### 1. Wire globally (once per machine)
Requires `bash` 3.2+ and `python3` (stdlib only):
```bash
./link.sh --dry-run   # preview JSON updates, mkdirs, and symlinks
./link.sh             # registers skills in Antigravity (~/.gemini/config/skills.json), Claude Code, Gemini CLI
```
- **Global rules (`AGENTS.md`, optional):**
  - Antigravity (`~/.gemini/GEMINI.md`): add `@[silicon-grimoire AGENTS.md](/path/to/silicon-grimoire/AGENTS.md)`
  - Claude Code (`~/.claude/CLAUDE.md`): add `@/path/to/silicon-grimoire/AGENTS.md`
  - Or run `./link.sh --rules` if those files do not exist yet (existing files are never overwritten; `SKIP` exits `3`).

### 2. Verify and invoke
- **Check access:** run `/skills` in Claude Code / Gemini CLI, or ask Antigravity to list its non-builtin skills.
- **Trigger:** agents auto-load skills from their `description:` frontmatter, or call a skill explicitly by name (e.g., *"Use `plan-first` before editing"*).

### 3. Typical build/review loop
1. **Map** a new repo once with `codebase-map`.
2. **Plan** with `plan-first` and answer any Tier 2 decisions before edits start.
3. **Build** under `AGENTS.md` rules, then visualize the diff with `change-map`.
4. **Review** with a different model using `cross-review` and answer its questions.

### 4. Add a new skill
1. Create `skills/custom/<name>/SKILL.md` (or `skills/imported/<name>/SKILL.md`) with `name` and `description` YAML frontmatter.
2. Re-run `./link.sh` (updates Claude Code and Gemini CLI symlinks; Antigravity picks up new folders automatically).
3. Add one row to the **Skills** table above.

### 5. Run `changemap.py` directly (Python repos)
```bash
S=skills/custom/change-map/scripts/changemap.py
python3 "$S" html  --base main                     # interactive offline docs/agent/map.html
python3 "$S" graph --base main                     # changed functions + callers/callees (Mermaid)
python3 "$S" flow  path/file.py::Class.method      # branch/loop control flow (Mermaid)
python3 "$S" calls path/file.py::main --depth 2    # call tree N levels down
```

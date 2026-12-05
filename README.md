# Agent control kit

Keeps coding agents (Claude Code, Gemini CLI) from deciding things behind your back, and makes them
show you what they built as diagrams at three zoom levels.

```
AGENTS.md                      control rules: decision tiers, scope, decision log, end-of-task report
.agents/skills.json            registers skills/custom and skills/imported locally for Antigravity
link.sh                        wires skills globally into Antigravity, Claude Code, and Gemini CLI (needs python3)
skills/
  custom/                      your own skills
    plan-first/                one-screen plan + decisions for you, then STOP
    change-map/                pipeline / call-graph / control-flow diagrams of a change
      scripts/changemap.py     ast-based call graph + flow charts → Mermaid (Python, stdlib only)
      scripts/map_template.html  the interactive map page (filled in by `changemap.py html`)
      scripts/vendor/          cytoscape.js + dagre layout (MIT), inlined so the map works offline
    codebase-map/              docs/ARCHITECTURE.md: stages, shapes, call trees, "where to change X"
    cross-review/              reviewer role: scope creep, undeclared decisions, questions for you
  imported/                    third-party skills (scanned automatically alongside custom/)
examples/                      what the output looks like on a toy ML pipeline (open examples/example-map.html)
```

## Install

**For all your projects (recommended):** keep this repo as your single source of truth and run `./link.sh` (requires `bash` 3.2+ and `python3` stdlib):
```bash
./link.sh --dry-run            # preview planned JSON edits, mkdirs, and symlinks
./link.sh                      # wire Antigravity (~/.gemini/config/skills.json), Claude Code, Gemini CLI
./link.sh --rules              # also symlink AGENTS.md if ~/.claude/CLAUDE.md / ~/.gemini/GEMINI.md do not exist
```
- **Antigravity (app + CLI):** reads `.agents/skills.json` inside this repo and `~/.gemini/config/skills.json` globally. Both list `skills/custom` and `skills/imported`, so new skill folders show up automatically.
- **Claude Code (CLI + VS Code) and Gemini CLI:** `link.sh` symlinks each skill into `~/.claude/skills/<name>` and `~/.gemini/skills/<name>`. Re-run `./link.sh` after adding a new skill folder.
- Existing files or conflicting symlinks are never overwritten (`link.sh` prints `SKIP` and exits `3`).

**Instructions file (per repo):** copy `AGENTS.md` into a project's root `AGENTS.md`.
- Claude Code reads `AGENTS.md` by itself only when there is no `CLAUDE.md`. If you keep a
  `CLAUDE.md`, put `@AGENTS.md` (or `@/path/to/silicon-grimoire/AGENTS.md`) at its top.
- Gemini CLI reads `GEMINI.md` by default. Either point it at `AGENTS.md` in `.gemini/settings.json`:
  `{ "context": { "fileName": ["AGENTS.md", "GEMINI.md"] } }`
  or symlink: `ln -s AGENTS.md GEMINI.md`.

**Skills, copied into a single repo (if not using `link.sh`):**
Skill folders must sit **one level** below `.agents/skills/`:
```bash
mkdir -p .agents/skills && cp -r skills/custom/* .agents/skills/
mkdir -p .claude && ln -s ../.agents/skills .claude/skills
```

Check: `/skills` in Claude Code or Gemini CLI should list the four skills. In Gemini CLI, skills may need enabling in `/settings` first.

**One layout for all four tools (per repo):**
```
AGENTS.md                 ← Antigravity, Claude Code (if no CLAUDE.md), Gemini CLI (via settings)
.agents/skills/<name>/    ← Antigravity, Gemini CLI (or .agents/skills.json pointing to skill groups)
.claude/skills → ../.agents/skills   ← Claude Code CLI + VS Code extension (symlink)
.gemini/settings.json     ← { "context": { "fileName": ["AGENTS.md", "GEMINI.md"] } }
```

**Seeing the diagrams:** GitHub renders Mermaid in Markdown. In VS Code, install a Mermaid preview
extension (e.g. "Markdown Preview Mermaid Support"). For PNGs: `npm i -g @mermaid-js/mermaid-cli`.

## The loop

| Step | Who | Skill | You do |
|---|---|---|---|
| 0. New repo / area | builder | `codebase-map` | read ARCHITECTURE.md once, fix what's wrong |
| 1. Plan | builder | `plan-first` | approve, or answer D1/D2…: **this is where you steer** |
| 2. Build | builder | (AGENTS.md rules) | nothing, unless it stops on a Tier 2 question |
| 3. Map | builder | `change-map` | look at L0 → L1, skim the reading order |
| 4. Review | other model | `cross-review` | answer "Questions for you" |
| 5. Fix | builder | — | — |

Swap builder and reviewer between Claude and Gemini as you like. The reviewer is most useful when
it did not see the build.

## The interactive map

```bash
python3 skills/custom/change-map/scripts/changemap.py html --base main   # → docs/agent/map.html, open in a browser
```
One offline HTML file with these views:
- **Overview:** pipeline stages (from `docs/agent/stages.json`) or modules, with call counts between them.
- **Changes:** changed functions and their callers and callees.
- **Explore:** grows as you double-click nodes or run queries.
- **Flow:** a function's branches and loops. Double-click a ▶ step to open the function it calls.

Query box: `callers X`, `callees X 2`, `path A B`, `flow X`, `group G`, or a name.
**Ask the agent** (right panel) copies a prompt. Paste it to Claude or Gemini; the agent answers and
saves the answer with `changemap.py note …`, then regenerates the map, so the answer shows up on that
function. Over time the map collects the "why" behind your code.

Commit `docs/agent/notes.json`, `decisions.md` and `stages.json`. `map.html` is generated, so
gitignore it or commit it as you prefer.

## Using the script directly

```bash
python3 skills/custom/change-map/scripts/changemap.py graph --base main         # what changed vs main
python3 skills/custom/change-map/scripts/changemap.py flow  src/train.py::train  # how one function branches
python3 skills/custom/change-map/scripts/changemap.py calls src/train.py::main --depth 3
```
Python only, no dependencies. Calls through local variables or containers (`model(x)`,
`for block in self.blocks`) are not followed. Solid arrows are resolved through names and imports; dotted arrows
are guesses from a unique method name (e.g. `model.loss(...)` where `model` is a local variable).
Library calls (torch, numpy) are left out of graphs and listed by name in flow charts.

## Tuning

- **Still too wordy?** The length limits and fixed message shapes in "How to write to me" do more
  than any "be concise" line. Tighten the line counts, and add the phrases that annoy you to the
  banned list.

- **Too many questions?** Move items from Tier 2 to Tier 1 in AGENTS.md. Start strict, then loosen.
- **Still surprised by choices?** Run `cross-review` and look at "Missing" decisions. Every
  recurring kind of choice the builder hides is a line to add to the Tier 1 or Tier 2 list.
- **ML-specific:** the Tier 2 line about numerical results is the most important one. Keep it.

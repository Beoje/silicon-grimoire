# Decisions

### D-1: Split skills into custom/ and imported/            [Tier 2-approved]
- Where: `skills/custom/`, `skills/imported/`
- Chose: Create `skills/custom/` and `skills/imported/` now so selfmade and premade skills stay separated without future path churn.
- Instead of: Flat `skills/<name>/` directory.
- Because: Both `.agents/skills.json` and `link.sh` accept multiple skill directories natively.
- Revert by: Move all skill folders up into `skills/`, remove the old symlinks in `~/.claude/skills/<name>` and `~/.gemini/skills/<name>` (and old entries in `~/.gemini/config/skills.json`), update `.agents/skills.json` and `link.sh` `SKILL_GROUPS`, then re-run `link.sh`.

### D-2: Promote agent-kit docs/examples and drop duplicates            [Tier 2-approved]
- Where: `README.md`, `examples/`, `agent-kit/`, `example-map.html`
- Chose: Move `agent-kit/README.md` to `README.md` and `agent-kit/examples/` to `examples/`; delete duplicate root `example-map.html`, `agent-kit/AGENTS.md`, and empty `agent-kit/`.
- Instead of: Keeping `agent-kit/` as a subfolder.
- Because: Eliminates duplicate copies of `AGENTS.md` and `example-map.html` and makes `silicon-grimoire` a single clean root.
- Revert by: Restore from `agent-kit.zip` or move `README.md`, `examples/`, and `skills/custom/` back into `agent-kit/`.

### D-3: Gate global rules wiring behind --rules flag            [Tier 2-approved]
- Where: `link.sh`
- Chose: Wire skills by default; wire global `AGENTS.md` (`~/.claude/CLAUDE.md`, `~/.gemini/GEMINI.md`) only when `--rules` is passed.
- Instead of: Wiring both skills and global rules by default.
- Because: Strict Tier-2 control rules may be unwanted in unrelated repos unless explicitly opted in.
- Revert by: Set `LINK_RULES=1` by default in `link.sh`.

### D-4: Place existing 4 skills in skills/custom/            [Tier 1]
- Where: `skills/custom/`
- Chose: Move `plan-first`, `change-map`, `codebase-map`, and `cross-review` into `skills/custom/` and add `skills/imported/.gitkeep`.
- Instead of: Putting them in `skills/imported/` or leaving `skills/imported/` uncreated.
- Because: User stated these were coded with another agent; keeping `.gitkeep` ensures `skills/imported/` exists in git and `skills.json` immediately.
- Revert by: `mv skills/custom/* skills/imported/`, remove stale symlinks in `~/.claude/skills/` and `~/.gemini/skills/`, then re-run `link.sh`.

### D-5: Non-destructive merge and conflict skipping in link.sh            [Tier 1]
- Where: `link.sh`
- Chose: Merge new skill dirs into `~/.gemini/config/skills.json` via Python's `json` module (preserving existing keys/entries, resolving symlinks before atomic UTF-8 replace), treat an existing `@<repo>/AGENTS.md` line in `~/.claude/CLAUDE.md` as `ok`, and skip any other conflicting file/symlink with a warning (plus manual hints for `--rules`) instead of overwriting.
- Instead of: Writing a fresh `skills.json`, replacing a symlinked config with a regular file, forcing symlinks with `ln -sf`, or auto-editing `~/.claude/CLAUDE.md` / `~/.gemini/GEMINI.md`.
- Because: Never silently destroys existing user skills, dotfiles symlinks, or global rules; makes `link.sh` safe to re-run whenever new skills are added.
- Revert by: Replace `SKIP` branch in `link_item` with backup-and-replace or append logic.

### D-6: Abort on invalid JSON or missing skill groups; skip on permission errors            [Tier 1]
- Where: `link.sh` (group validation and Antigravity `python3` block)
- Chose: Exit `1` immediately if any configured `SKILL_GROUPS` directory is missing or if `~/.gemini/config/skills.json` has invalid JSON / non-list `entries`; on `PermissionError` (reading or writing `skills.json`), print `SKIP`, increment `SKIP_COUNT`, continue wiring Claude/Gemini symlinks, and exit `3` at the end.
- Instead of: Continuing past corrupt JSON / missing repo dirs, or crashing with a traceback on unwritable config folders.
- Because: Missing skill groups or corrupt JSON require repair before proceeding, whereas an unreadable/unwritable Antigravity config should degrade cleanly to a skip (`exit 3`).
- Revert by: Change `sys.exit(3)` to `sys.exit(1)` in the `PermissionError` handlers.

### D-7: skills/custom/ takes precedence over skills/imported/ on name collision            [Tier 1]
- Where: `link.sh` (`SKILL_GROUPS` loop)
- Chose: Iterate `skills/custom` before `skills/imported`; if a skill name already appeared, print `SKIP`, increment `SKIP_COUNT` (triggering exit `3`), and keep the `custom/` version.
- Instead of: Aborting the entire run or letting `imported/` overwrite `custom/`.
- Because: Selfmade overrides should beat third-party skills with the same folder name while still flagging the collision via exit `3`.
- Revert by: Reverse `SKILL_GROUPS` order or exit `1` on duplicate name.

### D-8: Physical absolute paths in global wiring, relative paths in .agents/skills.json            [Tier 1]
- Where: `link.sh`, `.agents/skills.json`
- Chose: Resolve `REPO_DIR` to its physical path (`cd -P` / `pwd -P`) for global `~/.gemini/config/skills.json` entries and `~/.claude`/`~/.gemini` symlinks, while keeping repo-relative paths (`skills/custom`, `skills/imported`) in `.agents/skills.json`.
- Instead of: Using logical/unexpanded symlink paths, `~/`, or relative paths in global config.
- Because: `.agents/skills.json` travels with the git repo so relative paths work on any machine, while global links and `skills.json` stay valid even if `link.sh` is invoked through a symlink.
- Revert by: Format `desired` with `~/` in `link.sh` or use logical paths without `-P`.

### D-9: Exit 3 when link.sh skips any target            [Tier 1]
- Where: `link.sh` (`SKIP_COUNT`)
- Chose: Run all wiring steps to completion and exit `3` if one or more targets were skipped (conflicts, duplicate skill names, or unreadable config).
- Instead of: Exiting `0` on partial wiring.
- Because: Callers and scripts can distinguish a clean run (`0`) from partial wiring (`3`) without losing the full diagnostic output.
- Revert by: Remove the final `SKIP_COUNT` check at the bottom of `link.sh`.

### D-10: Gitignore docs/agent/reviews/            [Tier 2-approved]
- Where: `.gitignore`
- Chose: Ignore `docs/agent/reviews/` so per-task cross-review files stay local instead of accumulating in git history.
- Instead of: Committing every review file permanently or rewriting `cross-review/SKILL.md`.
- Because: Reviews are ephemeral per-change checks, while `decisions.md`, `notes.json`, and `stages.json` hold long-term rationale.
- Revert by: Remove `docs/agent/reviews/` from `.gitignore`.

### D-11: Tag own skill descriptions with [grimoire]            [Tier 1]
- Where: `skills/custom/*/SKILL.md` (frontmatter `description`)
- Chose: Prefix each description with `[grimoire]`, double-quoting the value because an unquoted YAML value starting with `[` parses as a list.
- Instead of: Renaming skill folders (`gr-*`, a Tier 2 rename) or packaging the repo as a plugin (`silicon-grimoire:` prefix, out of scope).
- Because: The tag is visible in `/skills` and the model's skill list without changing names, symlinks or `../change-map` paths.
- Revert by: Remove `[grimoire] ` and the surrounding quotes from the four `description` lines.

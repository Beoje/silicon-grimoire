#!/usr/bin/env bash
# Wire silicon-grimoire skills (and optionally global AGENTS.md rules) into
# Antigravity, Claude Code, and Gemini CLI using this repo as the single source.
# Requires: bash (3.2+) and python3 (stdlib only).
set -euo pipefail

# Resolve real script directory even when invoked via symlink or with CDPATH set.
resolve_repo_dir() {
  local src="$1"
  local dir
  while [ -L "$src" ]; do
    dir="$(CDPATH='' cd -P -- "$(dirname -- "$src")" >/dev/null && pwd -P)"
    src="$(readlink "$src")"
    case "$src" in
      /*) ;;
      *)  src="$dir/$src" ;;
    esac
  done
  CDPATH='' cd -P -- "$(dirname -- "$src")" >/dev/null && pwd -P
}

REPO_DIR="$(resolve_repo_dir "$0")"
SKILL_GROUPS=("skills/custom" "skills/imported")

DRY_RUN=0
LINK_RULES=0
SKIP_COUNT=0
SEEN_MKDIRS=""

usage() {
  cat <<'EOF'
Usage: ./link.sh [--dry-run] [--rules] [-h|--help]

Requirements:
  bash (3.2+) and python3 (stdlib only).

Options:
  --dry-run   Show planned config updates, mkdirs, and symlinks without modifying files.
  --rules     Also symlink AGENTS.md to ~/.claude/CLAUDE.md and ~/.gemini/GEMINI.md.
  -h, --help  Show this help message.

Exit codes:
  0  All actions succeeded (or dry-run had no skips/conflicts).
  1  Fatal error (invalid JSON or missing skill group directories).
  2  Invalid CLI usage.
  3  Completed with one or more skipped/conflicting targets.
EOF
}

for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN=1 ;;
    --rules)   LINK_RULES=1 ;;
    -h|--help) usage; exit 0 ;;
    *)         echo "Unknown option: $arg" >&2; usage >&2; exit 2 ;;
  esac
done

for group in "${SKILL_GROUPS[@]}"; do
  if [ ! -d "$REPO_DIR/$group" ]; then
    echo "ERROR: expected skill directory not found: $REPO_DIR/$group" >&2
    exit 1
  fi
done

link_item() {
  local src="$1"
  local dst="$2"
  local hint="${3:-}"
  local dst_dir
  dst_dir="$(dirname "$dst")"

  if [ -L "$dst" ]; then
    local current
    current="$(readlink "$dst")"
    if [ "$current" = "$src" ]; then
      echo "  ok       $dst -> $src"
      return 0
    fi
    echo "  SKIP     $dst (symlink points elsewhere: $current)" >&2
    [ -n "$hint" ] && echo "           $hint" >&2
    SKIP_COUNT=$((SKIP_COUNT + 1))
    return 0
  elif [ -e "$dst" ]; then
    echo "  SKIP     $dst (existing file/dir; remove or back up manually)" >&2
    [ -n "$hint" ] && echo "           $hint" >&2
    SKIP_COUNT=$((SKIP_COUNT + 1))
    return 0
  fi

  if [ "$DRY_RUN" -eq 1 ]; then
    if [ ! -d "$dst_dir" ]; then
      case "$SEEN_MKDIRS" in
        *"|$dst_dir|"*) ;;
        *)
          echo "  [dry-run] mkdir -p \"$dst_dir\""
          SEEN_MKDIRS="${SEEN_MKDIRS}|$dst_dir|"
          ;;
      esac
    fi
    echo "  [dry-run] ln -s \"$src\" \"$dst\""
  else
    mkdir -p "$dst_dir"
    ln -s "$src" "$dst"
    echo "  linked   $dst -> $src"
  fi
}

echo "==> Antigravity (~/.gemini/config/skills.json)"
AGY_SKILLS_JSON="$HOME/.gemini/config/skills.json"
agy_rc=0
python3 - "$AGY_SKILLS_JSON" "$REPO_DIR" "$DRY_RUN" "${SKILL_GROUPS[@]}" <<'PY' || agy_rc=$?
import json
import os
import sys
import tempfile

config_path = sys.argv[1]
repo_dir = sys.argv[2]
dry_run = sys.argv[3] == "1"
groups = sys.argv[4:]

desired = [os.path.join(repo_dir, g) for g in groups]

# Resolve symlinks so atomic os.replace updates the target file instead of replacing a symlink.
target_path = os.path.realpath(config_path) if os.path.islink(config_path) else config_path

data = {}
if os.path.exists(target_path):
    try:
        with open(target_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except PermissionError:
        action = "would skip" if dry_run else "skipping"
        print(
            f"  SKIP     cannot read {config_path} (permission denied); {action} update",
            file=sys.stderr,
        )
        sys.exit(3)
    except json.JSONDecodeError as exc:
        print(f"  ERROR    invalid JSON in {config_path}: {exc}", file=sys.stderr)
        sys.exit(1)
    if not isinstance(data, dict):
        print(f"  ERROR    expected JSON object in {config_path}", file=sys.stderr)
        sys.exit(1)

entries = data.get("entries", [])
if not isinstance(entries, list):
    print(f"  ERROR    expected 'entries' list in {config_path}", file=sys.stderr)
    sys.exit(1)

existing_paths = {
    os.path.realpath(os.path.expanduser(e["path"]))
    for e in entries
    if isinstance(e, dict) and isinstance(e.get("path"), str)
}

added = []
for p in desired:
    if os.path.realpath(p) not in existing_paths:
        entries.append({"path": p})
        added.append(p)

data["entries"] = entries
config_dir = os.path.dirname(target_path)

if not added:
    print(f"  ok       {config_path} already lists all skill groups")
elif dry_run:
    if not os.path.isdir(config_dir):
        print(f'  [dry-run] mkdir -p "{config_dir}"')
    print(f"  [dry-run] would add to {config_path}:")
    for p in added:
        print(f"    + {p}")
else:
    tmp_path = None
    try:
        os.makedirs(config_dir, exist_ok=True)
        existing_mode = os.stat(target_path).st_mode & 0o777 if os.path.exists(target_path) else 0o644
        fd, tmp_path = tempfile.mkstemp(dir=config_dir, prefix=".skills.json.", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.chmod(tmp_path, existing_mode)
        os.replace(tmp_path, target_path)
    except PermissionError:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)
        print(
            f"  SKIP     cannot write {target_path} (permission denied); skipping update",
            file=sys.stderr,
        )
        sys.exit(3)
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise
    print(f"  updated  {config_path} (+{len(added)} entries)")
PY
if [ "$agy_rc" -eq 3 ]; then
  SKIP_COUNT=$((SKIP_COUNT + 1))
elif [ "$agy_rc" -ne 0 ]; then
  exit "$agy_rc"
fi

echo "==> Claude Code (~/.claude/skills) and Gemini CLI (~/.gemini/skills)"
seen_names=""
skill_count=0
for group in "${SKILL_GROUPS[@]}"; do
  group_dir="$REPO_DIR/$group"
  for skill_dir in "$group_dir"/*; do
    [ -d "$skill_dir" ] || continue
    [ -f "$skill_dir/SKILL.md" ] || continue
    name="$(basename "$skill_dir")"
    case "$seen_names" in
      *"|$name|"*)
        echo "  SKIP     duplicate skill name '$name' in $group (keeping earlier group)" >&2
        SKIP_COUNT=$((SKIP_COUNT + 1))
        continue
        ;;
    esac
    seen_names="${seen_names}|$name|"
    skill_count=$((skill_count + 1))
    link_item "$skill_dir" "$HOME/.claude/skills/$name"
    link_item "$skill_dir" "$HOME/.gemini/skills/$name"
  done
done
echo "  found    $skill_count skill(s) across ${SKILL_GROUPS[*]}"

if [ "$LINK_RULES" -eq 1 ]; then
  echo "==> Global rules (AGENTS.md)"
  CLAUDE_MD="$HOME/.claude/CLAUDE.md"
  CLAUDE_INCLUDE="@$REPO_DIR/AGENTS.md"
  if [ -f "$CLAUDE_MD" ] && [ ! -L "$CLAUDE_MD" ] && grep -Fqx "$CLAUDE_INCLUDE" "$CLAUDE_MD" 2>/dev/null; then
    echo "  ok       $CLAUDE_MD already includes $CLAUDE_INCLUDE"
  else
    link_item \
      "$REPO_DIR/AGENTS.md" \
      "$CLAUDE_MD" \
      "Hint: to include manually in Claude Code, add $CLAUDE_INCLUDE to ~/.claude/CLAUDE.md"
  fi
  link_item \
    "$REPO_DIR/AGENTS.md" \
    "$HOME/.gemini/GEMINI.md" \
    "Hint: back up/remove ~/.gemini/GEMINI.md to symlink, or merge $REPO_DIR/AGENTS.md manually"
fi

if [ "$SKIP_COUNT" -gt 0 ]; then
  echo "Done with $SKIP_COUNT skipped target(s)." >&2
  exit 3
fi

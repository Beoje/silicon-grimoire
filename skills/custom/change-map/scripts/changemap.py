#!/usr/bin/env python3
"""changemap.py - ground-truth call graphs and control flow for Python code, as Mermaid.

Built for agents: parses the code with `ast` so diagrams show calls that really exist,
instead of calls a model assumes exist.

Commands
  graph   Call graph of the functions changed since a git ref, plus their direct callers/callees.
          python changemap.py graph [--base HEAD] [--root .] [--hops 1] [--out FILE] [--json]

  flow    Control-flow chart of one function: branches, loops, try/except, returns, calls.
          python changemap.py flow path/to/file.py::Class.method [--root .] [--out FILE]

  calls   Call graph rooted at one function (what it calls, N levels down). Good for
          "func_1 calls func_2 which calls ..." views of existing code.
          python changemap.py calls path/to/file.py::func [--depth 2] [--root .] [--out FILE]

  html    Interactive, queryable map (call graph + flow charts + source + notes) in one HTML file.
          python changemap.py html [--base HEAD] [--root .] [--out docs/agent/map.html]

  note    Attach an explanation to a function; it appears in the html map after regenerating.
          python changemap.py note pipe.model:Model.loss --question "why?" --text "..." [--by claude]

Edges:  solid = resolved by name/import,  dotted = inferred from a unique method name.
Only calls into this repository are drawn; library calls (torch, numpy, ...) are left out
of graphs but listed in flow charts.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
from collections import defaultdict
from dataclasses import dataclass, field

SKIP_DIRS = {".git", ".venv", "venv", "env", ".env", "node_modules", "__pycache__", "build", "dist",
             ".tox", ".mypy_cache", ".pytest_cache", ".ruff_cache", "site-packages", ".eggs",
             "wandb", "outputs", "lightning_logs"}
MAX_NODES = 70


# ----------------------------------------------------------------------------- git helpers

def git(root: str, *args: str, check: bool = True) -> str:
    r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    if check and r.returncode != 0:
        sys.exit(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout


def changed_py_files(root: str, base: str) -> tuple[list[str], list[str], list[str]]:
    """Return (modified_or_added, deleted, untracked) .py paths relative to root."""
    out = git(root, "diff", "--name-status", "--no-renames", base)
    changed, deleted = [], []
    for line in out.splitlines():
        status, _, path = line.partition("\t")
        if not path.endswith(".py"):
            continue
        (deleted if status.startswith("D") else changed).append(path)
    untracked = [p for p in git(root, "ls-files", "--others", "--exclude-standard").splitlines()
                 if p.endswith(".py")]
    return changed, deleted, untracked


HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def changed_lines(root: str, base: str, path: str) -> set[int]:
    out = git(root, "diff", "-U0", "--no-color", base, "--", path)
    lines: set[int] = set()
    for line in out.splitlines():
        m = HUNK.match(line)
        if not m:
            continue
        start, count = int(m.group(1)), int(m.group(2) or 1)
        if count == 0:  # pure deletion: mark the line it happened next to
            lines.update({max(start, 1), start + 1})
        else:
            lines.update(range(start, start + count))
    return lines


def file_at(root: str, ref: str, path: str) -> str | None:
    r = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=root, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


# ----------------------------------------------------------------------------- parsing

@dataclass
class Def:
    id: str                 # "module:Qual.name"
    module: str
    qual: str
    file: str
    start: int
    end: int
    cls: str | None         # enclosing class qual, for self.x() resolution
    is_class: bool = False
    raw_calls: list = field(default_factory=list)
    sig: str = ""
    doc: str = ""
    attrs: dict = field(default_factory=dict)  # classes: self.<attr> = <call> seen in methods


def module_name(relpath: str) -> str:
    parts = relpath[:-3].replace(os.sep, "/").split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    if parts and parts[0] in ("src", "lib"):
        parts = parts[1:]
    return ".".join(parts) or "__root__"


def raw_call(node: ast.Call):
    f = node.func
    if isinstance(f, ast.Name):
        return ("name", f.id)
    if isinstance(f, ast.Attribute):
        if isinstance(f.value, ast.Name):
            if f.value.id in ("self", "cls"):
                return ("self", f.attr)
            return ("attr", f.value.id, f.attr)
        if isinstance(f.value, ast.Attribute) and isinstance(f.value.value, ast.Name) and f.value.value.id == "self":
            return ("selfattr", f.value.attr, f.attr)
        return ("method", f.attr)
    return None


def calls_in(body_nodes) -> list:
    """Calls inside these nodes, not descending into nested defs/classes."""
    found = []
    stack = list(body_nodes)
    while stack:
        n = stack.pop()
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        if isinstance(n, ast.Call):
            rc = raw_call(n)
            if rc:
                found.append(rc)
        stack.extend(ast.iter_child_nodes(n))
    return found


def parse_module(source: str, relpath: str):
    """Return (defs: dict[qual, Def], imports: dict[local, dotted], module_level_lines)."""
    tree = ast.parse(source)
    mod = module_name(relpath)
    defs: dict[str, Def] = {}
    imports: dict[str, str] = {}

    pkg_parts = mod.split(".") if relpath.endswith("__init__.py") else mod.split(".")[:-1]
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                if a.asname:
                    imports[a.asname] = a.name
                else:
                    imports[a.name.split(".")[0]] = a.name.split(".")[0]
        elif isinstance(n, ast.ImportFrom):
            if n.level:
                base_parts = pkg_parts[: len(pkg_parts) - (n.level - 1)] if n.level > 1 else pkg_parts
                base = ".".join(base_parts + ([n.module] if n.module else []))
            else:
                base = n.module or ""
            for a in n.names:
                imports[a.asname or a.name] = f"{base}.{a.name}" if base else a.name

    def visit(node, prefix: str, cls: str | None):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qual = prefix + child.name
                defs[qual] = Def(f"{mod}:{qual}", mod, qual, relpath, child.lineno,
                                 child.end_lineno or child.lineno, cls,
                                 raw_calls=calls_in(child.body + child.args.defaults),
                                 sig=ast.unparse(child.args), doc=(ast.get_docstring(child) or "").strip())
                visit(child, qual + ".", None)
            elif isinstance(child, ast.ClassDef):
                qual = prefix + child.name
                attrs = {}
                for n in ast.walk(child):
                    if isinstance(n, (ast.Assign, ast.AnnAssign)) and isinstance(n.value, ast.Call):
                        for t in (n.targets if isinstance(n, ast.Assign) else [n.target]):
                            if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self":
                                rc = raw_call(n.value)
                                if rc:
                                    attrs.setdefault(t.attr, rc)
                defs[qual] = Def(f"{mod}:{qual}", mod, qual, relpath, child.lineno,
                                 child.end_lineno or child.lineno, None, is_class=True,
                                 doc=(ast.get_docstring(child) or "").strip(), attrs=attrs)
                visit(child, qual + ".", qual)
            elif isinstance(child, ast.stmt):
                visit(child, prefix, cls)

    visit(tree, "", None)

    # module-level code (e.g. `if __name__ == "__main__": main()`) as a pseudo-function
    top = [s for s in tree.body
           if not isinstance(s, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
           and not (isinstance(s, ast.Expr) and isinstance(getattr(s, "value", None), ast.Constant))]
    top_calls = calls_in(top)
    top_lines = set()
    for s in top:
        top_lines.update(range(s.lineno, (s.end_lineno or s.lineno) + 1))
    if top_calls:
        defs["<module>"] = Def(f"{mod}:<module>", mod, "<module>", relpath,
                               min(top_lines), max(top_lines), None, raw_calls=top_calls)
    return defs, imports, top_lines


class Repo:
    def __init__(self, root: str):
        self.root = root
        self.defs: dict[str, Def] = {}
        self.imports: dict[str, dict[str, str]] = {}
        self.module_lines: dict[str, set[int]] = {}
        self.by_method: dict[str, list[str]] = defaultdict(list)
        self.errors: list[str] = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
            for fn in filenames:
                if fn.endswith(".py"):
                    rel = os.path.relpath(os.path.join(dirpath, fn), root)
                    self.add_file(rel)
        for d in self.defs.values():
            if d.cls and not d.is_class:
                self.by_method[d.qual.rsplit(".", 1)[-1]].append(d.id)
        self._edges = None

    def add_file(self, rel: str):
        try:
            with open(os.path.join(self.root, rel), encoding="utf-8") as fh:
                src = fh.read()
            defs, imports, top = parse_module(src, rel)
        except (SyntaxError, UnicodeDecodeError) as e:
            self.errors.append(f"{rel}: {e}")
            return
        mod = module_name(rel)
        self.imports[mod] = imports
        self.module_lines[rel] = top
        for d in defs.values():
            self.defs[d.id] = d

    # -- resolution
    def _lookup_dotted(self, dotted: str) -> str | None:
        parts = dotted.split(".")
        for i in range(len(parts) - 1, 0, -1):
            did = ".".join(parts[:i]) + ":" + ".".join(parts[i:])
            if did in self.defs:
                return self._ctor(did)
        return None

    def _ctor(self, did: str) -> str:
        d = self.defs[did]
        if d.is_class:
            init = f"{did}.__init__"
            return init if init in self.defs else did
        return did

    def resolve(self, d: Def, rc) -> tuple[str, bool] | None:
        """Return (target_def_id, inferred) or None for library/unknown calls."""
        mod, imports = d.module, self.imports.get(d.module, {})
        kind = rc[0]
        if kind == "name":
            name = rc[1]
            if name == "self" and d.cls:  # nn.Module style: self(x) runs forward()
                for meth in ("__call__", "forward"):
                    cand = f"{mod}:{d.cls}.{meth}"
                    if cand in self.defs:
                        return cand, False
                return None
            # nested function in the same scope, then module level
            scope = d.qual.rsplit(".", 1)[0] + "." if "." in d.qual else ""
            for cand in (f"{mod}:{d.qual}.{name}", f"{mod}:{scope}{name}", f"{mod}:{name}"):
                if cand in self.defs:
                    return self._ctor(cand), False
            if name in imports:
                t = self._lookup_dotted(imports[name])
                if t:
                    return t, False
            return None
        if kind == "self":
            if d.cls:
                cand = f"{mod}:{d.cls}.{rc[1]}"
                if cand in self.defs:
                    return cand, False
                t = self._attr_call(d, rc[1], ("__call__", "forward"))
                if t:
                    return t, False
            return self._infer(rc[1])
        if kind == "selfattr":
            t = self._attr_call(d, rc[1], (rc[2],)) if d.cls else None
            return (t, False) if t else self._infer(rc[2])
        if kind == "attr":
            obj, attr = rc[1], rc[2]
            if obj in imports:
                t = self._lookup_dotted(f"{imports[obj]}.{attr}")
                return (t, False) if t else None
            cand = f"{mod}:{obj}.{attr}"
            if cand in self.defs:
                return cand, False
            return self._infer(attr)
        if kind == "method":
            return self._infer(rc[1])
        return None

    def _attr_call(self, d: Def, attr: str, methods) -> str | None:
        """self.<attr> was assigned an instance of a repo class in some method: find <attr>.<method>."""
        cls_def = self.defs.get(f"{d.module}:{d.cls}")
        rc = cls_def.attrs.get(attr) if cls_def else None
        if not rc:
            return None
        r = self.resolve(cls_def, rc)
        if not r:
            return None
        target = r[0][: -len(".__init__")] if r[0].endswith(".__init__") else r[0]
        if target not in self.defs or not self.defs[target].is_class:
            return None
        for m in methods:
            if f"{target}.{m}" in self.defs:
                return f"{target}.{m}"
        return None

    def _infer(self, method: str):
        if method.startswith("__"):
            return None
        c = self.by_method.get(method, [])
        return (c[0], True) if len(c) == 1 else None

    def edges(self) -> dict[str, dict[str, bool]]:
        """caller id -> {callee id: inferred}"""
        if self._edges is None:
            self._edges = defaultdict(dict)
            for d in self.defs.values():
                for rc in d.raw_calls:
                    r = self.resolve(d, rc)
                    if r and r[0] != d.id:
                        tgt, inferred = r
                        self._edges[d.id][tgt] = self._edges[d.id].get(tgt, True) and inferred
        return self._edges

    def callers(self, did: str) -> dict[str, bool]:
        return {c: inf for c, outs in self.edges().items() for t, inf in outs.items() if t == did}

    def find(self, spec: str) -> Def:
        path, _, qual = spec.partition("::")
        did = f"{module_name(os.path.normpath(path))}:{qual}"
        if did not in self.defs:
            near = [k for k in self.defs if k.endswith(":" + qual) or k.endswith("." + qual)]
            sys.exit(f"Not found: {spec}" + (f"\nDid you mean: {', '.join(near[:5])}" if near else ""))
        return self.defs[did]


# ----------------------------------------------------------------------------- mermaid helpers

def esc(s: str, limit: int = 60) -> str:
    s = " ".join(s.split())
    if len(s) > limit:
        s = s[: limit - 1] + "…"
    return (s.replace("&", "#amp;").replace('"', "#quot;").replace("<", "#lt;")
             .replace(">", "#gt;").replace("|", "#124;"))


def sid(text: str) -> str:
    return "n_" + re.sub(r"\W", "_", text)


CLASSDEFS = """    classDef added fill:#d9f2d9,stroke:#2e7d32,stroke-width:2px,color:#111
    classDef modified fill:#fff1c2,stroke:#b8860b,stroke-width:2px,color:#111
    classDef deleted fill:#fadada,stroke:#c62828,stroke-dasharray:4 3,color:#111
    classDef context fill:#f2f2f2,stroke:#9e9e9e,color:#333
    classDef root fill:#dde8fb,stroke:#1f5fbf,stroke-width:2px,color:#111"""

LEGEND = ("Legend: green = added, yellow = modified, red dashed = deleted, grey = unchanged "
          "caller/callee. Solid arrow = call resolved from names/imports; dotted = inferred from a "
          "unique method name (verify).")


def render_graph(nodes: dict[str, str], edges: list[tuple[str, str, bool]], defs: dict[str, Def]) -> str:
    out = ["```mermaid", "flowchart LR"]
    by_mod: dict[str, list[str]] = defaultdict(list)
    for nid in nodes:
        by_mod[nid.split(":", 1)[0]].append(nid)
    for mod, ids in sorted(by_mod.items()):
        out.append(f'    subgraph {sid("m_" + mod)}["{esc(mod)}"]')
        for nid in sorted(ids):
            qual = nid.split(":", 1)[1]
            label = qual if qual == "<module>" else qual + "()"
            out.append(f'        {sid(nid)}["{esc(label)}"]:::{nodes[nid]}')
        out.append("    end")
    for a, b, inferred in edges:
        out.append(f"    {sid(a)} {'-.->' if inferred else '-->'} {sid(b)}")
    out.append(CLASSDEFS)
    out.append("```")
    return "\n".join(out)


# ----------------------------------------------------------------------------- graph command

def compute_status(repo: Repo, root: str, base: str) -> tuple[dict[str, str], dict[str, str]]:
    """Return (status by def id, file of each deleted def id)."""
    changed, deleted_files, untracked = changed_py_files(root, base)
    status: dict[str, str] = {}
    gone_file: dict[str, str] = {}
    for rel in changed + untracked:
        if not os.path.exists(os.path.join(root, rel)):
            continue
        mod = module_name(rel)
        old_src = file_at(root, base, rel) if rel not in untracked else None
        old_defs: dict[str, Def] = {}
        if old_src is not None:
            try:
                old_defs = parse_module(old_src, rel)[0]
            except SyntaxError:
                pass
        old_quals = set(old_defs)
        lines = changed_lines(root, base, rel) if rel not in untracked else None
        for d in [x for x in repo.defs.values() if x.file == rel]:
            if d.is_class:
                continue
            if old_src is None or d.qual not in old_quals:
                status[d.id] = "added"
            elif lines and any(d.start <= ln <= d.end for ln in lines):
                # skip the change if it lies entirely inside a nested def (that def gets its own status)
                inner = [x for x in repo.defs.values()
                         if x.file == rel and x.id != d.id and d.start < x.start and x.end <= d.end]
                own = [ln for ln in lines if d.start <= ln <= d.end
                       and not any(x.start <= ln <= x.end for x in inner)]
                if own:
                    status[d.id] = "modified"
        if old_src is not None:
            new_quals = {x.qual for x in repo.defs.values() if x.file == rel}
            for q in old_quals - new_quals:
                if not old_defs[q].is_class:
                    status[f"{mod}:{q}"] = "deleted"
                    gone_file[f"{mod}:{q}"] = rel
    for rel in deleted_files:
        old_src = file_at(root, base, rel)
        if old_src:
            try:
                for q, d in parse_module(old_src, rel)[0].items():
                    if not d.is_class:
                        status[f"{module_name(rel)}:{q}"] = "deleted"
                        gone_file[f"{module_name(rel)}:{q}"] = rel
            except SyntaxError:
                pass
    return status, gone_file


def cmd_graph(args):
    root = os.path.abspath(args.root)
    repo = Repo(root)
    status, _ = compute_status(repo, root, args.base)

    live = {k for k, v in status.items() if v != "deleted"}
    nodes: dict[str, str] = dict(status)
    edges_out: list[tuple[str, str, bool]] = []
    frontier = set(live)
    for _ in range(max(args.hops, 0)):
        nxt = set()
        for did in frontier:
            for t, inf in repo.edges().get(did, {}).items():
                edges_out.append((did, t, inf))
                if t not in nodes:
                    nodes[t] = "context"
                    nxt.add(t)
            for c, inf in repo.callers(did).items():
                edges_out.append((c, did, inf))
                if c not in nodes:
                    nodes[c] = "context"
                    nxt.add(c)
        frontier = nxt
    edges_out = sorted(set(edges_out))

    dropped = 0
    if len(nodes) > MAX_NODES:
        ctx = [n for n, s in nodes.items() if s == "context"]
        keep = len(nodes) - MAX_NODES
        for n in ctx[:keep]:
            del nodes[n]
            dropped += 1
        edges_out = [e for e in edges_out if e[0] in nodes and e[1] in nodes]

    rows = []
    for did in sorted(status, key=lambda k: ({"added": 0, "modified": 1, "deleted": 2}[status[k]], k)):
        d = repo.defs.get(did)
        callers = repo.callers(did) if d else {}
        callees = repo.edges().get(did, {}) if d else {}
        rows.append({
            "function": did, "status": status[did],
            "location": f"{d.file}:{d.start}" if d else "(removed)",
            "callers": sorted(callers), "callees": sorted(callees),
        })

    if args.json:
        print(json.dumps({"base": args.base, "changed": rows, "parse_errors": repo.errors}, indent=2))
        return

    md = [f"## Call graph of changes since `{args.base}`", ""]
    if not status:
        md.append("_No Python function-level changes found._")
    else:
        md += [render_graph(nodes, edges_out, repo.defs), "", LEGEND, ""]
        if dropped:
            md.append(f"_{dropped} unchanged context nodes omitted to keep the diagram readable._\n")
        md += ["### Blast radius", "", "| Function | Status | Location | Called by | Calls |",
               "|---|---|---|---|---|"]
        for r in rows:
            short = lambda ids: ", ".join(i.split(":", 1)[1] for i in ids[:5]) + (f" +{len(ids)-5}" if len(ids) > 5 else "")
            md.append(f"| `{r['function']}` | {r['status']} | {r['location']} | "
                      f"{len(r['callers'])}: {short(r['callers']) or '-'} | {short(r['callees']) or '-'} |")
    if repo.errors:
        md += ["", "Files that could not be parsed: " + "; ".join(repo.errors)]
    emit("\n".join(md), args.out)


# ----------------------------------------------------------------------------- calls command

def cmd_calls(args):
    repo = Repo(os.path.abspath(args.root))
    start = repo.find(args.target)
    nodes = {start.id: "root"}
    edges, frontier = [], {start.id}
    for _ in range(args.depth):
        nxt = set()
        for did in frontier:
            for t, inf in repo.edges().get(did, {}).items():
                edges.append((did, t, inf))
                if t not in nodes:
                    nodes[t] = "context"
                    nxt.add(t)
        frontier = nxt
        if len(nodes) > MAX_NODES:
            break
    md = [f"## What `{start.qual}` calls ({args.depth} levels, in-repo only)", "",
          render_graph(nodes, sorted(set(edges)), repo.defs), "",
          "Blue = starting point. Dotted arrows are inferred from a unique method name (verify)."]
    emit("\n".join(md), args.out)


# ----------------------------------------------------------------------------- flow command

class Flow:
    """Control flow of one function as data (nodes/edges); rendered as Mermaid or embedded in HTML.

    Node kinds: start, block, call (calls into this repo), branch, loop, with, try, except,
    return, raise, end.
    """

    def __init__(self, repo: Repo, d: Def):
        self.repo, self.d = repo, d
        self.nodes: list[dict] = []
        self.edges: list[dict] = []
        self.loops: list[tuple[str, list]] = []  # (loop node id, break ends)

    def node(self, label: str, kind: str, targets=(), line: int | None = None) -> str:
        nid = f"f{len(self.nodes) + 1}"
        self.nodes.append({"id": nid, "label": " ".join(label.split())[:160], "kind": kind,
                           "targets": list(targets), "line": line})
        return nid

    def link(self, ends, target: str, style: str = "solid"):
        for src, label in ends:
            self.edges.append({"s": src, "t": target, "label": label, "style": style})

    def call_info(self, stmts) -> tuple[str, list[str]]:
        names, targets = [], []
        for rc in calls_in(stmts):
            r = self.repo.resolve(self.d, rc)
            txt = {"name": lambda: rc[1] if rc[1] != "self" else "self(…) → forward",
                   "self": lambda: f"self.{rc[1]}", "selfattr": lambda: f"self.{rc[1]}.{rc[2]}",
                   "attr": lambda: f"{rc[1]}.{rc[2]}", "method": lambda: f".{rc[1]}"}[rc[0]]()
            if r:
                txt = "▶ " + txt
                if r[0] not in targets:
                    targets.append(r[0])
            if txt not in names:
                names.append(txt)
        names.reverse()
        targets.reverse()
        return ", ".join(names[:4]) + (f" +{len(names)-4}" if len(names) > 4 else ""), targets

    def block(self, stmts, ends):
        calls, targets = self.call_info(stmts)
        if calls:
            label = "calls " + calls
        else:
            try:
                label = ast.unparse(stmts[0]).split("\n")[0]
            except Exception:
                label = type(stmts[0]).__name__
            if len(stmts) > 1:
                label += f"  (+{len(stmts)-1} stmts)"
        nid = self.node(label, "call" if targets else "block", targets, stmts[0].lineno)
        self.link(ends, nid)
        return [(nid, "")]

    def build(self, stmts, ends):
        pending: list = []
        for s in stmts:
            simple = not isinstance(s, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.With,
                                        ast.AsyncWith, ast.Return, ast.Raise, ast.Break, ast.Continue))
            if type(s).__name__ == "TryStar":
                simple = False
            if simple:
                pending.append(s)
                continue
            if pending:
                ends = self.block(pending, ends)
                pending = []
            ends = self.stmt(s, ends)
            if not ends:
                return []  # unreachable after return/raise/break
        if pending:
            ends = self.block(pending, ends)
        return ends

    def stmt(self, s, ends):
        if isinstance(s, ast.If):
            _, targets = self.call_info([s.test])
            nid = self.node(ast.unparse(s.test) + "?", "branch", targets, s.lineno)
            self.link(ends, nid)
            out = self.build(s.body, [(nid, "yes")])
            out += self.build(s.orelse, [(nid, "no")]) if s.orelse else [(nid, "no")]
            return out
        if isinstance(s, (ast.For, ast.AsyncFor, ast.While)):
            is_while = isinstance(s, ast.While)
            head = (f"while {ast.unparse(s.test)}" if is_while
                    else f"for {ast.unparse(s.target)} in {ast.unparse(s.iter)}")
            _, targets = self.call_info([s.test] if is_while else [s.iter])
            nid = self.node(head, "loop", targets, s.lineno)
            self.link(ends, nid)
            self.loops.append((nid, []))
            body_ends = self.build(s.body, [(nid, "true" if is_while else "each")])
            self.link(body_ends, nid, "back")
            _, breaks = self.loops.pop()
            out = [(nid, "done")]
            if s.orelse:
                out = self.build(s.orelse, out)
            return out + breaks
        if isinstance(s, (ast.With, ast.AsyncWith)):
            _, targets = self.call_info([i.context_expr for i in s.items])
            nid = self.node("with " + ", ".join(ast.unparse(i.context_expr) for i in s.items),
                            "call" if targets else "with", targets, s.lineno)
            self.link(ends, nid)
            return self.build(s.body, [(nid, "")])
        if isinstance(s, ast.Try) or type(s).__name__ == "TryStar":
            nid = self.node("try", "try", (), s.lineno)
            self.link(ends, nid)
            out = self.build(s.body, [(nid, "")])
            if s.orelse:
                out = self.build(s.orelse, out)
            for h in s.handlers:
                exc = ast.unparse(h.type) if h.type else "any exception"
                hid = self.node(f"except {exc}", "except", (), h.lineno)
                self.link([(nid, "raises")], hid, "raise")
                out += self.build(h.body, [(hid, "")])
            if s.finalbody:
                out = self.build(s.finalbody, out)
            return out
        if isinstance(s, ast.Return):
            _, targets = self.call_info([s]) if s.value else ("", [])
            nid = self.node("return " + (ast.unparse(s.value) if s.value else ""), "return", targets, s.lineno)
            self.link(ends, nid)
            return []
        if isinstance(s, ast.Raise):
            nid = self.node("raise " + (ast.unparse(s.exc) if s.exc else ""), "raise", (), s.lineno)
            self.link(ends, nid)
            return []
        if isinstance(s, ast.Break):
            if self.loops:
                self.loops[-1][1].extend((e[0], "break") for e in ends)
            return []
        if isinstance(s, ast.Continue):
            if self.loops:
                self.link([(e[0], "continue") for e in ends], self.loops[-1][0], "back")
            return []
        return self.block([s], ends)

    def to_mermaid(self) -> list[str]:
        shapes = {"start": '(["{}"])', "return": '(["{}"])', "raise": '(["{}"])', "end": '(["{}"])',
                  "block": '["{}"]', "try": '["{}"]', "with": '["{}"]', "call": '[["{}"]]',
                  "branch": '{{"{}"}}', "except": '{{"{}"}}', "loop": '{{{{"{}"}}}}'}
        cls = {"start": "root", "return": "ret", "end": "ret", "raise": "err"}
        out = ["```mermaid", "flowchart TD"]
        for n in self.nodes:
            out.append(f"    {n['id']}{shapes[n['kind']].format(esc(n['label'], 70))}"
                       + (f":::{cls[n['kind']]}" if n["kind"] in cls else ""))
        for e in self.edges:
            if e["style"] == "raise":
                out.append(f"    {e['s']} -. {e['label']} .-> {e['t']}")
            else:
                arrow = f"-- {esc(e['label'], 20)} -->" if e["label"] else "-->"
                out.append(f"    {e['s']} {arrow} {e['t']}")
        out += ["    classDef root fill:#dde8fb,stroke:#1f5fbf,stroke-width:2px,color:#111",
                "    classDef ret fill:#d9f2d9,stroke:#2e7d32,color:#111",
                "    classDef err fill:#fadada,stroke:#c62828,color:#111", "```"]
        return out


def build_flow(repo: Repo, d: Def, tree: ast.AST | None = None) -> Flow | None:
    if d.is_class or d.qual == "<module>":
        return None
    if tree is None:
        with open(os.path.join(repo.root, d.file), encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
    fn = next((n for n in ast.walk(tree)
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.lineno == d.start), None)
    if fn is None:
        return None
    f = Flow(repo, d)
    start = f.node(f"{d.qual}({d.sig})", "start", (), fn.lineno)
    body = fn.body
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
            and isinstance(body[0].value.value, str) and len(body) > 1:
        body = body[1:]  # skip docstring
    ends = f.build(body, [(start, "")])
    if ends:
        f.link(ends, f.node("end (returns None)", "end"))
    return f


def cmd_flow(args):
    repo = Repo(os.path.abspath(args.root))
    d = repo.find(args.target)
    if d.is_class or d.qual == "<module>":
        hint = f"Try {args.target}.__init__." if d.is_class else "Use `calls` on it, or `flow` on the function it calls."
        sys.exit(f"`flow` needs a function or method, not {'a class' if d.is_class else 'module-level code'}: "
                 f"{args.target}. {hint}")
    f = build_flow(repo, d)
    md = [f"## Control flow of `{d.qual}` ({d.file}:{d.start})", "", *f.to_mermaid(), "",
          "Double-bordered boxes and ▶ mark calls into this repo (drill in with `flow` on them). "
          "Diamonds are branches; hexagons are loops; dotted arrows go to exception handlers."]
    if len(f.nodes) > 60:
        md.append(f"\n_This function produced {len(f.nodes)} nodes. It may be worth splitting._")
    emit("\n".join(md), args.out)


# ----------------------------------------------------------------------------- notes, decisions, stages

def notes_path(root: str) -> str:
    return os.path.join(root, "docs", "agent", "notes.json")


def load_notes(root: str) -> dict:
    try:
        with open(notes_path(root), encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def cmd_note(args):
    root = os.path.abspath(args.root)
    target = args.target
    if "::" in target:
        target = Repo(root).find(target).id
    notes = load_notes(root)
    entry = {"text": args.text, "by": args.by,
             "date": __import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M")}
    if args.question:
        entry["question"] = args.question
    notes.setdefault(target, []).append(entry)
    os.makedirs(os.path.dirname(notes_path(root)), exist_ok=True)
    with open(notes_path(root), "w", encoding="utf-8") as fh:
        json.dump(notes, fh, indent=2, ensure_ascii=False)
    print(f"noted on {target} ({len(notes[target])} note(s)). Regenerate the map to see it.")


DEC_HEAD = re.compile(r"^###\s+(D-\d+)\s*:\s*(.*?)\s*(?:\[([^\]]*)\])?\s*$")
WHERE = re.compile(r"^\s*-\s*Where:\s*`?([^`\s]+)`?", re.I)


def load_decisions(repo: Repo) -> list[dict]:
    path = os.path.join(repo.root, "docs", "agent", "decisions.md")
    if not os.path.exists(path):
        return []
    out, cur = [], None
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            m = DEC_HEAD.match(line)
            if m:
                cur = {"id": m.group(1), "title": m.group(2), "tier": m.group(3) or "", "body": "", "def": None}
                out.append(cur)
                continue
            if line.startswith("#"):
                cur = None
                continue
            if cur is None:
                continue
            cur["body"] += line
            w = WHERE.match(line)
            if w and not cur["def"]:
                spec = w.group(1)
                if "::" in spec:
                    p, _, q = spec.partition("::")
                    did = f"{module_name(os.path.normpath(p))}:{q}" if p.endswith(".py") else f"{p}:{q}"
                else:
                    did = spec
                cur["def"] = did if did in repo.defs else None
                cur["where"] = spec
    for d in out:
        d["body"] = d["body"].strip()
    return out


def load_stages(root: str) -> dict | None:
    path = os.path.join(root, "docs", "agent", "stages.json")
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def stage_of(module: str, stages: dict | None) -> str:
    if not stages:
        return module
    best, best_len = None, -1
    for name, prefixes in stages.items():
        for p in prefixes if isinstance(prefixes, list) else [prefixes]:
            if (module == p or module.startswith(p + ".")) and len(p) > best_len:
                best, best_len = name, len(p)
    return best or f"other: {module.split('.')[0]}"


# ----------------------------------------------------------------------------- html command

def cmd_html(args):
    root = os.path.abspath(args.root)
    repo = Repo(root)
    is_git = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=root,
                            capture_output=True, text=True).returncode == 0
    status, gone_file = (compute_status(repo, root, args.base) if is_git and args.base != "none" else ({}, {}))
    stages = load_stages(root)
    notes = load_notes(root)

    defs_out: dict[str, dict] = {}
    flows: dict[str, dict] = {}
    trees: dict[str, ast.AST] = {}
    lines_cache: dict[str, list[str]] = {}
    for d in repo.defs.values():
        if d.file not in lines_cache:
            with open(os.path.join(root, d.file), encoding="utf-8") as fh:
                src = fh.read()
            lines_cache[d.file] = src.splitlines()
            trees[d.file] = ast.parse(src)
        src_lines = lines_cache[d.file][d.start - 1: d.end]
        if d.qual == "<module>":
            src_lines = []
        if len(src_lines) > args.max_src:
            src_lines = src_lines[: args.max_src] + [f"… ({d.end - d.start + 1} lines total)"]
        kind = "class" if d.is_class else "module" if d.qual == "<module>" else "method" if d.cls else "function"
        defs_out[d.id] = {"module": d.module, "qual": d.qual, "file": d.file, "line": d.start, "end": d.end,
                          "kind": kind, "sig": d.sig, "doc": d.doc[:600], "src": "\n".join(src_lines),
                          "status": status.get(d.id, ""), "group": stage_of(d.module, stages)}
        f = build_flow(repo, d, trees[d.file]) if kind in ("function", "method") else None
        if f and len(f.nodes) <= args.max_flow:
            flows[d.id] = {"nodes": f.nodes, "edges": f.edges}
    for did, st in status.items():
        if did not in defs_out:
            mod, _, qual = did.partition(":")
            defs_out[did] = {"module": mod, "qual": qual, "file": gone_file.get(did, ""), "line": 0, "end": 0,
                             "kind": "function", "sig": "", "doc": "", "src": "", "status": st,
                             "group": stage_of(mod, stages)}
    edges = [[a, b, 1 if inf else 0] for a, outs in repo.edges().items() for b, inf in outs.items()]

    head = git(root, "rev-parse", "--short", "HEAD", check=False).strip() if is_git else ""
    script = os.path.abspath(__file__)
    script_ref = os.path.relpath(script, root) if script.startswith(root + os.sep) else script
    out_path = args.out or os.path.join("docs", "agent", "map.html")
    data = {
        "meta": {"repo": os.path.basename(root), "base": args.base if status or is_git else "", "head": head,
                 "generated": __import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M"),
                 "script": script_ref, "out": os.path.relpath(os.path.abspath(out_path), root),
                 "stages": list(stages) if stages else None, "parse_errors": repo.errors},
        "defs": defs_out, "edges": edges, "flows": flows, "notes": notes,
        "decisions": load_decisions(repo),
    }

    here = os.path.dirname(script)
    with open(os.path.join(here, "map_template.html"), encoding="utf-8") as fh:
        page = fh.read()
    libs = ""
    for lib in ("cytoscape.min.js", "cytoscape-dagre.min.js"):
        with open(os.path.join(here, "vendor", lib), encoding="utf-8") as fh:
            libs += "<script>" + fh.read().replace("</script", "<\\/script") + "</script>\n"
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    page = page.replace("<!--__LIBS__-->", libs).replace("/*__DATA__*/null", blob)
    out_abs = os.path.join(root, out_path) if not os.path.isabs(out_path) else out_path
    os.makedirs(os.path.dirname(out_abs), exist_ok=True)
    with open(out_abs, "w", encoding="utf-8") as fh:
        fh.write(page)
    print(f"wrote {os.path.relpath(out_abs, root)}  ({len(defs_out)} definitions, {len(edges)} calls, "
          f"{len(status)} changed, {sum(len(v) for v in notes.values())} notes)")


# ----------------------------------------------------------------------------- main

def emit(text: str, out: str | None):
    if out:
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        print(f"wrote {out}")
    else:
        print(text)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("graph", help="call graph of changed functions")
    g.add_argument("--base", default="HEAD", help="git ref to diff against (default HEAD = uncommitted changes)")
    g.add_argument("--hops", type=int, default=1, help="caller/callee hops around changed functions")
    g.add_argument("--json", action="store_true")
    fl = sub.add_parser("flow", help="control flow of one function")
    fl.add_argument("target", help="path/to/file.py::Qual.name")
    c = sub.add_parser("calls", help="call tree from one function")
    c.add_argument("target", help="path/to/file.py::Qual.name")
    c.add_argument("--depth", type=int, default=2)
    h = sub.add_parser("html", help="interactive, queryable map of the repo and its changes")
    h.add_argument("--base", default="HEAD", help="git ref for change colouring, or 'none'")
    h.add_argument("--max-src", type=int, default=200, help="max source lines embedded per function")
    h.add_argument("--max-flow", type=int, default=150, help="skip flow charts with more nodes than this")
    n = sub.add_parser("note", help="attach an explanation to a function; shows in the html map")
    n.add_argument("target", help="module:Qual.name (as shown in the map) or path/to/file.py::Qual.name")
    n.add_argument("--text", required=True)
    n.add_argument("--question", default="")
    n.add_argument("--by", default="agent")
    n.add_argument("--root", default=".")
    for s in (g, fl, c, h):
        s.add_argument("--root", default=".")
        s.add_argument("--out")
    args = p.parse_args()
    {"graph": cmd_graph, "flow": cmd_flow, "calls": cmd_calls, "html": cmd_html, "note": cmd_note}[args.cmd](args)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Mechanical proof that a decomposition move changed no definition.

Parses the pre-change Python files from a git revision and the new modules in
the working tree, matches definitions by qualified name and compares
``ast.dump(node, include_attributes=False)``. A difference is allowed only when
it disappears after every ``a.b`` attribute is reduced to ``b`` -- that is, when
the only edit was a module-qualified name (``gouges._joint(...)`` instead of
``_joint(...)``).

The client half does the same for the top-level ``function``/``class`` bodies of
``static/app.js`` and ``static/studio/*.js`` on normalised text: whitespace is
collapsed and the ``view.``/``hooks.`` prefixes introduced by the D3 rewrite are
erased before comparing. Any other difference is reported and fails the run.

Usage:
    .venv/bin/python scripts/check_moves.py --base <git-rev>

Exit status 0 when every pre-change definition is accounted for and unchanged
(or changed only by a qualified name), 1 otherwise.
"""

from __future__ import annotations

import argparse
import ast
import copy
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]

#: Python files that existed before the change and whose definitions moved.
BASE_PYTHON = ("toolpath_sim.py", "kinematics.py", "server.py")
#: Modules that may hold a moved definition (the old files plus the new ones).
NEW_PYTHON = BASE_PYTHON + (
    "machine_config.py",
    "diagnostics.py",
)
#: New packages that may hold a moved definition.
NEW_PYTHON_GLOBS = ("toolpath/*.py", "server_support/*.py")
#: Client files compared by normalised text (no JS parser in the stdlib).
BASE_JS = ("static/app.js",)
NEW_JS_GLOBS = ("static/app.js", "static/studio/*.js")

#: Object prefixes the D3 rewrite is allowed to add in front of a bare name.
ALLOWED_JS_PREFIXES = ("view", "hooks")


class Report:
    def __init__(self) -> None:
        self.unchanged: list[str] = []
        self.allowed: list[tuple[str, str]] = []
        self.mismatched: list[tuple[str, str]] = []
        self.missing: list[str] = []
        self.added: list[str] = []
        self.duplicated: list[str] = []

    @property
    def ok(self) -> bool:
        return not (
            self.mismatched or self.missing or self.added or self.duplicated
        )


def git_show(base: str, path: str) -> str | None:
    result = subprocess.run(
        ["git", "show", f"{base}:{path}"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        return None
    return result.stdout


# -- Python -------------------------------------------------------------------


def python_definitions(source: str, filename: str) -> dict[str, ast.AST]:
    """Every function and class definition, keyed by its dotted qualname."""

    tree = ast.parse(source, filename=filename)
    found: dict[str, ast.AST] = {}

    def walk(body: Iterable[ast.AST], prefix: str) -> None:
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = f"{prefix}{node.name}"
                found[name] = node
                walk(node.body, f"{name}.")
            elif isinstance(node, (ast.If, ast.Try)):
                # Conditional definitions are still definitions; keep them addressable.
                walk(node.body, prefix)
                walk(getattr(node, "orelse", []), prefix)
                for handler in getattr(node, "handlers", []):
                    walk(handler.body, prefix)
            elif isinstance(node, ast.With):
                walk(node.body, prefix)

    walk(tree.body, "")
    return found


def unqualified(node: ast.AST) -> str:
    """``ast.dump`` with every ``a.b`` attribute collapsed to ``b``."""

    clone = copy.deepcopy(node)
    for child in ast.walk(clone):
        for field, value in ast.iter_fields(child):
            if isinstance(value, list):
                child.__setattr__(
                    field,
                    [
                        ast.Name(id=item.attr, ctx=ast.Load())
                        if isinstance(item, ast.Attribute)
                        else item
                        for item in value
                    ],
                )
            elif isinstance(value, ast.Attribute):
                child.__setattr__(field, ast.Name(id=value.attr, ctx=ast.Load()))
    return ast.dump(clone, include_attributes=False)


def compare_python(base: str, report: Report) -> None:
    base_defs: dict[str, tuple[str, ast.AST]] = {}
    for path in BASE_PYTHON:
        source = git_show(base, path)
        if source is None:
            print(f"check-moves: {path} is missing at {base}", file=sys.stderr)
            report.missing.append(f"{path} (base file)")
            continue
        for name, node in python_definitions(source, path).items():
            base_defs[name] = (path, node)

    new_defs: dict[str, tuple[str, ast.AST]] = {}
    paths = [ROOT / name for name in NEW_PYTHON]
    for pattern in NEW_PYTHON_GLOBS:
        paths.extend(sorted(ROOT.glob(pattern)))
    for path in paths:
        if not path.exists():
            continue
        rel = path.relative_to(ROOT).as_posix()
        for name, node in python_definitions(path.read_text(encoding="utf-8"), rel).items():
            if name in new_defs:
                report.duplicated.append(f"{name}: {new_defs[name][0]} and {rel}")
                continue
            new_defs[name] = (rel, node)

    for name, (origin, node) in sorted(base_defs.items()):
        if name not in new_defs:
            report.missing.append(f"{name} (was {origin})")
            continue
        target, moved = new_defs.pop(name)
        if ast.dump(node, include_attributes=False) == ast.dump(
            moved, include_attributes=False
        ):
            report.unchanged.append(f"{name}: {origin} -> {target}")
        elif unqualified(node) == unqualified(moved):
            report.allowed.append((name, f"{origin} -> {target} (qualified names only)"))
        else:
            report.mismatched.append((name, f"{origin} -> {target}"))

    for name, (origin, _node) in sorted(new_defs.items()):
        report.added.append(f"{name} ({origin})")


# -- JavaScript ---------------------------------------------------------------


_FUNCTION = re.compile(r"^(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(")
_CLASS = re.compile(r"^(?:export\s+)?class\s+([A-Za-z_$][\w$]*)[\s{]")
_PREFIX = re.compile(r"\b(?:" + "|".join(ALLOWED_JS_PREFIXES) + r")\.([A-Za-z_$][\w$]*)")


def js_definitions(source: str) -> dict[str, str]:
    """Top-level ``function``/``class`` bodies, from the signature to its closing brace."""

    lines = source.splitlines()
    found: dict[str, str] = {}
    index = 0
    while index < len(lines):
        line = lines[index]
        match = _FUNCTION.match(line) or _CLASS.match(line)
        if not match:
            index += 1
            continue
        end = index
        while end < len(lines) and lines[end] != "}":
            end += 1
        if end >= len(lines):
            raise SystemExit(f"check-moves: unbalanced braces after {match.group(1)}")
        found[match.group(1)] = "\n".join(lines[index : end + 1])
        index = end + 1
    return found


def normalise_js(body: str) -> tuple[str, str]:
    """(whitespace-collapsed body, body with the D3 prefixes erased)."""

    collapsed = re.sub(r"\s+", " ", body).strip()
    collapsed = re.sub(r"^export\s+", "", collapsed)
    return collapsed, _PREFIX.sub(r"\1", collapsed)


def compare_js(base: str, report: Report) -> None:
    base_defs: dict[str, tuple[str, str]] = {}
    for path in BASE_JS:
        source = git_show(base, path)
        if source is None:
            report.missing.append(f"{path} (base file)")
            continue
        for name, body in js_definitions(source).items():
            base_defs[name] = (path, body)

    new_defs: dict[str, tuple[str, str]] = {}
    for pattern in NEW_JS_GLOBS:
        for path in sorted(ROOT.glob(pattern)):
            rel = path.relative_to(ROOT).as_posix()
            for name, body in js_definitions(path.read_text(encoding="utf-8")).items():
                new_defs[name] = (rel, body)

    for name, (origin, body) in sorted(base_defs.items()):
        if name not in new_defs:
            report.missing.append(f"{name} (was {origin})")
            continue
        target, moved = new_defs.pop(name)
        exact, erased = normalise_js(body)
        moved_exact, moved_erased = normalise_js(moved)
        if exact == moved_exact:
            report.unchanged.append(f"{name}: {origin} -> {target}")
        elif erased == moved_erased:
            report.allowed.append((name, f"{origin} -> {target} (view./hooks. rewrite only)"))
        else:
            report.mismatched.append((name, f"{origin} -> {target}"))

    for name, (origin, _body) in sorted(new_defs.items()):
        report.added.append(f"{name} ({origin})")


# -- Main ---------------------------------------------------------------------


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="pre-change git revision")
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="print only the summary and the failures",
    )
    args = parser.parse_args(argv)

    report = Report()
    compare_python(args.base, report)
    compare_js(args.base, report)

    if not args.quiet:
        for line in report.unchanged:
            print(f"unchanged  {line}")
        for name, detail in report.allowed:
            print(f"allowed    {name}: {detail}")
    for name, detail in report.mismatched:
        print(f"MISMATCH   {name}: {detail}")
    for detail in report.missing:
        print(f"MISSING    {detail}")
    for detail in report.added:
        print(f"ADDED      {detail}")
    for detail in report.duplicated:
        print(f"DUPLICATE  {detail}")

    print(
        "check-moves: "
        f"unchanged={len(report.unchanged)} allowed={len(report.allowed)} "
        f"mismatched={len(report.mismatched)} missing={len(report.missing)} "
        f"added={len(report.added)} duplicated={len(report.duplicated)}"
    )
    print(f"check-moves: {'OK' if report.ok else 'FAILED'}")
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

"""Structure guards for the decomposed Python modules (decompose-monoliths).

Five checks, each also runnable against a temporary tree so its negative case
can be proved:

* **Facade.** ``toolpath_sim.py`` defines nothing and re-exports every name in
  ``tests/fixtures/facade_inventory.json``; ``toolpath/__init__.py`` is not a
  second facade.
* **Isolation.** Every ``toolpath.*``, ``machine_config``, ``diagnostics`` and
  ``server_support.*`` module imports on its own in a fresh ``python -I``.
* **Size budget.** 700 lines per source module, 900 per test file, with named
  exemptions.
* **Patching rule.** No test patches a ``toolpath_sim`` attribute.
* **Server placement.** ``server.py`` keeps ``_GEN_SEMAPHORE``, the job store and
  every ``@app`` route.
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
INVENTORY_PATH = ROOT / "tests" / "fixtures" / "facade_inventory.json"

SOURCE_BUDGET = 700
TEST_BUDGET = 900

#: Exempt source files, with the reason the exemption exists.
EXEMPTIONS: Mapping[str, str] = {
    "static/wax_sdf_core.js": (
        "one cohesive algorithm (voxel SDF plus marching tetrahedra) pinned by "
        "tests/fixtures/heated_sdf_parity.json; splitting it would add "
        "cross-module calls to the hot loop for no review benefit"
    ),
}

#: Modules that must import cleanly on their own (``toolpath`` and
#: ``server_support`` contribute one entry per file).
ISOLATED_PACKAGES = ("toolpath", "server_support")
ISOLATED_MODULES = ("machine_config", "diagnostics")

PATCH_PATTERNS = (
    re.compile(r"patch\.object\(\s*toolpath_sim\b"),
    re.compile(r"""patch\(\s*["']toolpath_sim\."""),
)


def load_inventory(path: Path = INVENTORY_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


# -- size budget --------------------------------------------------------------


def source_files(root: Path) -> list[Path]:
    files = sorted(root.glob("*.py"))
    for package in ("toolpath", "server_support"):
        files.extend(sorted((root / package).glob("*.py")))
    files.extend(sorted((root / "static").glob("**/*.js")))
    return [path for path in files if path.is_file()]


def test_files(root: Path) -> list[Path]:
    tests = root / "tests"
    files = sorted(tests.glob("test_*.py")) + sorted(tests.glob("*.mjs"))
    return [path for path in files if path.is_file()]


def count_lines(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


def size_violations(
    root: Path, exemptions: Mapping[str, str] = EXEMPTIONS
) -> list[str]:
    """One message per file over its budget, naming the path and its line count."""

    problems: list[str] = []
    for path in source_files(root):
        relative = path.relative_to(root).as_posix()
        if relative in exemptions:
            continue
        lines = count_lines(path)
        if lines > SOURCE_BUDGET:
            problems.append(f"{relative}: {lines} lines (source budget {SOURCE_BUDGET})")
    for path in test_files(root):
        relative = path.relative_to(root).as_posix()
        lines = count_lines(path)
        if lines > TEST_BUDGET:
            problems.append(f"{relative}: {lines} lines (test budget {TEST_BUDGET})")
    return problems


# -- facade -------------------------------------------------------------------


def facade_problems(root: Path, inventory: Mapping[str, Any]) -> list[str]:
    """``toolpath_sim.py`` must be imports, ``__all__`` and a docstring only."""

    problems: list[str] = []
    facade = root / "toolpath_sim.py"
    tree = ast.parse(facade.read_text(encoding="utf-8"), filename="toolpath_sim.py")
    body = list(tree.body)
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]
    exported: list[str] | None = None
    for node in body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name) and target.id == "__all__":
                exported = [
                    element.value
                    for element in getattr(node.value, "elts", [])
                    if isinstance(element, ast.Constant) and isinstance(element.value, str)
                ]
                continue
        problems.append(
            f"toolpath_sim.py defines {type(node).__name__} at line {node.lineno}; "
            "the facade may only hold imports, __all__ and a docstring"
        )
    if exported is None:
        problems.append("toolpath_sim.py has no __all__")

    package_init = root / "toolpath" / "__init__.py"
    if not package_init.exists():
        problems.append("toolpath/__init__.py is missing")
    else:
        init_tree = ast.parse(package_init.read_text(encoding="utf-8"))
        statements = [
            node
            for node in init_tree.body
            if not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant))
        ]
        if statements:
            problems.append(
                "toolpath/__init__.py must stay empty (it is not a second facade); "
                f"found {len(statements)} statement(s)"
            )

    names = inventory.get("toolpath_sim", {}).get("names", [])
    if exported is not None:
        missing = sorted(set(names) - set(exported))
        if missing:
            problems.append(f"toolpath_sim.__all__ is missing {missing}")
    module = import_module_from(root, "toolpath_sim")
    unresolved = sorted(name for name in names if not hasattr(module, name))
    if unresolved:
        problems.append(f"toolpath_sim does not resolve {unresolved}")
    return problems


def kinematics_facade_problems(root: Path, inventory: Mapping[str, Any]) -> list[str]:
    module = import_module_from(root, "kinematics")
    names = inventory.get("kinematics", {}).get("names", [])
    return sorted(
        f"kinematics does not export {name}" for name in names if not hasattr(module, name)
    )


def import_module_from(root: Path, name: str) -> Any:
    """Import ``name`` from ``root`` without disturbing the caller's modules."""

    import importlib

    previous = sys.modules.pop(name, None)
    added = str(root) not in sys.path
    if added:
        sys.path.insert(0, str(root))
    try:
        return importlib.import_module(name)
    finally:
        sys.modules.pop(name, None)
        if previous is not None:
            sys.modules[name] = previous
        if added:
            sys.path.remove(str(root))


# -- isolation ----------------------------------------------------------------


def isolated_modules(root: Path) -> list[str]:
    modules: list[str] = []
    for package in ISOLATED_PACKAGES:
        for path in sorted((root / package).glob("*.py")):
            if path.stem == "__init__":
                continue
            modules.append(f"{package}.{path.stem}")
    for name in ISOLATED_MODULES:
        if (root / f"{name}.py").exists():
            modules.append(name)
    return modules


def import_failures(root: Path, timeout: int = 180) -> list[str]:
    """Import each module alone, then all of them, in a fresh ``python -I``."""

    failures: list[str] = []
    modules = isolated_modules(root)
    if not modules:
        return failures
    preamble = f"import sys; sys.path.insert(0, {str(root)!r}); "
    commands = [(module, f"import {module}") for module in modules]
    commands.append(
        ("all modules", "; ".join(f"import {module}" for module in reversed(modules)))
    )
    for label, statement in commands:
        result = subprocess.run(
            [sys.executable, "-I", "-c", preamble + statement],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip().splitlines()
            failures.append(f"{label}: {detail[-1] if detail else 'import failed'}")
    return failures


# -- patching rule ------------------------------------------------------------


def patch_violations(root: Path) -> list[str]:
    problems: list[str] = []
    for path in sorted((root / "tests").glob("**/*.py")):
        for number, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if any(pattern.search(line) for pattern in PATCH_PATTERNS):
                relative = path.relative_to(root).as_posix()
                problems.append(
                    f"{relative}:{number} patches a toolpath_sim attribute; "
                    "patch the defining module (toolpath.gouges, toolpath.resample)"
                )
    return problems


# -- server placement ---------------------------------------------------------


def _assigned_names(tree: ast.Module) -> set[str]:
    names: set[str] = set()
    for node in tree.body:
        targets: Iterable[ast.AST] = ()
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
            targets = [node.target]
        for target in targets:
            if isinstance(target, ast.Name):
                names.add(target.id)
    return names


def _route_names(tree: ast.Module) -> list[str]:
    routes: list[str] = []
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            target = decorator.func if isinstance(decorator, ast.Call) else decorator
            if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
                if target.value.id == "app":
                    routes.append(node.name)
    return routes


def server_placement_problems(root: Path) -> list[str]:
    problems: list[str] = []
    tree = ast.parse((root / "server.py").read_text(encoding="utf-8"))
    assigned = _assigned_names(tree)
    for name in ("_GEN_SEMAPHORE", "_JOBS", "_JOBS_LOCK"):
        if name not in assigned:
            problems.append(f"server.py no longer defines {name}")
    routes = _route_names(tree)
    if len(routes) < 5:
        problems.append(f"server.py defines only {len(routes)} @app route(s)")
    for path in sorted((root / "server_support").glob("*.py")):
        support = ast.parse(path.read_text(encoding="utf-8"))
        relative = path.relative_to(root).as_posix()
        if _route_names(support):
            problems.append(f"{relative} defines an @app route; endpoints stay in server.py")
        for name in sorted(_assigned_names(support) & {"_GEN_SEMAPHORE", "_JOBS", "_JOBS_LOCK"}):
            problems.append(f"{relative} defines {name}; the job store stays in server.py")
    return problems


# -- tests --------------------------------------------------------------------


class FacadeTest(unittest.TestCase):
    def test_facade_defines_nothing_and_exports_the_inventory(self):
        self.assertEqual(facade_problems(ROOT, load_inventory()), [])

    def test_kinematics_keeps_its_public_names(self):
        self.assertEqual(kinematics_facade_problems(ROOT, load_inventory()), [])

    def test_a_facade_definition_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "toolpath").mkdir()
            (root / "toolpath" / "__init__.py").write_text("", encoding="utf-8")
            (root / "toolpath_sim.py").write_text(
                "def generate_synthetic_carve_path():\n    return None\n",
                encoding="utf-8",
            )
            problems = facade_problems(root, {"toolpath_sim": {"names": []}})
        self.assertTrue(any("defines FunctionDef" in item for item in problems), problems)


class IsolationTest(unittest.TestCase):
    def test_every_module_imports_alone(self):
        self.assertEqual(import_failures(ROOT), [])


class SizeBudgetTest(unittest.TestCase):
    def test_no_module_or_test_file_is_over_budget(self):
        self.assertEqual(size_violations(ROOT), [])

    def test_an_over_budget_file_is_named_with_its_line_count(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "toolpath").mkdir()
            (root / "tests").mkdir()
            (root / "heavy.py").write_text("x = 1\n" * (SOURCE_BUDGET + 1), encoding="utf-8")
            (root / "tests" / "test_heavy.py").write_text(
                "x = 1\n" * (TEST_BUDGET + 1), encoding="utf-8"
            )
            problems = size_violations(root)
        self.assertTrue(
            any("heavy.py" in item and f"{SOURCE_BUDGET + 1} lines" in item for item in problems),
            problems,
        )
        self.assertTrue(
            any("tests/test_heavy.py" in item for item in problems), problems
        )

    def test_exemptions_are_named_with_a_reason(self):
        for path, reason in EXEMPTIONS.items():
            self.assertTrue(reason.strip(), path)
            self.assertTrue((ROOT / path).exists(), path)


class PatchRuleTest(unittest.TestCase):
    def test_tests_patch_defining_modules(self):
        self.assertEqual(patch_violations(ROOT), [])

    def test_a_facade_patch_is_rejected(self):
        # The violating text is assembled at run time so this file does not trip
        # its own scanner (the fixture below is the only facade patch in tests/).
        facade = "toolpath" + "_sim"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "tests").mkdir()
            (root / "tests" / "test_facade_patch.py").write_text(
                "import unittest.mock\n"
                "from unittest.mock import patch\n"
                f"import {facade}\n"
                f"patch.object({facade}, 'GOUGE_CHUNK_POSES', 7)\n"
                f"patch('{facade}.RESAMPLE_CHUNK_SEGMENTS', 8)\n",
                encoding="utf-8",
            )
            problems = patch_violations(root)
        self.assertEqual(len(problems), 2, problems)
        self.assertIn("test_facade_patch.py:4", problems[0])
        self.assertIn("test_facade_patch.py:5", problems[1])


class ServerPlacementTest(unittest.TestCase):
    def test_guard_store_and_routes_stay_in_server(self):
        self.assertEqual(server_placement_problems(ROOT), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)

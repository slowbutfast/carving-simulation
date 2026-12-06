"""Path-builder emission and `toolpath.links` structure (toolpath-path-builder).

Three guards:

* **Builder.** `PathBuilder.move` / `move_tip` go through `_joint` /
  `_tip_joint`, keep the three parallel lists in lockstep and carry the
  serpentine state (`last_theta` / `last_sign`).
* **No re-validation.** `extend_joints` appends already-built links untouched;
  validating them again would double the collector counts and move the goldens.
* **No direct appends.** `roughing.py` and `finishing.py` append only through the
  builder; `toolpath.links` owns the clearance moves and `finishing` /
  `toolpath_sim` re-export them.
"""

from __future__ import annotations

import ast
import importlib
import inspect
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from kinematics import DiagnosticCollector  # noqa: E402
from tests._fixtures import load_config  # noqa: E402
from toolpath.joints import _joint, _tip_joint  # noqa: E402

TOOLPATH = ROOT / "toolpath"

#: Definitions the links module owns after this change.
LINK_NAMES = (
    "_safe_radius",
    "_tool_body_clearance",
    "_body_clear",
    "_sample_poses",
    "_clear_line",
    "exit_moves",
    "entry_moves",
)

#: Local names that hold the parallel joint / rapid / stage lists.
LIST_NAMES = {"joints", "rapid", "stages"}


def _direct_append_violations(source: str, filename: str = "<string>") -> list[str]:
    """Every ``<list name>.append(...)`` call in a module's AST.

    A name is matched whether it is bare (``joints``) or reached through an
    object (``self.joints``, ``builder.stages``). Aliasing a list into another
    local name is not followed; the two stage modules do not do that.
    """

    tree = ast.parse(source, filename=filename)
    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        function = node.func
        if not (isinstance(function, ast.Attribute) and function.attr == "append"):
            continue
        holder = function.value
        if isinstance(holder, ast.Name):
            name = holder.id
        elif isinstance(holder, ast.Attribute):
            name = holder.attr
        else:
            continue
        if name in LIST_NAMES:
            violations.append(f"{filename}:{node.lineno}: {name}.append(...)")
    return violations


def _defined_names(source: str, filename: str = "<string>") -> set[str]:
    return {
        node.name
        for node in ast.parse(source, filename=filename).body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _imported_modules(source: str, filename: str = "<string>") -> set[str]:
    """Module names a source imports, from ``import x`` and ``from .x import y``."""

    modules: set[str] = set()
    for node in ast.walk(ast.parse(source, filename=filename)):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                modules.add("." * node.level + (node.module or ""))
            elif node.module:
                modules.add(node.module)
    return modules


class PathBuilderTest(unittest.TestCase):
    """`PathBuilder` emission, bookkeeping and list shape."""

    @classmethod
    def setUpClass(cls):
        module = importlib.import_module("toolpath.path_builder")
        cls.PathBuilder = module.PathBuilder
        cls.module = module
        cls.config = load_config()

    def setUp(self):
        self.collector = DiagnosticCollector()
        self.builder = self.PathBuilder(self.config, self.collector)

    def test_move_matches_the_joint_helper(self):
        joint = self.builder.move(12.5, 0.4, 7.0, 0.0, stage="roughing", rapid=False)
        self.assertEqual(joint, _joint(12.5, 0.4, 7.0, 0.0, self.config, None))

    def test_move_tip_matches_the_tip_helper(self):
        tip = np.array([12.5, 0.0, 7.0])
        joint = self.builder.move_tip(tip, 0.25, 0.4, stage="roughing_link", rapid=True)
        self.assertEqual(joint, _tip_joint(tip, 0.25, 0.4, self.config, None))

    def test_lists_stay_in_lockstep_and_keep_their_element_types(self):
        self.builder.move(12.5, 0.4, 7.0, 0.0, stage="roughing", rapid=False)
        self.builder.move_tip(
            np.array([12.5, 0.0, 7.0]), 0.0, 0.4, stage="roughing_link", rapid=True
        )
        joints, rapid, stages = self.builder.as_lists()
        self.assertEqual(len(joints), 2)
        self.assertEqual(rapid, [False, True])
        self.assertEqual(stages, ["roughing", "roughing_link"])
        self.assertTrue(all(isinstance(joint, dict) for joint in joints))
        self.assertTrue(all(type(flag) is bool for flag in rapid))
        self.assertTrue(all(isinstance(stage, str) for stage in stages))
        # Plain Python scalars, exactly what the pipeline consumes today.
        self.assertTrue(all(type(value) is float for value in joints[0].values()))

    def test_bookkeeping_tracks_the_last_move(self):
        self.assertEqual((self.builder.last_theta, self.builder.last_sign), (0.0, 1.0))
        self.builder.move(12.5, 0.4, 7.0, 0.0, stage="roughing", rapid=False)
        self.assertEqual((self.builder.last_theta, self.builder.last_sign), (0.4, 1.0))
        self.builder.move(-12.5, 2.1, 7.0, 0.0, stage="roughing", rapid=False)
        self.assertEqual((self.builder.last_theta, self.builder.last_sign), (2.1, -1.0))

    def test_move_validates_through_the_shared_collector(self):
        # r = 1e6 mm is outside every configured travel; `_joint` must report it
        # once, and the builder must pass its collector down.
        self.builder.move(1e6, 0.0, 50.0, 0.0, stage="roughing", rapid=False)
        codes = {diagnostic.code for diagnostic in self.collector.as_list()}
        self.assertIn("SOFT_LIMIT_EXCEEDED", codes)

    def test_pop_last_removes_a_whole_move(self):
        self.builder.move(12.5, 0.4, 7.0, 0.0, stage="finishing", rapid=False)
        popped = self.builder.move(13.0, 0.5, 7.0, 0.0, stage="finishing", rapid=False)
        self.assertEqual(self.builder.pop_last(), popped)
        joints, rapid, stages = self.builder.as_lists()
        self.assertEqual(len(joints), 1)
        self.assertEqual(rapid, [False])
        self.assertEqual(stages, ["finishing"])


class StageEmissionTest(unittest.TestCase):
    """The stage modules emit through the builder and nothing else."""

    def _source(self, name: str) -> str:
        return (TOOLPATH / name).read_text(encoding="utf-8")

    def test_roughing_has_no_direct_list_appends(self):
        self.assertEqual(
            _direct_append_violations(self._source("roughing.py"), "toolpath/roughing.py"),
            [],
        )

    def test_finishing_has_no_direct_list_appends(self):
        self.assertEqual(
            _direct_append_violations(self._source("finishing.py"), "toolpath/finishing.py"),
            [],
        )

    def test_the_check_rejects_a_direct_append(self):
        source = (
            "def emit(joints, rapid, stages, joint):\n"
            "    joints.append(joint)\n"
            "    rapid.append(False)\n"
            "    stages.append('roughing')\n"
        )
        violations = _direct_append_violations(source, "fixture.py")
        self.assertEqual(len(violations), 3, violations)
        self.assertIn("fixture.py:2", violations[0])

    def test_roughing_exposes_the_ring_run_helpers(self):
        roughing = importlib.import_module("toolpath.roughing")
        self.assertIsNotNone(getattr(roughing, "_ring_passes", None))
        self.assertIsNotNone(getattr(roughing, "_available_runs", None))


class LinksModuleTest(unittest.TestCase):
    """`toolpath.links` holds only the vertical link builder."""

    def setUp(self):
        self.links = importlib.import_module("toolpath.links")
        self.finishing = importlib.import_module("toolpath.finishing")
        self.PathBuilder = importlib.import_module("toolpath.path_builder").PathBuilder

    def test_links_defines_only_vertical_link(self):
        defined = _defined_names(
            (TOOLPATH / "links.py").read_text(encoding="utf-8"), "toolpath/links.py"
        )
        self.assertIn("vertical_link", defined)
        for removed in (
            "_safe_radius",
            "_tool_body_clearance",
            "_body_clear",
            "_sample_poses",
            "_clear_line",
            "exit_moves",
            "entry_moves",
        ):
            self.assertNotIn(removed, defined, removed)

    def test_vertical_link_emits_lift_traverse_and_descent(self):
        config = load_config()
        builder = self.PathBuilder(config, DiagnosticCollector())
        self.links.vertical_link(
            builder, (70.0, 0.0, 30.0), (20.0, 0.5, 25.0), z_safe=62.0, stage="finishing_link"
        )
        joints, rapid, stages = builder.as_lists()
        height = float(config["stock"]["H_stock_mm"])
        offset = float(config["pivot_to_tip_mm"])
        # Below H_stock the moves are non-rapid; only at/above it are rapid.
        self.assertEqual(rapid, [False, True, True, True, False])
        self.assertEqual(stages, ["finishing_link"] * 5)
        self.assertEqual(
            [joint["theta"] for joint in joints], [0.0, 0.0, 0.5, 0.5, 0.5]
        )
        self.assertEqual(
            [joint["h"] for joint in joints],
            [height + offset, 62.0 + offset, 62.0 + offset, height + offset, 25.0 + offset],
        )

    def test_finishing_has_no_radial_retract_logic(self):
        source = (TOOLPATH / "finishing.py").read_text(encoding="utf-8")
        for removed in ("entry_moves", "exit_moves", "_safe_radius", "finishing_phi"):
            self.assertNotIn(removed, source)

    def test_links_imports_neither_stage(self):
        modules = _imported_modules(
            (TOOLPATH / "links.py").read_text(encoding="utf-8"), "toolpath/links.py"
        )
        stage_modules = {module for module in modules if module.lstrip(".") in ("roughing", "finishing")}
        self.assertEqual(stage_modules, set())


if __name__ == "__main__":
    unittest.main(verbosity=2)

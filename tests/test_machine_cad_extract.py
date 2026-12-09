"""OCP-gated tests for the offline CAD extractor.

Skipped when ``cadquery-ocp`` is not importable, so the normal runtime suite
does not require the dev-only CAD stack.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXTRACTOR = ROOT / "scripts" / "extract_machine.py"


def load_extractor():
    spec = importlib.util.spec_from_file_location("extract_machine", EXTRACTOR)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["extract_machine"] = module
    spec.loader.exec_module(module)
    return module


try:
    import OCP  # noqa: F401

    HAVE_OCP = True
except Exception:  # pragma: no cover - depends on the dev environment
    HAVE_OCP = False

try:  # noqa: E402
    from tests._tiers import ReleasesClassFixtures
except ImportError:  # direct `python tests/test_machine_cad_extract.py`
    from _tiers import ReleasesClassFixtures


@unittest.skipUnless(HAVE_OCP, "cadquery-ocp is not installed (dev-only)")
class TestExtraction(ReleasesClassFixtures, unittest.TestCase):
    _class_fixtures = ("module", "committed")

    @classmethod
    def setUpClass(cls):
        cls.module = load_extractor()
        cls.committed = json.loads(
            (ROOT / "machine_geometry.json").read_text(encoding="utf-8")
        )

    def test_extraction_is_deterministic(self):
        first = self.module.dumps(self.module.build_geometry(models_dir=None))
        second = self.module.dumps(self.module.build_geometry(models_dir=None))
        self.assertEqual(first, second)

    def test_committed_artifact_is_current(self):
        rebuilt = self.module.build_geometry(models_dir=None)
        committed = copy.deepcopy(self.committed)
        committed.pop("models", None)
        rebuilt.pop("models", None)
        self.assertEqual(json.dumps(rebuilt, sort_keys=True), json.dumps(committed, sort_keys=True))

    def test_glb_export_is_deterministic_within_the_budget(self):
        with tempfile.TemporaryDirectory() as first_dir, tempfile.TemporaryDirectory() as second_dir:
            a = self.module.build_geometry(models_dir=Path(first_dir))
            b = self.module.build_geometry(models_dir=Path(second_dir))
            self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
            for name in a["models"]:
                left = Path(first_dir) / f"{name}.glb"
                right = Path(second_dir) / f"{name}.glb"
                self.assertEqual(left.exists(), right.exists())
                if left.exists():
                    self.assertEqual(left.read_bytes(), right.read_bytes(), name)

    def test_unmatched_part_surfaces_as_unassigned(self):
        roles = json.loads((ROOT / "cad_part_roles.json").read_text(encoding="utf-8"))
        roles = copy.deepcopy(roles)
        roles["rules"] = [
            rule for rule in roles["rules"] if rule["prefix"] != "Platform_Ring"
        ]
        # The remaining rules must still assign everything else by prefix.
        occurrences = self.module.load_occurrences(ROOT / "assets" / "Wax+Face+Carver+v2.stp")
        by_link = self.module.assign_roles(occurrences, roles)
        unmatched = [name for name in by_link["unassigned"] if name.startswith("Platform_Ring")]
        self.assertTrue(unmatched, "a removed rule must surface its parts as unassigned")
        self.assertEqual(sum(len(names) for names in by_link.values()), 295)


class TestSwitchRoleRules(ReleasesClassFixtures, unittest.TestCase):
    """Rule-resolution tests that never need OCP."""

    _class_fixtures = ("module", "roles")

    @classmethod
    def setUpClass(cls):
        cls.module = load_extractor()
        cls.roles = json.loads((ROOT / "cad_part_roles.json").read_text(encoding="utf-8"))

    def test_no_generic_switch_prefix_rule(self):
        prefixes = [rule["prefix"] for rule in self.roles["rules"]]
        self.assertNotIn("Switch_SS-5GL", prefixes)

    def test_pinned_instance_rules_resolve_first(self):
        rules = self.roles["rules"]
        expected = {
            "Switch_SS-5GL:1": "z",
            "Switch_SS-5GL:2": "z",
            "Switch_SS-5GL:3": "orbit",
        }
        for name, link in expected.items():
            self.assertEqual(self.module._prefix_link(name, rules), link, name)
            first = next(r for r in rules if name.startswith(r["prefix"]))
            self.assertEqual(first["prefix"], name)

    def test_unpinned_switch_instance_is_unassigned_and_reported(self):
        occurrences = [
            {"name": name, "bbox_cad": [0, 0, 0, 1, 1, 1]}
            for name in ("Switch_SS-5GL:1", "Switch_SS-5GL:3", "Switch_SS-5GL:4")
        ]
        by_link = self.module.assign_roles(occurrences, self.roles)
        self.assertEqual(by_link["unassigned"], ["Switch_SS-5GL:4"])
        self.assertEqual(by_link["z"], ["Switch_SS-5GL:1"])
        self.assertEqual(by_link["orbit"], ["Switch_SS-5GL:3"])


class TestMountedPartsPlacement(ReleasesClassFixtures, unittest.TestCase):
    """Placement-invariant check on the committed GLB bounds (no OCP)."""

    _class_fixtures = ("placed", "link_of")
    MOVING = ("orbit", "z", "radial", "tilt")

    @classmethod
    def setUpClass(cls):
        import trimesh

        cls.placed = {}
        cls.link_of = {}
        for path in sorted((ROOT / "static" / "models").glob("*.glb")):
            scene = trimesh.load(path)
            for node in scene.graph.nodes_geometry:
                transform, geometry_name = scene.graph[node]
                mesh = scene.geometry[geometry_name].copy()
                mesh.apply_transform(transform)
                cls.placed[geometry_name] = mesh.bounds
                cls.link_of[geometry_name] = path.stem

    def test_switches_and_stops_sit_with_their_mounting_link(self):
        tolerance = 0.5
        tracked = [
            name
            for name in self.placed
            if name.startswith("Switch_") or "_Stop" in name
        ]
        self.assertTrue(any(n.startswith("Switch_SS-5GL") for n in tracked))
        for name in sorted(tracked):
            low, high = self.placed[name]
            mounts = set()
            for other, (other_low, other_high) in self.placed.items():
                if other == name or self.link_of[other] not in self.MOVING:
                    continue
                if all(
                    low[i] - tolerance <= other_high[i] and other_low[i] <= high[i] + tolerance
                    for i in range(3)
                ):
                    mounts.add(self.link_of[other])
            if mounts:
                self.assertIn(self.link_of[name], mounts, f"{name} overlaps {sorted(mounts)}")


if __name__ == "__main__":
    unittest.main(verbosity=2)

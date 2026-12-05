"""Top-anchored relief placement (`target_placement.place_target`).

The committed ``presets/demo_head.stl`` is a face-up bust whose XY footprint
bbox is centred on the origin and whose back is on z = 0. Placement turns it
into the target the generator carves for the *current* stock:

1. translate XY so ``axis_xy_mm`` lies on the orbit axis
2. fit-scale the footprint to the stock footprint (``fit_margin_mm``)
3. anchor the highest point at ``H_stock_mm - top_margin_mm``
4. slice and cap at ``z_floor = z_top - relief_depth_mm``

Meshes without a placement block (head_2, base_head) are returned unchanged.
"""

from __future__ import annotations

import json
import copy
import sys
import unittest
import unittest.mock
from pathlib import Path

import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import face_sculpt  # noqa: E402
import kinematics  # noqa: E402
import server  # noqa: E402
import target_placement  # noqa: E402
import toolpath_sim  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from server import app  # noqa: E402
from tests._tiers import ReleasesClassFixtures  # noqa: E402

from tests._fixtures import box_stock, legacy_cylinder_config  # noqa: E402

DEMO_STL = ROOT / "presets" / "demo_head.stl"
DEMO_SIDECAR = ROOT / "presets" / "demo_head.json"


def demo_head_config(**overrides):
    """The committed bust on a 100 x 120 x 56 box stock."""

    config = legacy_cylinder_config()
    target = dict(config.get("target_mesh") or {})
    target["path"] = "presets/demo_head.stl"
    config["target_mesh"] = target
    config["stock"] = box_stock()
    config = kinematics.load_config(config)
    for dotted, value in overrides.items():
        node = config
        parts = dotted.split(".")
        for part in parts[:-1]:
            node = node[part]
        node[parts[-1]] = value
    return config


def default_placement() -> dict:
    return json.loads(DEMO_SIDECAR.read_text(encoding="utf-8"))["placement"]


def load_demo() -> trimesh.Trimesh:
    return trimesh.load(DEMO_STL, force="mesh")


class TestTopAnchoredPlacement(unittest.TestCase):
    """The default block on the physical box, and how it follows stock edits."""

    @classmethod
    def setUpClass(cls):
        cls.mesh = load_demo()
        cls.placement = default_placement()

    def test_default_block_on_a_100x120x56_box(self):
        placed, report = target_placement.place_target(
            self.mesh, box_stock(), self.placement
        )
        self.assertAlmostEqual(report["scale"], 0.630, delta=0.005)
        self.assertAlmostEqual(report["z_top"], 55.5, places=6)
        self.assertAlmostEqual(report["z_floor"], 20.5, places=6)
        self.assertAlmostEqual(report["relief_depth_mm"], 35.0, places=9)
        self.assertEqual(report["axis_xy_mm"], [0.0, 0.0])
        for key in ("scale", "z_top", "z_floor", "axis_xy_mm", "footprint_mm",
                    "relief_depth_mm"):
            self.assertIn(key, report)
        self.assertTrue(placed.is_watertight)
        self.assertGreater(float(placed.volume), 0.0)
        self.assertAlmostEqual(float(placed.bounds[0][2]), 20.5, places=6)
        self.assertAlmostEqual(float(placed.bounds[1][2]), 55.5, places=6)
        self.assertLessEqual(float(np.abs(placed.vertices[:, 0]).max()), 48.5 + 1e-6)
        self.assertLessEqual(float(np.abs(placed.vertices[:, 1]).max()), 58.5 + 1e-6)

    def test_a_taller_stock_moves_the_z_values_not_the_scale(self):
        tall = box_stock(H_stock_mm=70.0)
        default_placed, default_report = target_placement.place_target(
            self.mesh, box_stock(), self.placement
        )
        placed, report = target_placement.place_target(
            self.mesh, tall, self.placement
        )
        self.assertAlmostEqual(report["z_top"], 69.5, places=6)
        self.assertAlmostEqual(report["z_floor"], 34.5, places=6)
        self.assertAlmostEqual(report["scale"], default_report["scale"], places=9)
        self.assertAlmostEqual(float(placed.bounds[1][2]), 69.5, places=6)
        self.assertAlmostEqual(float(placed.bounds[0][2]), 34.5, places=6)
        del default_placed

    def test_a_cylinder_fit_uses_the_radius(self):
        stock = {
            **box_stock(),
            "shape": "cylinder",
            "R_stock_mm": 40.0,
            "H_stock_mm": 120.0,
        }
        stock.pop("X_stock_mm")
        stock.pop("Y_stock_mm")
        placed, report = target_placement.place_target(
            self.mesh, stock, self.placement
        )
        radius = float(np.max(np.linalg.norm(self.mesh.vertices[:, :2], axis=1)))
        self.assertAlmostEqual(
            report["scale"], (40.0 - 1.5) / radius, delta=1e-6
        )
        radial = np.linalg.norm(placed.vertices[:, :2], axis=1)
        self.assertLessEqual(float(radial.max()), 40.0 - 1.5 + 1e-4)
        self.assertAlmostEqual(report["z_top"], 119.5, places=6)
        self.assertAlmostEqual(report["z_floor"], 84.5, places=6)

    def test_axis_offset_puts_that_point_on_the_axis(self):
        # A 20 x 10 x 10 block whose centre is at (10, 0): with axis_xy [10, 0]
        # it must land centred on the orbit axis, fitting a 100-wide stock at
        # s = 5 with no margin.
        block = trimesh.creation.box(extents=(20.0, 10.0, 10.0))
        block.apply_translation([10.0, 0.0, 5.0])
        placement = {
            "mode": "top_anchored",
            "relief_depth_mm": 5.0,
            "top_margin_mm": 0.5,
            "axis_xy_mm": [10.0, 0.0],
            "fit_margin_mm": 0.0,
        }
        placed, report = target_placement.place_target(
            block, box_stock(), placement
        )
        self.assertAlmostEqual(report["scale"], 5.0, places=6)
        self.assertAlmostEqual(float(placed.bounds[0][0]), -50.0, places=6)
        self.assertAlmostEqual(float(placed.bounds[1][0]), 50.0, places=6)
        self.assertAlmostEqual(report["axis_xy_mm"], [10.0, 0.0])

    def test_axis_offset_shrinks_the_scale_on_the_asymmetric_bust(self):
        _, centred = target_placement.place_target(
            self.mesh, box_stock(), self.placement
        )
        offset = dict(self.placement)
        offset["axis_xy_mm"] = [10.0, 0.0]
        _, shifted = target_placement.place_target(self.mesh, box_stock(), offset)
        self.assertLess(shifted["scale"], centred["scale"])

    def test_a_floor_below_the_plinth_is_rejected(self):
        placement = {**self.placement, "relief_depth_mm": 50.0}
        with self.assertRaises(target_placement.PlacementInvalid) as caught:
            target_placement.place_target(self.mesh, box_stock(), placement)
        self.assertIn("z_floor = 5.5 < z_plinth = 10", str(caught.exception))
        self.assertEqual(caught.exception.diagnostic.code, "PLACEMENT_INVALID")


class TestPlacementMergeAndUnplacedMeshes(unittest.TestCase):
    """`load_base_head` applies a placement block, keyed by sidecar + config."""

    def test_the_sidecar_block_is_applied(self):
        mesh = face_sculpt.load_base_head(demo_head_config())
        report = mesh.metadata.get("target_placement")
        self.assertIsNotNone(report)
        self.assertAlmostEqual(report["z_floor"], 20.5, places=6)
        self.assertAlmostEqual(report["scale"], 0.630, delta=0.005)

    def test_config_keys_override_the_sidecar_one_by_one(self):
        config = demo_head_config()
        config["target_mesh"]["placement"] = {"relief_depth_mm": 20.0}
        mesh = face_sculpt.load_base_head(config)
        report = mesh.metadata["target_placement"]
        # Only relief depth changed: z_top and the scale stay the sidecar's.
        self.assertAlmostEqual(report["z_floor"], 35.5, places=6)
        self.assertAlmostEqual(report["z_top"], 55.5, places=6)
        self.assertAlmostEqual(report["scale"], 0.630, delta=0.005)

        config = demo_head_config()
        config["target_mesh"]["placement"] = {"top_margin_mm": 5.0}
        mesh = face_sculpt.load_base_head(config)
        report = mesh.metadata["target_placement"]
        self.assertAlmostEqual(report["z_top"], 51.0, places=6)
        self.assertAlmostEqual(report["z_floor"], 16.0, places=6)

    def test_a_placement_override_can_disable_the_block(self):
        config = demo_head_config()
        config["target_mesh"]["placement"] = {"mode": "baked"}
        mesh = face_sculpt.load_base_head(config)
        self.assertIsNone(mesh.metadata.get("target_placement"))
        self.assertAlmostEqual(float(mesh.bounds[0][2]), 0.0, places=6)

    def test_head_2_is_returned_unchanged(self):
        mesh = face_sculpt.load_base_head(legacy_cylinder_config())
        raw = trimesh.load(ROOT / "presets" / "head_2.stl", force="mesh")
        np.testing.assert_array_equal(mesh.vertices, raw.vertices)
        self.assertIsNone(mesh.metadata.get("target_placement"))

    def test_base_head_is_returned_unchanged(self):
        mesh = face_sculpt.load_base_head(legacy_cylinder_config(target_mesh=None))
        raw = trimesh.load(ROOT / "presets" / "base_head.stl", force="mesh")
        np.testing.assert_array_equal(mesh.vertices, raw.vertices)
        self.assertIsNone(mesh.metadata.get("target_placement"))


class TestDemoHeadPlacementAPI(ReleasesClassFixtures, unittest.TestCase):
    """`mesh_path: demo_head.stl` reports the top-anchored placement.

    The trajectory generator is stubbed: what is under test is the placement
    report in `config.target_placement` and in the collision-log header.
    """

    _class_fixtures = ("client",)

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    @staticmethod
    def _box_config(**placement):
        config = legacy_cylinder_config()
        config["stock"] = box_stock()
        target = dict(config.get("target_mesh") or {})
        if placement:
            target["path"] = "presets/demo_head.stl"
            target["placement"] = placement
        config["target_mesh"] = target
        return config

    @staticmethod
    def _stub():
        return toolpath_sim.ToolpathResult(
            frames=[],
            diagnostics=[],
            preset="demo",
            collision_events=[],
            collision_log={
                "max_events_per_code": 200,
                "codes": {},
                "events": [],
            },
        )

    def _post(self, payload: dict, config: dict):
        stub = self._stub()
        with unittest.mock.patch.object(
            kinematics, "load_config", side_effect=lambda *a, **k: copy.deepcopy(config)
        ), unittest.mock.patch.object(
            toolpath_sim, "generate_synthetic_carve_path", return_value=stub
        ):
            return self.client.post("/api/sculpt-and-sim", json=payload)

    def test_presets_list_demo_head_with_the_face_up_label(self):
        response = self.client.get("/api/presets")
        self.assertEqual(response.status_code, 200)
        entry = next(
            preset
            for preset in response.json()["presets"]
            if preset["id"] == "demo_head"
        )
        self.assertEqual(entry["label"], "Demo Head (face-up)")

    def test_mesh_path_demo_head_reports_the_placement(self):
        response = self._post(
            {"preset": "demo", "mesh_path": "demo_head.stl"}, self._box_config()
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        placement = body["config"]["target_placement"]
        self.assertAlmostEqual(placement["scale"], 0.630, delta=0.005)
        self.assertAlmostEqual(placement["z_top"], 55.5, places=6)
        self.assertAlmostEqual(placement["z_floor"], 20.5, places=6)
        self.assertEqual(placement["axis_xy_mm"], [0.0, 0.0])
        self.assertEqual(body["collision_log"]["target_placement"], placement)

    def test_head_2_has_no_target_placement(self):
        response = self._post({"preset": "demo"}, legacy_cylinder_config())
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertNotIn("target_placement", body["config"])
        self.assertNotIn("target_placement", body["collision_log"])

    def test_floor_below_the_plinth_returns_422_placement_invalid(self):
        response = self._post(
            {"preset": "demo"},
            self._box_config(relief_depth_mm=50.0),
        )
        self.assertEqual(response.status_code, 422, response.text)
        detail = response.json()["detail"]
        self.assertEqual(detail["diagnostics"][0]["code"], "PLACEMENT_INVALID")
        self.assertIn(
            "z_floor = 5.5 < z_plinth = 10", detail["diagnostics"][0]["message"]
        )
        self.assertIsNone(detail["collision_log"])


class TestCollisionLogHeader(unittest.TestCase):
    """`_collision_log_header` carries the placement report when one exists."""

    def test_the_header_carries_the_report_when_present(self):
        from toolpath.collision_log import CollisionEventLog, _collision_log_header

        report = {
            "scale": 0.62965297,
            "z_top": 55.5,
            "z_floor": 20.5,
            "axis_xy_mm": [0.0, 0.0],
            "footprint_mm": [75.13, 113.43],
            "relief_depth_mm": 35.0,
        }
        header = _collision_log_header(CollisionEventLog(), "demo", 0, report)
        self.assertEqual(header["preset"], "demo")
        self.assertEqual(header["frames"], 0)
        self.assertEqual(header["target_placement"], report)

    def test_the_header_omits_the_report_when_absent(self):
        from toolpath.collision_log import CollisionEventLog, _collision_log_header

        header = _collision_log_header(CollisionEventLog(), "demo", 0)
        self.assertNotIn("target_placement", header)


if __name__ == "__main__":
    unittest.main(verbosity=2)

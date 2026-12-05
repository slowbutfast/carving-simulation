"""Facial sculpting and signed-distance tests (from test_carver_sim)."""

from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import face_sculpt  # noqa: E402
import kinematics  # noqa: E402
import target_placement  # noqa: E402
from tests._tiers import ReleasesClassFixtures  # noqa: E402

from tests._fixtures import box_stock, legacy_cylinder_config  # noqa: E402


class TestFacialSculpting(ReleasesClassFixtures, unittest.TestCase):
    _class_fixtures = ("base", "landmarks")

    @classmethod
    def setUpClass(cls):
        # Pinned to the analytic ellipsoid preset: `machine_config.json` points
        # `target_mesh.path` at the pre-normalized `head_2`, which has no
        # landmark sidecar (see TestHead2Target).
        cls.config = legacy_cylinder_config(target_mesh=None)
        cls.base = face_sculpt.load_base_head(cls.config)
        cls.landmarks = face_sculpt.load_landmarks(cls.config)

    def test_base_head_is_watertight_and_seated(self):
        mesh = self.base
        self.assertTrue(mesh.is_watertight)
        self.assertTrue(mesh.is_winding_consistent)
        self.assertGreater(mesh.volume, 0.0)
        z_plinth = self.config["stock"]["z_plinth_mm"]
        self.assertAlmostEqual(float(mesh.bounds[0][2]), z_plinth, delta=0.75)

    def test_landmarks_cover_all_facial_features(self):
        for name in ("nose", "brow", "cheeks", "jaw", "chin"):
            self.assertIn(name, self.landmarks)
            self.assertGreater(self.landmarks[name]["max_displacement_mm"], 0.0)

    def test_positive_sculpt_preserves_watertightness_and_bounds(self):
        params = {"nose": 1.0, "brow": 0.6, "cheeks": 0.4, "jaw": 0.3, "chin": 0.8}
        result = face_sculpt.apply_facial_modifications(self.base, params, self.config)
        self.assertEqual(result.diagnostics, [])
        mesh = result.mesh
        self.assertIsNotNone(mesh)
        self.assertTrue(mesh.is_watertight)
        self.assertTrue(mesh.is_winding_consistent)
        self.assertGreater(mesh.volume, 0.0)
        self.assertTrue(result.self_intersection_free)
        max_r = float(np.max(np.linalg.norm(mesh.vertices[:, :2], axis=1)))
        allowed_r = (
            self.config["stock"]["R_stock_mm"]
            - self.config["stock"]["finish_allowance_mm"]
        )
        self.assertLessEqual(max_r, allowed_r + 1e-6)
        self.assertGreaterEqual(float(mesh.bounds[0][2]), -1e-6)
        self.assertLessEqual(
            float(mesh.bounds[1][2]), self.config["stock"]["H_stock_mm"] + 1e-6
        )
        moved = np.linalg.norm(mesh.vertices - self.base.vertices, axis=1)
        self.assertGreater(float(np.max(moved)), 0.5)

    def test_sculpting_is_deterministic_and_preserves_topology(self):
        params = {"nose": 0.7, "chin": 0.5}
        a = face_sculpt.apply_facial_modifications(self.base, params, self.config)
        b = face_sculpt.apply_facial_modifications(self.base, params, self.config)
        np.testing.assert_allclose(a.mesh.vertices, b.mesh.vertices, atol=0.0)
        np.testing.assert_array_equal(a.mesh.faces, self.base.faces)

    def test_out_of_stock_deformation_reports_error(self):
        config = copy.deepcopy(self.config)
        config["stock"]["R_stock_mm"] = 24.0
        result = face_sculpt.apply_facial_modifications(
            self.base, {"nose": 1.0}, config
        )
        codes = {d.code for d in result.diagnostics}
        self.assertIn("STOCK_BOUNDS_EXCEEDED", codes)
        err = next(d for d in result.diagnostics if d.code == "STOCK_BOUNDS_EXCEEDED")
        self.assertEqual(err.severity, "error")
        self.assertEqual(err.axis, "r", "a cylinder names the radial axis")


class TestBoxStockContainment(unittest.TestCase):
    """Box stock: containment uses the faces, and the diagnostic names the axis.

    The stock here still carries the legacy ``R_stock_mm`` (40 mm), so a
    radius-based implementation would reject the (40, 55) vertex at radius 68.
    """

    @classmethod
    def setUpClass(cls):
        config = copy.deepcopy(legacy_cylinder_config())
        config["stock"] = {
            **config["stock"],
            "shape": "box",
            "X_stock_mm": 100.0,
            "Y_stock_mm": 120.0,
            "H_stock_mm": 56.0,
        }
        cls.config = kinematics.load_config(config)

    @staticmethod
    def _vertices(*points) -> trimesh.Trimesh:
        vertices = np.asarray(points, dtype=np.float64)
        return trimesh.Trimesh(
            vertices=vertices,
            faces=[[0, 1, 2]],
            process=False,
        )

    def test_a_vertex_past_the_x_face_names_the_x_axis(self):
        diagnostics = face_sculpt.stock_violations(
            self._vertices([49.0, 0.0, 30.0], [40.0, 55.0, 30.0]), self.config
        )
        self.assertEqual([d.axis for d in diagnostics], ["x"])
        self.assertEqual(diagnostics[0].code, "STOCK_BOUNDS_EXCEEDED")
        self.assertEqual(diagnostics[0].severity, "error")
        self.assertAlmostEqual(diagnostics[0].value, 49.0, places=9)

    def test_a_vertex_inside_both_faces_is_accepted(self):
        # radius 68 but |x| = 40 <= 48.5 and |y| = 55 <= 58.5.
        self.assertEqual(
            face_sculpt.stock_violations(
                self._vertices([40.0, 55.0, 30.0]), self.config
            ),
            [],
        )

    def test_a_vertex_past_the_y_face_names_the_y_axis(self):
        diagnostics = face_sculpt.stock_violations(
            self._vertices([0.0, 59.0, 30.0], [0.0, 30.0, 30.0]), self.config
        )
        self.assertEqual([d.axis for d in diagnostics], ["y"])

    def test_the_stock_top_is_still_reported_as_z(self):
        diagnostics = face_sculpt.stock_violations(
            self._vertices([0.0, 0.0, 30.0], [0.0, 0.0, 57.0]), self.config
        )
        self.assertEqual([d.axis for d in diagnostics], ["z"])

    def test_deformation_outside_the_box_reports_the_face_axis(self):
        config = copy.deepcopy(self.config)
        config["stock"]["X_stock_mm"] = 30.0
        config = kinematics.load_config(config)
        base = face_sculpt.build_base_head(config)
        result = face_sculpt.apply_facial_modifications(base, {}, config)
        exceeded = [
            d for d in result.diagnostics if d.code == "STOCK_BOUNDS_EXCEEDED"
        ]
        self.assertTrue(exceeded, [d.as_dict() for d in result.diagnostics])
        self.assertEqual(exceeded[0].axis, "x")
        self.assertFalse(result.ok)


class TestDemoHeadPlacementInSculpt(unittest.TestCase):
    """`load_base_head` places the bust before sculpting, and rejects a bad floor."""

    @staticmethod
    def _config(**placement):
        config = legacy_cylinder_config()
        target = dict(config.get("target_mesh") or {})
        target["path"] = "presets/demo_head.stl"
        if placement:
            target["placement"] = placement
        config["target_mesh"] = target
        config["stock"] = box_stock()
        return config

    def test_the_placed_mesh_is_inside_the_box_stock(self):
        config = self._config()
        mesh = face_sculpt.load_base_head(config)
        self.assertTrue(mesh.is_watertight)
        self.assertEqual(face_sculpt.stock_violations(mesh, config), [])
        result = face_sculpt.apply_facial_modifications(mesh, {}, config)
        self.assertTrue(result.ok, [d.as_dict() for d in result.diagnostics])

    def test_a_floor_below_the_plinth_raises_placement_invalid(self):
        config = self._config(relief_depth_mm=50.0)
        with self.assertRaises(target_placement.PlacementInvalid) as caught:
            face_sculpt.load_base_head(config)
        self.assertIn("z_floor = 5.5 < z_plinth = 10", str(caught.exception))


class TestSignedDistanceConvention(unittest.TestCase):
    """Locks trimesh's sign convention: POSITIVE inside, NEGATIVE outside.

    Inverting this was the root cause of the PATCH-10 `phi = 0` workaround, so it
    is asserted explicitly rather than assumed.
    """

    def test_signed_distance_is_positive_inside_watertight_mesh(self):
        sphere = trimesh.creation.icosphere(radius=10.0, subdivisions=3)
        self.assertTrue(sphere.is_watertight)
        inside = sphere.nearest.signed_distance([[0.0, 0.0, 0.0]])[0]
        outside = sphere.nearest.signed_distance([[30.0, 0.0, 0.0]])[0]
        self.assertGreater(inside, 0.0, "signed_distance is positive inside")
        self.assertLess(outside, 0.0, "signed_distance is negative outside")
        self.assertAlmostEqual(float(inside), 10.0, delta=0.2)
        self.assertAlmostEqual(float(outside), -20.0, delta=1e-6)
        # contains() agrees with the sign convention.
        self.assertTrue(bool(sphere.contains([[0.0, 0.0, 0.0]])[0]))
        self.assertFalse(bool(sphere.contains([[30.0, 0.0, 0.0]])[0]))

if __name__ == "__main__":
    unittest.main(verbosity=2)

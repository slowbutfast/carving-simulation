"""The committed head_2 target and its toolpath baseline (from test_carver_sim)."""

from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import face_sculpt  # noqa: E402
import toolpath_sim  # noqa: E402
from tests import _golden  # noqa: E402
from tests._tiers import ReleasesClassFixtures  # noqa: E402
from tests._tiers import heavy  # noqa: E402

from tests._fixtures import (  # noqa: E402
    GOLDEN_DIR,
    box_stock,
    legacy_cylinder_config,
    load_config,
)


def _demo_head_config():
    """The committed face-up bust placed on the 100 x 120 x 56 box stock."""

    config = legacy_cylinder_config()
    target = dict(config.get("target_mesh") or {})
    target["path"] = "presets/demo_head.stl"
    config["target_mesh"] = target
    config["stock"] = box_stock()
    return config


class TestHead2Target(ReleasesClassFixtures, unittest.TestCase):
    """The committed `presets/head_2.stl` default target mesh.

    `machine_config.json` points `target_mesh.path` at the pre-normalized head,
    so `load_base_head` / `POST /api/sculpt-and-sim` carve it by default.  The
    analytic ellipsoid classes above stay pinned to `target_mesh=None`.

    Geometry, landmark and slider checks need only the mesh, so this class never
    generates a toolpath; the heavy tier keeps the real `demo` baseline.
    """

    _class_fixtures = ("mesh", "landmarks")

    @classmethod
    def setUpClass(cls):
        cls.config = legacy_cylinder_config()
        cls.mesh = face_sculpt.load_base_head(cls.config)
        cls.landmarks = face_sculpt.load_landmarks(cls.config)

    # -- geometry ----------------------------------------------------------

    def test_configured_target_mesh_is_head_2(self):
        resolved = face_sculpt.resolve_mesh_path(self.config)
        self.assertEqual(resolved.name, "head_2.stl")
        self.assertEqual(resolved.parent.resolve(), (ROOT / "presets").resolve())
        self.assertNotEqual(
            resolved, face_sculpt.resolve_mesh_path(load_config(target_mesh=None))
        )

    def test_head_2_is_watertight_flat_seated_and_within_stock(self):
        mesh = self.mesh
        delta = 1e-3
        self.assertTrue(mesh.is_watertight)
        self.assertTrue(mesh.is_winding_consistent)
        self.assertGreater(float(mesh.volume), 0.0)
        z_plinth = float(self.config["stock"]["z_plinth_mm"])
        self.assertAlmostEqual(float(mesh.bounds[0][2]), z_plinth, delta=delta)
        max_r = float(np.max(np.linalg.norm(mesh.vertices[:, :2], axis=1)))
        self.assertLessEqual(max_r, 32.0 + delta)
        # The flat extruded base is a real face of the mesh, not a clipping
        # artefact: enough vertices sit exactly on the plinth datum.
        on_plinth = np.isclose(mesh.vertices[:, 2], z_plinth, atol=delta)
        self.assertGreaterEqual(int(np.count_nonzero(on_plinth)), 7)

    def test_sidecar_records_the_source_digest_and_transform(self):
        sidecar = json.loads(
            (ROOT / "presets" / "head_2.json").read_text(encoding="utf-8")
        )
        self.assertEqual(sidecar["mesh"], "head_2.stl")
        self.assertEqual(len(sidecar["source"]["sha256"]), 64)
        transform = sidecar["transform"]
        self.assertEqual(transform["rotation"], ["Z", "X", "Y"])
        self.assertAlmostEqual(transform["z_plinth_mm"], 10.0, places=9)
        self.assertAlmostEqual(transform["max_radius_mm"], 32.0, places=9)
        self.assertEqual(transform["neck_loop_edges"], 14)
        self.assertEqual(sorted(transform["ear_loop_edges"]), [6, 6])
        self.assertGreater(float(transform["scale"]), 0.0)
        self.assertEqual(len(transform["center_xy_mm"]), 2)
        self.assertTrue(sidecar["geometry"]["watertight"])
        credit = (ROOT / "presets" / "head_2_license.txt").read_text(encoding="utf-8")
        self.assertIn("CC-BY-4.0", credit)

    # -- mesh-keyed landmarks ---------------------------------------------

    def test_landmarks_are_keyed_to_the_active_mesh(self):
        self.assertIsNone(self.landmarks)
        self.assertFalse(face_sculpt.sliders_enabled(self.config))
        sidecar = face_sculpt.landmarks_path(self.config)
        self.assertEqual(sidecar.name, "head_2_landmarks.json")
        self.assertFalse(sidecar.exists())
        ellipsoid = load_config(target_mesh=None)
        self.assertTrue(face_sculpt.sliders_enabled(ellipsoid))
        self.assertEqual(
            face_sculpt.landmarks_path(ellipsoid).name, "base_head_landmarks.json"
        )
        for name in ("nose", "brow", "cheeks", "jaw", "chin"):
            self.assertIn(name, face_sculpt.load_landmarks(ellipsoid))

    def test_non_zero_sliders_emit_sculpt_sliders_ignored(self):
        result = face_sculpt.apply_facial_modifications(
            self.mesh, {"nose": 0.8}, self.config
        )
        self.assertEqual(result.max_displacement_mm, 0.0)
        self.assertTrue(result.ok, [d.as_dict() for d in result.diagnostics])
        np.testing.assert_array_equal(result.mesh.vertices, self.mesh.vertices)
        diag = next(
            d for d in result.diagnostics if d.code == "SCULPT_SLIDERS_IGNORED"
        )
        self.assertEqual(diag.severity, "info")
        self.assertIn("head_2", diag.message)
        # Zero sliders do not even warn.
        quiet = face_sculpt.apply_facial_modifications(self.mesh, {}, self.config)
        self.assertEqual(quiet.diagnostics, [])

    # -- early returns -----------------------------------------------------

    def test_early_return_paths_report_only_located_soft_limit_runs(self):
        config = copy.deepcopy(self.config)
        config["stock"]["H_stock_mm"] = 300.0
        block = trimesh.creation.box(extents=(30.0, 30.0, 40.0))
        block.apply_translation([0.0, 0.0, 30.0])
        result = toolpath_sim.generate_synthetic_carve_path(
            block, config, preset="demo"
        )
        self.assertEqual(result.frames, [])
        self.assertTrue(any(d.severity == "error" for d in result.diagnostics))
        # No trajectory exists, so the only events an early return can carry are
        # the located SOFT_LIMIT_EXCEEDED joint runs (verbose-generation-errors).
        self.assertTrue(result.collision_events)
        self.assertEqual(
            {event["code"] for event in result.collision_events},
            {"SOFT_LIMIT_EXCEEDED"},
        )
        for event in result.collision_events:
            self.assertIsNone(event["frame_range"])
            self.assertIn("joint_range", event)
            self.assertIn("stage", event)


class TestDemoHeadTarget(ReleasesClassFixtures, unittest.TestCase):
    """The committed `demo_head` bust: normalized preset + placed target."""

    _class_fixtures = ("config", "mesh", "landmarks")

    @classmethod
    def setUpClass(cls):
        cls.config = _demo_head_config()
        cls.mesh = face_sculpt.load_base_head(cls.config)
        cls.landmarks = face_sculpt.load_landmarks(cls.config)

    def test_committed_preset_is_valid_bounded_and_normalised(self):
        preset = trimesh.load(ROOT / "presets" / "demo_head.stl", force="mesh")
        self.assertTrue(preset.is_watertight)
        self.assertTrue(preset.is_winding_consistent)
        self.assertGreater(float(preset.volume), 0.0)
        self.assertLessEqual(len(preset.faces), 10_000)
        self.assertAlmostEqual(float(preset.bounds[0][2]), 0.0, delta=1e-6)
        centre = (preset.bounds[0][:2] + preset.bounds[1][:2]) / 2.0
        np.testing.assert_allclose(centre, [0.0, 0.0], atol=1e-6)

    def test_the_target_is_top_anchored_on_the_box(self):
        placed = self.mesh
        report = placed.metadata.get("target_placement")
        self.assertIsNotNone(report)
        self.assertAlmostEqual(report["z_top"], 55.5, places=6)
        self.assertAlmostEqual(report["z_floor"], 20.5, places=6)
        self.assertAlmostEqual(report["scale"], 0.630, delta=0.005)
        self.assertTrue(placed.is_watertight)
        self.assertGreater(float(placed.volume), 0.0)
        self.assertLessEqual(float(np.abs(placed.vertices[:, 0]).max()), 48.5 + 1e-6)
        self.assertLessEqual(float(np.abs(placed.vertices[:, 1]).max()), 58.5 + 1e-6)

    def test_sidecar_records_source_decimation_and_placement(self):
        sidecar = json.loads(
            (ROOT / "presets" / "demo_head.json").read_text(encoding="utf-8")
        )
        self.assertEqual(sidecar["mesh"], "demo_head.stl")
        self.assertEqual(len(sidecar["source"]["sha256"]), 64)
        self.assertEqual(sidecar["source"]["licence"], "unverified")
        self.assertLessEqual(sidecar["decimation"]["hausdorff_max_mm"], 0.3)
        self.assertEqual(sidecar["placement"]["mode"], "top_anchored")
        self.assertEqual(sidecar["placement"]["relief_depth_mm"], 35)

    def test_demo_head_has_no_landmarks_and_ignores_sliders(self):
        self.assertIsNone(self.landmarks)
        self.assertFalse(face_sculpt.sliders_enabled(self.config))
        result = face_sculpt.apply_facial_modifications(
            self.mesh, {"nose": 0.8}, self.config
        )
        self.assertEqual(result.max_displacement_mm, 0.0)
        self.assertTrue(result.ok, [d.as_dict() for d in result.diagnostics])
        np.testing.assert_array_equal(result.mesh.vertices, self.mesh.vertices)
        diag = next(
            d for d in result.diagnostics if d.code == "SCULPT_SLIDERS_IGNORED"
        )
        self.assertEqual(diag.severity, "info")
        self.assertIn("demo_head", diag.message)


@heavy
class TestHead2ToolpathBaseline(ReleasesClassFixtures, unittest.TestCase):
    """Heavy tier: the real head_2 `demo` baseline and its collision log."""

    _class_fixtures = ("mesh", "landmarks", "result")

    @classmethod
    def setUpClass(cls):
        cls.config = legacy_cylinder_config()
        cls.mesh = face_sculpt.load_base_head(cls.config)
        cls.landmarks = face_sculpt.load_landmarks(cls.config)
        cls.result = toolpath_sim.generate_synthetic_carve_path(
            cls.mesh, cls.config, preset="demo"
        )

    def test_output_matches_the_golden_digest(self):
        golden = json.loads((GOLDEN_DIR / "golden_head_2.json").read_text())
        _golden.assert_matches(_golden.digest_result(self.result), golden)

    def test_demo_baseline_keeps_its_expected_warnings(self):
        # Intended baseline of the committed mesh: zero errors, ~20.6% of surface
        # points require an unreachable pitch, and the blade buries ~12.7 mm in
        # the target.  This asserts the character of the baseline (it must not be
        # "fixed" to zero) rather than pinning float-exact values.
        result = self.result
        self.assertEqual(
            [d.as_dict() for d in result.diagnostics if d.severity == "error"], []
        )
        self.assertGreater(len(result.frames), 50_000)
        codes = {d.code: d for d in result.diagnostics}
        self.assertIn("UNREACHABLE_UNDERCUT_AREA", codes)
        unreachable = codes["UNREACHABLE_UNDERCUT_AREA"].value
        self.assertEqual(codes["UNREACHABLE_UNDERCUT_AREA"].severity, "warning")
        self.assertGreater(unreachable, 5.0)
        self.assertLess(unreachable, 50.0)
        allowance = float(self.config["stock"]["finish_allowance_mm"])
        self.assertIn("GOUGE", codes)
        self.assertEqual(codes["GOUGE"].severity, "warning")
        self.assertGreater(codes["GOUGE"].value, allowance)
        self.assertLess(codes["GOUGE"].value, 25.0)

    def test_the_sweep_is_emitted_but_logs_no_collision(self):
        self.assertIn("tilt_check", {frame["stage"] for frame in self.result.frames})
        self.assertEqual(
            [
                event
                for event in self.result.collision_events
                if event.get("stage") == "tilt_check"
            ],
            [],
            "the open-air sweep must not collide",
        )

    def test_collision_events_carry_frame_ranges_and_contact_geometry(self):
        events = self.result.collision_events
        self.assertTrue(events, "the demo baseline must log its warnings")
        self.assertEqual(self.result.collision_log["events"], events)
        self.assertEqual(
            set(self.result.collision_log["codes"]),
            {event["code"] for event in events},
        )
        for code, summary in self.result.collision_log["codes"].items():
            self.assertEqual(summary["runs"], sum(1 for e in events if e["code"] == code))
            self.assertIn("truncated", summary)
            self.assertIn("dropped", summary)

        gouges = [event for event in events if event["code"] == "GOUGE"]
        self.assertTrue(gouges)
        for event in gouges:
            self.assertEqual(
                set(event["joints"]), {"r_mm", "theta_deg", "h_mm", "phi_deg"}
            )
            self.assertEqual(
                set(event["pose"]), {"tip_xyz_wax", "tool_axis_wax"}
            )
            self.assertEqual(len(event["pose"]["tip_xyz_wax"]), 3)
            self.assertEqual(len(event["pose"]["tool_axis_wax"]), 3)
            self.assertEqual(len(event["frame_range"]), 2)
            self.assertGreaterEqual(event["frame_range"][1], event["frame_range"][0])
            self.assertEqual(len(event["deepest_sample_xyz_wax"]), 3)
            self.assertEqual(len(event["surface_point_xyz_wax"]), 3)
            self.assertGreater(event["excess_mm"], 0.0)
            self.assertGreater(event["depth_mm"], event["excess_mm"])
            self.assertIn(
                event["stage"],
                ("tilt_check", "finishing", "finishing_link", "roughing_link"),
            )
            # The reported surface point really is on the target surface and the
            # deepest sample really is buried below it.
            surface = float(
                self.mesh.nearest.signed_distance([event["surface_point_xyz_wax"]])[0]
            )
            self.assertAlmostEqual(surface, 0.0, delta=1e-3)
            buried = float(
                self.mesh.nearest.signed_distance([event["deepest_sample_xyz_wax"]])[0]
            )
            self.assertAlmostEqual(buried, event["depth_mm"], delta=1e-2)

        summary = next(
            event for event in events if event["code"] == "UNREACHABLE_UNDERCUT_AREA"
        )
        self.assertGreater(summary["count"], 0)
        self.assertLess(
            summary["z_range_mm"][0], summary["z_range_mm"][1] + 1e-9
        )
        self.assertLess(
            summary["theta_deg_range"][0], summary["theta_deg_range"][1] + 1e-9
        )
        self.assertEqual(len(summary["required_phi_deg_range"]), 2)
        self.assertEqual(
            summary["phi_limits_deg"],
            [float(v) for v in self.config["limits"]["phi_limits_deg"]],
        )

if __name__ == "__main__":
    unittest.main(verbosity=2)

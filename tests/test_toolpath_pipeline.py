"""Fixed-wrist toolpath, progress and memory tests."""

from __future__ import annotations

import json
import math
import os
import sys
import unittest
import unittest.mock
from pathlib import Path

import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import kinematics  # noqa: E402
import face_sculpt  # noqa: E402
import tool_model  # noqa: E402
import toolpath_sim  # noqa: E402
import toolpath  # noqa: E402
from tests import _golden  # noqa: E402
from tests._rss import RssSampler  # noqa: E402
from tests._tiers import ReleasesClassFixtures  # noqa: E402
from tests._tiers import heavy  # noqa: E402

import toolpath.collision_log  # noqa: E402
import toolpath.finishing  # noqa: E402
import toolpath.gouges  # noqa: E402
import toolpath.heightmap  # noqa: E402
import toolpath.resample  # noqa: E402
import toolpath.roughing  # noqa: E402
import toolpath.stock_model  # noqa: E402

from tests._fixtures import (  # noqa: E402
    GOLDEN_DIR,
    SLIDERS_DEMO,
    _demo_params,
    legacy_cylinder_config,
    load_config,
    short_stock_config,
    short_stock_target,
)

STAGES = {"roughing", "roughing_link", "finishing", "finishing_link"}
CUT_STAGES = ("roughing", "finishing")


class TestSyntheticToolpaths(ReleasesClassFixtures, unittest.TestCase):
    """The toolpath invariants on the 40 mm short-stock fixture (default tier)."""

    _class_fixtures = ("config", "mesh", "sculpt", "result", "progress")
    golden_name = "short_stock"

    @classmethod
    def setUpClass(cls):
        cls.config = short_stock_config()
        cls.mesh = short_stock_target(cls.config, SLIDERS_DEMO)
        cls.sculpt = cls.mesh
        cls.progress = []
        cls.result = toolpath_sim.generate_synthetic_carve_path(
            cls.sculpt,
            cls.config,
            preset="demo",
            on_progress=lambda phase, fraction, message: cls.progress.append(
                (phase, fraction, message)
            ),
        )

    def test_output_matches_the_golden_digest(self):
        golden = json.loads((GOLDEN_DIR / f"golden_{self.golden_name}.json").read_text())
        _golden.assert_matches(_golden.digest_result(self.result), golden)

    def test_frames_are_columnar_with_a_fixed_wrist(self):
        frames = self.result.frames
        self.assertGreater(len(frames), 200)
        required = {
            "t", "r", "theta", "h", "phi", "r_s", "theta_s", "z_s",
            "v_tip", "is_rapid", "tip_xyz_wax", "tool_axis_wax", "stage",
        }
        self.assertTrue(required.issubset(frames[0].keys()))
        for frame in frames:
            self.assertEqual(frame["phi"], 0.0)
            np.testing.assert_allclose(frame["tool_axis_wax"], [0.0, 0.0, -1.0], atol=1e-12)
        for prev, cur in zip(frames, frames[1:]):
            self.assertGreaterEqual(cur["t"], prev["t"] - 1e-12)
            self.assertGreaterEqual(cur["v_tip"], 0.0)

    def test_stage_vocabulary_and_vertical_links(self):
        stages = {frame["stage"] for frame in self.result.frames}
        self.assertTrue(stages.issubset(STAGES), stages)
        self.assertNotIn("tilt_check", stages)
        self.assertIn("roughing", stages)
        self.assertIn("finishing", stages)
        # Every link move is part of the vertical lift / traverse / descent whose
        # traverse and lift are rapid and whose descent is not.
        link = [
            frame
            for frame in self.result.frames
            if frame["stage"] in ("roughing_link", "finishing_link")
        ]
        self.assertTrue(link)
        self.assertTrue(any(frame["is_rapid"] for frame in link))
        self.assertTrue(any(not frame["is_rapid"] for frame in link))

    def test_rapids_are_at_the_safe_plane(self):
        height = float(self.config["stock"]["H_stock_mm"])
        frames = self.result.frames
        checked = 0
        for previous, frame in zip(frames, frames[1:]):
            if not frame["is_rapid"]:
                continue
            # Both endpoints of every rapid sit at or above the stock top; the
            # below-stock parts of a lift/descent are non-rapid (vertical_link).
            self.assertGreaterEqual(float(frame["z_s"]), height - 1e-6)
            self.assertGreaterEqual(float(previous["z_s"]), height - 1e-6)
            checked += 1
        self.assertGreater(checked, 10)

    def test_heated_blade_resampling_bound(self):
        tool = self.config["tool"]
        limit = 0.5 * (
            float(tool["blade_thickness_mm"]) + 2.0 * float(tool["melt_kerf_mm"])
        )
        frames = self.result.frames
        worst = 0.0
        for prev, cur in zip(frames, frames[1:]):
            if cur["is_rapid"]:
                continue
            a = tool_model.tool_pose(prev["tip_xyz_wax"], prev["theta"], prev["phi"], self.config)
            b = tool_model.tool_pose(cur["tip_xyz_wax"], cur["theta"], cur["phi"], self.config)
            corners_a = tool_model.heated_corners(a, self.config)
            corners_b = tool_model.heated_corners(b, self.config)
            worst = max(worst, float(np.max(np.linalg.norm(corners_b - corners_a, axis=1))))
        self.assertLessEqual(worst, limit + 1e-6)

    def test_cutting_feeds_are_slice(self):
        frames = self.result.frames
        lengths = {"slice": 0.0, "broadside": 0.0, "plunge": 0.0}
        for prev, cur in zip(frames, frames[1:]):
            if cur["is_rapid"] or cur["stage"] not in CUT_STAGES:
                continue
            direction = np.asarray(cur["tip_xyz_wax"]) - np.asarray(prev["tip_xyz_wax"])
            if float(np.linalg.norm(direction)) <= 1e-12:
                continue
            pose = tool_model.tool_pose(cur["tip_xyz_wax"], cur["theta"], cur["phi"], self.config)
            lengths[tool_model.feed_class(direction, pose, self.config)] += float(
                np.linalg.norm(direction)
            )
        total = sum(lengths.values())
        self.assertGreater(total, 0.0)
        self.assertGreaterEqual(lengths["slice"] / total, 0.90)

    def test_progress_callback_is_monotonic_within_the_weight_table(self):
        fractions = [fraction for _phase, fraction, _message in self.progress]
        self.assertGreater(len(fractions), 10)
        self.assertEqual(fractions, sorted(fractions), "progress regressed")
        self.assertGreaterEqual(fractions[0], 0.01)
        self.assertLessEqual(fractions[-1], 0.98)
        self.assertEqual(
            {phase for phase, _fraction, _message in self.progress},
            {"roughing", "finishing", "resample", "trajectory", "gouges", "feed_class"},
        )

    def test_success_path_diagnostics_have_no_context(self):
        for diagnostic in self.result.diagnostics:
            self.assertNotIn("context", diagnostic.as_dict())

    def test_gouge_detection_flags_tool_inside_target(self):
        centre = np.asarray(self.mesh.bounds, dtype=float).mean(axis=0)
        bad_tip = centre - np.array([4.0, 0.0, 0.0])
        pose = {
            "tip_xyz_wax": tuple(float(v) for v in bad_tip),
            "tool_axis_wax": (1.0, 0.0, 0.0),
            "theta": 0.0,
        }
        diagnostics = toolpath_sim.detect_gouges(self.mesh, [pose], self.config)
        self.assertTrue(any(d.code == "GOUGE" for d in diagnostics))

    def test_pole_and_slow_feed_diagnostics(self):
        codes = {d.code for d in self.result.diagnostics}
        self.assertIn("POLE_RESIDUAL", codes)
        self.assertIn("SLOW_FEED_NEAR_AXIS", codes)


@heavy
class TestSyntheticToolpathsFullTarget(TestSyntheticToolpaths):
    """Heavy tier: the same assertions on the full-size sculpted base head."""

    golden_name = "base_head"

    @classmethod
    def setUpClass(cls):
        if os.environ.get("RUN_HEAVY_TESTS") != "1":
            return
        cls.config = legacy_cylinder_config()
        cls.config["target_mesh"] = None
        cls.config = kinematics.load_config(cls.config)
        cls.mesh = face_sculpt.load_base_head(cls.config)
        cls.sculpt = face_sculpt.apply_facial_modifications(
            cls.mesh, SLIDERS_DEMO, cls.config
        ).mesh
        cls.progress = []
        cls.result = toolpath_sim.generate_synthetic_carve_path(
            cls.sculpt,
            cls.config,
            preset="demo",
            on_progress=lambda phase, fraction, message: cls.progress.append(
                (phase, fraction, message)
            ),
        )


class TestDefaultDemoTarget(ReleasesClassFixtures, unittest.TestCase):
    """Heavy tier: the committed default demo_head box target."""

    _class_fixtures = ("result",)

    @classmethod
    def setUpClass(cls):
        if os.environ.get("RUN_HEAVY_TESTS") != "1":
            return
        cls.config = load_config()
        cls.mesh = face_sculpt.load_base_head(cls.config)
        cls.result = toolpath_sim.generate_synthetic_carve_path(
            cls.mesh, cls.config, preset="demo"
        )

    @heavy
    def test_default_demo_has_zero_errors(self):
        errors = [d for d in self.result.diagnostics if d.severity == "error"]
        self.assertEqual(errors, [])
        self.assertGreater(len(self.result.frames), 10_000)
        self.assertLessEqual(len(self.result.frames), self.config["api"]["max_frames"])

    @heavy
    def test_gouge_depth_is_bounded(self):
        allowance = float(self.config["stock"]["finish_allowance_mm"])
        cell = float(self.config["toolpath"]["heightmap_cell_mm"])
        gouges = [d for d in self.result.diagnostics if d.code == "GOUGE"]
        for diagnostic in gouges:
            self.assertLessEqual(float(diagnostic.value), cell + allowance + 1e-6)


class TestProgressWeights(unittest.TestCase):
    WEIGHTS = (
        ("roughing", 0.01, 0.02),
        ("finishing", 0.02, 0.77),
        ("resample", 0.77, 0.90),
        ("trajectory", 0.90, 0.91),
        ("gouges", 0.91, 0.97),
        ("feed_class", 0.97, 0.98),
    )

    def _generate_with_stubbed_phases(self, on_progress, calls, *, error=False):
        config = load_config()
        joints = [
            {"r": 30.0, "theta": 0.0, "h": 100.0, "phi": 0.0},
            {"r": 30.0, "theta": 0.1, "h": 100.0, "phi": 0.0},
        ]
        frames = [
            {
                "t": 0.0, "r": 30.0, "theta": 0.0, "h": 100.0, "phi": 0.0,
                "r_s": 30.0, "theta_s": 0.0, "z_s": 100.0, "v_tip": 1.0,
                "is_rapid": False, "tip_xyz_wax": (30.0, 0.0, 100.0),
                "tool_axis_wax": (0.0, 0.0, -1.0),
            },
            {
                "t": 0.5, "r": 30.0, "theta": 0.1, "h": 100.0, "phi": 0.0,
                "r_s": 30.0, "theta_s": 0.1, "z_s": 100.0, "v_tip": 1.0,
                "is_rapid": False, "tip_xyz_wax": (30.0, 0.5, 100.0),
                "tool_axis_wax": (0.0, 0.0, -1.0),
            },
        ]

        def roughing(
            mesh, cfg, params, collector=None, on_progress=None,
            heightmap=None, stock_model=None,
        ):
            calls.append("roughing")
            on_progress(0.0, "Roughing")
            on_progress(1.0, "Roughing")
            return [dict(joint) for joint in joints], [False, False], ["roughing"] * 2, 0.1

        def finishing(
            mesh, cfg, params, diagnostics, theta_start=0.0,
            unreachable_samples=None, on_progress=None, heightmap=None,
            stock_model=None,
        ):
            calls.append("finishing")
            if error:
                diagnostics.add(
                    "SOFT_LIMIT_EXCEEDED", "error",
                    "radial joint r=300.000 mm outside [-51.0, 135.0] mm",
                    axis="r", value=300.0,
                )
            for fraction in (0.0, 0.5, 1.0):
                on_progress(fraction, "Finishing")
            return [], [], [], 0, 0.0

        def resample(path, rapid, stages, cfg, max_frames=None, on_progress=None):
            calls.append("resample")
            on_progress(0.0, "Resampling")
            on_progress(1.0, "Resampling")
            return [dict(joint) for joint in path], list(rapid), list(stages)

        def trajectory(path, rapid, cfg, stages=None):
            calls.append("trajectory")
            return [dict(frame) for frame in frames], []

        def gouges(mesh, path, stages, cfg, on_progress=None):
            calls.append("gouges")
            on_progress(0.0, "Gouge check")
            on_progress(1.0, "Gouge check")
            return toolpath_sim.GougeReport()

        def feed_class(direction, pose, cfg):
            calls.append("feed_class")
            return "slice"

        with unittest.mock.patch.multiple(
            toolpath.roughing, build_roughing=roughing
        ), unittest.mock.patch.multiple(
            toolpath.finishing, build_finishing=finishing
        ), unittest.mock.patch.multiple(
            toolpath.resample, resample_path=resample
        ), unittest.mock.patch.multiple(
            toolpath.gouges, detect_gouges_detailed=gouges
        ), unittest.mock.patch.multiple(
            toolpath.collision_log, soft_limit_runs=lambda path, cfg: []
        ), unittest.mock.patch.multiple(
            kinematics, build_trajectory=trajectory
        ), unittest.mock.patch.multiple(
            tool_model,
            tool_pose=lambda *args, **kwargs: object(),
            feed_class=feed_class,
        ):
            return toolpath_sim.generate_synthetic_carve_path(
                trimesh.creation.box(extents=(1.0, 1.0, 1.0)),
                config,
                preset="demo",
                on_progress=on_progress,
            )

    def test_local_fractions_map_through_the_measured_weight_table(self):
        seen = []
        calls = []
        self._generate_with_stubbed_phases(
            lambda phase, fraction, message: seen.append((phase, fraction, message)),
            calls,
        )
        self.assertEqual(calls, [name for name, _low, _high in self.WEIGHTS])
        per_phase = {}
        for phase, fraction, _message in seen:
            per_phase.setdefault(phase, []).append(fraction)
        for phase, low, high in self.WEIGHTS:
            with self.subTest(phase=phase):
                self.assertAlmostEqual(per_phase[phase][0], low, places=9)
                self.assertAlmostEqual(per_phase[phase][-1], high, places=9)
        self.assertEqual(len(seen), 13)

    def test_collector_errors_return_early_without_regressing(self):
        seen = []
        calls = []
        result = self._generate_with_stubbed_phases(
            lambda phase, fraction, _message: seen.append((phase, fraction)),
            calls, error=True,
        )
        self.assertEqual(result.frames, [])
        self.assertIn("SOFT_LIMIT_EXCEEDED", {d.code for d in result.diagnostics})
        self.assertEqual(calls, ["roughing", "finishing"])
        fractions = [fraction for _phase, fraction in seen]
        self.assertEqual(fractions, sorted(fractions))

    def test_zero_iteration_phases_still_emit_start_and_end(self):
        config = load_config()
        seen = []
        self.assertEqual(
            toolpath_sim.resample_path(
                [], [], [], config, on_progress=lambda fraction, message: seen.append(fraction)
            ),
            ([], [], []),
        )
        self.assertEqual(seen, [0.0, 1.0])
        seen.clear()
        report = toolpath_sim.detect_gouges_detailed(
            trimesh.creation.box(extents=(1.0, 1.0, 1.0)),
            [], [], config,
            on_progress=lambda fraction, message: seen.append(fraction),
        )
        self.assertEqual(seen, [0.0, 1.0])
        self.assertEqual(report.diagnostics, [])

    def test_job_cancelled_from_a_callback_aborts_the_generation(self):
        self.assertTrue(issubclass(toolpath_sim.JobCancelled, RuntimeError))
        seen = []
        calls = []

        def on_progress(phase, fraction, message):
            seen.append(phase)
            if phase == "finishing":
                raise toolpath_sim.JobCancelled("cancelled by DELETE")

        with self.assertRaises(toolpath_sim.JobCancelled):
            self._generate_with_stubbed_phases(on_progress, calls)
        self.assertNotIn("resample", seen)


class TestSoftLimitDiagnostics(ReleasesClassFixtures, unittest.TestCase):
    _class_fixtures = ("config", "mesh", "result", "joints", "stages")
    H_LIMIT_LOW_MM = 120.0

    @classmethod
    def setUpClass(cls):
        cls.config = short_stock_config(
            **{"limits.h_limits_mm": [cls.H_LIMIT_LOW_MM, 231.0]}
        )
        cls.mesh = short_stock_target(cls.config, SLIDERS_DEMO)
        captured = []
        original = toolpath.collision_log.soft_limit_joint_runs

        def spy(joints, stages, config):
            captured.append((joints, stages))
            return original(joints, stages, config)

        with unittest.mock.patch.object(
            toolpath.collision_log, "soft_limit_joint_runs", side_effect=spy
        ):
            cls.result = toolpath_sim.generate_synthetic_carve_path(
                cls.mesh, cls.config, preset="demo"
            )
        cls.joints, cls.stages = captured[0]

    def test_generation_returns_no_frames_and_one_diagnostic_per_axis(self):
        self.assertEqual(self.result.frames, [])
        soft = [d for d in self.result.diagnostics if d.code == "SOFT_LIMIT_EXCEEDED"]
        self.assertEqual([d.axis for d in soft], ["h"])

    def test_the_diagnostic_names_the_stage_and_the_worst_pose(self):
        diagnostic = next(
            d for d in self.result.diagnostics if d.code == "SOFT_LIMIT_EXCEEDED"
        )
        context = diagnostic.as_dict()["context"]
        self.assertIn(context["stage"], set(self.stages))
        self.assertGreater(context["worst"]["overshoot"], 0.0)
        self.assertIn(context["stage"], diagnostic.message)

    def test_the_post_pass_agrees_with_validate_joints(self):
        expected = sum(
            1
            for joint in self.joints
            if any(
                diag.axis == "h"
                for diag in kinematics.validate_joints(
                    joint["r"], joint["theta"], joint["h"], joint["phi"], self.config
                )
            )
        )
        self.assertGreater(expected, 0)
        diagnostic = next(
            d for d in self.result.diagnostics if d.code == "SOFT_LIMIT_EXCEEDED"
        )
        self.assertEqual(diagnostic.count, expected)


@heavy
class TestFinishingMemoryBudget(ReleasesClassFixtures, unittest.TestCase):
    BUDGET_MB = 512.0

    def test_finishing_peak_rss_stays_inside_the_budget(self):
        config = legacy_cylinder_config()
        config["target_mesh"] = None
        config = kinematics.load_config(config)
        base = face_sculpt.load_base_head(config)
        sculpt = face_sculpt.apply_facial_modifications(base, SLIDERS_DEMO, config).mesh
        params = _demo_params(config)
        collector = kinematics.DiagnosticCollector()
        z_floor = toolpath.heightmap.relief_floor(config)
        hm = toolpath.heightmap.build(sculpt, config, z_floor)
        model = toolpath.stock_model.build(config, hm)
        rough = toolpath_sim.build_roughing(
            sculpt, config, params, collector, heightmap=hm, stock_model=model
        )
        with RssSampler() as meter:
            toolpath_sim.build_finishing(
                sculpt,
                config,
                params,
                collector,
                rough[3],
                [],
                heightmap=hm,
                stock_model=model,
            )
        self.assertLessEqual(
            meter.peak_mb,
            self.BUDGET_MB,
            f"finishing peaked at {meter.peak_mb:.0f} MiB",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)

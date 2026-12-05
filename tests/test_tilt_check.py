"""The opening tilt-check sweep (tilt-check-sweep).

The sweep holds one joint pose and steps the wrist pitch through its full
travel, so the rig (and, with hardware, the servo) shows tilt within the first
seconds of a path. These tests pin the phi schedule, the held joints, the travel
limits and the clearance from the stock.
"""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import kinematics  # noqa: E402
import tool_model  # noqa: E402
import toolpath.gouges  # noqa: E402
import toolpath.tilt_check  # noqa: E402
from toolpath.path_builder import PathBuilder  # noqa: E402
from tests._fixtures import legacy_cylinder_config, short_stock_config  # noqa: E402

TOLERANCE = 1e-9


def _phi_limits(config):
    lo, hi = (math.radians(float(value)) for value in config["limits"]["phi_limits_deg"])
    return lo, hi


def _sweep_poses(joints, config):
    """Tool poses of the sweep joints, via the same FK the pipeline uses."""

    poses = []
    for joint in joints:
        frame = kinematics.forward_kinematics(
            joint["r"], joint["theta"], joint["h"], joint["phi"], config
        )
        poses.append(
            tool_model.tool_pose(
                frame.tip_xyz_wax, joint["theta"], joint["phi"], config
            )
        )
    return poses


def _stock_cylinder(config):
    stock = config["stock"]
    height = float(stock["H_stock_mm"])
    cylinder = trimesh.creation.cylinder(
        radius=float(stock["R_stock_mm"]), height=height, sections=96
    )
    cylinder.apply_translation([0.0, 0.0, height / 2.0])
    return cylinder


class TestPhiSchedule(unittest.TestCase):
    """`tilt_check.phi_schedule` is 0 -> phi_lo -> phi_hi -> 0, in bounded steps."""

    def test_starts_and_ends_at_zero_and_reaches_both_limits_exactly(self):
        lo, hi = math.radians(-60.0), math.radians(75.0)
        schedule = toolpath.tilt_check.phi_schedule(lo, hi, math.radians(5.0))
        self.assertEqual(schedule[0], 0.0)
        self.assertEqual(schedule[-1], 0.0)
        self.assertTrue(any(abs(value - lo) <= TOLERANCE for value in schedule))
        self.assertTrue(any(abs(value - hi) <= TOLERANCE for value in schedule))
        self.assertTrue(all(lo - TOLERANCE <= value <= hi + TOLERANCE for value in schedule))

    def test_no_step_exceeds_the_configured_increment_and_none_repeats(self):
        lo, hi = math.radians(-60.0), math.radians(75.0)
        step = math.radians(5.0)
        schedule = toolpath.tilt_check.phi_schedule(lo, hi, step)
        steps = [second - first for first, second in zip(schedule, schedule[1:])]
        self.assertTrue(steps)
        self.assertTrue(all(abs(value) <= step + 1e-12 for value in steps), steps)
        self.assertTrue(all(abs(value) > 1e-12 for value in steps), "duplicate phi point")

    def test_a_limit_between_steps_is_still_included_exactly(self):
        step = math.radians(5.0)
        schedule = toolpath.tilt_check.phi_schedule(
            math.radians(-7.0), math.radians(11.0), step
        )
        self.assertIn(math.radians(11.0), schedule)
        self.assertIn(math.radians(-7.0), schedule)
        steps = [second - first for first, second in zip(schedule, schedule[1:])]
        self.assertTrue(all(abs(value) <= step + 1e-12 for value in steps), steps)


class TestBuildTiltCheck(unittest.TestCase):
    """`build_tilt_check` emits a validated, non-rapid sweep of held joints."""

    @classmethod
    def setUpClass(cls):
        cls.config = legacy_cylinder_config()
        cls.collector = kinematics.DiagnosticCollector()
        cls.builder = toolpath.tilt_check.build_tilt_check(cls.config, cls.collector)
        cls.joints, cls.rapid, cls.stages = cls.builder.as_lists()

    def test_every_move_is_a_non_rapid_tilt_check(self):
        self.assertGreater(len(self.joints), 20)
        self.assertEqual(set(self.stages), {"tilt_check"})
        self.assertFalse(any(self.rapid))
        self.assertIsInstance(self.builder, PathBuilder)

    def test_the_sweep_holds_r_theta_and_h(self):
        for key in ("r", "theta", "h"):
            values = {joint[key] for joint in self.joints}
            self.assertEqual(len(values), 1, f"{key} changed during the sweep: {values}")
        self.assertEqual({joint["theta"] for joint in self.joints}, {0.0})

    def test_the_sweep_pose_is_the_documented_joint(self):
        joint = self.joints[0]
        stock = self.config["stock"]
        expected_rs = (
            float(stock["R_stock_mm"])
            + float(stock["retract_clearance_mm"])
            + float(tool_model.radial_support_extent(0.0, self.config))
        )
        expected_zs = float(stock["H_stock_mm"]) + float(stock["retract_clearance_mm"])
        pivot = float(self.config["pivot_to_tip_mm"])
        self.assertAlmostEqual(joint["r"], expected_rs, places=12)
        self.assertAlmostEqual(joint["h"], expected_zs + pivot, places=12)
        # The committed configuration's sweep pose (research.md, verified facts).
        self.assertAlmostEqual(joint["r"], 48.5, places=9)
        self.assertAlmostEqual(joint["h"], 186.0, places=9)

    def test_the_sweep_covers_the_full_phi_range(self):
        phis = [joint["phi"] for joint in self.joints]
        lo, hi = _phi_limits(self.config)
        self.assertEqual(phis[0], 0.0)
        self.assertEqual(phis[-1], 0.0)
        self.assertAlmostEqual(min(phis), lo, places=12)
        self.assertAlmostEqual(max(phis), hi, places=12)
        step = math.radians(
            float(self.config["toolpath"].get("tilt_check_step_deg", 5.0))
        )
        steps = [second - first for first, second in zip(phis, phis[1:])]
        self.assertTrue(all(abs(value) <= step + 1e-12 for value in steps), steps)

    def test_every_joint_passes_validate_joints(self):
        for joint in self.joints:
            self.assertEqual(
                kinematics.validate_joints(
                    joint["r"], joint["theta"], joint["h"], joint["phi"], self.config
                ),
                [],
                joint,
            )
        self.assertEqual(self.collector.as_list(), [])

    def test_move_joint_validates_the_raw_joint(self):
        collector = kinematics.DiagnosticCollector()
        builder = PathBuilder(self.config, collector)
        raw = {"r": 1e6, "theta": 0.0, "h": 106.0, "phi": 0.0}
        appended = builder.move_joint(raw, stage="tilt_check", rapid=False)
        self.assertEqual(appended, raw)
        self.assertEqual(builder.as_lists()[0], [raw])
        self.assertEqual(builder.as_lists()[1], [False])
        self.assertEqual(builder.as_lists()[2], ["tilt_check"])
        codes = {diagnostic.code for diagnostic in collector.as_list()}
        self.assertIn("SOFT_LIMIT_EXCEEDED", codes)


class TestSweepStaysClearOfTheStock(unittest.TestCase):
    """No sweep pose touches the initial stock cylinder (spec scenario)."""

    def _assert_clear(self, config):
        builder = toolpath.tilt_check.build_tilt_check(config)
        joints, _rapid, _stages = builder.as_lists()
        stock = config["stock"]
        radius = float(stock["R_stock_mm"])
        height = float(stock["H_stock_mm"])
        clearance = float(stock["retract_clearance_mm"])

        poses = _sweep_poses(joints, config)
        self.assertFalse(
            tool_model.body_penetrates(_stock_cylinder(config), poses, config).any(),
            "an unheated body sample is inside the stock cylinder",
        )

        for pose, joint in zip(poses, joints):
            samples = toolpath.gouges._heated_gouge_samples(pose, config)
            radial = np.hypot(samples[:, 0], samples[:, 1])
            inside = (
                (radial <= radius)
                & (samples[:, 2] >= 0.0)
                & (samples[:, 2] <= height)
            )
            self.assertFalse(
                bool(inside.any()),
                f"heated sample inside the stock at phi={math.degrees(joint['phi']):.3f}",
            )
            self.assertGreaterEqual(
                float(pose.tip_xyz[2]), height + clearance - 1e-9, joint
            )

    def test_the_default_target_sweep_clears_the_stock(self):
        self._assert_clear(legacy_cylinder_config())

    def test_the_short_stock_sweep_clears_the_stock(self):
        self._assert_clear(short_stock_config())


if __name__ == "__main__":
    unittest.main(verbosity=2)

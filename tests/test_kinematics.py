"""Fixed-wrist 3-DOF kinematics, limits and timing tests."""

from __future__ import annotations

import copy
import json
import math
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import kinematics  # noqa: E402
import tool_model  # noqa: E402
import toolpath_sim  # noqa: E402

from tests._fixtures import legacy_cylinder_config, load_config  # noqa: E402


HW_FIXTURE = ROOT / "tests" / "fixtures" / "hardware_poses.json"


def fk_frame(r, theta, h, config):
    """Build the flat frame dict consumed by the timing helpers."""

    fk = kinematics.forward_kinematics(r, theta, h, config)
    return {
        "r": r,
        "theta": theta,
        "h": h,
        "phi": 0.0,
        "r_s": fk.r_s,
        "theta_s": fk.theta_s,
        "z_s": fk.z_s,
        "tip_xyz_wax": fk.tip_xyz_wax,
        "tool_axis_wax": fk.tool_axis_wax,
    }


class TestFixedWristForwardKinematics(unittest.TestCase):
    def setUp(self):
        self.config = legacy_cylinder_config()
        self.x = self.config["arm_radial_offset_mm"]
        self.h2 = self.config["arm_to_pivot_z_mm"]
        self.p = self.config["pivot_to_tip_mm"]

    def test_config_declares_datums_tool_and_limits(self):
        self.assertAlmostEqual(self.p, 60.0, delta=0.05)
        self.assertAlmostEqual(self.x, 0.0, delta=0.05)
        self.assertAlmostEqual(self.h2, 0.0, delta=0.05)
        self.assertEqual(self.config["stock"]["R_stock_mm"], 40.0)
        self.assertEqual(self.config["stock"]["H_stock_mm"], 120.0)
        self.assertEqual(self.config["singularity"]["r_s_min_mm"], 2.0)
        self.assertLessEqual(self.config["v_max"]["theta_rad_s"], 1.0)
        self.assertNotIn("phi_limits_deg", self.config["limits"])
        self.assertNotIn("phi_deg_s", self.config["v_max"])

    def test_cad_reference_pose_reproduces_the_cad_reference_point(self):
        pose = self.config["cad_reference_pose"]
        fk = kinematics.forward_kinematics(
            float(pose["r"]),
            math.radians(float(pose["theta_deg"])),
            float(pose["h"]),
            self.config,
        )
        np.testing.assert_allclose(fk.tip_xyz_wax, [0.0, 0.0, 91.0], atol=0.05)
        np.testing.assert_allclose(fk.tool_axis_wax, [0.0, 0.0, -1.0], atol=1e-12)

    def test_forward_kinematics_algebra(self):
        fk = kinematics.forward_kinematics(30.0, 0.0, 80.0, self.config)
        self.assertAlmostEqual(fk.theta_s, 0.0, places=12)
        self.assertAlmostEqual(fk.r_s, 30.0 - self.x, places=12)
        self.assertAlmostEqual(fk.z_s, 80.0 - self.p - self.h2, places=12)
        np.testing.assert_allclose(fk.tip_xyz_wax, [fk.r_s, 0.0, fk.z_s], atol=1e-12)

        fk = kinematics.forward_kinematics(-20.0, math.pi / 2.0, 90.0, self.config)
        self.assertAlmostEqual(fk.r_s, -20.0 - self.x, places=12)
        np.testing.assert_allclose(
            fk.tip_xyz_wax, [0.0, -20.0 - self.x, fk.z_s], atol=1e-12
        )
        np.testing.assert_allclose(fk.tool_axis_wax, [0.0, 0.0, -1.0], atol=1e-12)

    def test_frames_carry_phi_zero(self):
        frames, _ = kinematics.build_trajectory(
            [{"r": 10.0, "theta": 0.0, "h": 100.0, "phi": 0.0}], [False], self.config
        )
        self.assertEqual(frames[0]["phi"], 0.0)

    def test_numpy_trig_matches_libm_on_this_machine(self):
        angles = np.random.default_rng(14).uniform(-9.0, 9.0, 50_000)
        for name in ("sin", "cos"):
            numpy_values = getattr(np, name)(angles)
            libm_values = np.array([getattr(math, name)(a) for a in angles])
            self.assertTrue(
                np.array_equal(
                    np.ascontiguousarray(numpy_values).view(np.int64),
                    np.ascontiguousarray(libm_values).view(np.int64),
                ),
                name,
            )


class TestInverseKinematicsAndLimits(unittest.TestCase):
    def setUp(self):
        self.config = load_config()

    def test_round_trip(self):
        theta = 0.5
        r, h = 64.0, 96.0
        fk = kinematics.forward_kinematics(r, theta, h, self.config)
        ik = kinematics.inverse_kinematics((fk.r_s, fk.theta_s, fk.z_s), self.config)
        self.assertTrue(ik.ok, ik.diagnostics)
        self.assertEqual(ik.phi, 0.0)
        rt = kinematics.forward_kinematics(ik.r, ik.theta, ik.h, self.config)
        self.assertAlmostEqual(rt.r_s, fk.r_s, places=9)
        self.assertAlmostEqual(rt.theta_s, fk.theta_s, places=9)
        self.assertAlmostEqual(rt.z_s, fk.z_s, places=9)

    def test_out_of_bounds_joint_target_rejected(self):
        ik = kinematics.inverse_kinematics((200.0, 0.0, 40.0), self.config)
        self.assertFalse(ik.ok)
        err = next(d for d in ik.diagnostics if d.code == "SOFT_LIMIT_EXCEEDED")
        self.assertEqual(err.axis, "r")

    def test_height_limit_is_enforced(self):
        ik = kinematics.inverse_kinematics((10.0, 0.0, 400.0), self.config)
        self.assertFalse(ik.ok)
        codes = {d.code for d in ik.diagnostics}
        self.assertIn("SOFT_LIMIT_EXCEEDED", codes)

    def test_signed_r_solution_avoids_a_configured_orbit_stop(self):
        config = copy.deepcopy(self.config)
        config["limits"]["theta_limits_deg"] = [-170.0, 170.0]
        previous = math.radians(160.0)
        target_azimuth = math.radians(-170.0)
        ik = kinematics.inverse_kinematics(
            (20.0, target_azimuth, 40.0), config, previous_theta_rad=previous
        )
        self.assertTrue(ik.ok, ik.diagnostics)
        self.assertLess(ik.r, 0.0)
        self.assertAlmostEqual(math.degrees(ik.theta), 10.0, places=6)
        fk = kinematics.forward_kinematics(ik.r, ik.theta, ik.h, config)
        expected = (
            20.0 * math.cos(target_azimuth),
            20.0 * math.sin(target_azimuth),
            40.0,
        )
        np.testing.assert_allclose(fk.tip_xyz_wax, expected, atol=1e-5)

    def test_non_zero_phi_is_rejected(self):
        diagnostics = kinematics.validate_joints(30.0, 0.0, 100.0, 0.1, self.config)
        error = next(d for d in diagnostics if d.code == "SOFT_LIMIT_EXCEEDED")
        self.assertEqual(error.axis, "phi")
        self.assertEqual(error.severity, "error")

    def test_removed_config_keys_fail_validation_by_name(self):
        base = load_config()
        base.pop("geometry", None)
        cases = (
            (("limits", "phi_limits_deg"), [-60.0, 75.0]),
            (("v_max", "phi_deg_s"), 120.0),
            (("toolpath", "tilt_check"), True),
            (("toolpath", "tilt_check_step_deg"), 5.0),
            (("toolpath", "finish_phi_search_step_deg"), 5.0),
        )
        for (section, key), value in cases:
            with self.subTest(key=key):
                raw = copy.deepcopy(base)
                raw[section][key] = value
                with self.assertRaises(kinematics.ConfigError) as caught:
                    kinematics.load_config(raw)
                self.assertIn(key, str(caught.exception))

    def test_deleted_phi_policy_symbols_are_gone(self):
        for name in (
            "phi_selection_policy",
            "inverse_kinematics_with_policy",
            "_project_normal",
        ):
            self.assertFalse(hasattr(kinematics, name), name)


class TestTimingAndDiagnostics(unittest.TestCase):
    def setUp(self):
        self.config = load_config()
        self.p = self.config["pivot_to_tip_mm"]
        self.h2 = self.config["arm_to_pivot_z_mm"]
        self.feed = self.config["feeds"]["feed_cut_mm_s"]

    def test_pure_orbit_rotation_reports_relative_tip_speed(self):
        rs = 30.0
        r = rs + self.config["arm_radial_offset_mm"]
        h = 50.0 + self.p + self.h2
        a = fk_frame(r, 0.0, h, self.config)
        b = fk_frame(r, 0.1, h, self.config)
        dt, v_tip = kinematics.segment_timing(a, b, False, self.config)
        self.assertAlmostEqual(dt, rs * 0.1 / self.feed, places=6)
        self.assertAlmostEqual(v_tip, self.feed, places=6)

    def test_timing_has_no_phi_term(self):
        # A non-zero phi key on the input must not change timing: the wrist is
        # fixed and the frame's phi is always 0.
        a = fk_frame(20.0, 0.0, 90.0, self.config)
        b = fk_frame(20.0, 0.2, 90.0, self.config)
        dt, _ = kinematics.segment_timing(a, b, False, self.config)
        a2 = dict(a, phi=0.3)
        b2 = dict(b, phi=0.3)
        dt2, _ = kinematics.segment_timing(a2, b2, False, self.config)
        self.assertAlmostEqual(dt, dt2, places=12)

    def test_timing_respects_joint_velocity_limits(self):
        a = fk_frame(70.0, 0.0, 90.0, self.config)
        b = fk_frame(70.0, 2.0, 90.0, self.config)
        dt, _ = kinematics.segment_timing(a, b, True, self.config)
        self.assertLessEqual(2.0 / dt, self.config["v_max"]["theta_rad_s"] + 1e-9)

    def test_near_axis_fast_rotation_emits_singularity(self):
        r = 1.0 + self.config["arm_radial_offset_mm"]
        h = 40.0 + self.p + self.h2
        joints = [
            {"r": r, "theta": 0.0, "h": h, "phi": 0.0},
            {"r": r, "theta": 0.5, "h": h, "phi": 0.0},
        ]
        frames, diagnostics = kinematics.build_trajectory(joints, [False, False], self.config)
        self.assertEqual(len(frames), 2)
        self.assertIn("SINGULARITY_HIGH_THETA_DOT", {d.code for d in diagnostics})

    def test_slow_feed_near_axis_is_quantified(self):
        config = copy.deepcopy(self.config)
        config["v_max"]["theta_rad_s"] = 1.0
        config["feeds"]["feed_cut_mm_s"] = 20.0
        config["toolpath"]["slow_feed_fraction"] = 0.5
        r = 5.0 + config["arm_radial_offset_mm"]
        h = 40.0 + self.p + self.h2
        joints = [
            {"r": r, "theta": 0.01 * index, "h": h, "phi": 0.0}
            for index in range(6)
        ]
        stages = ["finishing"] * len(joints)
        frames, diagnostics = kinematics.build_trajectory(
            joints, [False] * len(joints), config, stages
        )
        slow = next(d for d in diagnostics if d.code == "SLOW_FEED_NEAR_AXIS")
        self.assertEqual(slow.severity, "warning")
        self.assertAlmostEqual(float(slow.value), 100.0, places=6)
        self.assertIn("r_s range [", slow.message)
        upper = float(slow.message.split("[")[1].split("]")[0].split(",")[1])
        self.assertLessEqual(upper, 10.0)


class TestBatchedKinematics(unittest.TestCase):
    @staticmethod
    def _bits(array):
        return np.ascontiguousarray(array, dtype=np.float64).view(np.int64)

    def test_forward_kinematics_batch_is_bit_identical(self):
        config = load_config()
        rng = np.random.default_rng(12)
        n = 4000
        r = rng.uniform(-60.0, 120.0, n)
        theta = rng.uniform(-8.0, 8.0, n)
        h = rng.uniform(70.0, 230.0, n)
        batch = kinematics.forward_kinematics_batch(r, theta, h, config)
        scalar = [
            kinematics.forward_kinematics(r[i], theta[i], h[i], config)
            for i in range(n)
        ]
        for name in ("theta_s", "r_s", "z_s", "tip_xyz_wax", "tool_axis_wax"):
            want = np.array([getattr(fk, name) for fk in scalar])
            self.assertTrue(
                np.array_equal(self._bits(getattr(batch, name)), self._bits(want)), name
            )

    def test_heated_corners_batch_is_bit_identical(self):
        config = load_config()
        rng = np.random.default_rng(13)
        n = 2000
        tips = rng.uniform(-60.0, 60.0, (n, 3))
        theta = rng.uniform(-8.0, 8.0, n)
        batch = tool_model.heated_corners_batch(tips, theta, np.zeros(n), config)
        want = np.array(
            [
                tool_model.heated_corners(
                    tool_model.tool_pose(tips[i], theta[i], 0.0, config), config
                )
                for i in range(n)
            ]
        )
        self.assertTrue(np.array_equal(self._bits(batch), self._bits(want)))


if __name__ == "__main__":
    unittest.main(verbosity=2)

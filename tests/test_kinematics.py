"""Kinematics, limits and timing tests (from test_carver_sim)."""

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


CONFIG_PATH = ROOT / "machine_config.json"
HW_FIXTURE = ROOT / "tests" / "fixtures" / "hardware_poses.json"


def fk_frame(r, theta, h, phi, config):
    """Build the flat frame dict consumed by the timing helpers."""
    fk = kinematics.forward_kinematics(r, theta, h, phi, config)
    return {
        "r": r,
        "theta": theta,
        "h": h,
        "phi": phi,
        "r_s": fk.r_s,
        "theta_s": fk.theta_s,
        "z_s": fk.z_s,
        "tip_xyz_wax": fk.tip_xyz_wax,
        "tool_axis_wax": fk.tool_axis_wax,
    }


def engaged_cone_displacement(a, b, length_mm, samples=17):
    """Independent dense-sample check of the full heated blade sweep."""
    tip_a = np.asarray(a["tip_xyz_wax"], dtype=float)
    tip_b = np.asarray(b["tip_xyz_wax"], dtype=float)
    axis_a = np.asarray(a["tool_axis_wax"], dtype=float)
    axis_b = np.asarray(b["tool_axis_wax"], dtype=float)
    worst = 0.0
    for s in np.linspace(0.0, length_mm, samples):
        pa = tip_a - axis_a * s
        pb = tip_b - axis_b * s
        worst = max(worst, float(np.linalg.norm(pb - pa)))
    return worst


class TestConfigAndForwardKinematics(unittest.TestCase):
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
        self.assertEqual(self.config["stock"]["z_plinth_mm"], 10.0)
        self.assertEqual(self.config["stock"]["finish_allowance_mm"], 1.5)
        self.assertEqual(self.config["singularity"]["r_s_min_mm"], 2.0)
        self.assertEqual(self.config["singularity"]["theta_dot_warn_rad_s"], 3.0)
        self.assertLessEqual(self.config["v_max"]["theta_rad_s"], 1.0)
        for key in (
            "blade_thickness_mm",
            "blade_width_mm",
            "blade_length_mm",
            "melt_kerf_mm",
            "heated_length_mm",
        ):
            self.assertIn(key, self.config["tool"])
        for key in (
            "tip_radius_mm",
            "cone_half_angle_deg",
            "engaged_length_mm",
            "tip_width_mm",
            "shank_radius_mm",
            "shank_length_mm",
        ):
            self.assertNotIn(key, self.config["tool"])

    def test_toolpath_module_has_no_cone_geometry(self):
        sources = [Path(toolpath_sim.__file__)]
        sources.extend(sorted((ROOT / "toolpath").glob("*.py")))
        for path in sources:
            text = path.read_text(encoding="utf-8")
            for token in (
                "cone_half_angle_deg",
                "tip_radius_mm",
                "engaged_length_mm",
                "tip_width_mm",
                "shank_radius_mm",
                "shank_length_mm",
            ):
                self.assertNotIn(token, text, f"{path.name} still references {token}")

    def test_cad_reference_pose_reproduces_the_cad_reference_point(self):
        pose = self.config["cad_reference_pose"]
        fk = kinematics.forward_kinematics(
            float(pose["r"]),
            math.radians(float(pose["theta_deg"])),
            float(pose["h"]),
            math.radians(float(pose["phi_deg"])),
            self.config,
        )
        np.testing.assert_allclose(fk.tip_xyz_wax, [0.0, 0.0, 91.0], atol=0.05)

    def test_fk_phi_zero(self):
        r, theta, h, phi = 60.0, 0.30, 80.0, 0.0
        fk = kinematics.forward_kinematics(r, theta, h, phi, self.config)
        self.assertAlmostEqual(fk.theta_s, theta, places=8)
        self.assertAlmostEqual(fk.r_s, r - self.x, places=8)
        self.assertAlmostEqual(fk.z_s, h - self.p - self.h2, places=8)
        tip = np.asarray(fk.tip_xyz_wax)
        np.testing.assert_allclose(
            tip,
            [fk.r_s * math.cos(theta), fk.r_s * math.sin(theta), fk.z_s],
            atol=1e-9,
        )
        np.testing.assert_allclose(
            np.asarray(fk.tool_axis_wax), [0.0, 0.0, -1.0], atol=1e-9
        )

    def test_fk_phi_ninety_degrees(self):
        r, theta, h = 60.0, 0.4, 80.0
        fk = kinematics.forward_kinematics(r, theta, h, math.pi / 2, self.config)
        self.assertAlmostEqual(fk.r_s, r - self.x - self.p, places=8)
        self.assertAlmostEqual(fk.z_s, h - self.h2, places=8)
        # +phi tilts the tip inward (decreasing r_s).
        lower = kinematics.forward_kinematics(r, theta, h, 0.2, self.config)
        higher = kinematics.forward_kinematics(r, theta, h, 0.8, self.config)
        self.assertLess(higher.r_s, lower.r_s)

    def test_fk_arbitrary_phi_vectors(self):
        r, theta, h, phi = 55.0, -0.9, 72.0, 0.37
        fk = kinematics.forward_kinematics(r, theta, h, phi, self.config)
        self.assertAlmostEqual(
            fk.r_s, r - self.x - self.p * math.sin(phi), places=8
        )
        self.assertAlmostEqual(
            fk.z_s, h - self.p * math.cos(phi) - self.h2, places=8
        )
        axis = np.asarray(fk.tool_axis_wax)
        expected = np.asarray(
            [
                -math.sin(phi) * math.cos(theta),
                -math.sin(phi) * math.sin(theta),
                -math.cos(phi),
            ]
        )
        np.testing.assert_allclose(axis, expected, atol=1e-9)
        self.assertAlmostEqual(float(np.linalg.norm(axis)), 1.0, places=9)

    @unittest.skipUnless(
        HW_FIXTURE.exists(),
        "pending physical hardware pose measurements (fixture not recorded yet)",
    )
    def test_hardware_calibration_fixture_within_one_mm(self):
        fixture = json.loads(HW_FIXTURE.read_text(encoding="utf-8"))
        for pose in fixture["poses"]:
            fk = kinematics.forward_kinematics(
                pose["r"], pose["theta"], pose["h"], math.radians(pose["phi_deg"]),
                self.config,
            )
            measured = pose["measured"]
            self.assertAlmostEqual(fk.r_s, measured["r_s"], delta=1.0)
            self.assertAlmostEqual(fk.theta_s, measured["theta_s"], delta=1.0)
            self.assertAlmostEqual(fk.z_s, measured["z_s"], delta=1.0)


class TestInverseKinematicsAndLimits(unittest.TestCase):
    def setUp(self):
        self.config = load_config()

    def test_ik_round_trip_with_phi_policy(self):
        theta = 0.5
        phi = 0.31
        r, h = 64.0, 96.0
        fk = kinematics.forward_kinematics(r, theta, h, phi, self.config)
        normal = (
            math.sin(phi) * math.cos(theta),
            math.sin(phi) * math.sin(theta),
            math.cos(phi),
        )
        ik = kinematics.inverse_kinematics_with_policy(
            (fk.r_s, fk.theta_s, fk.z_s), normal, self.config
        )
        self.assertTrue(ik.ok, ik.diagnostics)
        self.assertAlmostEqual(ik.phi, phi, places=6)
        rt = kinematics.forward_kinematics(ik.r, ik.theta, ik.h, ik.phi, self.config)
        self.assertAlmostEqual(rt.r_s, fk.r_s, places=6)
        self.assertAlmostEqual(rt.theta_s, fk.theta_s, places=6)
        self.assertAlmostEqual(rt.z_s, fk.z_s, places=6)

    def test_phi_policy_clamped_is_informational(self):
        config = copy.deepcopy(self.config)
        config["limits"]["phi_limits_deg"] = [-45.0, 60.0]
        phi_ideal = math.radians(80.0)
        normal = (math.sin(phi_ideal), 0.0, math.cos(phi_ideal))
        ik = kinematics.inverse_kinematics_with_policy(
            (20.0, 0.0, 45.0), normal, config
        )
        codes = {d.code for d in ik.diagnostics}
        self.assertIn("PHI_POLICY_CLAMPED", codes)
        self.assertAlmostEqual(ik.phi, math.radians(60.0), places=6)
        self.assertTrue(ik.ok)
        clamped = next(d for d in ik.diagnostics if d.code == "PHI_POLICY_CLAMPED")
        self.assertEqual(clamped.severity, "info")
        # Clamping the policy must never silently clamp a joint past soft limits.
        self.assertNotIn("SOFT_LIMIT_EXCEEDED", codes)

    def test_tangential_normal_falls_back_to_zero_phi(self):
        theta = 0.8
        normal = (-math.sin(theta), math.cos(theta), 0.0)
        ik = kinematics.inverse_kinematics_with_policy(
            (18.0, theta, 40.0), normal, self.config
        )
        self.assertTrue(ik.ok)
        self.assertAlmostEqual(ik.phi, 0.0, places=9)
        rt = kinematics.forward_kinematics(ik.r, ik.theta, ik.h, ik.phi, self.config)
        self.assertAlmostEqual(rt.r_s, 18.0, places=6)
        self.assertAlmostEqual(rt.z_s, 40.0, places=6)

    def test_out_of_bounds_joint_is_rejected_with_axis(self):
        ik = kinematics.inverse_kinematics_with_policy(
            (200.0, 0.0, 40.0), None, self.config
        )
        self.assertFalse(ik.ok)
        err = next(d for d in ik.diagnostics if d.code == "SOFT_LIMIT_EXCEEDED")
        self.assertEqual(err.severity, "error")
        self.assertEqual(err.axis, "r")
        self.assertGreater(abs(err.value), self.config["limits"]["r_limits_mm"][1])

    def test_height_limit_is_enforced(self):
        ik = kinematics.inverse_kinematics_with_policy(
            (10.0, 0.0, 400.0), None, self.config
        )
        self.assertFalse(ik.ok)
        codes = {d.code for d in ik.diagnostics}
        self.assertIn("SOFT_LIMIT_EXCEEDED", codes)

    def test_signed_r_solution_avoids_a_configured_orbit_stop(self):
        # Synthetic fixture: it asserts the policy, not that +/-170 deg was
        # measured from the CAD. previous=160 deg, target azimuth=-170 deg.
        config = copy.deepcopy(self.config)
        config["limits"]["theta_limits_deg"] = [-170.0, 170.0]
        previous = math.radians(160.0)
        target_azimuth = math.radians(-170.0)
        target = (20.0, target_azimuth, 40.0)
        ik = kinematics.inverse_kinematics_with_policy(
            target, None, config, previous_theta_rad=previous
        )
        self.assertTrue(ik.ok, ik.diagnostics)
        self.assertLess(ik.r, 0.0)
        self.assertAlmostEqual(math.degrees(ik.theta), 10.0, places=6)
        fk = kinematics.forward_kinematics(ik.r, ik.theta, ik.h, ik.phi, config)
        expected = (
            20.0 * math.cos(target_azimuth),
            20.0 * math.sin(target_azimuth),
            40.0,
        )
        np.testing.assert_allclose(fk.tip_xyz_wax, expected, atol=1e-5)

    def test_unknown_cad_travel_limit_requires_an_explicit_fallback(self):
        geometry = copy.deepcopy(self.config["geometry"])
        geometry["theta_travel_deg"] = None
        raw = copy.deepcopy(self.config)
        raw.pop("geometry", None)
        raw["limits"]["theta_limits_deg"] = None
        raw["limits"].pop("fallbacks", None)
        with self.assertRaises(kinematics.ConfigError):
            kinematics.merge_geometry(raw, geometry)
        # An explicitly labelled fallback is accepted.
        raw["limits"]["theta_limits_deg"] = [-170.0, 170.0]
        raw["limits"]["fallbacks"] = {
            "theta_limits_deg": {"verified": False, "reason": "unmeasured"}
        }
        merged = kinematics.merge_geometry(raw, geometry)
        self.assertEqual(merged["limits"]["theta_limits_deg"], [-170.0, 170.0])
        self.assertIn(
            "theta_limits_deg", merged["geometry_provenance"]["unverified_limits"]
        )

    def test_configuration_may_narrow_but_never_widen_cad_travel(self):
        geometry = self.config["geometry"]
        raw = copy.deepcopy(self.config)
        raw.pop("geometry", None)
        raw["limits"]["r_limits_mm"] = [-1000.0, 1000.0]
        merged = kinematics.merge_geometry(raw, geometry)
        self.assertEqual(merged["limits"]["r_limits_mm"], [-51.0, 135.0])
        raw["limits"]["r_limits_mm"] = [0.0, 100.0]
        narrowed = kinematics.merge_geometry(raw, geometry)
        self.assertEqual(narrowed["limits"]["r_limits_mm"], [0.0, 100.0])

    def test_known_cad_travel_rejects_an_out_of_range_target(self):
        ik = kinematics.inverse_kinematics_with_policy(
            (140.0, 0.0, 40.0), None, self.config
        )
        self.assertFalse(ik.ok)
        err = next(d for d in ik.diagnostics if d.code == "SOFT_LIMIT_EXCEEDED")
        self.assertEqual(err.axis, "r")


class TestTipSpeedTimingAndSingularity(unittest.TestCase):
    def setUp(self):
        self.config = load_config()
        self.x = self.config["arm_radial_offset_mm"]
        self.p = self.config["pivot_to_tip_mm"]
        self.h2 = self.config["arm_to_pivot_z_mm"]
        self.feed = self.config["feeds"]["feed_cut_mm_s"]

    def test_pure_turntable_rotation_reports_relative_tip_speed(self):
        rs = 30.0
        r = rs + self.x
        h = 50.0 + self.p + self.h2
        a = fk_frame(r, 0.0, h, 0.0, self.config)
        b = fk_frame(r, 0.1, h, 0.0, self.config)
        dt, v_tip = kinematics.segment_timing(a, b, False, self.config)
        self.assertAlmostEqual(dt, rs * 0.1 / self.feed, places=6)
        self.assertAlmostEqual(v_tip, rs * 0.1 / dt, places=6)
        self.assertAlmostEqual(v_tip, self.feed, places=6)

    def test_combined_motion_uses_full_relative_tip_speed(self):
        a = fk_frame(58.0, 0.0, 95.0, 0.0, self.config)
        b = fk_frame(61.5, 0.12, 97.5, 0.22, self.config)
        dt, v_tip = kinematics.segment_timing(a, b, False, self.config)
        expected = math.sqrt(
            ((b["r_s"] - a["r_s"]) / dt) ** 2
            + (0.5 * (a["r_s"] + b["r_s"]) * (b["theta_s"] - a["theta_s"]) / dt) ** 2
            + ((b["z_s"] - a["z_s"]) / dt) ** 2
        )
        self.assertAlmostEqual(v_tip, expected, places=6)
        self.assertGreater(v_tip, (b["theta_s"] - a["theta_s"]) * 0.0)  # nonzero

    def test_timing_respects_joint_velocity_limits(self):
        a = fk_frame(70.0, 0.0, 90.0, 0.0, self.config)
        b = fk_frame(70.0, 2.0, 90.0, 0.0, self.config)
        rapid = True
        dt, _ = kinematics.segment_timing(a, b, rapid, self.config)
        vmax = self.config["v_max"]["theta_rad_s"]
        self.assertLessEqual(2.0 / dt, vmax + 1e-9)

    def test_near_axis_fast_rotation_emits_singularity(self):
        config = copy.deepcopy(self.config)
        r = 1.0 + config["arm_radial_offset_mm"]
        h = 40.0 + config["pivot_to_tip_mm"] + config["arm_to_pivot_z_mm"]
        joints = [
            {"r": r, "theta": 0.0, "h": h, "phi": 0.0},
            {"r": r, "theta": 0.5, "h": h, "phi": 0.0},
            {"r": r, "theta": 1.0, "h": h, "phi": 0.0},
        ]
        frames, diagnostics = kinematics.build_trajectory(joints, [False, False, False], config)
        self.assertEqual(len(frames), 3)
        codes = {d.code for d in diagnostics}
        self.assertIn("SINGULARITY_HIGH_THETA_DOT", codes)
        for i in range(1, len(frames)):
            self.assertAlmostEqual(
                frames[i]["theta_s"], frames[i]["theta"], places=9
            )
        # timestamps strictly increase
        self.assertGreater(frames[1]["t"], 0.0)
        self.assertLess(frames[0]["t"], frames[1]["t"])

    def test_axis_crossing_emits_singularity_on_both_sides(self):
        config = copy.deepcopy(self.config)
        h = 40.0 + config["pivot_to_tip_mm"] + config["arm_to_pivot_z_mm"]
        joints = [
            {"r": 1.0, "theta": 0.0, "h": h, "phi": 0.0},
            {"r": -1.0, "theta": 0.5, "h": h, "phi": 0.0},
        ]
        frames, diagnostics = kinematics.build_trajectory(
            joints, [False, False], config
        )
        self.assertEqual(len(frames), 2)
        codes = {d.code for d in diagnostics}
        self.assertIn("SINGULARITY_HIGH_THETA_DOT", codes)
        self.assertLessEqual(config["v_max"]["theta_rad_s"], 1.0)

    def test_unwrapped_theta_has_no_wrap_discontinuity(self):
        r = 20.0 + self.config["arm_radial_offset_mm"]
        h = 60.0 + self.p + self.h2
        joints = [
            {"r": r, "theta": math.radians(deg), "h": h, "phi": 0.0}
            for deg in (0.0, 90.0, 180.0, 270.0, 360.0, 450.0)
        ]
        frames, _ = kinematics.build_trajectory(joints, [False] * 6, self.config)
        self.assertAlmostEqual(frames[-1]["theta_s"], 2.5 * math.pi, places=6)
        for prev, cur in zip(frames, frames[1:]):
            self.assertGreater(cur["theta_s"], prev["theta_s"])


class TestBatchedKinematics(unittest.TestCase):
    """The vectorised FK and corner maths must be bit-identical to the scalar code."""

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
        phi = rng.uniform(-1.3, 1.3, n)
        batch = kinematics.forward_kinematics_batch(r, theta, h, phi, config)
        scalar = [
            kinematics.forward_kinematics(r[i], theta[i], h[i], phi[i], config)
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
        n = 4000
        tips = rng.uniform(-60.0, 60.0, (n, 3))
        theta = rng.uniform(-8.0, 8.0, n)
        phi = rng.uniform(-1.3, 1.3, n)
        batch = tool_model.heated_corners_batch(tips, theta, phi, config)
        want = np.array(
            [
                tool_model.heated_corners(
                    tool_model.tool_pose(tips[i], theta[i], phi[i], config), config
                )
                for i in range(n)
            ]
        )
        self.assertEqual(batch.shape, (n, 8, 3))
        self.assertTrue(np.array_equal(self._bits(batch), self._bits(want)))

    def test_numpy_trig_matches_libm_on_this_machine(self):
        # Guards the premise of the batched FK: a CPU/NumPy build whose SIMD
        # sin/cos differ from math.sin/math.cos would silently change split points.
        # The committed golden digests are platform-specific for the same reason
        # (captured on aarch64): if this is red on a new machine, the goldens must
        # be recaptured from the unmodified code there, not read as a regression.
        angles = np.random.default_rng(14).uniform(-9.0, 9.0, 50_000)
        for name in ("sin", "cos"):
            numpy_values = getattr(np, name)(angles)
            libm_values = np.array([getattr(math, name)(a) for a in angles])
            self.assertTrue(
                np.array_equal(self._bits(numpy_values), self._bits(libm_values)), name
            )

if __name__ == "__main__":
    unittest.main(verbosity=2)

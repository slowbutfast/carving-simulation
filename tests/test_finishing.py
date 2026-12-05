"""Finishing helpers and patch-10 toolpath regressions (from test_carver_sim)."""

from __future__ import annotations

import copy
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
import toolpath_sim  # noqa: E402
from tests._tiers import ReleasesClassFixtures  # noqa: E402

from tests._fixtures import _FakeNeedle, legacy_cylinder_config  # noqa: E402


def _tool_body_points(mesh, config, tip, axis):
    """Independent reference: heated blade corners in the wax frame."""

    del mesh
    theta = 0.0
    pose = toolpath_sim._pose_for_axis(tip, axis, theta, config)
    return tool_model.heated_corners(pose, config)


class TestFinishingHelpers(unittest.TestCase):
    """Unit tests for the PATCH-10c finishing helpers on analytic fixtures.

    Each helper is gated on the helper actually existing so the red/green
    ladder is unambiguous and a missing seam is reported as a helper gap, not
    as an end-to-end count.
    """

    @classmethod
    def setUpClass(cls):
        cls.config = legacy_cylinder_config()
        stock = cls.config["stock"]
        cls.R = float(stock["R_stock_mm"])
        cls.H = float(stock["H_stock_mm"])
        cls.tool = cls.config["tool"]
        cls.kerf = float(cls.tool["melt_kerf_mm"])
        cls.length = float(cls.tool["heated_length_mm"])

    def helper(self, name):
        fn = getattr(toolpath_sim, name, None)
        if fn is None:
            self.fail(f"toolpath_sim.{name} is missing")
        return fn

    # -- tolerances under `mesh_contains` -------------------------------------
    def _axis_of(self, phi, theta):
        return np.array(
            [-math.sin(phi) * math.cos(theta), -math.sin(phi) * math.sin(theta), -math.cos(phi)]
        )

    def _ring(self, tip, axis, station, radius):
        tmp = np.array([0.0, 0.0, 1.0])
        if abs(float(axis @ tmp)) > 0.9:
            tmp = np.array([1.0, 0.0, 0.0])
        e1 = np.cross(axis, tmp)
        e1 /= np.linalg.norm(e1)
        e2 = np.cross(axis, e1)
        base = tip - axis * station
        angles = np.arange(8) * (math.pi / 4.0)
        return base + radius * (
            np.cos(angles)[:, None] * e1[None, :] + np.sin(angles)[:, None] * e2[None, :]
        )

    def _pose(self, cc, phi, theta, extra=0.0):
        """Tool pose with its reference point at the support-function CL."""

        n = np.array([math.cos(theta), math.sin(theta), 0.0])
        axes = tool_model.tool_pose(cc, theta, phi, self.config)
        tip = tool_model.place_on_contact(cc, n, axes, self.config)
        if extra:
            tip = tip - n * extra
        return tip, self._axis_of(phi, theta)

    def _distances(self, mesh, points):
        return np.abs(mesh.nearest.signed_distance(np.atleast_2d(points)))

    # -- (1) section_polylines ----------------------------------------------
    def test_section_polylines_continuous_clipped_and_ordered(self):
        polylines = self.helper("section_polylines")
        step = 2.0
        box = trimesh.creation.box(extents=(30.0, 30.0, 40.0))
        box.apply_translation([0.0, 0.0, 30.0])
        lines = polylines(box, 0.0, 10.0, self.H, step)
        self.assertGreaterEqual(len(lines), 1)
        for line in lines:
            self.assertGreater(len(line), 1)
            pts = np.asarray([p["point"] for p in line], dtype=float)
            dists = np.linalg.norm(np.diff(pts, axis=0), axis=1)
            self.assertLessEqual(float(np.max(dists)), 1.5 * step + 1e-6)
            self.assertGreaterEqual(min(p["radius"] for p in line), -1e-9)
            self.assertLessEqual(max(p["radius"] for p in line), self.R + 1e-6)
            for p in line:
                self.assertGreaterEqual(p["z"], 10.0 + 1.5 - 1e-6)
                self.assertLessEqual(p["z"], self.H + 1e-6)
            zs = [p["z"] for p in line]
            self.assertLessEqual(abs(zs[0] - min(zs)), 1e-6)
            self.assertLessEqual(abs(zs[-1] - max(zs)), 1e-6)
            # Normals are planar and unit length.
            for p in line:
                self.assertAlmostEqual(
                    math.hypot(p["n_r"], p["n_z"]), 1.0, places=6
                )
        # A 30x30 prism is one contour: bottom clip, wall, top face, far wall.
        self.assertEqual(len(lines), 1)

    def test_section_polylines_split_islands(self):
        polylines = self.helper("section_polylines")
        body = trimesh.creation.box(extents=(30.0, 30.0, 40.0))
        body.apply_translation([0.0, 0.0, 30.0])
        needle = trimesh.creation.box(extents=(1.6, 1.6, 16.0))
        needle.apply_translation([20.0, 0.0, 48.0])
        mesh = trimesh.util.concatenate([body, needle])
        lines = polylines(mesh, 0.0, 10.0, self.H, 2.0)
        # The body crosses the axis, so it is clipped into one open polyline:
        # the wall from z = 11.5, then the top face inward to r = 0.  The needle
        # is an untouched closed island, split into two bottom-to-top halves.
        # Total 3; a loop that touches a boundary is never split.
        self.assertEqual(len(lines), 3, [len(line) for line in lines])
        self.assertTrue(any(p["radius"] > 20.8 - 1e-6 for line in lines for p in line))
        self.assertTrue(any(p["radius"] < 15.01 for line in lines for p in line))
        # The r = 0 end of the body polyline is the top face reaching the axis
        # (the needle's own points are at r >= 19.2, so this is unambiguously
        # the body).
        self.assertTrue(any(p["radius"] < 15.01 and p["z"] > 40.0 for line in lines for p in line))
        self.assertGreater(max(p["z"] for line in lines for p in line), 50.0)
        for line in lines:
            pts = np.asarray([p["point"] for p in line], dtype=float)
            self.assertLessEqual(
                float(np.max(np.linalg.norm(np.diff(pts, axis=0), axis=1))), 3.0 + 1e-6
            )

    def test_section_contour_flattens_polylines(self):
        contour = self.helper("section_contour")
        box = trimesh.creation.box(extents=(30.0, 30.0, 40.0))
        box.apply_translation([0.0, 0.0, 30.0])
        flat = contour(box, 0.0, 10.0, self.H, 2.0)
        self.assertGreater(len(flat), 5)
        self.assertEqual(
            set(flat[0]),
            {"point", "radius", "z", "n_r", "n_z"},
            "section_contour keeps its flat point schema",
        )

    # -- (2) finishing_phi table --------------------------------------------
    def test_finishing_phi_table(self):
        phi_lo, phi_hi = (float(v) for v in self.config["limits"]["phi_limits_deg"])
        table = [0.0, 40.0, 90.0, 120.0, 179.0, -40.0]
        for beta_deg in table:
            beta = math.radians(beta_deg)
            phi, ok = toolpath_sim.finishing_phi(
                math.sin(beta), math.cos(beta), self.config
            )
            expected = min(max(beta_deg, phi_lo), phi_hi)
            self.assertAlmostEqual(math.degrees(phi), expected, delta=1e-6, msg=beta_deg)
            self.assertTrue(ok, beta_deg)

    def test_finishing_phi_never_flips_an_undercut_forward(self):
        # A steep overhang clamps at phi_hi; it is never mirrored across zero.
        beta = math.radians(150.0)
        phi, _ = toolpath_sim.finishing_phi(math.sin(beta), math.cos(beta), self.config)
        self.assertGreater(phi, 0.0)
        self.assertAlmostEqual(
            math.degrees(phi),
            float(self.config["limits"]["phi_limits_deg"][1]),
            places=6,
        )

    # -- (3) cutter_location ------------------------------------------------
    def test_cutter_location_is_the_support_function_placement(self):
        cutter_location = self.helper("cutter_location")
        # A box rotated 45 deg about y gives an *exact* plane with normal
        # (1, 0, 1)/sqrt2 - no tessellation error, so the fixture is analytic.
        normal = np.array([1.0, 0.0, 1.0]) / math.sqrt(2.0)
        box = trimesh.creation.box(extents=(20.0, 20.0, 20.0))
        box.apply_transform(trimesh.transformations.rotation_matrix(math.radians(45.0), [0.0, 1.0, 0.0]))
        box.apply_translation([0.0, 0.0, 30.0])
        face = int(np.argmax(box.face_normals @ normal))
        cc = np.asarray(box.triangles_center[face], dtype=float)
        self.assertAlmostEqual(float(box.nearest.signed_distance([cc])[0]), 0.0, places=6)
        n_r = float(normal[0])
        n_z = float(normal[2])
        cl = cutter_location(cc, n_r, n_z, 0.0, self.config)
        phi, _ = toolpath_sim.finishing_phi(n_r, n_z, self.config)
        expected = tool_model.place_on_contact(
            cc,
            normal,
            tool_model.tool_pose(cc, 0.0, phi, self.config),
            self.config,
        )
        np.testing.assert_allclose(cl, expected, atol=1e-12)
        # The heated region touches the plane at cc (rounded-box distance 0).
        pose = tool_model.tool_pose(cl, 0.0, phi, self.config)
        self.assertAlmostEqual(
            float(tool_model.heated_sdf([cc], pose, self.config)[0]), 0.0, places=9
        )
        # And it is not a scalar standoff along the normal alone.
        naive = cc + (0.5 * float(self.tool["blade_thickness_mm"]) + self.kerf) * normal
        self.assertGreater(float(np.linalg.norm(cl - naive)), 1e-3)


    def test_tool_body_clear_pose_does_not_penetrate(self):
        penetrates = self.helper("tool_body_penetrates")
        box = trimesh.creation.box(extents=(20.0, 20.0, 20.0))
        box.apply_translation([0.0, 0.0, 30.0])
        # Top-face cut at theta = 0: phi = 0, blade tangent, shaft 14+ mm up.
        phi, reachable = toolpath_sim.finishing_phi(0.0, 1.0, self.config)
        self.assertTrue(reachable)
        cc = np.array([5.0, 0.0, 40.0])
        tip, axis = self._pose(cc, phi, 0.0)
        self.assertFalse(bool(penetrates(box, [tip], [axis], self.config, [0.0])[0]))

    def test_tool_body_penetrates_when_pushed_in(self):
        penetrates = self.helper("tool_body_penetrates")
        box = trimesh.creation.box(extents=(20.0, 20.0, 20.0))
        box.apply_translation([0.0, 0.0, 30.0])
        phi, _ = toolpath_sim.finishing_phi(0.0, 1.0, self.config)
        cc = np.array([5.0, 0.0, 40.0])
        tip, axis = self._pose(cc, phi, 0.0)
        self.assertFalse(bool(penetrates(box, [tip], [axis], self.config, [0.0])[0]))
        # The unheated shaft starts at blade_length (14 mm) above the reference
        # point, so a 3 mm push-in only buries the heated blade (a GOUGE, not a
        # body collision). Pushing 20 mm brings the shaft into the top face.
        pushed = tip - np.array([0.0, 0.0, 20.0])
        self.assertTrue(
            bool(penetrates(box, [pushed], [axis], self.config, [0.0])[0]),
            "a 20 mm push-in must bring the shaft into the block",
        )

    def test_tool_body_penetrates_when_the_shaft_reaches_a_wall(self):
        penetrates = self.helper("tool_body_penetrates")
        # A tall wall whose face is at x = 10.
        # A tall block whose face is at x = 10, spanning the shaft height but
        # stopping below the tilt head so this is a shaft-only collision.
        wall = trimesh.creation.box(extents=(10.0, 30.0, 30.0))
        wall.apply_translation([15.0, 0.0, 85.0])
        tip_clear = np.array([7.0, 0.0, 65.0])
        tip_buried = np.array([9.0, 0.0, 65.0])
        axis = np.array([0.0, 0.0, -1.0])
        self.assertFalse(
            bool(penetrates(wall, [tip_clear], [axis], self.config, [0.0])[0])
        )
        self.assertTrue(
            bool(penetrates(wall, [tip_buried], [axis], self.config, [0.0])[0])
        )

    # -- (5) exit_moves -----------------------------------------------------
    def test_exit_moves_are_clear_and_end_outboard(self):
        exit_moves = self.helper("exit_moves")
        # Box overhang: an 80 mm wide slab whose underside is at z = 90, over a
        # column wall at r = 10 (plus the stock body the wall belongs to).
        slab = trimesh.creation.box(extents=(80.0, 80.0, 20.0))
        slab.apply_translation([0.0, 0.0, 150.0])
        column = trimesh.creation.box(extents=(20.0, 20.0, 80.0))
        column.apply_translation([0.0, 0.0, 50.0])
        body = trimesh.creation.box(extents=(19.0, 19.0, 79.0))
        body.apply_translation([-0.5, 0.0, 50.0])
        mesh = trimesh.util.concatenate([slab, column, body])
        clearance_target = self.R + float(self.config["stock"]["retract_clearance_mm"])
        theta = 0.0
        # A pitched 75 deg cut on the column wall at r = 10, placed with the
        # support function so the heated blade touches the wall, tucked at
        # z = 82 under the overhang at z = 90.
        phi = math.radians(75.0)
        cc = np.array([10.0, 0.0, 82.0])
        tip, _axis = self._pose(cc, phi, theta)
        collector = kinematics.DiagnosticCollector()
        moves = exit_moves(tip, phi, theta, mesh, self.config, clearance_target, collector)
        self.assertGreaterEqual(len(moves), 2)
        self.assertAlmostEqual(float(moves[-1]["phi"]), 0.0, places=9)
        self.assertGreaterEqual(float(moves[-1]["r"]) or 0.0, 0.0)
        # Sample each non-rapid pose every 1 mm and require the body to clear.
        # (poses are dicts in joint space; FK them back to wax poses)
        poses = []
        for move in moves:
            fk = kinematics.forward_kinematics(
                float(move["r"]), float(move["theta"]), float(move["h"]), float(move["phi"]), self.config
            )
            poses.append((np.asarray(fk.tip_xyz_wax), np.asarray(fk.tool_axis_wax)))
        self.assertGreaterEqual(float(np.hypot(*poses[-1][0][:2])), self.R + 1e-6)
        for tip_i, axis_i in poses[:-1]:
            self.assertFalse(
                bool(
                    self.helper("tool_body_penetrates")(
                        mesh, [tip_i], [axis_i], self.config, [theta]
                    )[0]
                ),
                "exit pose buried",
            )


class TestPatch10ToolpathRegressions(ReleasesClassFixtures, unittest.TestCase):
    _class_fixtures = ("needle", "_needle_result")

    @classmethod
    def setUpClass(cls):
        cls.config = legacy_cylinder_config()
        cls.needle = _FakeNeedle.build()

    @classmethod
    def needle_result(cls):
        """One `demo` run on the needle, shared by every assertion that needs it."""

        if not hasattr(cls, "_needle_result"):
            cls._needle_result = toolpath_sim.generate_synthetic_carve_path(
                cls.needle, cls.config, preset="demo"
            )
        return cls._needle_result

    # (a) planar r-Z sections ------------------------------------------------

    def test_planar_section_keeps_off_centerline_radii(self):
        needle = self.needle
        # A needle at (r=20, theta=0) is invisible to a slice at theta=0.4 rad.
        away = toolpath_sim.section_contour(needle, 0.4, 10.0, 80.0)
        self.assertTrue(all(point["radius"] <= 22.0 for point in away))
        # The slice through theta = 0 sees both needle flanks as distinct radii.
        # The needle is an axis-aligned box centred on y = 0, so the plane cuts
        # through its middle: its outer face at r = 20.8 spans z 40-56.
        through = toolpath_sim.section_contour(needle, 0.0, 10.0, 80.0)
        needle_points = [p for p in through if p["radius"] > 20.5 and p["z"] > 45.0]
        self.assertGreaterEqual(len(needle_points), 4)
        radii = sorted({round(p["radius"], 1) for p in needle_points})
        self.assertTrue(any(r > 20.3 for r in radii), radii)
        # Every contour point lies exactly on the section plane.
        e_theta = np.array([0.0, 1.0, 0.0])
        for point in through:
            self.assertAlmostEqual(float(np.dot(point["point"], e_theta)), 0.0, places=6)

    def test_finishing_follows_planar_contours(self):
        # Machine-cad-integration exit criterion: the PATCH-10f expectedFailure
        # is gone. Every finishing cut must place the *heated blade* on the
        # target surface (support-function CL), not one cone standoff away.
        result = self.needle_result()
        finishing = [
            f for f in result.frames if f["stage"] == "finishing" and not f["is_rapid"]
        ]
        self.assertGreater(len(finishing), 40)
        allowance = float(self.config["stock"]["finish_allowance_mm"])
        checked = 0
        for frame in finishing[:: max(1, len(finishing) // 40)]:
            pose = tool_model.tool_pose(
                frame["tip_xyz_wax"], frame["theta"], frame["phi"], self.config
            )
            samples = toolpath_sim._heated_gouge_samples(pose, self.config)
            signed = np.asarray(self.needle.nearest.signed_distance(samples))
            # signed_distance is POSITIVE inside. A tangent blade touches the
            # surface: at least one sample sits near the surface. Deeper burial
            # elsewhere is the existing finishing-strategy limitation the spec
            # reports as GOUGE (the strategy redesign is a follow-up change).
            self.assertLessEqual(float(np.min(np.abs(signed))), 0.75)
            checked += 1
        self.assertGreater(checked, 10)

        # The reported depth must cover the same sampled poses the generator
        # checks. Measure a subset of that selection (a subset cannot exceed
        # the reported maximum).
        stages = [frame["stage"] for frame in result.frames]
        sample = toolpath_sim.gouge_sample_poses(result.frames, stages)
        self.assertGreater(len(sample), 0)
        measured = 0.0
        for entry in sample[:: max(1, len(sample) // 40)]:
            pose = toolpath_sim._pose_for_axis(
                entry["tip_xyz_wax"], entry["tool_axis_wax"], entry["theta"], self.config
            )
            signed = np.asarray(
                self.needle.nearest.signed_distance(
                    toolpath_sim._heated_gouge_samples(pose, self.config)
                )
            )
            measured = max(measured, float(np.max(signed)))
        if measured > allowance + 1e-6:
            gouges = [d for d in result.diagnostics if d.code == "GOUGE"]
            self.assertTrue(gouges, "deep burial must be reported as GOUGE")
            self.assertGreaterEqual(
                max(float(d.value) for d in gouges),
                measured - 1e-6,
                "reported GOUGE depth must not understate the measured burial",
            )

    # (b) reachability condition -------------------------------------------

    def test_finishing_phi_policy_projects_into_the_surface_frame(self):
        # beta is the surface-normal angle from +Z. The policy asks for that
        # pitch and clamps only at the configured phi limits; no cone
        # half-angle is subtracted any more.
        beta_ok = math.radians(40.0)
        phi, reachable = toolpath_sim.finishing_phi(
            math.sin(beta_ok), math.cos(beta_ok), self.config
        )
        self.assertTrue(reachable)
        self.assertAlmostEqual(phi, beta_ok, places=9)

        phi_hi = math.radians(float(self.config["limits"]["phi_limits_deg"][1]))
        phi_c, _ = toolpath_sim.finishing_phi(1.0, 0.0, self.config)
        self.assertAlmostEqual(phi_c, phi_hi, places=9)

        # A downward-facing overhang must clamp, never flip across zero.
        beta_bad = math.radians(179.0)
        phi_bad, _ = toolpath_sim.finishing_phi(
            math.sin(beta_bad), math.cos(beta_bad), self.config
        )
        self.assertGreater(phi_bad, 0.0)

    # (c) safe three-step approach/retract ---------------------------------

    def test_approach_and_retract_never_drop_below_cut_height(self):
        result = self.needle_result()
        frames = result.frames
        stock_top = float(self.config["stock"]["H_stock_mm"])
        clearance = float(self.config["stock"]["retract_clearance_mm"])
        pivot = float(self.config["pivot_to_tip_mm"])
        blade_length = float(self.config["tool"]["blade_length_mm"])
        # Corrected (PATCH-10c): the generator's safe plane is
        # H_stock + retract_clearance, and the apex at phi = 0 sits p below the
        # pivot, so the apex may rise p above that plane.  The old bound
        # (H_stock) contradicted the generator's own safe_zs.
        ceiling = stock_top + clearance + pivot + 1e-6
        transitions = [
            (prev, cur)
            for prev, cur in zip(frames, frames[1:])
            if cur["is_rapid"] or prev["is_rapid"]
        ]
        self.assertGreater(len(transitions), 10)
        for prev, cur in transitions:
            phi_prev = float(prev["phi"])
            phi_cur = float(cur["phi"])
            if abs(phi_prev - phi_cur) > 1e-6:
                # A phi reorientation must be a well-clear move, not a cut.
                self.assertGreaterEqual(abs(float(cur["r_s"])), float(self.config["stock"]["R_stock_mm"]))
                self.assertGreaterEqual(abs(float(prev["r_s"])), float(self.config["stock"]["R_stock_mm"]))
        # Approach into a cut is a multi-step move: descending h with phi change
        # is never a single step from clearance straight to a tilted cut.
        for prev, cur in zip(frames, frames[1:]):
            if bool(prev["is_rapid"]) and not bool(cur["is_rapid"]):
                # arrive vertical first, then reorient in place
                self.assertAlmostEqual(float(cur["phi"]), 0.0, places=6)
        for frame in frames:
            self.assertGreaterEqual(float(frame["z_s"]), -blade_length - 1e-6)
            # Link moves ("finishing_link") use the same safe plane as rapids.
            self.assertLessEqual(float(frame["z_s"]), ceiling, frame["stage"])

    # (d) multiple_hits shadow ----------------------------------------------

    def test_shadow_profile_uses_multiple_hits(self):
        # Corrected (PATCH-10c): "r ~= 21.2 at z = 20" was the box *corner
        # diagonal* (15 sqrt 2); along theta = 0 the wall is at r = 15.  The
        # needle spans z 40-56, so probe z = 45 (both layers present) rather
        # than z = 56, which only grazes the needle's top face.
        profile = toolpath_sim.radial_profiles(
            self.needle, [0.0], np.array([20.0, 45.0])
        )
        # The body wall alone is 15.0; the needle outer face at 20.8 is only
        # reported when every hit along the ray is collected.
        self.assertAlmostEqual(float(profile[0, 0]), 15.0, delta=0.5)
        self.assertGreaterEqual(float(profile[0, 1]), 20.5)

    # (e) joint limits ------------------------------------------------------

    def test_out_of_bounds_stock_emits_soft_limit_exceeded(self):
        config = copy.deepcopy(self.config)
        config["stock"]["H_stock_mm"] = 600.0
        result = toolpath_sim.generate_synthetic_carve_path(
            self.needle, config, preset="demo"
        )
        codes = {diag.code for diag in result.diagnostics}
        self.assertIn("SOFT_LIMIT_EXCEEDED", codes)
        diag = next(d for d in result.diagnostics if d.code == "SOFT_LIMIT_EXCEEDED")
        self.assertEqual(diag.severity, "error")

    # (f) frame cap ---------------------------------------------------------

    def test_frame_cap_exceedance_raises(self):
        config = copy.deepcopy(self.config)
        config["api"]["max_frames"] = 500
        with self.assertRaises(toolpath_sim.FrameCapExceededError):
            toolpath_sim.generate_synthetic_carve_path(self.needle, config, preset="demo")

if __name__ == "__main__":
    unittest.main(verbosity=2)

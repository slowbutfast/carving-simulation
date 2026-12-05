"""Synthetic toolpath, progress and memory tests (from test_carver_sim)."""

from __future__ import annotations

import json
import math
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
import stock_geometry  # noqa: E402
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
import toolpath.resample  # noqa: E402
import toolpath.roughing  # noqa: E402

from tests._fixtures import GOLDEN_DIR, SLIDERS_DEMO, _demo_params, box_config, legacy_cylinder_config, load_config, short_stock_config, short_stock_target  # noqa: E402


class TestSyntheticToolpaths(ReleasesClassFixtures, unittest.TestCase):
    """The toolpath invariants on the 40 mm short-stock fixture (default tier)."""

    _class_fixtures = ("config", "mesh", "sculpt", "result", "progress")
    #: Golden digest this class's ``result`` is compared with (tests/fixtures).
    golden_name = "short_stock"

    @classmethod
    def setUpClass(cls):
        # Ellipsoid preset again: the committed `head_2` target is exercised by
        # TestHead2Target and by the API tests below, which load the default
        # configuration. The short stock keeps this class inside the default
        # memory budget; TestSyntheticToolpathsFullTarget keeps the real-scale
        # copy in the heavy tier.
        cls.config = short_stock_config()
        cls.mesh = short_stock_target(
            cls.config, {"nose": 1.0, "chin": 0.6, "brow": 0.4}
        )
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
        # The optimisation work must leave the toolpath byte-identical: the golden
        # was captured on the unmodified code (scripts/extract_golden.py).
        golden = json.loads((GOLDEN_DIR / f"golden_{self.golden_name}.json").read_text())
        _golden.assert_matches(_golden.digest_result(self.result), golden)

    def test_frames_are_columnar_and_well_formed(self):
        frames = self.result.frames
        self.assertGreater(len(frames), 200)
        required = {
            "t", "r", "theta", "h", "phi", "r_s", "theta_s", "z_s",
            "v_tip", "is_rapid", "tip_xyz_wax", "tool_axis_wax", "stage",
        }
        self.assertTrue(required.issubset(frames[0].keys()))
        for prev, cur in zip(frames, frames[1:]):
            self.assertGreaterEqual(cur["t"], prev["t"] - 1e-12)
            self.assertGreaterEqual(cur["v_tip"], 0.0)

    def test_roughing_is_shadow_clipped_and_phi_zero(self):
        frames = [f for f in self.result.frames if f["stage"] == "roughing" and not f["is_rapid"]]
        self.assertGreater(len(frames), 50)
        for f in frames:
            self.assertAlmostEqual(math.degrees(abs(f["phi"])), 0.0, places=6)
        # Independent shadow check on a deterministic subset of poses. Use the
        # tip's physical azimuth: for a negative-r_s cut theta_s points 180 deg
        # away from the material being cut.
        stock = self.config["stock"]
        allowance = stock["finish_allowance_mm"]
        for f in frames[:: max(1, len(frames) // 12)]:
            theta = math.atan2(f["tip_xyz_wax"][1], f["tip_xyz_wax"][0])
            z = f["z_s"]
            e_r = np.array([math.cos(theta), math.sin(theta), 0.0])
            worst = 0.0
            for z_probe in np.linspace(z, stock["H_stock_mm"], 7):
                origin = np.array([[0.0, 0.0, z_probe]])
                hits, _, _ = self.mesh.ray.intersects_location(
                    origin, e_r[None, :], multiple_hits=True
                )
                if len(hits):
                    worst = max(worst, float(np.max(hits[:, 0] * e_r[0] + hits[:, 1] * e_r[1])))
            required = min(stock["R_stock_mm"], worst + allowance)
            self.assertGreaterEqual(abs(f["r_s"]), required - 1e-3)

    def test_rapids_retract_outside_stock_and_tool_extent(self):
        clearance = self.config["stock"]["retract_clearance_mm"]
        height = self.config["stock"]["H_stock_mm"]
        rapids = [f for f in self.result.frames if f["is_rapid"]]
        self.assertGreater(len(rapids), 0)
        for f in rapids:
            extent = tool_model.radial_support_extent(float(f["phi"]), self.config)
            limit = self.config["stock"]["R_stock_mm"] + clearance + extent
            # Above the stock plane a rapid is clear regardless of radius;
            # cross-axis repositions use that safe plane.
            clear = (
                abs(f["r_s"]) >= limit - 1e-6
                or f["z_s"] >= height + clearance - 1e-6
            )
            self.assertTrue(
                clear,
                f"rapid at r_s={f['r_s']:.3f}, z_s={f['z_s']:.3f} is not clear",
            )

    def test_no_cross_axis_move_below_the_stock_plane(self):
        # Switching the signed-r branch must happen above H_stock, never at a
        # cutting level; otherwise the blade sweeps through the head.
        height = float(self.config["stock"]["H_stock_mm"])
        stages = (
            "tilt_check",
            "roughing",
            "finishing",
            "roughing_link",
            "finishing_link",
        )
        for prev, cur in zip(self.result.frames, self.result.frames[1:]):
            if cur["is_rapid"] or cur["stage"] not in stages:
                continue
            if float(prev["r_s"]) * float(cur["r_s"]) < -1e-9:
                self.assertGreaterEqual(
                    min(float(prev["z_s"]), float(cur["z_s"])),
                    height - 1e-6,
                    (
                        f"non-rapid {cur['stage']} crosses r_s=0 at "
                        f"z={min(prev['z_s'], cur['z_s']):.2f} < {height}"
                    ),
                )

    def test_finishing_uses_phi_and_reports_unreachable_undercuts(self):
        finishing = [f for f in self.result.frames if f["stage"] == "finishing" and not f["is_rapid"]]
        self.assertGreater(len(finishing), 20)
        self.assertTrue(any(abs(f["phi"]) > 0.05 for f in finishing))
        codes = {d.code for d in self.result.diagnostics}
        self.assertIn("UNREACHABLE_UNDERCUT_AREA", codes)
        diag = next(d for d in self.result.diagnostics if d.code == "UNREACHABLE_UNDERCUT_AREA")
        self.assertEqual(diag.severity, "warning")
        self.assertGreater(diag.value, 0.0)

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
            a = tool_model.tool_pose(
                prev["tip_xyz_wax"], prev["theta"], prev["phi"], self.config
            )
            b = tool_model.tool_pose(
                cur["tip_xyz_wax"], cur["theta"], cur["phi"], self.config
            )
            corners_a = tool_model.heated_corners(a, self.config)
            corners_b = tool_model.heated_corners(b, self.config)
            worst = max(worst, float(np.max(np.linalg.norm(corners_b - corners_a, axis=1))))
        self.assertLessEqual(worst, limit + 1e-6)

    def test_roughing_passes_slice_and_broadside_is_reported(self):
        frames = self.result.frames
        lengths = {"slice": 0.0, "broadside": 0.0, "plunge": 0.0}
        for prev, cur in zip(frames, frames[1:]):
            if cur["is_rapid"] or cur["stage"] != "roughing":
                continue
            direction = np.asarray(cur["tip_xyz_wax"]) - np.asarray(prev["tip_xyz_wax"])
            if float(np.linalg.norm(direction)) <= 1e-12:
                continue
            pose = tool_model.tool_pose(
                cur["tip_xyz_wax"], cur["theta"], cur["phi"], self.config
            )
            kind = tool_model.feed_class(direction, pose, self.config)
            lengths[kind] += float(np.linalg.norm(direction))
        total = sum(lengths.values())
        self.assertGreater(total, 0.0)
        self.assertGreaterEqual(lengths["slice"] / total, 0.90)
        if lengths["broadside"] > 0.0:
            codes = {d.code for d in self.result.diagnostics}
            self.assertIn("BLADE_BROADSIDE_FEED", codes)

    def test_unwrapped_theta_is_continuous_within_cut_runs(self):
        # The orbit is bounded by the stop block, so a cut run sweeps the
        # configured arc and the rapid between slices may reset theta. Within
        # any non-rapid run the unwrapped angle is continuous.
        frames = self.result.frames
        for prev, cur in zip(frames, frames[1:]):
            if cur["is_rapid"] or cur["stage"] not in ("roughing", "finishing"):
                continue
            delta = float(cur["theta_s"]) - float(prev["theta_s"])
            self.assertGreaterEqual(delta, -0.5)
            self.assertLessEqual(delta, 5.0)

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
        self.assertTrue(
            all(message for _phase, _fraction, message in self.progress),
            "every progress callback must carry a phase label",
        )
        finishing = [fraction for phase, fraction, _m in self.progress if phase == "finishing"]
        self.assertAlmostEqual(finishing[0], 0.02)
        self.assertAlmostEqual(finishing[-1], 0.77)

    def test_success_path_diagnostics_have_no_context(self):
        self.assertTrue(self.result.diagnostics, "the fixture reports diagnostics")
        for diagnostic in self.result.diagnostics:
            self.assertNotIn("context", diagnostic.as_dict())

    def test_gouge_detection_flags_tool_inside_target(self):
        # Construct a deliberately bad CL pose that buries the tool in the target.
        centre = np.asarray(self.mesh.bounds, dtype=float).mean(axis=0)
        normal = np.array([1.0, 0.0, 0.0])
        bad_tip = centre - normal * 4.0
        pose = {
            "tip_xyz_wax": tuple(float(v) for v in bad_tip),
            "tool_axis_wax": (1.0, 0.0, 0.0),
            "theta": 0.0,
        }
        diags = toolpath_sim.detect_gouges(self.mesh, [pose], self.config)
        self.assertTrue(any(d.code == "GOUGE" for d in diags))

    def test_every_azimuth_bin_receives_cutting_frames(self):
        # The orbit is bounded, so the azimuths behind the head (170..190 deg)
        # are reached with the signed-r branch (theta = azimuth - 180 deg,
        # r_s < 0). Every 10 degree bin must see at least one cutting frame.
        frames = [
            frame
            for frame in self.result.frames
            if not frame["is_rapid"] and frame["stage"] in ("roughing", "finishing")
        ]
        self.assertGreater(len(frames), 100)
        bins = set()
        for frame in frames:
            x, y, _ = frame["tip_xyz_wax"]
            azimuth = math.degrees(math.atan2(y, x)) % 360.0
            bins.add(int(azimuth // 10.0))
        missing = sorted(set(range(36)) - bins)
        self.assertEqual(missing, [], f"azimuth bins with no cutting frames: {missing}")
        self.assertTrue(
            any(float(frame["r_s"]) < 0.0 for frame in frames),
            "no negative-r_s cutting frames: the back-side azimuths are uncovered",
        )

    # -- tilt-check sweep (tilt-check-sweep) -------------------------------

    def _tilt_check_frames(self):
        """The leading ``tilt_check`` run, in frame order."""

        frames = []
        for frame in self.result.frames:
            if frame["stage"] != "tilt_check":
                break
            frames.append(frame)
        return frames

    def test_trajectory_opens_with_the_tilt_check_sweep(self):
        sweep = self._tilt_check_frames()
        self.assertGreater(len(sweep), 20, "the sweep is missing from the path")
        for key in ("r", "theta", "h"):
            values = {frame[key] for frame in sweep}
            self.assertEqual(
                len(values), 1, f"{key} changes during the sweep: {sorted(values)}"
            )
        self.assertEqual({frame["theta"] for frame in sweep}, {0.0})
        lo, hi = (
            math.radians(float(value))
            for value in self.config["limits"]["phi_limits_deg"]
        )
        phis = [frame["phi"] for frame in sweep]
        self.assertEqual(phis[0], 0.0)
        self.assertEqual(phis[-1], 0.0)
        self.assertAlmostEqual(min(phis), lo, places=12)
        self.assertAlmostEqual(max(phis), hi, places=12)
        step = math.radians(float(self.config["toolpath"]["tilt_check_step_deg"]))
        steps = [second - first for first, second in zip(phis, phis[1:])]
        self.assertTrue(all(abs(value) <= step + 1e-9 for value in steps), steps)
        self.assertFalse(any(frame["is_rapid"] for frame in sweep))

        # The roughing home pose follows the sweep's final phi = 0 pose.
        rest = self.result.frames[len(sweep) :]
        self.assertTrue(rest)
        self.assertTrue(rest[0]["is_rapid"], "the transition to the home pose is a rapid")
        height = float(self.config["stock"]["H_stock_mm"])
        home = next(
            frame
            for frame in rest
            if frame["stage"] == "roughing_link"
            and abs(float(frame["z_s"]) - height) <= 1e-9
        )
        self.assertAlmostEqual(float(home["r_s"]), float(sweep[0]["r"]), places=9)
        self.assertEqual(home["theta"], 0.0)
        self.assertEqual(home["phi"], 0.0)

    def test_tilt_check_frames_stay_clear_of_the_stock(self):
        sweep = self._tilt_check_frames()
        self.assertTrue(sweep)
        stock = self.config["stock"]
        height = float(stock["H_stock_mm"])
        clearance = float(stock["retract_clearance_mm"])
        cylinder = trimesh.creation.cylinder(
            radius=float(stock["R_stock_mm"]), height=height, sections=96
        )
        cylinder.apply_translation([0.0, 0.0, height / 2.0])
        poses = [
            tool_model.tool_pose(
                frame["tip_xyz_wax"], frame["theta_s"], frame["phi"], self.config
            )
            for frame in sweep
        ]
        self.assertFalse(tool_model.body_penetrates(cylinder, poses, self.config).any())
        for frame, pose in zip(sweep, poses):
            samples = toolpath.gouges._heated_gouge_samples(pose, self.config)
            inside = (
                (np.hypot(samples[:, 0], samples[:, 1]) <= float(stock["R_stock_mm"]))
                & (samples[:, 2] >= 0.0)
                & (samples[:, 2] <= height)
            )
            self.assertFalse(bool(inside.any()), frame["phi"])
            self.assertGreaterEqual(float(frame["z_s"]), height + clearance - 1e-9)

    def test_tilt_check_can_be_disabled(self):
        if self.golden_name != "short_stock":
            self.skipTest("the disabled-path equivalence runs on the short-stock fixture")
        config = short_stock_config(**{"toolpath.tilt_check": False})
        disabled = toolpath_sim.generate_synthetic_carve_path(
            self.sculpt, config, preset="demo"
        )
        self.assertEqual(
            [frame for frame in disabled.frames if frame["stage"] == "tilt_check"], []
        )
        first = disabled.frames[0]
        self.assertEqual(first["stage"], "roughing_link")
        self.assertAlmostEqual(
            float(first["r_s"]),
            float(self.config["stock"]["R_stock_mm"])
            + float(self.config["stock"]["retract_clearance_mm"])
            + float(tool_model.radial_support_extent(0.0, self.config)),
            places=9,
        )
        self.assertEqual(first["theta"], 0.0)
        self.assertEqual(first["phi"], 0.0)
        self.assertAlmostEqual(
            float(first["z_s"]), float(self.config["stock"]["H_stock_mm"]), places=9
        )
        # Apart from the sweep prefix, the joint path is unchanged.
        enabled = [
            (frame["r"], frame["theta"], frame["h"], frame["phi"])
            for frame in self.result.frames
        ]
        start = enabled.index(
            (first["r"], first["theta"], first["h"], first["phi"])
        )
        self.assertEqual(
            enabled[start:],
            [(frame["r"], frame["theta"], frame["h"], frame["phi"]) for frame in disabled.frames],
        )
        self.assertEqual(
            [frame["stage"] for frame in self.result.frames[start:]],
            [frame["stage"] for frame in disabled.frames],
        )

    def test_standard_preset_produces_denser_path(self):
        standard = toolpath_sim.generate_synthetic_carve_path(
            self.sculpt, self.config, preset="standard"
        )
        self.assertGreater(len(standard.frames), len(self.result.frames))
        self.assertLessEqual(
            len(standard.frames), self.config["api"]["max_frames"]
        )


@heavy
class TestSyntheticToolpathsFullTarget(TestSyntheticToolpaths):
    """Heavy tier: the same assertions on the full-size sculpted base head."""

    golden_name = "base_head"

    @classmethod
    def setUpClass(cls):
        cls.config = load_config(target_mesh=None)
        cls.mesh = face_sculpt.load_base_head(cls.config)
        cls.sculpt = face_sculpt.apply_facial_modifications(
            cls.mesh, {"nose": 1.0, "chin": 0.6, "brow": 0.4}, cls.config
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

    def test_real_target_progress_is_monotonic_and_weighted(self):
        # Reuses the class fixture above: a second full generation would double
        # the heavy tier's cost for the same information.
        fractions = [fraction for _phase, fraction, _message in self.progress]
        self.assertGreater(len(fractions), 20)
        self.assertEqual(fractions, sorted(fractions), "real-target progress regressed")
        self.assertGreaterEqual(fractions[0], 0.01)
        self.assertLessEqual(fractions[-1], 0.98)
        self.assertEqual(
            {phase for phase, _fraction, _message in self.progress},
            {"roughing", "finishing", "resample", "trajectory", "gouges", "feed_class"},
        )
        finishing = [fraction for phase, fraction, _m in self.progress if phase == "finishing"]
        self.assertAlmostEqual(finishing[0], 0.02)
        self.assertAlmostEqual(finishing[-1], 0.77)
        # 75% of the wall clock is finishing, so it must dominate the weights.
        self.assertGreater(finishing[-1] - finishing[0], 0.5)


class TestProgressWeights(unittest.TestCase):
    """`generate_synthetic_carve_path` maps local fractions through one table.

    The phase functions report local ``[0.0, 1.0]`` progress; only the weight
    table in ``generate_synthetic_carve_path`` (measured on ``base_head``
    ``demo``) turns those into global fractions, so the mapping is asserted
    against stubbed phases. The real-pipeline assertions live in
    ``TestSyntheticToolpaths``.
    """

    #: `test-memory-scoping` D7 phase timings: 0.4%, 75.0%, 12.8%, 0.5%,
    #: 11.4%, plus the post-gouge feed-direction pass.
    WEIGHTS = (
        ("roughing", 0.01, 0.02),
        ("finishing", 0.02, 0.77),
        ("resample", 0.77, 0.90),
        ("trajectory", 0.90, 0.91),
        ("gouges", 0.91, 0.97),
        ("feed_class", 0.97, 0.98),
    )

    def _generate_with_stubbed_phases(self, on_progress, calls, *, error=False):
        """Run the real entry point with every phase replaced by a stub.

        Each stub reports local ``[0.0, 1.0]`` fractions, so the assertions
        isolate the single weight table from the phase implementations.
        """
        config = load_config()
        # The tilt-check sweep is exercised by TestSyntheticToolpaths on a real
        # path; this unit test isolates the weight table and the phase calls.
        config["toolpath"]["tilt_check"] = False
        joints = [
            {"r": 30.0, "theta": 0.0, "h": 100.0, "phi": 0.0},
            {"r": 30.0, "theta": 0.1, "h": 100.0, "phi": 0.0},
        ]
        frames = [
            {
                "t": 0.0, "r": 30.0, "theta": 0.0, "h": 100.0, "phi": 0.0,
                "r_s": 30.0, "theta_s": 0.0, "z_s": 100.0, "v_tip": 1.0,
                "is_rapid": False,
                "tip_xyz_wax": (30.0, 0.0, 100.0),
                "tool_axis_wax": (0.0, 0.0, -1.0),
            },
            {
                "t": 0.5, "r": 30.0, "theta": 0.1, "h": 100.0, "phi": 0.0,
                "r_s": 30.0, "theta_s": 0.1, "z_s": 100.0, "v_tip": 1.0,
                "is_rapid": False,
                "tip_xyz_wax": (30.0, 0.5, 100.0),
                "tool_axis_wax": (0.0, 0.0, -1.0),
            },
        ]

        def roughing(mesh, cfg, params, collector=None, on_progress=None):
            calls.append("roughing")
            on_progress(0.0, "Roughing")
            on_progress(1.0, "Roughing")
            return [dict(joint) for joint in joints], [False, False], ["roughing"] * 2, 0.1

        def finishing(
            mesh,
            cfg,
            params,
            diagnostics,
            theta_start,
            unreachable_samples=None,
            on_progress=None,
        ):
            calls.append("finishing")
            if error:
                diagnostics.add(
                    "SOFT_LIMIT_EXCEEDED",
                    "error",
                    "radial joint r=300.000 mm outside [-51.0, 135.0] mm",
                    axis="r",
                    value=300.0,
                )
            for fraction in (0.0, 0.5, 1.0):
                on_progress(fraction, "Finishing")
            return [], [], [], 0, 0.0

        def resample(path, rapid, stages, cfg, max_frames=None, on_progress=None):
            calls.append("resample")
            on_progress(0.0, "Resampling")
            on_progress(1.0, "Resampling")
            return [dict(joint) for joint in path], list(rapid), list(stages)

        def trajectory(path, rapid, cfg):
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
        seen: list[tuple[str, float, str]] = []
        calls: list[str] = []
        self._generate_with_stubbed_phases(
            lambda phase, fraction, message: seen.append((phase, fraction, message)),
            calls,
        )
        self.assertEqual(calls, [name for name, _low, _high in self.WEIGHTS])

        per_phase: dict[str, list[float]] = {}
        for phase, fraction, _message in seen:
            per_phase.setdefault(phase, []).append(fraction)
        self.assertEqual(
            list(per_phase), [name for name, _low, _high in self.WEIGHTS]
        )
        for phase, low, high in self.WEIGHTS:
            with self.subTest(phase=phase):
                self.assertAlmostEqual(per_phase[phase][0], low, places=9)
                self.assertAlmostEqual(per_phase[phase][-1], high, places=9)
        # Local 0.5 of the finishing phase is 75% of the wall clock.
        self.assertAlmostEqual(per_phase["finishing"][1], 0.395, places=9)
        self.assertEqual(len(seen), 13)

        fractions = [fraction for _phase, fraction, _message in seen]
        self.assertEqual(fractions, sorted(fractions), "global progress regressed")
        self.assertGreaterEqual(fractions[0], 0.01)
        self.assertLessEqual(fractions[-1], 0.98)
        self.assertEqual(
            {message for _phase, _fraction, message in seen},
            {"Roughing", "Finishing", "Resampling", "Trajectory", "Gouge check", "Feed check"},
        )

    def test_collector_errors_return_early_without_regressing(self):
        seen: list[tuple[str, float]] = []
        calls: list[str] = []
        result = self._generate_with_stubbed_phases(
            lambda phase, fraction, _message: seen.append((phase, fraction)),
            calls,
            error=True,
        )
        self.assertEqual(result.frames, [])
        self.assertIn("SOFT_LIMIT_EXCEEDED", {d.code for d in result.diagnostics})
        self.assertEqual(calls, ["roughing", "finishing"])
        fractions = [fraction for _phase, fraction in seen]
        self.assertEqual(fractions, sorted(fractions))
        self.assertGreaterEqual(fractions[0], 0.01)
        self.assertLessEqual(fractions[-1], 0.98)

    def test_zero_iteration_phases_still_emit_start_and_end(self):
        config = load_config()
        seen: list[float] = []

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
            [],
            [],
            config,
            on_progress=lambda fraction, message: seen.append(fraction),
        )
        self.assertEqual(seen, [0.0, 1.0])
        self.assertEqual(report.diagnostics, [])
        self.assertEqual(report.events, [])

    def test_job_cancelled_from_a_callback_aborts_the_generation(self):
        self.assertTrue(issubclass(toolpath_sim.JobCancelled, RuntimeError))
        seen: list[str] = []
        calls: list[str] = []

        def on_progress(phase, fraction, message):
            seen.append(phase)
            if phase == "finishing":
                raise toolpath_sim.JobCancelled("cancelled by DELETE")

        with self.assertRaises(toolpath_sim.JobCancelled):
            self._generate_with_stubbed_phases(on_progress, calls)

        self.assertEqual(calls, ["roughing", "finishing"])
        self.assertNotIn("resample", seen)
        self.assertNotIn("gouges", seen)
        self.assertNotIn("feed_class", seen)


class TestSoftLimitDiagnostics(ReleasesClassFixtures, unittest.TestCase):
    """A generation-time soft limit names its stage, joint range and pose."""

    _class_fixtures = ("config", "mesh", "result", "joints", "stages")

    #: Above the copy of the short stock the generator can reach (its floor is
    #: ``h_min - pivot_to_tip``), so finishing joints fail while the rest runs.
    H_LIMIT_LOW_MM = 120.0

    @classmethod
    def setUpClass(cls):
        cls.config = short_stock_config(
            **{"limits.h_limits_mm": [cls.H_LIMIT_LOW_MM, 231.0]}
        )
        cls.mesh = short_stock_target(
            cls.config, {"nose": 1.0, "chin": 0.6, "brow": 0.4}
        )
        captured: list[tuple[list[dict], list[str]]] = []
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

    def _h_diagnostic(self):
        matches = [
            diagnostic
            for diagnostic in self.result.diagnostics
            if diagnostic.code == "SOFT_LIMIT_EXCEEDED" and diagnostic.axis == "h"
        ]
        self.assertEqual(len(matches), 1, "one top-level diagnostic per axis")
        return matches[0]

    def test_generation_returns_no_frames_and_one_diagnostic_per_axis(self):
        self.assertEqual(self.result.frames, [])
        soft = [d for d in self.result.diagnostics if d.code == "SOFT_LIMIT_EXCEEDED"]
        self.assertEqual([d.axis for d in soft], ["h"])

    def test_the_diagnostic_names_the_stage_and_the_worst_pose(self):
        diagnostic = self._h_diagnostic()
        context = diagnostic.as_dict()["context"]
        self.assertIn(context["stage"], set(self.stages))
        first, last = context["joint_range"]
        self.assertLessEqual(first, last)
        self.assertGreaterEqual(context["runs"], 1)
        self.assertGreater(context["worst"]["overshoot"], 0.0)
        self.assertLess(context["worst"]["joints"]["h_mm"], self.H_LIMIT_LOW_MM)
        self.assertEqual(context["worst"]["bound"], self.H_LIMIT_LOW_MM)
        self.assertIn(context["stage"], diagnostic.message)
        self.assertIn("worst at", diagnostic.message)

    def test_the_post_pass_agrees_with_validate_joints(self):
        # `count` keeps the source validator's meaning: every violating joint,
        # not every run.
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
        self.assertEqual(self._h_diagnostic().count, expected)

    def test_the_collision_log_carries_the_located_runs(self):
        events = [
            event
            for event in self.result.collision_log["events"]
            if event["code"] == "SOFT_LIMIT_EXCEEDED"
        ]
        self.assertTrue(events)
        for event in events:
            self.assertEqual(event["axis"], "h")
            self.assertIsNone(event["frame_range"])
            self.assertIn(event["stage"], set(self.stages))
            self.assertIn(event["side"], ("low", "high"))
            self.assertEqual(event["limits"], [self.H_LIMIT_LOW_MM, 231.0])
            self.assertGreater(event["overshoot"], 0.0)
            self.assertEqual(
                set(event["joints"]), {"r_mm", "theta_deg", "h_mm", "phi_deg"}
            )
            self.assertEqual(set(event["wax"]), {"r_s_mm", "z_s_mm"})
            first, last = event["joint_range"]
            self.assertLessEqual(first, last)
        self.assertTrue(
            any(event["side"] == "low" for event in events),
            "raising the h floor is a low-side violation",
        )


@heavy
class TestFinishingMemoryBudget(ReleasesClassFixtures, unittest.TestCase):
    """Heavy tier: finishing on the full-size base head stays inside 512 MiB.

    Sampled with ``RssSampler`` (no ``clear_refs``) so the runner's own peak
    accounting is not disturbed. The unmodified code peaks at ~3,270 MiB here.
    """

    BUDGET_MB = 512.0

    def test_finishing_peak_rss_stays_inside_the_budget(self):
        config = load_config(target_mesh=None)
        base = face_sculpt.load_base_head(config)
        sculpt = face_sculpt.apply_facial_modifications(base, SLIDERS_DEMO, config).mesh
        params = _demo_params(config)
        collector = kinematics.DiagnosticCollector()
        rough = toolpath_sim.build_roughing(sculpt, config, params, collector)
        with RssSampler() as meter:
            toolpath_sim.build_finishing(sculpt, config, params, collector, rough[3], [])
        self.assertLessEqual(
            meter.peak_mb,
            self.BUDGET_MB,
            f"finishing peaked at {meter.peak_mb:.0f} MiB (started at {meter.start_mb:.0f})",
        )

class TestBoxStockRoughing(unittest.TestCase):
    """Box stock: circumradius rings, the azimuth wax filter, vertical retracts.

    Roughing only (not the whole pipeline): the invariants are about the rings and
    the links, and this keeps the default tier inside its memory budget.
    """

    @staticmethod
    def _target() -> trimesh.Trimesh:
        """A small target on the axis, so the shadow stays inside the stock."""

        mesh = trimesh.creation.cylinder(radius=15.0, height=40.0, sections=64)
        mesh.apply_translation([0.0, 0.0, 31.0])
        return mesh

    @classmethod
    def _rough(cls, config):
        collector = kinematics.DiagnosticCollector()
        joints, rapid, stages, theta = toolpath.roughing.build_roughing(
            cls._target(), config, _demo_params(config), collector
        )
        return (joints, rapid, stages, theta), collector

    @staticmethod
    def _wax_radius(joint, config) -> float:
        """``r_s`` of a joint (roughing is always at phi = 0)."""

        return float(joint["r"]) - float(config["arm_radial_offset_mm"]) - float(
            config["pivot_to_tip_mm"]
        ) * math.sin(float(joint["phi"]))

    def test_rings_start_at_the_circumradius_and_stay_on_the_wax(self):
        config = box_config()
        (joints, rapid, stages, _theta), collector = self._rough(config)
        stock = config["stock"]
        reach = tool_model.radial_support_extent(0.0, config)
        stepover = float(_demo_params(config)["rough_stepover_mm"])
        cuts = [
            joint
            for joint, is_rapid, stage in zip(joints, rapid, stages)
            if stage == "roughing" and not is_rapid
        ]
        self.assertGreater(len(cuts), 200)
        radii = [abs(self._wax_radius(joint, config)) for joint in cuts]
        self.assertGreater(max(radii), 40.0 + reach, "the rings start at the circumradius")
        self.assertLessEqual(
            max(radii), stock_geometry.stock_circumradius(stock) + reach + 1e-6
        )
        for joint in cuts:
            r_s = self._wax_radius(joint, config)
            azimuth = float(joint["theta"]) + (0.0 if r_s >= 0.0 else math.pi)
            self.assertLessEqual(
                abs(r_s),
                stock_geometry.stock_radius_at(azimuth, stock) + reach + stepover + 1e-6,
                f"a cut at r_s={r_s:.3f} lies outside the wax at {azimuth:.4f} rad",
            )
        self.assertEqual([d for d in collector.as_list() if d.severity == "error"], [])

    def test_a_wide_box_retracts_vertically_on_the_negative_branch(self):
        config = box_config(X_stock_mm=120.0, Y_stock_mm=100.0)
        (joints, rapid, stages, _theta), collector = self._rough(config)
        lo, hi = (float(value) for value in config["limits"]["r_limits_mm"])
        self.assertEqual(
            [j["r"] for j in joints if not (lo - 1e-9 <= float(j["r"]) <= hi + 1e-9)],
            [],
            "a roughing joint leaves r_limits_mm",
        )
        self.assertEqual([d for d in collector.as_list() if d.severity == "error"], [])
        stock = config["stock"]
        safe_h = (
            float(stock["H_stock_mm"])
            + float(stock["retract_clearance_mm"])
            + float(config["pivot_to_tip_mm"])
        )
        lifts = [
            index
            for index in range(1, len(joints))
            if stages[index] == "roughing_link"
            and rapid[index]
            and abs(float(joints[index]["h"]) - safe_h) <= 1e-9
            and abs(float(joints[index]["r"]) - float(joints[index - 1]["r"])) <= 1e-9
            and abs(float(joints[index]["theta"]) - float(joints[index - 1]["theta"]))
            <= 1e-9
        ]
        self.assertTrue(lifts, "no vertical lift to H_stock + retract_clearance_mm")

    def test_a_cylinder_never_needs_a_vertical_retract(self):
        config = legacy_cylinder_config()
        (joints, rapid, stages, _theta), collector = self._rough(config)
        stock = config["stock"]
        reach = tool_model.radial_support_extent(0.0, config)
        lo, hi = (float(value) for value in config["limits"]["r_limits_mm"])
        self.assertEqual(
            [j["r"] for j in joints if not (lo - 1e-9 <= float(j["r"]) <= hi + 1e-9)],
            [],
        )
        cuts = [
            abs(self._wax_radius(joint, config))
            for joint, is_rapid, stage in zip(joints, rapid, stages)
            if stage == "roughing" and not is_rapid
        ]
        self.assertLessEqual(max(cuts), float(stock["R_stock_mm"]) + reach + 1e-6)
        self.assertEqual([d for d in collector.as_list() if d.severity == "error"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)

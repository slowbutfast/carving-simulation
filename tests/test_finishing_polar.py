"""Fixed-wrist polar finishing tests (replaces the phi-search test_finishing)."""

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

import face_sculpt  # noqa: E402
import kinematics  # noqa: E402
import tool_model  # noqa: E402
import toolpath.finishing as finishing  # noqa: E402
import toolpath.heightmap as heightmap  # noqa: E402
import toolpath.roughing as roughing  # noqa: E402
from toolpath import stock_model  # noqa: E402
from toolpath.path_builder import PathBuilder  # noqa: E402
from tests._fixtures import _demo_params, box_config, load_config  # noqa: E402
from tests._tiers import heavy  # noqa: E402


def _wax_rs(joint, config):
    return float(joint["r"]) - float(config["arm_radial_offset_mm"])


def _wax_zs(joint, config):
    return (
        float(joint["h"])
        - float(config["pivot_to_tip_mm"])
        - float(config["arm_to_pivot_z_mm"])
    )


class TestTargetRuns(unittest.TestCase):
    def test_short_gap_is_bridged_and_long_gap_splits(self):
        thetas = np.linspace(0.0, 0.5, 51)
        on = np.ones(thetas.shape, dtype=bool)
        on[20:24] = False  # gap of 3 samples (~3 mm of arc at r = 30)
        runs = finishing._target_runs(thetas, on, radius=30.0, bridge=8.0)
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0][0], 0)
        self.assertEqual(runs[0][-1], 50)
        # A wider gap splits: 28 samples x 0.3 mm of arc > 8 mm.
        on = np.ones(thetas.shape, dtype=bool)
        on[10:38] = False
        runs = finishing._target_runs(thetas, on, radius=30.0, bridge=8.0)
        self.assertEqual(len(runs), 2)
        self.assertEqual(runs[0][-1], 9)
        self.assertEqual(runs[1][0], 38)


class TestFinishingDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = box_config(X_stock_mm=60.0, Y_stock_mm=60.0, H_stock_mm=40.0)
        cls.mesh = trimesh.creation.box(extents=(30.0, 30.0, 8.0))
        cls.mesh.apply_translation([0.0, 0.0, 16.0])
        cls.params = _demo_params(cls.config)
        cls.z_floor = heightmap.relief_floor(cls.config)
        cls.hm = heightmap.build(cls.mesh, cls.config, cls.z_floor)
        cls.collector = kinematics.DiagnosticCollector()
        # Finishing shares the in-process stock with roughing, so rough first.
        cls.model = stock_model.build(cls.config, cls.hm)
        roughing.build_roughing(
            cls.mesh,
            cls.config,
            cls.params,
            cls.collector,
            heightmap=cls.hm,
            stock_model=cls.model,
        )
        (
            cls.joints,
            cls.rapid,
            cls.stages,
            cls.cuts,
            cls.unreachable,
        ) = finishing.build_finishing(
            cls.mesh,
            cls.config,
            cls.params,
            cls.collector,
            heightmap=cls.hm,
            stock_model=cls.model,
        )

    def _finishing(self):
        return [
            joint
            for joint, is_rapid, stage in zip(self.joints, self.rapid, self.stages)
            if stage == "finishing" and not is_rapid
        ]

    def test_no_pose_sits_below_the_drop_cut_height(self):
        cuts = self._finishing()
        self.assertGreater(len(cuts), 100)
        rng = np.random.default_rng(3)
        sample = [cuts[index] for index in rng.choice(len(cuts), size=min(400, len(cuts)), replace=False)]
        for joint in sample:
            rs = _wax_rs(joint, self.config)
            theta = float(joint["theta"])
            drop = float(self.hm.drop_cut([rs], [theta])[0])
            self.assertGreaterEqual(_wax_zs(joint, self.config), drop - 1e-6)

    def test_pole_residual_matches_the_target_range(self):
        residual = [
            d for d in self.collector.as_list() if d.code == "POLE_RESIDUAL"
        ]
        self.assertEqual(len(residual), 1)
        self.assertEqual(residual[0].severity, "info")
        r_min = finishing.r_ring_min(self.config)
        radii = np.linspace(0.0, r_min, 12)
        angles = np.linspace(0.0, 2.0 * math.pi, 72, endpoint=False)
        rr, aa = np.meshgrid(radii, angles, indexing="ij")
        top = float(self.mesh.bounds[1][2]) + 1.0
        origins = np.column_stack(
            [
                rr.reshape(-1) * np.cos(aa.reshape(-1)),
                rr.reshape(-1) * np.sin(aa.reshape(-1)),
                np.full(rr.size, top),
            ]
        )
        directions = np.tile([0.0, 0.0, -1.0], (rr.size, 1))
        locations, _index, _ = self.mesh.ray.intersects_location(
            origins, directions, multiple_hits=False
        )
        self.assertGreater(len(locations), 0)
        heights = np.asarray(locations)[:, 2]
        measured = float(heights.max() - heights.min())
        self.assertAlmostEqual(float(residual[0].value), measured, delta=0.25)

    def test_finishing_feeds_by_slicing(self):
        cuts = self._finishing()
        tips = []
        for joint in cuts:
            fk = kinematics.forward_kinematics(
                float(joint["r"]), float(joint["theta"]), float(joint["h"]), self.config
            )
            tips.append((np.asarray(fk.tip_xyz_wax), float(joint["theta"])))
        lengths = {"slice": 0.0, "broadside": 0.0, "plunge": 0.0}
        for (a_tip, a_theta), (b_tip, b_theta) in zip(tips, tips[1:]):
            direction = b_tip - a_tip
            length = float(np.linalg.norm(direction))
            if length <= 1e-12 or abs(b_theta - a_theta) > 0.5:
                continue
            pose = tool_model.tool_pose(b_tip, b_theta, 0.0, self.config)
            lengths[tool_model.feed_class(direction, pose, self.config)] += length
        total = sum(lengths.values())
        self.assertGreater(total, 0.0)
        self.assertGreaterEqual(lengths["slice"] / total, 0.90)

    def test_back_wedge_is_covered_inside_the_negative_travel(self):
        r_min = abs(float(self.config["limits"]["r_limits_mm"][0]))
        wedge = [
            joint
            for joint in self._finishing()
            if _wax_rs(joint, self.config) < 0.0
            and abs(_wax_rs(joint, self.config)) <= r_min + 1e-9
            and abs(float(joint["theta"])) <= math.radians(12.0)
        ]
        self.assertTrue(wedge, "no -r back-wedge finishing cuts")
        codes = {d.code for d in self.collector.as_list()}
        self.assertNotIn("BACK_WEDGE_UNREACHED", codes)


class TestBackWedgeUnreached(unittest.TestCase):
    def test_a_wide_x_box_reports_the_back_wedge(self):
        config = box_config(X_stock_mm=120.0, Y_stock_mm=100.0)
        target = trimesh.creation.box(extents=(110.0, 30.0, 20.0))
        target.apply_translation([0.0, 0.0, 30.0])
        collector = kinematics.DiagnosticCollector()
        finishing.build_finishing(
            target, config, _demo_params(config), collector
        )
        codes = {d.code: d for d in collector.as_list()}
        self.assertIn("BACK_WEDGE_UNREACHED", codes)
        self.assertGreater(float(codes["BACK_WEDGE_UNREACHED"].value), 0.0)


def _base_params(config):
    params = dict(config["toolpath"])
    params["rapid_clearance_mm"] = float(
        config["stock"].get("retract_clearance_mm", 6.0)
    )
    params["rough_stepdown_mm"] = 8.0
    params["rough_stepover_mm"] = 1.75
    params["finish_stepover_mm"] = float(
        config["presets"]["demo"]["finish_stepover_mm"]
    )
    return params


def _pocket_fixture():
    """A 2 mm-wide, 16 mm-deep pocket between two walls (shaft-blocking)."""

    config = box_config(X_stock_mm=60.0, Y_stock_mm=60.0, H_stock_mm=40.0)
    base = trimesh.creation.box(extents=(40.0, 40.0, 30.0))
    base.apply_translation([0.0, 0.0, 15.0])
    slot = trimesh.creation.box(extents=(2.0, 40.0, 16.0))
    slot.apply_translation([0.0, 0.0, 22.0])
    return config, base.difference(slot, engine="manifold")


class TestShaftBlockedArea(unittest.TestCase):
    def test_a_narrow_pocket_reports_shaft_blocked_area(self):
        config, mesh = _pocket_fixture()
        z_floor = heightmap.relief_floor(config)
        hm = heightmap.build(mesh, config, z_floor)
        params = _base_params(config)
        collector = kinematics.DiagnosticCollector()
        model = stock_model.build(config, hm)
        roughing.build_roughing(
            mesh, config, params, collector, heightmap=hm, stock_model=model
        )
        finishing.build_finishing(
            mesh, config, params, collector, heightmap=hm, stock_model=model
        )
        codes = {diagnostic.code: diagnostic for diagnostic in collector.as_list()}
        self.assertIn("SHAFT_BLOCKED_AREA", codes)
        self.assertEqual(codes["SHAFT_BLOCKED_AREA"].severity, "warning")
        self.assertGreater(float(codes["SHAFT_BLOCKED_AREA"].value), 0.0)


class TestFinishingRapidsStayAboveTheStock(unittest.TestCase):
    def test_rapids_only_at_or_above_h_stock(self):
        config, mesh = _pocket_fixture()
        z_floor = heightmap.relief_floor(config)
        hm = heightmap.build(mesh, config, z_floor)
        params = _base_params(config)
        collector = kinematics.DiagnosticCollector()
        model = stock_model.build(config, hm)
        roughing.build_roughing(
            mesh, config, params, collector, heightmap=hm, stock_model=model
        )
        joints, rapid, stages, _cuts, _unreachable = finishing.build_finishing(
            mesh, config, params, collector, heightmap=hm, stock_model=model
        )
        height = float(config["stock"]["H_stock_mm"])
        previous_z = None
        checked = 0
        for joint, is_rapid, stage in zip(joints, rapid, stages):
            z_s = _wax_zs(joint, config)
            if is_rapid and stage == "finishing_link":
                self.assertGreaterEqual(z_s, height - 1e-6)
                if previous_z is not None:
                    self.assertGreaterEqual(
                        previous_z, height - 1e-6,
                        "a finishing rapid starts below H_stock",
                    )
                    checked += 1
            previous_z = z_s
        self.assertGreater(checked, 5)


class TestFinishingSegmentGate(unittest.TestCase):
    """The gate must cover the swept segment, not just its two endpoints."""

    def test_a_finishing_segment_that_dips_between_two_clear_samples_is_not_emitted(self):
        # The arithmetic under test is the interpolation, so use a point-sized
        # shaft probe: every silhouette sample enters the gate identically, and
        # a point keeps the synthetic ridge local to the segment. The 1.0 mm
        # margin makes the gate probe the midpoint of the 2 mm segment.
        config = box_config(X_stock_mm=40.0, Y_stock_mm=40.0, H_stock_mm=40.0)
        config["toolpath"] = {
            **config["toolpath"],
            "shaft_lateral_margin_mm": 1.0,
            "shaft_clearance_tol_mm": 0.25,
        }
        span, cell, z_floor = 16.0, 0.25, 5.0
        count = int(math.ceil(2.0 * span / cell)) + 1
        hm = heightmap.Heightmap(
            grid=np.full((count, count), z_floor),
            x0=-span,
            y0=-span,
            cell=cell,
            z_floor=z_floor,
            silhouette=heightmap.silhouette(config),
        )
        model = stock_model.build(config, hm)
        model.silhouette = np.array(
            [[0.0, 0.0, float(config["tool"]["blade_length_mm"])]]
        )
        model.grid[:] = z_floor

        radius = 10.0
        thetas = np.array([0.0, 2.0 / radius])  # 2 mm of arc apart
        drops = np.array([5.1, 7.0])  # the midpoint z_tip is lower than 7.0
        midpoint = float(thetas.mean())
        mx = radius * math.cos(midpoint)
        my = radius * math.sin(midpoint)
        ridge_i = int(round((mx - model.x0) / model.cell))
        ridge_j = int(round((my - model.y0) / model.cell))
        model.grid[ridge_i, ridge_j] = 20.0

        # Both endpoint poses clear; only the interpolated midpoint sees the ridge.
        self.assertTrue(
            bool(np.all(model.clears(np.full(2, radius), thetas, drops)))
        )

        builder = PathBuilder(config, kinematics.DiagnosticCollector())
        z_safe = float(config["stock"]["H_stock_mm"]) + float(
            config["stock"]["retract_clearance_mm"]
        )
        cuts, cleared = finishing._emit_ring(
            builder,
            radius=radius,
            sign=1.0,
            thetas=thetas,
            drops=drops,
            z_floor=z_floor,
            bridge=8.0,
            z_safe=z_safe,
            home=(radius, 0.0, z_safe),
            config=config,
            model=model,
        )

        self.assertEqual(cuts, 2)
        self.assertTrue(bool(np.all(cleared)))
        finishing_moves = [
            index for index, stage in enumerate(builder.stages) if stage == "finishing"
        ]
        self.assertEqual(len(finishing_moves), 2)
        self.assertIn(
            "finishing_link",
            builder.stages[finishing_moves[0] + 1 : finishing_moves[1]],
            "the second sample was emitted without a vertical link",
        )


@heavy
class TestDefaultShaftBlockedArea(unittest.TestCase):
    def test_default_demo_shaft_blocked_area_is_at_most_five_percent(self):
        import toolpath_sim

        config = load_config()
        mesh = face_sculpt.load_base_head(config)
        result = toolpath_sim.generate_synthetic_carve_path(mesh, config, preset="demo")
        blocked = [
            d for d in result.diagnostics if d.code == "SHAFT_BLOCKED_AREA"
        ]
        if blocked:
            self.assertLessEqual(float(blocked[0].value), 5.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)

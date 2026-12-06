"""Fixed-wrist relief roughing tests on the default demo_head box target."""

from __future__ import annotations

import copy
import math
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import face_sculpt  # noqa: E402
import kinematics  # noqa: E402
import stock_geometry  # noqa: E402
import toolpath.heightmap as heightmap  # noqa: E402
import toolpath.roughing as roughing  # noqa: E402
from toolpath import stock_model  # noqa: E402
from tests._fixtures import _demo_params, box_config, load_config  # noqa: E402
from tests.test_stock_model import _poses_from_joints, replay_violations  # noqa: E402


def _wax_rs(joint, config):
    return float(joint["r"]) - float(config["arm_radial_offset_mm"])


def _wax_zs(joint, config):
    return (
        float(joint["h"])
        - float(config["pivot_to_tip_mm"])
        - float(config["arm_to_pivot_z_mm"])
    )


class TestReliefRoughing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import trimesh
        from tests._fixtures import box_config

        # A small box fixture keeps the default tier inside its wall budget; the
        # demo_head floor is pinned by the heavy class below.
        cls.config = box_config(X_stock_mm=60.0, Y_stock_mm=60.0, H_stock_mm=40.0)
        cls.mesh = trimesh.creation.box(extents=(30.0, 30.0, 8.0))
        cls.mesh.apply_translation([0.0, 0.0, 16.0])
        cls.params = _demo_params(cls.config)
        cls.z_floor = heightmap.relief_floor(cls.config)
        cls.hm = heightmap.build(cls.mesh, cls.config, cls.z_floor)
        cls.collector = kinematics.DiagnosticCollector()
        cls.joints, cls.rapid, cls.stages, _ = roughing.build_roughing(
            cls.mesh, cls.config, cls.params, cls.collector, heightmap=cls.hm
        )

    def _cuts(self):
        return [
            joint
            for joint, is_rapid, stage in zip(self.joints, self.rapid, self.stages)
            if stage == "roughing" and not is_rapid
        ]

    def test_roughing_stops_at_the_relief_floor(self):
        cuts = self._cuts()
        self.assertTrue(cuts, "roughing emitted no cuts")
        lowest = min(_wax_zs(joint, self.config) for joint in cuts)
        self.assertAlmostEqual(lowest, self.z_floor, places=6)
        self.assertTrue(
            all(_wax_zs(joint, self.config) >= self.z_floor - 1e-9 for joint in cuts)
        )

    def test_no_roughing_cut_gouges_the_allowance(self):
        cuts = self._cuts()
        allowance = float(self.config["stock"]["finish_allowance_mm"])
        rng = np.random.default_rng(5)
        sample = [cuts[index] for index in rng.choice(len(cuts), size=min(400, len(cuts)), replace=False)]
        for joint in sample:
            rs = _wax_rs(joint, self.config)
            theta = float(joint["theta"])
            drop = float(self.hm.drop_cut([rs], [theta])[0])
            z_s = _wax_zs(joint, self.config)
            if z_s <= self.z_floor + 1e-9:
                # The floor level clears empty columns only; there is no target
                # above the floor there, so the finishing allowance does not apply.
                self.assertGreaterEqual(z_s, drop - 1e-6)
            else:
                self.assertGreaterEqual(z_s, drop + allowance - 1e-6)

    def test_plunges_enter_previously_cut_columns(self):
        # Group the cut columns by their level.
        levels = sorted({round(_wax_zs(joint, self.config), 6) for joint in self._cuts()})
        cut_columns = {level: set() for level in levels}
        for joint in self._cuts():
            level = round(_wax_zs(joint, self.config), 6)
            cut_columns[level].add(
                (round(_wax_rs(joint, self.config), 4), round(float(joint["theta"]), 6))
            )
        checked = 0
        for index in range(1, len(self.joints)):
            if self.stages[index] != "roughing_link" or self.rapid[index]:
                continue
            joint = self.joints[index]
            level = round(_wax_zs(joint, self.config), 6)
            if level not in cut_columns:
                continue
            if level == max(levels):
                continue  # the top level plunges into wax by construction
            # Levels descend, so the previous level is the next one up.
            previous = levels[levels.index(level) + 1]
            column = (round(_wax_rs(joint, self.config), 4), round(float(joint["theta"]), 6))
            self.assertIn(
                column,
                cut_columns[previous],
                f"plunge at level {level} was not cut at {previous}",
            )
            checked += 1
        self.assertGreater(checked, 10)

    def test_pole_pass_is_present_when_the_pole_disk_is_cuttable(self):
        # demo_head's nose occupies the pole disk above every roughing level, so
        # there is no roughing pole pass. A ring target leaves the disk empty and
        # the pass must appear.
        import trimesh
        from tests._fixtures import box_config

        config = box_config()
        outer = trimesh.creation.cylinder(radius=20.0, height=10.0, sections=64)
        outer.apply_translation([0.0, 0.0, 25.0])
        inner = trimesh.creation.cylinder(radius=6.0, height=14.0, sections=64)
        inner.apply_translation([0.0, 0.0, 25.0])
        target = outer.difference(inner, engine="manifold")
        collector = kinematics.DiagnosticCollector()
        joints, rapid, stages, _ = roughing.build_roughing(
            target, config, _demo_params(config), collector
        )
        pole = [
            joint
            for joint, is_rapid, stage in zip(joints, rapid, stages)
            if stage == "roughing"
            and not is_rapid
            and abs(_wax_rs(joint, config)) <= 1e-9
        ]
        self.assertTrue(pole, "no roughing pole pass")
        thetas = [float(joint["theta"]) for joint in pole]
        self.assertGreaterEqual(max(thetas) - min(thetas), math.pi - 1e-6)

    def test_no_joint_violates_limits(self):
        errors = [d for d in self.collector.as_list() if d.severity == "error"]
        self.assertEqual(errors, [])
        lo, hi = (float(v) for v in self.config["limits"]["r_limits_mm"])
        for joint in self.joints:
            self.assertTrue(lo - 1e-9 <= float(joint["r"]) <= hi + 1e-9)

    def test_stepdown_validation(self):
        raw = copy.deepcopy(self.config)
        raw.pop("geometry", None)
        raw["toolpath"]["rough_stepdown_mm"] = 13.0
        with self.assertRaises(kinematics.ConfigError) as caught:
            kinematics.load_config(raw)
        self.assertIn("rough_stepdown_mm", str(caught.exception))


class TestDemoReliefFloor(unittest.TestCase):
    """Heavy: the committed demo_head box target stops at z_floor 20.5."""

    @unittest.skipUnless(__import__("os").environ.get("RUN_HEAVY_TESTS") == "1", "heavy")
    def test_demo_roughing_stops_at_20_5(self):
        config = load_config()
        mesh = face_sculpt.load_base_head(config)
        z_floor = float(config["target_placement"]["z_floor"])
        self.assertAlmostEqual(z_floor, 20.5, places=6)
        hm = heightmap.build(mesh, config, z_floor)
        collector = kinematics.DiagnosticCollector()
        joints, rapid, stages, _ = roughing.build_roughing(
            mesh, config, _demo_params(config), collector, heightmap=hm
        )
        cuts = [
            joint
            for joint, is_rapid, stage in zip(joints, rapid, stages)
            if stage == "roughing" and not is_rapid
        ]
        self.assertAlmostEqual(
            min(_wax_zs(joint, config) for joint in cuts), z_floor, places=6
        )


def _base_params(config):
    params = dict(config["toolpath"])
    params["rapid_clearance_mm"] = float(
        config["stock"].get("retract_clearance_mm", 6.0)
    )
    return params


def _levels(config, params, z_floor):
    stepdown = float(params["rough_stepdown_mm"])
    top = float(config["stock"]["H_stock_mm"]) - stepdown
    levels = []
    level = top
    while level > z_floor + 1e-9:
        levels.append(level)
        level -= stepdown
    levels.append(float(z_floor))
    return levels


class TestRingOverlapValidation(unittest.TestCase):
    def test_ridge_leaving_stepover_is_rejected(self):
        raw = copy.deepcopy(load_config())
        raw.pop("geometry", None)
        raw["toolpath"]["rough_stepover_mm"] = 2.0
        raw["presets"]["demo"]["rough_stepover_mm"] = 2.0
        with self.assertRaises(kinematics.ConfigError) as caught:
            kinematics.load_config(raw)
        message = str(caught.exception)
        self.assertIn("rough_stepover_mm", message)
        self.assertIn("1.75", message)

    def test_ring_overlapping_stepover_is_accepted(self):
        raw = copy.deepcopy(load_config())
        raw.pop("geometry", None)
        raw["toolpath"]["rough_stepover_mm"] = 1.75
        raw["presets"]["demo"]["rough_stepover_mm"] = 1.75
        kinematics.load_config(raw)  # must not raise


class TestFlatSlabRidge(unittest.TestCase):
    def test_roughing_leaves_no_ridge_between_rings(self):
        import trimesh

        config = box_config(X_stock_mm=60.0, Y_stock_mm=60.0, H_stock_mm=40.0)
        slab = trimesh.creation.box(extents=(40.0, 40.0, 10.0))
        slab.apply_translation([0.0, 0.0, 15.0])  # top at z = 20
        z_floor = heightmap.relief_floor(config)
        hm = heightmap.build(slab, config, z_floor)
        params = _base_params(config)
        params["rough_stepdown_mm"] = 8.0
        params["rough_stepover_mm"] = 1.75
        model = stock_model.build(config, hm)
        roughing.build_roughing(
            slab,
            config,
            params,
            kinematics.DiagnosticCollector(),
            heightmap=hm,
            stock_model=model,
        )
        levels = _levels(config, params, z_floor)
        allowance = float(config["stock"]["finish_allowance_mm"])
        lowest_cuttable = min(level for level in levels if level >= 20.0 + allowance)
        xs = model.x0 + np.arange(model.grid.shape[0]) * model.cell
        xx, yy = np.meshgrid(xs, xs, indexing="ij")
        inside = (np.abs(xx) <= 17.0) & (np.abs(yy) <= 17.0)
        values = model.grid[inside]
        self.assertGreater(values.size, 1000)
        self.assertLessEqual(float(values.max()), lowest_cuttable + model.cell + 1e-6)
        self.assertGreaterEqual(float(values.min()), lowest_cuttable - 1e-6)


class TestGrooveShaftClearance(unittest.TestCase):
    """A 2 mm-wide groove is left above the depth where the shaft meets the walls."""

    @classmethod
    def setUpClass(cls):
        import trimesh

        cls.config = box_config(X_stock_mm=60.0, Y_stock_mm=60.0, H_stock_mm=40.0)
        base = trimesh.creation.box(extents=(40.0, 40.0, 30.0))
        base.apply_translation([0.0, 0.0, 15.0])
        slot = trimesh.creation.box(extents=(2.0, 40.0, 16.0))
        slot.apply_translation([0.0, 0.0, 22.0])  # z 14..30, 2 mm wide
        cls.mesh = base.difference(slot, engine="manifold")
        cls.z_floor = heightmap.relief_floor(cls.config)
        cls.hm = heightmap.build(cls.mesh, cls.config, cls.z_floor)
        cls.params = _base_params(cls.config)
        cls.params["rough_stepdown_mm"] = 8.0
        cls.params["rough_stepover_mm"] = 1.75
        cls.model = stock_model.build(cls.config, cls.hm)
        cls.joints, cls.rapid, cls.stages, _ = roughing.build_roughing(
            cls.mesh,
            cls.config,
            cls.params,
            kinematics.DiagnosticCollector(),
            heightmap=cls.hm,
            stock_model=cls.model,
        )

    def test_no_emitted_pose_fails_the_replayed_clearance(self):
        poses = _poses_from_joints(self.joints, self.rapid, self.stages, self.config)
        violations = replay_violations(poses, self.config, self.z_floor)
        self.assertEqual(violations, [], f"{len(violations)} groove poses fail clearance")

    def test_groove_stops_before_the_shaft_enters_the_walls(self):
        levels = _levels(self.config, self.params, self.z_floor)
        highest = max(levels)
        slot = [
            _wax_zs(joint, self.config)
            for joint, stage, is_rapid in zip(self.joints, self.stages, self.rapid)
            if stage == "roughing"
            and not is_rapid
            and abs(_wax_rs(joint, self.config) * math.cos(float(joint["theta"])))
            < 1.0
        ]
        self.assertTrue(slot, "roughing never entered the groove")
        self.assertLess(min(slot), highest - 1e-6)
        self.assertGreater(min(slot), 16.0 + 1e-6)
        self.assertGreaterEqual(min(slot), self.z_floor - 1e-9)

    def test_descents_below_the_stock_top_are_non_rapid(self):
        height = float(self.config["stock"]["H_stock_mm"])
        descents = [
            index
            for index in range(1, len(self.joints))
            if self.stages[index] == "roughing_link"
            and not self.rapid[index]
            and _wax_zs(self.joints[index], self.config) < height - 1e-6
        ]
        self.assertTrue(descents, "no non-rapid descent below H_stock")


class TestRoughingSpacingInsideTheGuardBand(unittest.TestCase):
    def test_roughing_sample_spacing_stays_inside_the_guard_band_coverage(self):
        config = load_config()
        tool = config["tool"]
        margin = float(config["toolpath"]["shaft_lateral_margin_mm"])
        shaft = float(tool["shaft_radius_mm"])
        bound = 2.0 * math.sqrt(2.0 * shaft * margin + margin * margin)
        radius = stock_geometry.stock_circumradius(config["stock"])
        ordered = roughing._ring_passes(
            radius, config, float(config["toolpath"]["finish_arc_step_mm"])
        )
        forward = [theta for _azimuth, theta, sign in ordered if sign > 0.0]
        self.assertGreater(len(forward), 1)
        spacings = [
            abs(second - first) * radius
            for first, second in zip(forward, forward[1:])
        ]
        self.assertLessEqual(max(spacings), bound + 1e-9)


class TestRoughingRapidsStayAboveTheStock(unittest.TestCase):
    def test_rapids_only_at_or_above_h_stock(self):
        import trimesh

        config = box_config(X_stock_mm=60.0, Y_stock_mm=60.0, H_stock_mm=40.0)
        slab = trimesh.creation.box(extents=(40.0, 40.0, 10.0))
        slab.apply_translation([0.0, 0.0, 15.0])
        z_floor = heightmap.relief_floor(config)
        hm = heightmap.build(slab, config, z_floor)
        model = stock_model.build(config, hm)
        joints, rapid, stages, _ = roughing.build_roughing(
            slab,
            config,
            _base_params(config),
            kinematics.DiagnosticCollector(),
            heightmap=hm,
            stock_model=model,
        )
        height = float(config["stock"]["H_stock_mm"])
        previous_z = None
        checked = 0
        for joint, is_rapid in zip(joints, rapid):
            z_s = _wax_zs(joint, config)
            if is_rapid:
                self.assertGreaterEqual(z_s, height - 1e-6)
                if previous_z is not None:
                    self.assertGreaterEqual(
                        previous_z,
                        height - 1e-6,
                        "a rapid segment starts below H_stock",
                    )
                    checked += 1
            previous_z = z_s
        self.assertGreater(checked, 5)


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""In-process stock model ``W`` and the independent replay oracle.

``W(x, y)`` is the top of the remaining wax on the heightmap grid. It starts at
``H_stock`` inside the stock footprint and ``-inf`` outside; every emitted cut
lowers it to the tip z under the kerf-inflated blade footprint; and every
cutting or link pose must keep its *unheated* silhouette above ``W``.

The replay oracle below is coded from the dimensions in ``machine_config`` and
``machine_geometry`` alone: it never imports ``toolpath.stock_model`` to check a
path, so it cannot inherit a bug from the generator.
"""

from __future__ import annotations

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

import face_sculpt  # noqa: E402
import kinematics  # noqa: E402
import stock_geometry  # noqa: E402
import toolpath.heightmap as heightmap  # noqa: E402
import toolpath_sim  # noqa: E402
from toolpath import stock_model  # noqa: E402
from tests._fixtures import box_config, load_config  # noqa: E402
from tests._tiers import heavy  # noqa: E402

CUT_STAGES = ("roughing", "finishing")


# ---------------------------------------------------------------------------
# Replay oracle (independent of toolpath.stock_model)
# ---------------------------------------------------------------------------


def _unheated_samples(config) -> np.ndarray:
    """Unheated silhouette samples ``(a_n, a_w, z_offset)`` from tool dims."""

    tool = config["tool"]
    heated = float(tool.get("heated_length_mm", tool["blade_length_mm"]))
    samples: list[tuple[float, float, float]] = []

    def disk(radius: float, z_offset: float, angles: int = 24) -> None:
        for ring in (0.0, 0.5 * radius, radius):
            if ring <= 0.0:
                samples.append((0.0, 0.0, z_offset))
                continue
            for index in range(angles):
                angle = 2.0 * math.pi * index / angles
                samples.append((ring * math.cos(angle), ring * math.sin(angle), z_offset))

    disk(float(tool["shaft_radius_mm"]), float(tool["blade_length_mm"]))
    body = float(tool.get("body_radius_mm", 0.0))
    if body > 0.0:
        disk(body, 75.0)
    envelope = tool.get("head_envelope")
    half = envelope.get("half_extents_mm") if isinstance(envelope, dict) else None
    if half is not None:
        clearance = float(tool.get("head_clearance_mm", 0.0))
        hn, hw = float(half[0]), float(half[1])
        for a_n in (-hn, 0.0, hn):
            for a_w in (-hw, 0.0, hw):
                samples.append((a_n, a_w, clearance))
    array = np.asarray(samples, dtype=np.float64)
    return array[array[:, 2] >= heated - 1e-9]


class _ReplayField:
    """A height field with the same blade footprint the generator describes."""

    def __init__(self, config, z_floor: float, cell: float = 0.25) -> None:
        stock = config["stock"]
        tool = config["tool"]
        self.cell = cell
        self.stock = stock
        self.height = float(stock["H_stock_mm"])
        self.tol = float(config.get("toolpath", {}).get("shaft_clearance_tol_mm", 0.25))
        self.half_n = 0.5 * float(tool["blade_thickness_mm"]) + float(tool["melt_kerf_mm"])
        self.half_w = 0.5 * float(tool["blade_width_mm"]) + float(tool["melt_kerf_mm"])
        sil = _unheated_samples(config)
        pad = float(np.max(np.hypot(sil[:, 0], sil[:, 1]))) if len(sil) else 0.0
        circum = stock_geometry.stock_circumradius(stock)
        half = circum + pad
        count = max(2, int(math.ceil(2.0 * half / cell)) + 1)
        self.x0 = -half
        self.y0 = -half
        self.n = count
        self.grid = np.full((count, count), -np.inf, dtype=np.float64)
        xs = self.x0 + np.arange(count) * cell
        xx, yy = np.meshgrid(xs, xs, indexing="ij")
        points = np.column_stack([xx.reshape(-1), yy.reshape(-1), np.zeros(count * count)])
        inside = stock_geometry.stock_contains_points(points, stock)
        self.grid.reshape(-1)[inside] = self.height

    def sample(self, xs, ys):
        xa = np.atleast_1d(np.asarray(xs, dtype=np.float64))
        ya = np.atleast_1d(np.asarray(ys, dtype=np.float64))
        i = np.clip(np.round((xa - self.x0) / self.cell).astype(np.int64), 0, self.n - 1)
        j = np.clip(np.round((ya - self.y0) / self.cell).astype(np.int64), 0, self.n - 1)
        return self.grid[i, j]

    def margin(self, rs: float, theta: float, z_tip: float, samples) -> float:
        """max over the unheated samples of ``W - (z_tip + z_offset) + tol`` (> 0 violates W <= z_tip + z_offset - tol)."""

        cos_t, sin_t = math.cos(theta), math.sin(theta)
        a_n = samples[:, 0]
        a_w = samples[:, 1]
        radial = rs - a_n
        xs = radial * cos_t - a_w * sin_t
        ys = radial * sin_t + a_w * cos_t
        wax = self.sample(xs, ys)
        return float(np.max(wax - (z_tip + samples[:, 2]) + self.tol))

    def stamp(self, rs: float, theta: float, z_tip: float) -> None:
        cos_t, sin_t = math.cos(theta), math.sin(theta)
        corners_x = []
        corners_y = []
        for a_n in (-self.half_n, self.half_n):
            for a_w in (-self.half_w, self.half_w):
                radial = rs - a_n
                corners_x.append(radial * cos_t - a_w * sin_t)
                corners_y.append(radial * sin_t + a_w * cos_t)
        i_lo = max(0, int(math.floor((min(corners_x) - self.x0) / self.cell)) - 1)
        i_hi = min(self.n - 1, int(math.ceil((max(corners_x) - self.x0) / self.cell)) + 1)
        j_lo = max(0, int(math.floor((min(corners_y) - self.y0) / self.cell)) - 1)
        j_hi = min(self.n - 1, int(math.ceil((max(corners_y) - self.y0) / self.cell)) + 1)
        ii, jj = np.meshgrid(
            np.arange(i_lo, i_hi + 1), np.arange(j_lo, j_hi + 1), indexing="ij"
        )
        x = self.x0 + ii * self.cell
        y = self.y0 + jj * self.cell
        radial = x * cos_t + y * sin_t
        a_w = -x * sin_t + y * cos_t
        mask = (np.abs(rs - radial) <= self.half_n) & (np.abs(a_w) <= self.half_w)
        target = self.grid[ii[mask], jj[mask]]
        self.grid[ii[mask], jj[mask]] = np.minimum(target, z_tip)


def _poses_from_joints(joints, rapid, stages, config):
    x = float(config["arm_radial_offset_mm"])
    p = float(config["pivot_to_tip_mm"])
    h2 = float(config["arm_to_pivot_z_mm"])
    return [
        (float(joint["r"]) - x, float(joint["theta"]), float(joint["h"]) - p - h2,
         bool(flag), stage)
        for joint, flag, stage in zip(joints, rapid, stages)
    ]


def _poses_from_frames(frames):
    return [
        (float(frame["r_s"]), float(frame["theta_s"]), float(frame["z_s"]),
         bool(frame["is_rapid"]), frame["stage"])
        for frame in frames
    ]


def replay_violations(poses, config, z_floor: float, cell: float = 0.25):
    """Return ``[{frame, stage, margin}]`` for every pose that fails clearance."""

    field = _ReplayField(config, z_floor, cell=cell)
    samples = _unheated_samples(config)
    z_min = float(samples[:, 2].min())
    height = field.height
    violations = []
    for index, (rs, theta, z_tip, rapid, stage) in enumerate(poses):
        if stage in CUT_STAGES and z_tip + z_min - field.tol < height:
            margin = field.margin(rs, theta, z_tip, samples)
            if margin > 1e-9:
                violations.append(
                    {"frame": index, "stage": stage, "margin": margin, "rapid": rapid}
                )
        if stage in CUT_STAGES:
            field.stamp(rs, theta, z_tip)
    return violations


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _frame_config():
    return box_config(X_stock_mm=40.0, Y_stock_mm=40.0, H_stock_mm=40.0)


def _empty_heightmap(config, span: float = 16.0, cell: float = 0.25, z_floor: float = 5.0):
    count = max(2, int(math.ceil(2.0 * span / cell)) + 1)
    return heightmap.Heightmap(
        grid=np.full((count, count), float(z_floor)),
        x0=-span,
        y0=-span,
        cell=cell,
        z_floor=float(z_floor),
        silhouette=heightmap.silhouette(config),
    )


# ---------------------------------------------------------------------------
# W initialisation, stamp, clears
# ---------------------------------------------------------------------------


class TestStockModelInit(unittest.TestCase):
    def test_w_is_h_stock_inside_and_minus_inf_outside(self):
        config = _frame_config()
        hm = _empty_heightmap(config, span=16.0, z_floor=5.0)
        model = stock_model.build(config, hm)
        self.assertEqual(model.grid.shape, hm.grid.shape)
        xs = model.x0 + np.arange(model.grid.shape[0]) * model.cell
        xx, yy = np.meshgrid(xs, xs, indexing="ij")
        points = np.column_stack([xx.reshape(-1), yy.reshape(-1), np.zeros(xx.size)])
        inside = stock_geometry.stock_contains_points(points, config["stock"])
        flat = model.grid.reshape(-1)
        np.testing.assert_allclose(flat[inside], float(config["stock"]["H_stock_mm"]))
        self.assertTrue(np.all(np.isneginf(flat[~inside])))


class TestStockModelStamp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = _frame_config()
        cls.hm = _empty_heightmap(cls.config, span=16.0, z_floor=5.0)

    def _fresh(self):
        return stock_model.build(self.config, self.hm)

    def _value(self, model, x, y):
        i = int(round((x - model.x0) / model.cell))
        j = int(round((y - model.y0) / model.cell))
        self.assertTrue(0 <= i < model.grid.shape[0] and 0 <= j < model.grid.shape[1])
        return float(model.grid[i, j])

    def test_stamp_rotates_with_theta(self):
        half_n = 0.5 * 1.2 + 0.4  # 1.0 mm radially
        half_w = 0.5 * 6.0 + 0.4  # 3.4 mm tangentially
        for theta, inside_xy, outside_xy in (
            (0.0, (10.0, 0.0), (10.0, 5.0)),
            (math.pi / 4.0, (10.0 * math.cos(math.pi / 4.0), 10.0 * math.sin(math.pi / 4.0)),
             (-5.0 * math.sin(math.pi / 4.0), 5.0 * math.cos(math.pi / 4.0))),
            (math.pi / 2.0, (0.0, 10.0), (5.0, 10.0)),
        ):
            with self.subTest(theta=theta):
                model = self._fresh()
                model.stamp(10.0, theta, 5.0)
                self.assertAlmostEqual(self._value(model, *inside_xy), 5.0, places=6)
                self.assertAlmostEqual(
                    self._value(model, *outside_xy),
                    float(self.config["stock"]["H_stock_mm"]),
                    places=6,
                )
        # The radial half-width is 1.0 mm, the tangential half-width 3.4 mm.
        self.assertAlmostEqual(half_n, 1.0)
        self.assertAlmostEqual(half_w, 3.4)

    def test_stamp_lowers_to_the_minimum(self):
        model = self._fresh()
        model.stamp(10.0, 0.0, 8.0)
        model.stamp(10.0, 0.0, 12.0)
        self.assertAlmostEqual(self._value(model, 10.0, 0.0), 8.0, places=6)


class TestStockModelClears(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = _frame_config()
        cls.hm = _empty_heightmap(cls.config, span=16.0, z_floor=5.0)

    def test_clears_before_and_after_neighbour_stamps(self):
        # Pin the guard band off: this test is about the bare 5 mm shaft disk.
        config = {**self.config, "toolpath": {**self.config["toolpath"], "shaft_lateral_margin_mm": 0.0}}
        model = stock_model.build(config, self.hm)
        # Tip z = 5 -> the shaft bottom sits at 19, below H_stock = 40: blocked.
        before = model.clears([8.0], [0.0], [5.0])
        self.assertFalse(bool(np.all(before)))
        # Stamp the rings that cover the 5 mm shaft disk around r = 8.
        for radius in (6.5, 8.5, 10.5):
            model.stamp(radius, 0.0, 5.0)
        after = model.clears([8.0], [0.0], [5.0])
        self.assertTrue(bool(np.all(after)))

    def _strip_field(self, margin):
        """``W`` with rings 8/10/12 stamped to z = 5 over a wide arc; the wax edge
        lies 0.5 mm outside the 2.5 mm shaft disk around r = 10 (radial 7.0..13.0)."""

        config = _frame_config()
        config["toolpath"] = {**config["toolpath"], "shaft_lateral_margin_mm": margin}
        model = stock_model.build(config, self.hm)
        for radius in (8.0, 10.0, 12.0):
            for theta in np.linspace(-0.8, 0.8, 33):
                model.stamp(radius, float(theta), 5.0)
        return model

    def test_without_a_guard_band_a_shaft_edge_0_5_mm_from_the_wax_clears(self):
        model = self._strip_field(0.0)
        self.assertTrue(bool(np.all(model.clears([10.0], [0.0], [5.0]))))

    def test_a_guard_band_blocks_a_shaft_edge_closer_than_the_margin(self):
        # The 1.0 mm band inflates the 2.5 mm shaft to 3.5 mm, past the wax edge.
        model = self._strip_field(1.0)
        self.assertFalse(bool(np.any(model.clears([10.0], [0.0], [5.0]))))

    def test_clears_requires_the_shaft_tol_above_the_wax_not_tol_inside_it(self):
        # W <= z_tip + z_offset - tol: a wax top 0.1 mm below the lowest shaft
        # sample is inside the 0.25 mm tolerance and must NOT clear.
        model = self._strip_field(0.0)
        z_tip = 5.0
        lowest = float(np.min(model.silhouette[:, 2]))
        model.grid[:] = np.where(np.isfinite(model.grid), z_tip + lowest - 0.1, model.grid)
        self.assertFalse(bool(np.any(model.clears([10.0], [0.0], [z_tip]))))
        model.grid[:] = np.where(np.isfinite(model.grid), z_tip + lowest - 0.4, model.grid)
        self.assertTrue(bool(np.all(model.clears([10.0], [0.0], [z_tip]))))

    def test_clears_agrees_with_min_clearance(self):
        model = self._strip_field(0.0)
        rng = np.random.default_rng(11)
        rs = rng.uniform(6.0, 14.0, 80)
        thetas = rng.uniform(-0.9, 0.9, 80)
        zs = rng.uniform(3.0, 12.0, 80)
        np.testing.assert_array_equal(
            model.clears(rs, thetas, zs),
            model.min_clearance(rs, thetas, zs) >= -1e-9,
        )

    def test_the_guard_band_leaves_the_blade_stamp_alone(self):
        plain = self._strip_field(0.0)
        banded = self._strip_field(1.0)
        np.testing.assert_array_equal(plain.grid, banded.grid)

    def test_committed_config_carries_the_guard_band(self):
        config = load_config()
        self.assertEqual(float(config["toolpath"]["shaft_lateral_margin_mm"]), 0.75)

    def test_a_negative_guard_band_is_rejected(self):
        config = load_config()
        config["toolpath"] = {**config["toolpath"], "shaft_lateral_margin_mm": -0.1}
        with self.assertRaises(Exception) as caught:
            kinematics.load_config(config)
        self.assertIn("shaft_lateral_margin_mm", str(caught.exception))

    def test_chunked_clears_match_unchunked(self):
        model = stock_model.build(self.config, self.hm)
        rng = np.random.default_rng(4)
        rs = rng.uniform(-15.0, 15.0, 60)
        thetas = rng.uniform(-math.pi, math.pi, 60)
        zs = rng.uniform(5.0, 20.0, 60)
        with unittest.mock.patch.object(stock_model, "STOCK_MODEL_CHUNK_POSITIONS", 60):
            whole = model.clears(rs, thetas, zs)
        with unittest.mock.patch.object(stock_model, "STOCK_MODEL_CHUNK_POSITIONS", 7):
            chunked = model.clears(rs, thetas, zs)
        np.testing.assert_array_equal(whole, chunked)


# ---------------------------------------------------------------------------
# The independent replay oracle on a real generated path
# ---------------------------------------------------------------------------


def _short_demo_config():
    """The committed demo_head, scaled into a 60 x 60 x 40 box (fast default tier)."""

    config = load_config()
    config["stock"] = {
        "shape": "box",
        "X_stock_mm": 60.0,
        "Y_stock_mm": 60.0,
        "H_stock_mm": 40.0,
        "z_plinth_mm": 10.0,
        "finish_allowance_mm": 1.5,
        "retract_clearance_mm": 6.0,
    }
    target = dict(config.get("target_mesh") or {})
    target["path"] = "presets/demo_head.stl"
    target["placement"] = {"relief_depth_mm": 20.0}
    config["target_mesh"] = target
    return kinematics.load_config(config)


class TestReplayOracle(unittest.TestCase):
    def test_short_demo_head_path_clears_the_replayed_stock(self):
        config = _short_demo_config()
        mesh = face_sculpt.load_base_head(config)
        z_floor = float(config["target_placement"]["z_floor"])
        result = toolpath_sim.generate_synthetic_carve_path(mesh, config, preset="demo")
        self.assertGreater(len(result.frames), 1000)
        violations = replay_violations(_poses_from_frames(result.frames), config, z_floor)
        self.assertEqual(
            violations[:5],
            [],
            f"{len(violations)} poses fail the replayed-stock clearance",
        )

    @heavy
    def test_default_box_demo_head_path_clears_the_replayed_stock(self):
        config = load_config()
        mesh = face_sculpt.load_base_head(config)
        z_floor = float(config["target_placement"]["z_floor"])
        result = toolpath_sim.generate_synthetic_carve_path(mesh, config, preset="demo")
        violations = replay_violations(_poses_from_frames(result.frames), config, z_floor)
        self.assertEqual(
            violations[:5],
            [],
            f"{len(violations)} poses fail the replayed-stock clearance",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)

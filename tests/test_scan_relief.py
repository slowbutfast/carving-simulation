"""The relief pipeline: registration, fusion, mask, fill, taper, solid, preset.

The checks are the scenarios in
``openspec/changes/add-face-scan-relief-pipeline/specs/face-scan-relief/spec.md``.
Everything is synthetic; no phone and no real depth data are involved.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT, ROOT / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import scan_bundle  # noqa: E402
import scan_relief  # noqa: E402
import target_placement  # noqa: E402
from scan_bundle import FrameRecord, read_bundle  # noqa: E402
from tests import _scan_synth  # noqa: E402
from tests._fixtures import box_stock  # noqa: E402
from tests._rss import RssSampler  # noqa: E402

GOLDEN_BIN = ROOT / "tests" / "fixtures" / "scan_bundle_golden.bin"
CLI = ROOT / "scripts" / "scan_to_preset.py"
PINNED_NOW = datetime(2026, 12, 8, 15, 30, 12, tzinfo=timezone.utc)


def golden_bundle() -> scan_bundle.CaptureBundle:
    return read_bundle(GOLDEN_BIN.read_bytes())


def golden_bytes() -> bytes:
    return GOLDEN_BIN.read_bytes()


def grid_axes(half: float = 100.0, pitch: float = 0.75):
    axes = np.arange(-half, half + 1e-9, pitch)
    return axes, axes


def simple_frame(
    *,
    width: int = 32,
    height: int = 24,
    depth: np.ndarray | None = None,
    intrinsics: np.ndarray | None = None,
    ref_width: int | None = None,
    ref_height: int | None = None,
    anchor: np.ndarray | None = None,
    camera: np.ndarray | None = None,
) -> FrameRecord:
    return FrameRecord(
        width=width,
        height=height,
        dtype_code=0,
        depth=(
            np.full((height, width), 0.4, dtype=np.float32)
            if depth is None
            else np.asarray(depth, dtype=np.float32)
        ),
        intrinsics=(
            np.array(
                [[50.0, 0.0, width / 2.0], [0.0, 50.0, height / 2.0], [0.0, 0.0, 1.0]]
            )
            if intrinsics is None
            else np.asarray(intrinsics, dtype=np.float64)
        ),
        ref_width=width if ref_width is None else ref_width,
        ref_height=height if ref_height is None else ref_height,
        anchor=np.eye(4) if anchor is None else np.asarray(anchor, dtype=np.float64),
        camera=(
            _scan_synth.rigid(np.eye(3), [0.0, 0.0, 0.4])
            if camera is None
            else np.asarray(camera, dtype=np.float64)
        ),
    )


def cell_index(axes: np.ndarray, value: float) -> int:
    return int(np.argmin(np.abs(np.asarray(axes) - value)))


class RegistrationTest(unittest.TestCase):
    def test_principal_point_unprojects_onto_the_face_plane(self):
        frame = simple_frame()
        points = scan_relief.frame_points_mm(frame)
        self.assertEqual(len(points), frame.width * frame.height)
        centre = points[(frame.height // 2) * frame.width + frame.width // 2]
        # The payload is float32, so the unprojection is exact to its last bit
        # (a 0.4 m sample is 0.40000000596 m), not to 1e-9 mm.
        np.testing.assert_allclose(centre, [0.0, 0.0, 0.0], atol=1e-4)

    def test_off_axis_pixel_matches_the_hand_computed_point(self):
        frame = simple_frame()
        points = scan_relief.frame_points_mm(frame)
        # u = cx + 10 at 0.4 m with fx = 50 px -> X = 10/50 * 400 = 80 mm.
        right = points[(frame.height // 2) * frame.width + (frame.width // 2 + 10)]
        np.testing.assert_allclose(right, [80.0, 0.0, 0.0], atol=1e-4)
        # v below the principal point is below the face centre: negative y.
        below = points[(frame.height // 2 + 4) * frame.width + frame.width // 2]
        np.testing.assert_allclose(below, [0.0, -32.0, 0.0], atol=1e-4)

    def test_world_frame_is_cancelled_by_the_anchor(self):
        frame = simple_frame()
        transform = _scan_synth.rigid(
            _scan_synth.rotation_z(0.4) @ _scan_synth.rotation_x(0.2),
            [0.013, -0.007, 0.005],
        )
        moved = simple_frame(
            anchor=transform @ frame.anchor, camera=transform @ frame.camera
        )
        np.testing.assert_allclose(
            scan_relief.frame_points_mm(moved),
            scan_relief.frame_points_mm(frame),
            atol=1e-9,
        )

    def test_out_of_range_samples_are_dropped(self):
        depth = np.full((24, 32), 0.4, dtype=np.float32)
        depth[0, :5] = [0.05, 2.0, np.nan, 0.0, -0.2]
        frame = simple_frame(depth=depth)
        self.assertEqual(len(scan_relief.frame_points_mm(frame)), 24 * 32 - 5)

        empty = simple_frame(depth=np.full((24, 32), 0.05, dtype=np.float32))
        self.assertEqual(len(scan_relief.frame_points_mm(empty)), 0)

        one = np.zeros((24, 32), dtype=np.float32)
        one[12, 16] = 0.4
        points = scan_relief.frame_points_mm(simple_frame(depth=one))
        np.testing.assert_allclose(points, [[0.0, 0.0, 0.0]], atol=1e-4)


class FusionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params = scan_relief.ReliefParams()

    def test_world_frame_invariance_of_the_fused_grid(self):
        data = _scan_synth.make_bundle(frames=4, seed=3)
        baseline = scan_relief.fuse(read_bundle(data), self.params)

        bundle = _scan_synth.synth_bundle(frames=4, seed=3)
        # A signed permutation is exact in float32, so the only difference left
        # is matrix-inversion roundoff rather than pose quantisation.
        transform = np.array(
            [
                [0.0, -1.0, 0.0, 0.0],
                [1.0, 0.0, 0.0, 0.0],
                [0.0, 0.0, 1.0, 0.0],
                [0.0, 0.0, 0.0, 1.0],
            ]
        )
        for frame in bundle.frames:
            frame.anchor = transform @ frame.anchor
            frame.camera = transform @ frame.camera
        moved = scan_relief.fuse(read_bundle(_scan_synth.serialise(bundle)), self.params)

        np.testing.assert_array_equal(np.isnan(baseline.heights_mm), np.isnan(moved.heights_mm))
        np.testing.assert_allclose(
            baseline.heights_mm, moved.heights_mm, atol=1e-6, rtol=0.0, equal_nan=True
        )

    def test_median_rejects_noise_on_a_spherical_cap(self):
        bundle = read_bundle(
            _scan_synth.make_bundle(
                frames=30,
                surface=_scan_synth.CAP_SURFACE,
                noise_mm=1.0,
                dtype_code=_scan_synth.DTYPE_FLOAT32,
                yaw_deg=0.0,
                pitch_deg=0.0,
                jitter_mm=0.0,
                anchor_yaw_deg=0.0,
                anchor_jitter_mm=0.0,
                seed=11,
            )
        )
        fused = scan_relief.fuse(bundle, self.params)
        grid_x, grid_y = np.meshgrid(fused.x_mm, fused.y_mm)
        observed = ~np.isnan(fused.heights_mm)
        central = observed & (np.abs(grid_x) < 45.0) & (np.abs(grid_y) < 60.0)
        self.assertGreater(int(central.sum()), 1000)
        true = _scan_synth.CAP_SURFACE.height(grid_x[central], grid_y[central])
        error = fused.heights_mm[central] - true
        self.assertLess(float(np.sqrt(np.mean(error**2))), 0.35)

    def test_a_single_outlier_frame_is_rejected(self):
        options = dict(
            frames=30,
            surface=_scan_synth.CAP_SURFACE,
            dtype_code=_scan_synth.DTYPE_FLOAT32,
            yaw_deg=0.0,
            pitch_deg=0.0,
            jitter_mm=0.0,
            anchor_yaw_deg=0.0,
            anchor_jitter_mm=0.0,
            seed=5,
        )
        clean = read_bundle(_scan_synth.make_bundle(**options))
        bundle = _scan_synth.synth_bundle(**options)
        bundle.frames[0].depth = (
            np.asarray(bundle.frames[0].depth, dtype=np.float64) + 0.020
        ).astype(np.float32)
        outlier = read_bundle(_scan_synth.serialise(bundle))

        baseline = scan_relief.fuse(clean, self.params)
        fused = scan_relief.fuse(outlier, self.params)
        full = fused.counts == options["frames"]
        self.assertGreater(int(full.sum()), 1000)
        np.testing.assert_allclose(
            fused.heights_mm[full], baseline.heights_mm[full], atol=0.1, rtol=0.0
        )

    def test_a_cell_seen_in_two_frames_is_unobserved(self):
        options = dict(
            frames=30,
            surface=_scan_synth.CAP_SURFACE,
            dtype_code=_scan_synth.DTYPE_FLOAT32,
            yaw_deg=0.0,
            pitch_deg=0.0,
            jitter_mm=0.0,
            anchor_yaw_deg=0.0,
            anchor_jitter_mm=0.0,
            seed=7,
        )
        bundle = _scan_synth.synth_bundle(**options)
        cy, cx = bundle.frames[0].height // 2, bundle.frames[0].width // 2
        for index in range(2, len(bundle.frames)):
            depth = np.asarray(bundle.frames[index].depth, dtype=np.float64).copy()
            depth[cy - 8 : cy + 8, cx - 8 : cx + 8] = 0.0
            bundle.frames[index].depth = depth.astype(np.float32)
        fused = scan_relief.fuse(read_bundle(_scan_synth.serialise(bundle)), self.params)
        sparse = fused.counts == 2
        self.assertGreater(int(sparse.sum()), 0)
        self.assertTrue(np.isnan(fused.heights_mm[sparse]).all())
        self.assertFalse(np.isnan(fused.heights_mm[fused.counts == 30]).any())

    def test_observation_floor_is_max_three_or_a_fifth(self):
        self.assertEqual(scan_relief.min_observations(1), 3)
        self.assertEqual(scan_relief.min_observations(5), 3)
        self.assertEqual(scan_relief.min_observations(30), 6)
        self.assertEqual(scan_relief.min_observations(60), 12)


class MaskTest(unittest.TestCase):
    def test_hull_mask_contains_the_origin_and_excludes_far_away(self):
        x_axis, y_axis = grid_axes()
        vertices = _scan_synth.face_vertices_mm()
        mask = scan_relief.mask_from_vertices(x_axis, y_axis, vertices, 6.0)
        self.assertTrue(mask[cell_index(y_axis, 0.0), cell_index(x_axis, 0.0)])
        self.assertFalse(mask[cell_index(y_axis, 0.0), cell_index(x_axis, 90.0)])
        self.assertFalse(mask[cell_index(y_axis, 90.0), cell_index(x_axis, 0.0)])
        self.assertEqual(mask.shape, (len(y_axis), len(x_axis)))

    def test_hull_mask_respects_the_margin(self):
        x_axis = np.arange(-40.0, 40.01, 1.0)
        y_axis = np.arange(-40.0, 40.01, 1.0)
        vertices = np.array([[-10.0, -10.0, 0.0], [10.0, -10.0, 0.0], [10.0, 10.0, 0.0], [-10.0, 10.0, 0.0]])
        tight = scan_relief.mask_from_vertices(x_axis, y_axis, vertices, 0.0)
        loose = scan_relief.mask_from_vertices(x_axis, y_axis, vertices, 6.0)
        row = cell_index(y_axis, 0.0)
        self.assertTrue(tight[row, cell_index(x_axis, 10.0)])
        self.assertFalse(tight[row, cell_index(x_axis, 14.0)])
        self.assertTrue(loose[row, cell_index(x_axis, 14.0)])
        self.assertFalse(loose[row, cell_index(x_axis, 18.0)])

    def test_ellipse_fallback_is_recorded(self):
        bundle = read_bundle(_scan_synth.make_bundle(frames=6, vertices=False, seed=2))
        relief = scan_relief.relief_from_bundle(bundle, scan_relief.ReliefParams())
        self.assertEqual(relief.mask_source, "ellipse")
        self.assertGreater(int(relief.face_mask.sum()), 1000)

    def test_hull_mask_is_recorded_as_hull(self):
        bundle = read_bundle(_scan_synth.make_bundle(frames=4, seed=4))
        relief = scan_relief.relief_from_bundle(bundle, scan_relief.ReliefParams())
        self.assertEqual(relief.mask_source, "hull")

    def test_mask_from_ellipse_uses_well_observed_cells(self):
        axes = np.arange(-100.0, 100.01, 1.0)
        counts = np.zeros((len(axes), len(axes)), dtype=int)
        counts[80:120, 80:120] = 30
        mask = scan_relief.mask_from_ellipse(axes, axes, counts, 30, 1.0)
        self.assertTrue(mask[100, 100])
        self.assertFalse(mask[10, 10])
        self.assertFalse(mask[100, 190])


class FillSmoothGateTest(unittest.TestCase):
    def setUp(self):
        self.params = scan_relief.ReliefParams()
        self.axes = np.arange(30) * 0.75
        grid_x, grid_y = np.meshgrid(self.axes, self.axes)
        self.true = 40.0 + 0.02 * grid_x + 0.01 * grid_y
        self.mask = np.ones_like(self.true, dtype=bool)

    def test_scattered_holes_are_filled_from_their_neighbours(self):
        observed = np.ones_like(self.true, dtype=bool)
        holes = np.zeros_like(self.true, dtype=bool)
        holes[5:7, 5:7] = True
        holes[12:14, 20] = True
        holes[22, 8:11] = True
        observed &= ~holes
        self.assertLess(holes.sum() / self.mask.sum(), 0.03)

        filled, _extrapolated = scan_relief.fill_and_smooth(
            np.where(observed, self.true, np.nan), observed, self.mask, self.params
        )
        error = np.abs(filled[holes] - self.true[holes])
        self.assertLess(float(error.max()), 0.5)

    def test_low_coverage_is_rejected_with_value_and_threshold(self):
        with self.assertRaises(scan_relief.QualityError) as caught:
            scan_relief.check_coverage(0.5, self.params)
        self.assertEqual(caught.exception.code, "coverage_low")
        self.assertAlmostEqual(caught.exception.value, 0.5)
        self.assertAlmostEqual(caught.exception.threshold, 0.6)

    def test_flat_relief_is_rejected(self):
        with self.assertRaises(scan_relief.QualityError) as caught:
            scan_relief.check_relief(3.0, self.params)
        self.assertEqual(caught.exception.code, "relief_flat")
        self.assertAlmostEqual(caught.exception.value, 3.0)
        self.assertAlmostEqual(caught.exception.threshold, 8.0)

    def test_absurd_relief_is_rejected(self):
        with self.assertRaises(scan_relief.QualityError) as caught:
            scan_relief.check_relief(200.0, self.params)
        self.assertEqual(caught.exception.code, "relief_extreme")
        self.assertAlmostEqual(caught.exception.value, 200.0)
        self.assertAlmostEqual(caught.exception.threshold, 120.0)

    def test_coverage_counts_only_observed_face_cells(self):
        counts = np.zeros_like(self.true, dtype=int)
        counts[:20, :20] = 30
        mask = np.zeros_like(self.true, dtype=bool)
        mask[:20, :20] = True
        self.assertAlmostEqual(scan_relief.coverage_of(counts, mask, 30), 1.0)
        counts[:20, :10] = 0
        self.assertAlmostEqual(scan_relief.coverage_of(counts, mask, 30), 0.5)


class GainTest(unittest.TestCase):
    def test_gain_scales_about_the_median(self):
        values = np.linspace(10.0, 40.0, 100).reshape(10, 10)
        mask = np.ones_like(values, dtype=bool)
        scaled = scan_relief.apply_gain(values, mask, 2.0)
        self.assertAlmostEqual(float(np.median(values[mask])), float(np.median(scaled[mask])), places=9)
        self.assertAlmostEqual(float(scaled[mask].max() - scaled[mask].min()), 60.0, places=9)

    def test_out_of_range_gain_is_refused(self):
        for gain in (3.0, 0.4):
            with self.subTest(gain=gain):
                with self.assertRaises(ValueError) as caught:
                    scan_relief.ReliefParams(z_gain=gain)
                self.assertIn("z_gain", str(caught.exception))

    def test_parameter_validation_names_the_field(self):
        for kwargs, field in (
            ({"pitch_mm": 0.0}, "pitch_mm"),
            ({"taper_mm": -1.0}, "taper_mm"),
            ({"base_thickness_mm": 0.0}, "base_thickness_mm"),
            ({"min_coverage": 0.0}, "min_coverage"),
            ({"target_faces": 0}, "target_faces"),
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError) as caught:
                    scan_relief.ReliefParams(**kwargs)
                self.assertIn(field, str(caught.exception))


class TaperTest(unittest.TestCase):
    def test_border_cells_sit_exactly_on_the_floor(self):
        axes = np.arange(80) * 1.0 - 39.5
        grid_x, grid_y = np.meshgrid(axes, axes)
        mask = (grid_x**2 / 20.0**2 + grid_y**2 / 20.0**2) <= 1.0
        values = np.full(grid_x.shape, np.nan)
        values[mask] = 70.0 + 30.0 * np.exp(
            -(grid_x[mask] ** 2 + grid_y[mask] ** 2) / 10.0**2
        )
        heights, floor = scan_relief.taper_to_floor(
            values, mask, 1.0, scan_relief.ReliefParams()
        )
        self.assertAlmostEqual(floor, float(np.nanmax(values[mask])) - 90.0, places=9)
        for border in (heights[0, :], heights[-1, :], heights[:, 0], heights[:, -1]):
            np.testing.assert_allclose(border, floor, atol=1e-9)
        self.assertGreaterEqual(float(heights.min()), floor - 1e-9)
        self.assertAlmostEqual(float(heights.max()), float(np.nanmax(values[mask])), places=9)
        self.assertGreater(float(heights[mask].min()), floor)

    def test_a_zero_taper_drops_straight_to_the_floor(self):
        axes = np.arange(80) * 1.0 - 39.5
        grid_x, grid_y = np.meshgrid(axes, axes)
        mask = (grid_x**2 + grid_y**2) <= 400.0
        values = np.where(mask, 50.0, np.nan)
        heights, floor = scan_relief.taper_to_floor(
            values, mask, 1.0, scan_relief.ReliefParams(taper_mm=0.0)
        )
        self.assertAlmostEqual(floor, 50.0 - 90.0, places=9)
        np.testing.assert_allclose(heights[~mask], floor, atol=1e-9)
        np.testing.assert_allclose(heights[mask], 50.0, atol=1e-9)

    def test_a_face_deeper_than_the_base_rests_on_the_floor(self):
        # A real capture's silhouette fringe can drop more than
        # base_thickness_mm below the nose; it must not pierce the bottom cap.
        axes = np.arange(80) * 1.0 - 39.5
        grid_x, grid_y = np.meshgrid(axes, axes)
        mask = (grid_x**2 + grid_y**2) <= 400.0
        values = np.where(mask, 50.0, np.nan)
        values[mask & (grid_x > 15.0)] = -80.0
        heights, floor = scan_relief.taper_to_floor(
            values, mask, 1.0, scan_relief.ReliefParams()
        )
        self.assertAlmostEqual(floor, 50.0 - 90.0, places=9)
        self.assertGreaterEqual(float(heights.min()), floor)
        np.testing.assert_allclose(heights[mask & (grid_x > 15.0)], floor, atol=1e-9)
        np.testing.assert_allclose(heights[mask & (grid_x < 0.0)], 50.0, atol=1e-9)


class SolidTest(unittest.TestCase):
    def _axes(self, count=24, pitch=1.0):
        axes = np.arange(count) * pitch
        return axes, axes

    def test_a_tapered_grid_builds_a_closed_positive_solid(self):
        axes, _ = self._axes()
        grid_x, grid_y = np.meshgrid(axes, axes)
        heights = 10.0 + 20.0 * np.exp(
            -((grid_x - 12.0) ** 2 + (grid_y - 12.0) ** 2) / 104.0
        )
        heights[0, :] = heights[-1, :] = heights[:, 0] = heights[:, -1] = 0.0
        mesh = scan_relief.solid_from_grid(axes, axes, heights, 0.0)
        self.assertTrue(mesh.is_watertight)
        self.assertTrue(mesh.is_winding_consistent)
        self.assertGreater(float(mesh.volume), 0.0)

    def test_a_flat_region_and_a_single_cell_spike_stay_closed(self):
        axes, _ = self._axes()
        flat = np.full((len(axes), len(axes)), 5.0)
        flat[0, :] = flat[-1, :] = flat[:, 0] = flat[:, -1] = 0.0
        flat[12, 12] = 60.0
        for grid in (flat, np.full_like(flat, 3.0)):
            with self.subTest(low=float(grid.min()), high=float(grid.max())):
                mesh = scan_relief.solid_from_grid(axes, axes, grid, 0.0)
                self.assertTrue(mesh.is_watertight)
                self.assertTrue(mesh.is_winding_consistent)
                self.assertGreater(float(mesh.volume), 0.0)

    def test_a_raised_border_gets_real_walls(self):
        axes, _ = self._axes()
        grid = np.full((len(axes), len(axes)), 7.0)
        mesh = scan_relief.solid_from_grid(axes, axes, grid, 0.0)
        self.assertTrue(mesh.is_watertight)
        self.assertAlmostEqual(float(mesh.volume), 7.0 * 23.0 * 23.0, places=3)

    def test_orientation_is_face_up_and_forehead_positive(self):
        relief = scan_relief.relief_from_bundle(golden_bundle(), scan_relief.ReliefParams())
        mesh = scan_relief.solid_from_grid(
            relief.x_mm, relief.y_mm, relief.heights_mm, relief.floor_mm
        )
        top = mesh.vertices[np.argmax(mesh.vertices[:, 2])]
        self.assertLess(abs(float(top[0])), 15.0)
        self.assertGreater(float(top[1]), -10.0)

        def height_at(x_mm: float, y_mm: float) -> float:
            column = int(np.argmin(np.abs(relief.x_mm - x_mm)))
            row = int(np.argmin(np.abs(relief.y_mm - y_mm)))
            return float(relief.heights_mm[row, column])

        bump = height_at(35.0, -10.0)
        self.assertGreater(bump - height_at(35.0, 10.0), 2.0)
        self.assertGreater(bump - height_at(-35.0, -10.0), 2.0)

    def test_mirrored_depth_with_the_flag_matches_the_unmirrored_bundle(self):
        params = scan_relief.ReliefParams()
        plain = scan_relief.relief_from_bundle(
            read_bundle(_scan_synth.make_bundle(frames=5, seed=9)), params
        )
        mirrored = scan_relief.relief_from_bundle(
            read_bundle(
                _scan_synth.make_bundle(
                    frames=5,
                    seed=9,
                    mirror=True,
                    metadata=_scan_synth.standard_meta(depth_mirrored=True),
                )
            ),
            params,
        )
        np.testing.assert_array_equal(
            np.isnan(plain.heights_mm), np.isnan(mirrored.heights_mm)
        )
        np.testing.assert_allclose(
            plain.heights_mm, mirrored.heights_mm, atol=1e-6, rtol=0.0
        )

        unflipped = scan_relief.relief_from_bundle(
            read_bundle(_scan_synth.make_bundle(frames=5, seed=9, mirror=True)), params
        )
        column = int(np.argmin(np.abs(unflipped.x_mm - 35.0)))
        row = int(np.argmin(np.abs(unflipped.y_mm + 10.0)))
        self.assertLess(float(unflipped.heights_mm[row, column]), bump_height(plain))


def bump_height(relief) -> float:
    column = int(np.argmin(np.abs(relief.x_mm - 35.0)))
    row = int(np.argmin(np.abs(relief.y_mm + 10.0)))
    return float(relief.heights_mm[row, column])


class PresetOutputTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.out_dir = Path(cls.temp.name) / "presets"
        cls.out_dir.mkdir()
        cls.preset_id, cls.metrics = scan_relief.write_scan_preset(
            golden_bytes(), cls.out_dir, now=PINNED_NOW
        )
        cls.stl = cls.out_dir / f"{cls.preset_id}.stl"
        cls.sidecar_path = cls.out_dir / f"{cls.preset_id}.json"
        cls.sidecar = json.loads(cls.sidecar_path.read_text(encoding="utf-8"))
        cls.mesh = trimesh.load(cls.stl, force="mesh")

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_id_shape_and_files(self):
        sha = hashlib.sha256(golden_bytes()).hexdigest()
        self.assertEqual(self.preset_id, f"scan_20261208_153012_{sha[:6]}")
        self.assertTrue(self.stl.is_file())
        self.assertTrue(self.sidecar_path.is_file())
        self.assertEqual(self.sidecar["mesh"], self.stl.name)

    def test_sidecar_records_the_bundle_provenance(self):
        source = self.sidecar["source"]
        self.assertEqual(
            source["sha256"], hashlib.sha256(golden_bytes()).hexdigest()
        )
        self.assertEqual(source["path"], f"bundle:{self.preset_id}")
        self.assertIs(source["consent"], True)
        self.assertEqual(source["generator"], "scan_relief")
        self.assertNotIn("assets/", source["path"])
        self.assertIn("subject", source)
        self.assertEqual(source.get("expression"), "neutral")
        self.assertEqual(source.get("device"), "synthetic")

    def test_preset_contract_and_face_budget(self):
        mesh = self.mesh
        self.assertTrue(mesh.is_watertight)
        self.assertTrue(mesh.is_winding_consistent)
        self.assertLessEqual(len(mesh.faces), 10_000)
        self.assertAlmostEqual(float(mesh.bounds[0][2]), 0.0, delta=1e-6)
        centre = (mesh.bounds[0][:2] + mesh.bounds[1][:2]) / 2.0
        np.testing.assert_allclose(centre, [0.0, 0.0], atol=1e-6)
        self.assertEqual(self.sidecar["placement"]["mode"], "top_anchored")
        self.assertEqual(self.sidecar["placement"]["relief_depth_mm"], 35)

    def test_metrics_are_reported(self):
        self.assertGreater(self.metrics["coverage"], 0.6)
        self.assertGreater(self.metrics["relief_mm"], 8.0)
        self.assertEqual(self.metrics["frames"], 8)
        self.assertLessEqual(self.metrics["faces"], 10_000)
        self.assertLessEqual(self.metrics["hausdorff_max_mm"], 0.3)
        self.assertGreater(self.metrics["hausdorff_max_mm"], 0.0)

    def test_placement_into_the_default_stock(self):
        placed, report = target_placement.place_target(
            self.mesh, box_stock(), self.sidecar["placement"]
        )
        self.assertTrue(placed.is_watertight)
        self.assertGreater(float(placed.volume), 0.0)
        self.assertAlmostEqual(report["z_floor"], 55.5 - 35.0, places=3)


class DeterminismTest(unittest.TestCase):
    def test_two_runs_are_byte_identical(self):
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "a"
            second = Path(directory) / "b"
            first_id, first_metrics = scan_relief.write_scan_preset(
                golden_bytes(), first, now=PINNED_NOW
            )
            second_id, second_metrics = scan_relief.write_scan_preset(
                golden_bytes(), second, now=PINNED_NOW
            )
            self.assertEqual(first_id, second_id)
            self.assertEqual(first_metrics, second_metrics)
            self.assertEqual(
                (first / f"{first_id}.stl").read_bytes(),
                (second / f"{second_id}.stl").read_bytes(),
            )
            self.assertEqual(
                (first / f"{first_id}.json").read_bytes(),
                (second / f"{second_id}.json").read_bytes(),
            )


class AtomicityTest(unittest.TestCase):
    def _snapshot(self, directory: Path):
        return sorted(
            (path.name, path.stat().st_mtime_ns) for path in directory.iterdir()
        )

    def test_a_low_coverage_bundle_writes_nothing(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            (out / "sentinel.txt").write_text("keep", encoding="utf-8")
            before = self._snapshot(out)
            bundle = _scan_synth.make_bundle(frames=6, dropout=0.85, seed=13)
            with self.assertRaises(scan_relief.QualityError) as caught:
                scan_relief.write_scan_preset(bundle, out, now=PINNED_NOW)
            self.assertEqual(caught.exception.code, "coverage_low")
            self.assertEqual(self._snapshot(out), before)

    def test_an_importer_refusal_writes_nothing(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            (out / "sentinel.txt").write_text("keep", encoding="utf-8")
            before = self._snapshot(out)
            with self.assertRaises(ValueError):
                scan_relief.write_scan_preset(
                    golden_bytes(),
                    out,
                    params=scan_relief.ReliefParams(target_faces=120),
                    now=PINNED_NOW,
                )
            self.assertEqual(self._snapshot(out), before)


class CliTest(unittest.TestCase):
    def _run(self, *arguments, cwd: Path):
        environment = dict(os.environ)
        environment.pop("PYTHONPATH", None)
        return subprocess.run(
            [sys.executable, "-I", str(CLI), *arguments],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=600,
            env=environment,
        )

    def test_cli_writes_the_preset_from_another_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            result = self._run(
                str(GOLDEN_BIN), "--out-dir", str(work / "out"), cwd=work
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("scan_", result.stdout)
            written = sorted((work / "out").iterdir())
            self.assertEqual(len(written), 2)
            self.assertEqual({path.suffix for path in written}, {".stl", ".json"})

    def test_cli_corrupt_bundle_exits_two(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            corrupt = work / "corrupt.bin"
            corrupt.write_bytes(golden_bytes()[:-40])
            result = self._run(
                str(corrupt), "--out-dir", str(work / "out"), cwd=work
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn("truncated", (result.stdout + result.stderr).lower())

    def test_cli_bad_parameter_exits_two(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            result = self._run(
                str(GOLDEN_BIN),
                "--out-dir",
                str(work / "out"),
                "--z-gain",
                "3.0",
                cwd=work,
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn("z_gain", result.stdout + result.stderr)

    def test_cli_quality_failure_exits_three_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            bundle = work / "sparse.bin"
            bundle.write_bytes(
                _scan_synth.make_bundle(frames=6, dropout=0.85, seed=13)
            )
            out = work / "out"
            result = self._run(str(bundle), "--out-dir", str(out), cwd=work)
            self.assertEqual(result.returncode, 3, result.stderr)
            self.assertIn("coverage_low", result.stdout + result.stderr)
            self.assertFalse(out.exists() and any(out.iterdir()))


class WorstCaseTest(unittest.TestCase):
    def test_sixty_frames_and_four_hundred_cells_stay_small(self):
        options = dict(
            frames=60,
            width=128,
            height=96,
            ref_width=384,
            ref_height=288,
            dtype_code=_scan_synth.DTYPE_FLOAT16,
            vertex_count=0,
            seed=42,
            dropout=0.0,
        )
        bundle = _scan_synth.synth_bundle(**options)
        bundle.vertices_mm = _scan_synth.face_vertices_mm(
            half_width_mm=150.0, half_height_mm=150.0, count=64
        )
        data = _scan_synth.serialise(bundle)
        with RssSampler() as sampler:
            parsed = read_bundle(data)
            fused = scan_relief.fuse(parsed, scan_relief.ReliefParams())
        self.assertLessEqual(len(fused.x_mm), scan_relief.MAX_CELLS_PER_SIDE)
        self.assertLessEqual(len(fused.y_mm), scan_relief.MAX_CELLS_PER_SIDE)
        self.assertEqual(fused.frame_count, 60)
        delta_mb = sampler.peak_mb - sampler.start_mb
        print(
            f"scan worst case: {len(fused.x_mm)}x{len(fused.y_mm)} cells, "
            f"start={sampler.start_mb:.1f} MB peak={sampler.peak_mb:.1f} MB "
            f"delta={delta_mb:.1f} MB",
            flush=True,
        )
        self.assertLess(delta_mb, 400.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)

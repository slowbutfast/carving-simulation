"""Resampler frame-cap and equivalence tests (from test_carver_sim)."""

from __future__ import annotations

import sys
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import kinematics  # noqa: E402
import toolpath_sim  # noqa: E402
import toolpath  # noqa: E402
from tests import _reference  # noqa: E402
from tests._tiers import ReleasesClassFixtures  # noqa: E402

import toolpath.resample  # noqa: E402

from tests._fixtures import SLIDERS_DEMO, _demo_params, load_config, short_stock_config, short_stock_target  # noqa: E402


class TestResampleFrameCap(unittest.TestCase):
    """D4: `resample_path` stops as soon as the frame cap is exceeded."""

    @classmethod
    def setUpClass(cls):
        cls.config = load_config(target_mesh=None)

    @staticmethod
    def _path(segments: int, step: float):
        joints = [
            {"r": 30.0, "theta": index * step, "h": 100.0, "phi": 0.0}
            for index in range(segments)
        ]
        return joints, [False] * segments, ["roughing"] * segments

    def test_aborts_at_the_cap_with_bounded_overshoot(self):
        joints, rapid, stages = self._path(20, 1.0)
        full, _, _ = toolpath_sim.resample_path(joints, rapid, stages, self.config)
        self.assertGreater(len(full), 500)
        with self.assertRaises(toolpath_sim.FrameCapExceededError) as caught:
            toolpath_sim.resample_path(
                joints, rapid, stages, self.config, max_frames=500
            )
        error = caught.exception
        self.assertEqual(error.max_frames, 500)
        self.assertGreater(error.frames, 500)
        self.assertLessEqual(error.frames, 500 + 2**11)
        self.assertEqual(error.diagnostic().code, "FRAME_CAP_EXCEEDED")

    def test_paths_under_the_cap_are_identical(self):
        joints, rapid, stages = self._path(5, 0.1)
        capped = toolpath_sim.resample_path(
            joints, rapid, stages, self.config, max_frames=1000
        )
        uncapped = toolpath_sim.resample_path(joints, rapid, stages, self.config)
        self.assertEqual(capped, uncapped)


class TestResampleEquivalence(ReleasesClassFixtures, unittest.TestCase):
    """``resample_path`` must emit exactly what the recursive bisection emitted."""

    _class_fixtures = ("config", "joints", "rapid", "stages")

    @classmethod
    def setUpClass(cls):
        cls.config = short_stock_config()
        mesh = short_stock_target(cls.config, SLIDERS_DEMO)
        params = _demo_params(cls.config)
        collector = kinematics.DiagnosticCollector()
        rough_j, rough_r, rough_s, last = toolpath_sim.build_roughing(
            mesh, cls.config, params, collector
        )
        fin_j, fin_r, fin_s, _points, _pct = toolpath_sim.build_finishing(
            mesh, cls.config, params, collector, last, []
        )
        cls.joints = rough_j + fin_j
        cls.rapid = rough_r + fin_r
        cls.stages = rough_s + fin_s

    def test_matches_the_reference_on_the_short_stock_path(self):
        got = toolpath_sim.resample_path(self.joints, self.rapid, self.stages, self.config)
        want = _reference.reference_resample_path(
            self.joints, self.rapid, self.stages, self.config
        )
        self.assertEqual(len(got[0]), len(want[0]))
        self.assertEqual(got, want)

    def test_depth_capped_rapid_and_degenerate_segments_match(self):
        joints = [
            {"r": 30.0, "theta": 0.0, "h": 100.0, "phi": 0.0},
            {"r": 30.0, "theta": 6.0, "h": 100.0, "phi": 0.0},
            {"r": -40.0, "theta": 6.0, "h": 220.0, "phi": 1.2},
            {"r": -40.0, "theta": 6.0, "h": 220.0, "phi": 1.2},  # zero length
            {"r": 500.0, "theta": -9.0, "h": 50.0, "phi": -1.0},  # past the depth cap
        ]
        rapid = [False, False, True, False, False]
        stages = ["roughing"] * len(joints)
        got = toolpath_sim.resample_path(joints, rapid, stages, self.config)
        want = _reference.reference_resample_path(joints, rapid, stages, self.config)
        self.assertGreaterEqual(len(want[0]), 2**11, "fixture must reach the depth cap")
        self.assertEqual(got, want)

    def test_single_point_and_empty_paths(self):
        for joints in ([], [{"r": 30.0, "theta": 0.0, "h": 100.0, "phi": 0.0}]):
            with self.subTest(points=len(joints)):
                flags = [False] * len(joints)
                names = ["roughing"] * len(joints)
                self.assertEqual(
                    toolpath_sim.resample_path(joints, flags, names, self.config),
                    _reference.reference_resample_path(joints, flags, names, self.config),
                )

    def test_the_pass_size_never_changes_the_output(self):
        joints, rapid, stages = self.joints[:600], self.rapid[:600], self.stages[:600]
        want = _reference.reference_resample_path(joints, rapid, stages, self.config)
        for chunk in (1, 7, 100, 10_000):
            with self.subTest(chunk_segments=chunk), unittest.mock.patch.object(
                toolpath.resample, "RESAMPLE_CHUNK_SEGMENTS", chunk
            ):
                self.assertEqual(
                    toolpath_sim.resample_path(joints, rapid, stages, self.config), want
                )

    def test_the_frontier_guard_halves_a_pass_without_changing_the_output(self):
        # A tiny frontier forces every multi-segment pass to split until it fits.
        joints, rapid, stages = self.joints[:600], self.rapid[:600], self.stages[:600]
        want = _reference.reference_resample_path(joints, rapid, stages, self.config)
        with unittest.mock.patch.object(
            toolpath.resample, "RESAMPLE_MAX_FRONTIER", 64
        ), unittest.mock.patch.object(toolpath.resample, "RESAMPLE_CHUNK_SEGMENTS", 10_000):
            self.assertEqual(
                toolpath_sim.resample_path(joints, rapid, stages, self.config), want
            )

    def test_frame_cap_error_carries_the_reference_count(self):
        joints = self.joints[:1500]
        rapid, stages = self.rapid[:1500], self.stages[:1500]
        full = _reference.reference_resample_path(joints, rapid, stages, self.config)
        cap = len(full[0]) // 2
        with self.assertRaises(toolpath_sim.FrameCapExceededError) as want:
            _reference.reference_resample_path(joints, rapid, stages, self.config, max_frames=cap)
        with self.assertRaises(toolpath_sim.FrameCapExceededError) as got:
            toolpath_sim.resample_path(joints, rapid, stages, self.config, max_frames=cap)
        self.assertEqual(got.exception.frames, want.exception.frames)
        self.assertEqual(got.exception.max_frames, want.exception.max_frames)
        self.assertEqual(
            got.exception.diagnostic().as_dict(), want.exception.diagnostic().as_dict()
        )

    def test_progress_is_monotonic_and_covers_zero_to_one(self):
        fractions: list[float] = []
        toolpath_sim.resample_path(
            self.joints[:1500],
            self.rapid[:1500],
            self.stages[:1500],
            self.config,
            on_progress=lambda fraction, _message: fractions.append(fraction),
        )
        self.assertEqual(fractions[0], 0.0)
        self.assertEqual(fractions[-1], 1.0)
        self.assertEqual(fractions, sorted(fractions))

    def test_cancellation_propagates(self):
        def cancel(_fraction, _message):
            raise toolpath_sim.JobCancelled()

        with self.assertRaises(toolpath_sim.JobCancelled):
            toolpath_sim.resample_path(
                self.joints[:1500], self.rapid[:1500], self.stages[:1500], self.config,
                on_progress=cancel,
            )

if __name__ == "__main__":
    unittest.main(verbosity=2)

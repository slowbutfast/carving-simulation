"""Sampled and batched gouge detection tests (from test_carver_sim)."""

from __future__ import annotations

import sys
import unittest
import unittest.mock
from pathlib import Path

import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import toolpath_sim  # noqa: E402
import toolpath  # noqa: E402
from tests import _reference  # noqa: E402
from tests._tiers import ReleasesClassFixtures  # noqa: E402

import toolpath.gouges  # noqa: E402

from tests._fixtures import SLIDERS_DEMO, load_config, short_stock_config, short_stock_target  # noqa: E402


class TestSampledGougeRuns(ReleasesClassFixtures, unittest.TestCase):
    """`detect_gouges_detailed` groups consecutive *sampled* frames into runs."""

    _class_fixtures = ("mesh",)

    @classmethod
    def setUpClass(cls):
        cls.config = load_config(target_mesh=None)
        block = trimesh.creation.box(extents=(30.0, 30.0, 40.0))
        block.apply_translation([0.0, 0.0, 30.0])
        cls.mesh = block
        cls.buried = ([0.0, 0.0, 30.0], (0.0, 0.0, -1.0))
        cls.clear = ([0.0, 0.0, 200.0], (0.0, 0.0, -1.0))

    def _frames(self, buried: set[int], count: int = 260) -> tuple[list, list]:
        frames = []
        stages = []
        for index in range(count):
            tip, axis = self.buried if index in buried else self.clear
            frames.append(
                {
                    "r": 60.0,
                    "theta": 0.0,
                    "h": 90.0,
                    "phi": 0.0,
                    "r_s": 60.0,
                    "theta_s": 0.0,
                    "z_s": float(tip[2]),
                    "v_tip": 1.0,
                    "is_rapid": False,
                    "tip_xyz_wax": tip,
                    "tool_axis_wax": axis,
                }
            )
            stages.append("finishing" if index < 40 else "finishing_link")
        return frames, stages

    def test_finishing_stride_4_and_link_stride_50_group_separately(self):
        frames, stages = self._frames({0, 4, 8, 12, 100, 150})
        report = toolpath_sim.detect_gouges_detailed(self.mesh, frames, stages, self.config)
        ranges = [event["frame_range"] for event in report.events]
        self.assertEqual(ranges, [[0, 12], [100, 150]])
        self.assertEqual([event["stage"] for event in report.events],
                         ["finishing", "finishing_link"])
        self.assertEqual([event["samples"] for event in report.events], [4, 2])
        self.assertTrue(all(event["code"] == "GOUGE" for event in report.events))
        # The single worst-depth diagnostic is still produced for the log.
        self.assertEqual(len(report.diagnostics), 1)
        worst = max(event["depth_mm"] for event in report.events)
        self.assertAlmostEqual(float(report.diagnostics[0].value), worst, places=6)

    def test_unsampled_frames_break_a_run(self):
        frames, stages = self._frames({0, 4, 12})  # frame 8 is clean
        report = toolpath_sim.detect_gouges_detailed(self.mesh, frames, stages, self.config)
        self.assertEqual(
            [event["frame_range"] for event in report.events], [[0, 4], [12, 12]]
        )

    def test_roughing_link_is_sampled_at_the_link_stride(self):
        self.assertEqual(
            toolpath.gouges.GOUGE_STRIDE_BY_STAGE["roughing_link"],
            toolpath.gouges.GOUGE_LINK_STRIDE,
        )
        frames, _ = self._frames({0, 50, 100})
        stages = ["roughing_link"] * len(frames)
        report = toolpath_sim.detect_gouges_detailed(
            self.mesh, frames, stages, self.config
        )
        self.assertEqual(
            [event["stage"] for event in report.events], ["roughing_link"]
        )
        self.assertEqual([event["frame_range"] for event in report.events], [[0, 100]])
        self.assertEqual([event["samples"] for event in report.events], [3])

    def test_detect_gouges_keeps_its_public_contract(self):
        frames, stages = self._frames({0})
        poses = toolpath_sim.gouge_sample_poses(frames, stages)
        self.assertEqual(poses[0]["frame"], 0)
        self.assertEqual(poses[0]["stage"], "finishing")
        self.assertEqual(
            set(poses[0]["joints"]), {"r_mm", "theta_deg", "h_mm", "phi_deg"}
        )
        diagnostics = toolpath_sim.detect_gouges(self.mesh, poses, self.config)
        self.assertIsInstance(diagnostics, list)
        self.assertTrue(all(d.code == "GOUGE" for d in diagnostics))


class TestBatchedGougeEquivalence(ReleasesClassFixtures, unittest.TestCase):
    """The chunked gouge scan must report exactly what the per-pose scan reported."""

    _class_fixtures = ("config", "mesh", "frames", "stages", "buried", "buried_stages")

    @classmethod
    def setUpClass(cls):
        cls.config = short_stock_config()
        cls.mesh = short_stock_target(cls.config, SLIDERS_DEMO)
        result = toolpath_sim.generate_synthetic_carve_path(cls.mesh, cls.config, preset="demo")
        cls.frames = result.frames
        cls.stages = [frame["stage"] for frame in cls.frames]
        cls.buried = _reference.buried_frames(cls.frames, cls.mesh)
        cls.buried_stages = [frame["stage"] for frame in cls.buried]

    def _reference_report(self, frames, stages):
        with _reference.trimesh_engine():
            return _reference.reference_detect_gouges_detailed(
                self.mesh, frames, stages, self.config
            )

    def test_batched_samples_and_shrink_equal_the_scalar_functions_bit_for_bit(self):
        rng = np.random.default_rng(41)
        count = 250
        poses = []
        for _ in range(count):
            axis = rng.normal(size=3)
            axis[2] = -abs(axis[2]) - 0.2
            poses.append(
                {
                    "tip_xyz_wax": tuple(rng.uniform(-40.0, 40.0, 3)),
                    "tool_axis_wax": tuple(axis / np.linalg.norm(axis)),
                    "theta": float(rng.uniform(-3.0, 3.0)),
                }
            )
        table = toolpath_sim._gouge_local_table(self.config)
        self.assertEqual(table.shape, (29, 3))
        batched = toolpath_sim._gouge_pose_samples(poses, self.config, table)
        shrunken = toolpath_sim._shrink_samples(batched)
        bits = lambda array: np.ascontiguousarray(array, dtype=np.float64).view(np.int64)
        for index, pose in enumerate(poses):
            frame = toolpath_sim._pose_for_axis(
                np.asarray(pose["tip_xyz_wax"]),
                np.asarray(pose["tool_axis_wax"]),
                pose["theta"],
                self.config,
            )
            scalar = toolpath_sim._heated_gouge_samples(frame, self.config)
            self.assertTrue(np.array_equal(bits(batched[index]), bits(scalar)), index)
            # The shrink step exactly as _gouge_at_pose computes it for one pose.
            centre = scalar.mean(axis=0)
            offsets = scalar - centre
            lengths = np.linalg.norm(offsets, axis=1)
            want = scalar - 0.1 * offsets / np.where(lengths == 0.0, 1.0, lengths)[:, None]
            self.assertTrue(np.array_equal(bits(shrunken[index]), bits(want)), index)

    def test_matches_on_the_generated_path(self):
        want = self._reference_report(self.frames, self.stages)
        got = toolpath_sim.detect_gouges_detailed(
            self.mesh, self.frames, self.stages, self.config
        )
        self.assertEqual(got, want)

    def test_links_are_sampled_but_the_free_air_lifts_do_not_gouge(self):
        self.assertIn("roughing_link", self.stages)
        report = toolpath_sim.detect_gouges_detailed(
            self.mesh, self.frames, self.stages, self.config
        )
        self.assertEqual(
            [event for event in report.events if event["stage"] == "roughing_link"], []
        )

    def test_matches_when_blocks_of_the_path_are_buried(self):
        want = self._reference_report(self.buried, self.buried_stages)
        self.assertGreater(len(want.events), 3, "the fixture must produce several runs")
        self.assertTrue(
            any(event["samples"] > 1 for event in want.events),
            "the fixture must exercise run grouping",
        )
        got = toolpath_sim.detect_gouges_detailed(
            self.mesh, self.buried, self.buried_stages, self.config
        )
        self.assertEqual(got, want)

    def test_detect_gouges_keeps_its_public_contract(self):
        poses = toolpath_sim.gouge_sample_poses(self.buried, self.buried_stages)
        want = self._reference_report(self.buried, self.buried_stages)
        got = toolpath_sim.detect_gouges(self.mesh, poses, self.config)
        self.assertEqual(
            [d.as_dict() for d in got], [d.as_dict() for d in want.diagnostics]
        )

    def test_chunking_does_not_change_the_report(self):
        want = self._reference_report(self.buried, self.buried_stages)
        for chunk in (1, 7, 64):
            with self.subTest(chunk_poses=chunk), unittest.mock.patch.object(
                toolpath.gouges, "GOUGE_CHUNK_POSES", chunk
            ):
                got = toolpath_sim.detect_gouges_detailed(
                    self.mesh, self.buried, self.buried_stages, self.config
                )
                self.assertEqual(got, want)

    def test_progress_is_monotonic_and_covers_zero_to_one(self):
        fractions: list[float] = []
        with unittest.mock.patch.object(toolpath.gouges, "GOUGE_CHUNK_POSES", 64):
            toolpath_sim.detect_gouges_detailed(
                self.mesh, self.buried, self.buried_stages, self.config,
                on_progress=lambda fraction, _message: fractions.append(fraction),
            )
        self.assertEqual(fractions[0], 0.0)
        self.assertEqual(fractions[-1], 1.0)
        self.assertEqual(fractions, sorted(fractions))
        self.assertGreater(len(fractions), 5, "progress must tick per chunk")

    def test_cancellation_stops_within_one_chunk(self):
        import inside_test

        chunk = 64
        seen: list[int] = []

        def cancel_on_fourth(_fraction, _message):
            seen.append(int(inside_test.counters()["points"]))
            if len(seen) == 4:
                raise toolpath_sim.JobCancelled()

        inside_test.reset_counters()
        with unittest.mock.patch.object(toolpath.gouges, "GOUGE_CHUNK_POSES", chunk):
            with self.assertRaises(toolpath_sim.JobCancelled):
                toolpath_sim.detect_gouges_detailed(
                    self.mesh, self.buried, self.buried_stages, self.config,
                    on_progress=cancel_on_fourth,
                )
        samples_per_pose = 29
        # Callbacks fire at chunk boundaries: after the raise, no further chunk ran.
        self.assertLessEqual(
            int(inside_test.counters()["points"]), 3 * chunk * samples_per_pose
        )

if __name__ == "__main__":
    unittest.main(verbosity=2)

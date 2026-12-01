"""The single inside-test entry point (toolpath-performance).

``inside_test.contains(mesh, points, engine=None)`` must return exactly
``mesh.contains``'s booleans, with transient memory bounded per call, and rebuild
its index when the mesh changes.

These tests are written first (TDD): until ``inside_test.py`` exists they fail on
import, which is the expected state of task group 1.
"""

from __future__ import annotations

import sys
import tracemalloc
import unittest
import unittest.mock
from pathlib import Path

import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import inside_test  # noqa: E402
import tool_model  # noqa: E402
from tests import _inside_corpus as corpus  # noqa: E402
from tests._tiers import ReleasesClassFixtures  # noqa: E402


class TestAgreementWithTrimesh(ReleasesClassFixtures, unittest.TestCase):
    """Zero mismatches against ``mesh.contains`` on every corpus set and mesh."""

    _class_fixtures = ("meshes",)

    @classmethod
    def setUpClass(cls):
        cls.meshes = corpus.corpus_meshes()

    def _check(self, name: str, label: str, points: np.ndarray) -> None:
        mesh, _config = self.meshes[name]
        expected = corpus.reference_contains(mesh, points)
        actual = inside_test.contains(mesh, points, engine="bucketed")
        self.assertEqual(actual.dtype, bool)
        self.assertEqual(actual.shape, expected.shape)
        mismatches = np.flatnonzero(actual != expected)
        self.assertEqual(
            len(mismatches),
            0,
            f"{name}/{label}: {len(mismatches)} of {len(points)} differ, first "
            f"{points[mismatches[:3]].tolist()}",
        )

    def test_uniform_points_on_every_mesh(self):
        for name, (mesh, _config) in self.meshes.items():
            with self.subTest(mesh=name):
                self._check(name, "uniform", corpus.uniform_points(mesh, 3000, seed=1))

    def test_points_a_hair_off_the_surface(self):
        for name, (mesh, _config) in self.meshes.items():
            with self.subTest(mesh=name):
                self._check(
                    name, "near-surface", corpus.near_surface_points(mesh, 2000, seed=2)
                )

    def test_rays_through_vertices_and_edges(self):
        for name, (mesh, _config) in self.meshes.items():
            with self.subTest(mesh=name):
                self._check(
                    name, "vertex-aligned", corpus.vertex_aligned_points(mesh, 1500, seed=3)
                )
                self._check(
                    name, "edge-aligned", corpus.edge_aligned_points(mesh, 1500, seed=4)
                )

    def test_body_samples_of_poses_in_and_around_the_mesh(self):
        for name in ("head_2", "base_head"):
            mesh, config = self.meshes[name]
            with self.subTest(mesh=name):
                points = corpus.pose_body_samples(mesh, config, n_poses=60, seed=5)
                self.assertGreater(len(points), 5000)
                self._check(name, "body-samples", points)

    def test_delegated_degenerate_rays_are_counted_and_still_exact(self):
        mesh, _config = self.meshes["head_2"]
        inside_test.reset_counters()
        points = corpus.vertex_aligned_points(mesh, 1500, seed=6)
        actual = inside_test.contains(mesh, points, engine="bucketed")
        expected = corpus.reference_contains(mesh, points)
        self.assertTrue(np.array_equal(actual, expected))
        counters = inside_test.counters()
        # Rays through a vertex are exactly the degenerate case: they must be
        # recognised (and answered by trimesh) rather than silently counted.
        self.assertGreater(counters["degenerate_points"], 0)
        self.assertLess(counters["degenerate_points"], len(points))

    def test_the_trimesh_engine_is_the_rollback_path(self):
        mesh, _config = self.meshes["head_2"]
        points = corpus.uniform_points(mesh, 1000, seed=7)
        expected = corpus.reference_contains(mesh, points)
        actual = inside_test.contains(mesh, points, engine="trimesh")
        self.assertTrue(np.array_equal(actual, expected))
        with unittest.mock.patch.object(inside_test, "ENGINE", "trimesh"):
            self.assertTrue(np.array_equal(inside_test.contains(mesh, points), expected))


def _tetrahedron(a, b, c, apex) -> trimesh.Trimesh:
    mesh = trimesh.Trimesh(
        [a, b, c, apex], [[0, 1, 2], [0, 3, 1], [1, 3, 2], [2, 3, 0]], process=False
    )
    mesh.fix_normals()
    return mesh


class TestSliversAndParallelFaces(unittest.TestCase):
    """Faces trimesh skips or solves badly must be delegated, never counted by the engine.

    trimesh ignores a triangle with ``|n.d| <= 1e-5`` and solves its barycentrics by
    Cramer's rule on the 3D triangle. A shape ratio of the *shadow* cannot stand in for
    either: for a triangle stretched along the ray it scales as ``L * |n.d| / w``, and a
    needle seen end-on has a well-shaped shadow. The bundled heads contain no such faces,
    so the golden digests cannot catch a regression here; these meshes do.
    """

    @staticmethod
    def _geometry():
        d = inside_test.TRIMESH_DIRECTION / np.linalg.norm(inside_test.TRIMESH_DIRECTION)
        e1, e2 = inside_test._shadow_basis()
        return d, e1, e2

    def _aimed(self, mesh, centre, d, count=6000, spread=(0.15, 0.5e-4), seed=1):
        _d, e1, e2 = self._geometry()
        rng = np.random.default_rng(seed)
        along = rng.uniform(-30.0, 30.0, count)
        jitter = rng.uniform(-1.0, 1.0, (count, 2)) * spread
        points = centre + along[:, None] * d + jitter[:, :1] * e1 + jitter[:, 1:] * e2
        return points[trimesh.bounds.contains(mesh.bounds, points)]

    def _assert_exact(self, mesh, points):
        inside_test.reset_counters()
        got = inside_test.contains(mesh, points, engine="bucketed")
        want = corpus.reference_contains(mesh, points)
        self.assertEqual(int(np.count_nonzero(got != want)), 0)
        return inside_test.counters()

    def test_needle_tetrahedron_with_two_near_parallel_faces(self):
        # The reviewer's repro: both long faces have |n.d| < 1e-5 (trimesh skips them),
        # a neighbour's apex is ~1 mm away in the shadow plane. Before the fix this gave
        # 5,052 mismatches on 15,495 aimed points: trimesh outside, the engine inside.
        d, e1, e2 = self._geometry()
        length, width = 50.0, 0.5
        v = d + 5e-6 * e2
        a = np.zeros(3)
        b = a + length * v
        c = a + width * e1
        apex = a + 0.5 * length * v - 0.3 * e1 + 0.3 * e2
        mesh = _tetrahedron(a, b, c, apex)
        self.assertTrue(mesh.is_watertight and mesh.volume > 0)
        index = inside_test.build_index(mesh)
        for face in (0, 1):
            self.assertLessEqual(abs(index.normal_dot_dir[face]), 1e-5, "trimesh skips it")
            self.assertTrue(index.bad[face], f"face {face} must be flagged")
        centre = (a + b + c) / 3
        points = self._aimed(mesh, centre, d, count=20_000)
        self.assertGreater(len(points), 5000)
        counters = self._assert_exact(mesh, points)
        self.assertGreater(counters["degenerate_points"], 0, "the aimed points are delegated")

    def test_the_parallel_margin_is_ten_times_trimesh_cut_off(self):
        # |n.d| of 5e-5 is *not* skipped by trimesh (it is > 1e-5), but is within the
        # engine's margin, so it must be delegated; |n.d| of 5e-4 must not be.
        d, e1, e2 = self._geometry()
        for tilt, flagged in ((5e-5, True), (5e-4, False)):
            with self.subTest(n_dot_d=tilt):
                v = d + tilt * e2  # a face containing e1 and v has |n.d| ~ tilt
                a = np.zeros(3)
                mesh = _tetrahedron(a, a + 20.0 * v, a + 20.0 * e1, a + 10.0 * v + 8.0 * e2 - 4.0 * e1)
                index = inside_test.build_index(mesh)
                self.assertEqual(bool(index.bad[0]), flagged, abs(index.normal_dot_dir[0]))
                centre = (a + (a + 20.0 * v) + (a + 20.0 * e1)) / 3
                self._assert_exact(mesh, self._aimed(mesh, centre, d, spread=(5.0, 5.0)))

    def test_a_long_needle_seen_end_on_is_flagged_by_its_3d_shape(self):
        # 3D ratio w/L = 5e-4: trimesh's Cramer barycentrics lose ~1e-8 here. The shadow
        # looks fine (ratio ~3e-3) and |n.d| = sin(10 deg) is large, so only the 3D check
        # sees it.
        d, e1, e2 = self._geometry()
        alpha = np.radians(10.0)
        axis = np.cos(alpha) * d + np.sin(alpha) * e1
        length, width = 50.0, 0.025
        a = np.zeros(3)
        b = a + length * axis
        c = a + width * e2
        apex = a + 0.5 * length * axis + 0.4 * e1 + 0.3 * e2
        mesh = _tetrahedron(a, b, c, apex)
        self.assertTrue(mesh.is_watertight and mesh.volume > 0)
        index = inside_test.build_index(mesh)
        self.assertGreater(abs(index.normal_dot_dir[0]), 1e-2, "not near-parallel")
        self.assertTrue(index.bad[0], "flagged by the 3D shape alone")
        centre = (a + b + c) / 3
        points = self._aimed(mesh, centre, d, spread=(3.0, 0.05))
        self._assert_exact(mesh, points)

    def test_healthy_faces_are_not_flagged(self):
        for name in ("sphere", "box", "head_2"):
            with self.subTest(mesh=name):
                mesh = corpus.corpus_meshes()[name][0]
                self.assertEqual(int(inside_test.build_index(mesh).bad.sum()), 0)


class TestEdgeCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mesh = trimesh.creation.icosphere(subdivisions=2, radius=10.0)

    def test_empty_input(self):
        result = inside_test.contains(self.mesh, np.zeros((0, 3)))
        self.assertEqual(result.shape, (0,))
        self.assertEqual(result.dtype, bool)

    def test_single_point_of_shape_3(self):
        self.assertEqual(inside_test.contains(self.mesh, np.zeros(3)).tolist(), [True])
        self.assertEqual(
            inside_test.contains(self.mesh, np.array([50.0, 0.0, 0.0])).tolist(), [False]
        )

    def test_points_outside_the_bounds_cost_no_candidate_pairs(self):
        inside_test.reset_counters()
        far = np.array([[100.0, 0.0, 0.0], [0.0, -100.0, 0.0], [0.0, 0.0, 100.0]])
        self.assertFalse(inside_test.contains(self.mesh, far, engine="bucketed").any())
        counters = inside_test.counters()
        self.assertEqual(counters["calls"], 1)
        self.assertEqual(counters["points"], 3)
        self.assertEqual(counters["in_aabb_points"], 0)
        self.assertEqual(counters["candidate_pairs_est"], 0)

    def test_integer_and_float32_input_are_accepted(self):
        points = np.array([[0, 0, 0], [20, 0, 0]], dtype=np.int64)
        self.assertEqual(inside_test.contains(self.mesh, points).tolist(), [True, False])
        self.assertEqual(
            inside_test.contains(self.mesh, points.astype(np.float32)).tolist(),
            [True, False],
        )

    def test_a_wrong_shape_is_rejected(self):
        with self.assertRaises(ValueError):
            inside_test.contains(self.mesh, np.zeros((4, 2)))


class TestIndexLifecycle(unittest.TestCase):
    def test_the_index_is_built_once_per_mesh_state(self):
        mesh = trimesh.creation.icosphere(subdivisions=2, radius=10.0)
        inside_test.reset_counters()
        points = corpus.uniform_points(mesh, 200, seed=8)
        for _ in range(3):
            inside_test.contains(mesh, points, engine="bucketed")
        self.assertEqual(inside_test.counters()["index_builds"], 1)

    def test_a_moved_mesh_is_requeried_not_served_from_a_stale_index(self):
        mesh = trimesh.creation.icosphere(subdivisions=2, radius=10.0)
        inside_point = np.array([[0.0, 0.0, 0.0]])
        self.assertTrue(inside_test.contains(mesh, inside_point, engine="bucketed")[0])
        mesh.vertices = mesh.vertices + np.array([100.0, 0.0, 0.0])
        self.assertFalse(inside_test.contains(mesh, inside_point, engine="bucketed")[0])
        self.assertTrue(
            inside_test.contains(mesh, inside_point + [100.0, 0.0, 0.0], engine="bucketed")[0]
        )

    def test_distinct_meshes_do_not_share_an_index(self):
        small = trimesh.creation.icosphere(subdivisions=2, radius=5.0)
        large = trimesh.creation.icosphere(subdivisions=2, radius=50.0)
        point = np.array([[20.0, 0.0, 0.0]])
        self.assertFalse(inside_test.contains(small, point, engine="bucketed")[0])
        self.assertTrue(inside_test.contains(large, point, engine="bucketed")[0])

    def test_the_index_is_small(self):
        mesh = corpus.corpus_meshes()["base_head"][0]
        index = inside_test.build_index(mesh)
        self.assertLess(index.nbytes, 1 << 20, "5,120 faces must index in under 1 MiB")
        self.assertGreater(index.cells, 100)
        self.assertLess(index.mean_triangles_per_nonempty_cell, 32.0)  # ~18 on the 5,120-face head


class TestMemoryPerCall(unittest.TestCase):
    """Peak transient allocation must not grow with the number of query points."""

    @staticmethod
    def _peak_bytes(mesh, points) -> int:
        tracemalloc.start()
        try:
            tracemalloc.reset_peak()
            base, _ = tracemalloc.get_traced_memory()
            result = inside_test.contains(mesh, points, engine="bucketed")
            _current, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        del result
        return peak - base

    def test_peak_does_not_scale_with_the_query(self):
        mesh = corpus.corpus_meshes()["base_head"][0]
        inside_test.contains(mesh, np.zeros((1, 3)), engine="bucketed")  # build the index
        small = corpus.uniform_points(mesh, 10_000, seed=9)
        large = corpus.uniform_points(mesh, 200_000, seed=9)
        peak_small = self._peak_bytes(mesh, small)
        peak_large = self._peak_bytes(mesh, large)
        allowance = len(large) + (32 << 20)  # result array plus 32 MiB
        self.assertLessEqual(
            peak_large - peak_small,
            allowance,
            f"peak grew {peak_large - peak_small} B from 10k to 200k points",
        )

    def test_chunk_constants_bound_the_per_engine_work(self):
        self.assertLessEqual(inside_test.CHUNK_TRIMESH, 256)
        self.assertGreaterEqual(inside_test.CHUNK_BUCKETED, inside_test.CHUNK_TRIMESH)

    def test_the_trimesh_path_never_sends_a_big_call_to_trimesh(self):
        mesh = corpus.corpus_meshes()["head_2"][0]
        seen: list[int] = []
        original = trimesh.Trimesh.contains

        def watching(self, points):
            seen.append(len(points))
            return original(self, points)

        points = corpus.uniform_points(mesh, 2000, seed=10)
        with unittest.mock.patch.object(trimesh.Trimesh, "contains", watching):
            inside_test.contains(mesh, points, engine="trimesh")
        self.assertGreater(len(seen), 1)
        self.assertLessEqual(max(seen), inside_test.CHUNK_TRIMESH)


class TestFastSignedDistance(ReleasesClassFixtures, unittest.TestCase):
    """``inside_test.signed_distance`` returns trimesh's numbers, with the fast sign test."""

    _class_fixtures = ("meshes",)

    @classmethod
    def setUpClass(cls):
        cls.meshes = corpus.corpus_meshes()

    @staticmethod
    def _reference(mesh, points):
        # Chunked: trimesh's own sign fallback is the memory-hungry slow path.
        parts = [
            np.asarray(mesh.nearest.signed_distance(points[start : start + 100]), dtype=np.float64)
            for start in range(0, len(points), 100)
        ]
        return np.concatenate(parts)

    def test_bit_identical_to_trimesh_on_every_mesh_and_point_set(self):
        bits = lambda array: np.ascontiguousarray(array, dtype=np.float64).view(np.int64)
        for name, (mesh, _config) in self.meshes.items():
            sets = {
                "uniform": corpus.uniform_points(mesh, 500, seed=31),
                "near-surface": corpus.near_surface_points(mesh, 300, seed=32, eps=1e-3),
                "vertex-aligned": corpus.vertex_aligned_points(mesh, 300, seed=33),
            }
            for label, points in sets.items():
                with self.subTest(mesh=name, points=label):
                    got = inside_test.signed_distance(mesh, points)
                    want = self._reference(mesh, points)
                    self.assertEqual(got.shape, want.shape)
                    self.assertTrue(np.array_equal(bits(got), bits(want)))
                    self.assertTrue((got > 0).any() and (got < 0).any(), "needs both signs")

    def test_the_slow_ray_cast_is_never_used(self):
        mesh = self.meshes["base_head"][0]
        points = corpus.uniform_points(mesh, 300, seed=34)
        with unittest.mock.patch(
            "trimesh.ray.ray_triangle.RayMeshIntersector.contains_points",
            side_effect=AssertionError("trimesh's slow ray cast was used"),
        ):
            inside_test.signed_distance(mesh, points)

    def test_each_call_is_counted(self):
        mesh = self.meshes["sphere"][0]
        inside_test.reset_counters()
        inside_test.signed_distance(mesh, np.array([[1.0, 2.0, 3.0]]))
        inside_test.signed_distance(mesh, np.array([[30.0, 0.0, 0.0]]))
        self.assertEqual(inside_test.counters()["exact_distance_calls"], 2)

    def test_empty_input(self):
        mesh = self.meshes["sphere"][0]
        self.assertEqual(inside_test.signed_distance(mesh, np.zeros((0, 3))).shape, (0,))


class TestRuntimeDependencies(unittest.TestCase):
    """The runtime install must cover trimesh's ray fallback (needs ``rtree``)."""

    @staticmethod
    def _declared(path: Path) -> set[str]:
        names = set()
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            if line:
                names.add(line.split(">")[0].split("=")[0].split("<")[0].strip().lower())
        return names

    def test_requirements_txt_declares_rtree(self):
        runtime = self._declared(ROOT / "requirements.txt")
        self.assertIn("rtree", runtime)
        self.assertIn("trimesh", runtime)

    def test_rtree_is_importable_and_builds_the_triangle_tree(self):
        mesh = trimesh.creation.icosphere(subdivisions=2, radius=10.0)
        self.assertGreater(mesh.triangles_tree.count(mesh.triangles_tree.bounds), 0)


class TestBodyPenetratesGoesThroughTheEntryPoint(ReleasesClassFixtures, unittest.TestCase):
    _class_fixtures = ("mesh", "config")

    @classmethod
    def setUpClass(cls):
        cls.mesh, cls.config = corpus.corpus_meshes()["head_2"]

    def test_engines_give_identical_per_pose_results(self):
        rng = np.random.default_rng(11)
        low, high = self.mesh.bounds[0] - 10.0, self.mesh.bounds[1] + 10.0
        poses = [
            tool_model.tool_pose(
                rng.uniform(low, high),
                rng.uniform(-np.pi, np.pi),
                rng.uniform(-1.0, 1.0),
                self.config,
            )
            for _ in range(150)
        ]
        with unittest.mock.patch.object(inside_test, "ENGINE", "trimesh"):
            expected = tool_model.body_penetrates(self.mesh, poses, self.config)
        with unittest.mock.patch.object(inside_test, "ENGINE", "bucketed"):
            actual = tool_model.body_penetrates(self.mesh, poses, self.config)
        self.assertTrue(np.array_equal(actual, expected))
        self.assertTrue(expected.any() and not expected.all(), "poses must straddle the mesh")

    def test_body_penetrates_uses_inside_test_and_not_mesh_contains(self):
        pose = tool_model.tool_pose(self.mesh.centroid, 0.0, 0.0, self.config)
        inside_test.reset_counters()
        with unittest.mock.patch.object(
            trimesh.Trimesh, "contains", side_effect=AssertionError("mesh.contains called")
        ):
            with unittest.mock.patch.object(inside_test, "ENGINE", "bucketed"):
                tool_model.body_penetrates(self.mesh, [pose], self.config)
        self.assertGreaterEqual(inside_test.counters()["calls"], 1)


if __name__ == "__main__":
    unittest.main()

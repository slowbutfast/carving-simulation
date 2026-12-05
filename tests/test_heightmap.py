"""Cartesian heightmap, silhouette and drop-cut placement tests."""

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

import kinematics  # noqa: E402
import tool_model  # noqa: E402
import toolpath.heightmap as heightmap  # noqa: E402
from tests._fixtures import box_config, load_config  # noqa: E402
from tests._tiers import heavy  # noqa: E402


def _plane_mesh(top_z: float = 30.0) -> trimesh.Trimesh:
    box = trimesh.creation.box(extents=(40.0, 40.0, 20.0))
    box.apply_translation([0.0, 0.0, top_z - 10.0])
    return box


def _config():
    config = load_config()
    config["toolpath"]["heightmap_cell_mm"] = 0.25
    return kinematics.load_config(config)


class TestHeightmapSurface(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = _config()

    def test_plane_height_and_floor(self):
        hm = heightmap.build(_plane_mesh(30.0), self.config, 10.0)
        self.assertAlmostEqual(float(hm.sample(0.0, 0.0)[0]), 30.0, delta=1e-6)
        self.assertAlmostEqual(float(hm.sample(80.0, 80.0)[0]), 10.0, delta=1e-6)

    def test_hemisphere_top(self):
        sphere = trimesh.creation.icosphere(subdivisions=3, radius=20.0)
        sphere.apply_translation([0.0, 0.0, 25.0])
        hm = heightmap.build(sphere, self.config, 10.0)
        centre = float(hm.sample(0.0, 0.0)[0])
        self.assertAlmostEqual(centre, 45.0, delta=0.5)

    def test_blade_orientation_follows_theta(self):
        base = trimesh.creation.box(extents=(60.0, 60.0, 20.0))
        base.apply_translation([0.0, 0.0, 10.0])
        # Radial wall: 1 mm wide in the tangential direction, 10 mm long.
        wall = trimesh.creation.box(extents=(10.0, 1.0, 5.0))
        wall.apply_translation([20.0, 0.0, 22.5])
        mesh = trimesh.util.concatenate([base, wall])
        hm = heightmap.build(mesh, self.config, 10.0)

        centre = float(hm.drop_cut([20.0], [0.0])[0])
        self.assertAlmostEqual(centre, 25.0, delta=0.1)
        # +/- 2 mm of arc is still under the 6.8 mm tangential blade width.
        for theta in (2.0 / 20.0, -2.0 / 20.0):
            raised = float(hm.drop_cut([20.0], [theta])[0])
            self.assertAlmostEqual(raised, 25.0, delta=0.1)
        # 4.5 mm of arc (beyond the 3.4 mm half-width, plus the 0.5 mm wall
        # half-width) leaves the wall.
        outside = float(hm.drop_cut([20.0], [4.5 / 20.0])[0])
        self.assertLess(outside, 21.0)

        # A thin tangential ring is only reached within the blade's radial
        # half-width (~1 mm), so a 1.5 mm radial offset is not raised.
        ring = trimesh.creation.cylinder(radius=20.0, height=5.0, sections=96)
        ring.apply_translation([0.0, 0.0, 22.5])
        shell = ring.difference(
            trimesh.creation.cylinder(radius=19.0, height=7.0, sections=96).apply_translation(
                [0.0, 0.0, 22.5]
            ),
            engine="manifold",
        )
        only_ring = trimesh.util.concatenate([base, shell])
        hm_ring = heightmap.build(only_ring, self.config, 10.0)
        self.assertAlmostEqual(float(hm_ring.drop_cut([20.0], [0.0])[0]), 25.0, delta=0.2)
        self.assertLess(float(hm_ring.drop_cut([21.5], [0.0])[0]), 21.0)

    def test_chunked_results_equal_unchunked(self):
        hm = heightmap.build(_plane_mesh(30.0), self.config, 10.0)
        rng = np.random.default_rng(7)
        rs = rng.uniform(0.0, 30.0, 200)
        thetas = rng.uniform(-math.pi, math.pi, 200)
        with unittest.mock.patch.object(
            heightmap, "HEIGHTMAP_CHUNK_POSITIONS", 200
        ):
            whole = hm.drop_cut(rs, thetas)
        with unittest.mock.patch.object(
            heightmap, "HEIGHTMAP_CHUNK_POSITIONS", 13
        ):
            chunked = hm.drop_cut(rs, thetas)
        np.testing.assert_array_equal(whole, chunked)

    def test_hidden_overhang_is_reported(self):
        base = trimesh.creation.box(extents=(40.0, 40.0, 10.0))
        base.apply_translation([0.0, 0.0, 15.0])
        # A 5 mm cantilevered plate whose underside is hidden from above.
        plate = trimesh.creation.box(extents=(25.0, 30.0, 4.0))
        plate.apply_translation([12.0, 0.0, 25.0])
        mesh = trimesh.util.concatenate([base, plate])
        hm = heightmap.build(mesh, self.config, 10.0)
        percent, samples = heightmap.unreachable_percent(mesh, hm, 10.0)
        self.assertTrue(samples)
        total = float(np.sum(mesh.area_faces[mesh.triangles_center[:, 2] > 10.0]))
        hidden = float(
            np.sum(
                mesh.area_faces[
                    (mesh.triangles_center[:, 2] > 10.0)
                    & (mesh.face_normals[:, 2] < -0.5)
                ]
            )
        )
        self.assertAlmostEqual(percent, 100.0 * hidden / total, delta=1.0)


class TestDropCutOracle(unittest.TestCase):
    """Every drop-cut pose clears the unheated body and bounds the heated burial."""

    def _check_mesh(self, mesh, config, z_floor, poses: int, seed: int):
        hm = heightmap.build(mesh, config, z_floor)
        rng = np.random.default_rng(seed)
        radii = rng.uniform(0.0, 70.0, poses)
        thetas = rng.uniform(-math.radians(170.0), math.radians(170.0), poses)
        drops = hm.drop_cut(radii, thetas)
        tips = np.column_stack(
            [
                radii * np.cos(thetas),
                radii * np.sin(thetas),
                drops,
            ]
        )
        poses_list = [
            tool_model.tool_pose(tip, theta, 0.0, config)
            for tip, theta in zip(tips, thetas)
        ]
        penetrating = tool_model.body_penetrates(mesh, poses_list, config)
        self.assertFalse(bool(np.any(penetrating)), "an unheated body penetrated")

        vertices = np.asarray(mesh.vertices, dtype=np.float64)
        for tip, pose in zip(tips, poses_list):
            nearby = vertices[np.linalg.norm(vertices - tip, axis=1) < 20.0]
            if len(nearby) == 0:
                continue
            sdf = tool_model.heated_sdf(nearby, pose, config)
            deepest = float(np.min(sdf))
            # The heated SDF is inflated by the melt kerf in every direction,
            # including below the tip; the drop-cut footprint carries the kerf
            # laterally only, so the vertical tolerance is cell + kerf.
            self.assertLessEqual(
                -deepest,
                heightmap_height(config)
                + float(config["tool"]["melt_kerf_mm"])
                + 1e-9,
            )

    def test_default_tier_oracle(self):
        from tests._fixtures import box_config

        config = box_config(X_stock_mm=60.0, Y_stock_mm=60.0, H_stock_mm=40.0)
        mesh = trimesh.creation.box(extents=(30.0, 30.0, 8.0))
        mesh.apply_translation([0.0, 0.0, 16.0])
        self._check_mesh(mesh, config, 11.0, 150, 11)

    @heavy
    def test_full_oracle(self):
        import face_sculpt

        config = load_config()
        mesh = face_sculpt.load_base_head(config)
        report = config.get("target_placement") or {}
        self._check_mesh(mesh, config, float(report.get("z_floor", 20.5)), 2000, 12)


def heightmap_height(config):
    return float(config["toolpath"]["heightmap_cell_mm"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

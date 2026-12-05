"""Shared point corpus for the inside-test agreement test and benchmark.

Every generator takes a seed so the corpus is reproducible. ``reference_contains``
is trimesh's own ``mesh.contains``, chunked: trimesh materialises roughly 500 bytes
per (ray, triangle) candidate, ~880 candidates per point on the full-size head, so an
unchunked call with a few thousand points allocates GiB (that is the spike this change
removes). The reference must not reproduce it.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import trimesh

import face_sculpt
import kinematics
import tool_model
from tests._fixtures import legacy_cylinder_config

#: trimesh's fixed parity-ray direction (``trimesh.ray.ray_util.contains_points``).
TRIMESH_DIRECTION = np.array([0.4395064455, 0.617598629942, 0.652231566745])
REFERENCE_CHUNK = 256


def reference_contains(mesh: trimesh.Trimesh, points: np.ndarray) -> np.ndarray:
    """``mesh.contains`` in memory-bounded chunks (the oracle)."""

    points = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    out = np.zeros(len(points), dtype=bool)
    for start in range(0, len(points), REFERENCE_CHUNK):
        chunk = points[start : start + REFERENCE_CHUNK]
        out[start : start + len(chunk)] = np.asarray(mesh.contains(chunk), dtype=bool)
    return out


def uniform_points(mesh: trimesh.Trimesh, n: int, seed: int, pad: float = 5.0) -> np.ndarray:
    """Uniform points in the mesh bounds expanded by ``pad`` mm."""

    rng = np.random.default_rng(seed)
    low, high = mesh.bounds[0] - pad, mesh.bounds[1] + pad
    return rng.uniform(low, high, size=(n, 3))


def near_surface_points(
    mesh: trimesh.Trimesh, n: int, seed: int, eps: float = 1e-6
) -> np.ndarray:
    """Points ``+-eps`` off random surface points, along the face normal.

    Exactly-on-surface points are undefined in trimesh, so the corpus stays a hair
    off; that is still where a float-level difference between engines would show.
    """

    rng = np.random.default_rng(seed)
    points, face = trimesh.sample.sample_surface(mesh, n, seed=seed)
    normals = mesh.face_normals[face]
    sign = rng.choice([-1.0, 1.0], size=(n, 1))
    return points + sign * eps * normals


def vertex_aligned_points(mesh: trimesh.Trimesh, n: int, seed: int) -> np.ndarray:
    """Points whose parity ray (trimesh's direction) passes exactly through a vertex.

    ``p = v - t d``: the forward ray from ``p`` hits vertex ``v`` at parameter
    ``t``, which is the classic double-count case for a ray/triangle test.
    """

    rng = np.random.default_rng(seed)
    vertices = mesh.vertices[rng.integers(0, len(mesh.vertices), size=n)]
    t = rng.uniform(0.5, 30.0, size=(n, 1))
    return vertices - t * TRIMESH_DIRECTION


def edge_aligned_points(mesh: trimesh.Trimesh, n: int, seed: int) -> np.ndarray:
    """Points whose parity ray passes through the midpoint of a mesh edge."""

    rng = np.random.default_rng(seed)
    edges = mesh.vertices[mesh.edges_unique[rng.integers(0, len(mesh.edges_unique), size=n)]]
    midpoints = edges.mean(axis=1)
    t = rng.uniform(0.5, 30.0, size=(n, 1))
    return midpoints - t * TRIMESH_DIRECTION


def pose_body_samples(
    mesh: trimesh.Trimesh,
    config: dict[str, Any],
    n_poses: int,
    seed: int,
) -> np.ndarray:
    """Body samples of random poses placed in, on and above the mesh.

    Tips are drawn from the mesh bounds expanded 10 mm, azimuth over the full circle
    and pitch over the configured limits, so many shafts, cartridges and head boxes
    pass through the mesh. Sampling is exactly ``tool_model.body_penetrates``'s.
    """

    rng = np.random.default_rng(seed)
    tool = config["tool"]
    envelope = tool.get("head_envelope")
    phi_lo, phi_hi = (math.radians(float(v)) for v in config["limits"]["phi_limits_deg"])
    low, high = mesh.bounds[0] - 10.0, mesh.bounds[1] + 10.0
    blocks = []
    for _ in range(n_poses):
        tip = rng.uniform(low, high)
        theta = rng.uniform(-math.pi, math.pi)
        phi = rng.uniform(phi_lo, phi_hi)
        pose = tool_model.tool_pose(tip, theta, phi, config)
        blocks.append(tool_model._pose_body_points(pose, tool))
        if envelope is not None:
            blocks.append(tool_model._head_points(pose, envelope, pitch=0.5))
    return np.concatenate(blocks, axis=0)


def corpus_meshes() -> dict[str, tuple[trimesh.Trimesh, dict[str, Any]]]:
    """``name -> (mesh, config)``: a sphere, a box, head_2 and the sculpted base head."""

    config = legacy_cylinder_config()
    head_2 = face_sculpt.load_base_head(config)

    base_config = legacy_cylinder_config()
    base_config["target_mesh"] = None
    base_config = kinematics.load_config(base_config)
    base = face_sculpt.load_base_head(base_config)
    sculpt = face_sculpt.apply_facial_modifications(
        base, {"nose": 1.0, "chin": 0.6, "brow": 0.4}, base_config
    ).mesh
    assert sculpt is not None

    sphere = trimesh.creation.icosphere(subdivisions=3, radius=20.0)
    box = trimesh.creation.box(extents=(30.0, 20.0, 10.0))
    return {
        "sphere": (sphere, config),
        "box": (box, config),
        "head_2": (head_2, config),
        "base_head": (sculpt, base_config),
    }

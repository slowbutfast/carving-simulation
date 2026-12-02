"""Cutter placement and tool-body clearance geometry."""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np
import trimesh

import tool_model


def finishing_phi(n_r: float, n_z: float, config: Mapping[str, Any]) -> tuple[float, bool]:
    """Wrist-pitch preference for a section normal, from the IK policy.

    There is no cone half-angle any more: the blade's flank does not define a
    reachability band. The pitch is ``atan2(n_r, n_z)`` projected into the
    configured phi limits, and reachability is decided later by the
    body-collision search over candidate pitches. Always returns ``True`` for
    the policy step (the tuple is kept for callers that distinguish a
    tangential normal).
    """

    magnitude = math.hypot(float(n_r), float(n_z))
    if magnitude < 1e-3:
        return 0.0, True
    n_r = float(n_r) / magnitude
    n_z = float(n_z) / magnitude
    phi_lo, phi_hi = (math.radians(float(v)) for v in config["limits"]["phi_limits_deg"])
    phi = min(max(math.atan2(n_r, n_z), phi_lo), phi_hi)
    return phi, True


def _melt_kerf(config: Mapping[str, Any]) -> float:
    return float(config["tool"]["melt_kerf_mm"])


def cutter_location(
    point_xyz: Sequence[float],
    n_r: float,
    n_z: float,
    theta: float,
    config: Mapping[str, Any],
) -> np.ndarray:
    """Reference point for a contact point, via the blade support function.

    The section normal is ``n_r e_r + n_z e_z`` (planar slices carry no
    tangential component). ``tool_model.place_on_contact`` replaces the old
    ``(rho + kerf) * n`` offset, which was wrong by up to half the blade
    thickness on tangential normals.
    """

    e_r = np.array([math.cos(theta), math.sin(theta), 0.0])
    normal = float(n_r) * e_r + float(n_z) * np.array([0.0, 0.0, 1.0])
    magnitude = float(np.linalg.norm(normal)) or 1.0
    normal = normal / magnitude
    phi, _ = finishing_phi(n_r, n_z, config)
    axes = tool_model.tool_pose(point_xyz, theta, phi, config)
    return tool_model.place_on_contact(point_xyz, normal, axes, config)


def _pose_for_axis(
    tip: Sequence[float],
    axis: Sequence[float],
    theta: float,
    config: Mapping[str, Any],
) -> tool_model.ToolPose:
    """Rebuild the tool frame from a reference point, axis and azimuth."""

    e_r = np.array([math.cos(theta), math.sin(theta), 0.0])
    u = np.asarray(axis, dtype=np.float64)
    u = u / (float(np.linalg.norm(u)) or 1.0)
    phi = math.atan2(-float(u @ e_r), -float(u[2]))
    return tool_model.tool_pose(tip, theta, phi, config)


def tool_body_penetrates(
    mesh: trimesh.Trimesh,
    tips: Sequence[Sequence[float]],
    axes: Sequence[Sequence[float]],
    config: Mapping[str, Any],
    thetas: Sequence[float] | None = None,
) -> np.ndarray:
    """Vectorised test: does an unheated tool body intersect the mesh?

    Sign convention: ``trimesh.contains`` is POSITIVE inside the mesh. The wax
    SDF used by the worker is the opposite and states it separately.
    """

    tips = np.atleast_2d(np.asarray(tips, dtype=np.float64))
    axes = np.atleast_2d(np.asarray(axes, dtype=np.float64))
    if len(tips) == 0:
        return np.zeros(0, dtype=bool)
    poses = []
    for index, (tip, axis) in enumerate(zip(tips, axes)):
        theta = float(thetas[index]) if thetas is not None else 0.0
        poses.append(_pose_for_axis(tip, axis, theta, config))
    return tool_model.body_penetrates(mesh, poses, config)

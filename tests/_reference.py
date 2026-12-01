"""Frozen reference implementations (toolpath-performance, task 1.8).

These are verbatim copies of the pre-optimisation recursive resampler and the
per-pose gouge scan. The optimised production code must reproduce their output
exactly; keeping the originals here (not in production) means the oracle cannot
drift when production changes.

They call only helpers that production keeps: ``max_engaged_displacement``,
``_gouge_at_pose``, ``gouge_sample_poses`` and the report/diagnostic helpers.
``trimesh_engine()`` pins the inside test to trimesh so the gouge oracle does not
depend on the engine under test.
"""

from __future__ import annotations

import contextlib
import unittest.mock
from typing import Any, Callable, Iterator, Mapping, Sequence

import numpy as np

import toolpath_sim
from toolpath_sim import (
    GOUGE_STRIDE_BY_STAGE,
    FrameCapExceededError,
    GougeReport,
    _gouge_at_pose,
    _gouge_diagnostic,
    _local_reporter,
    _pose_of,
    gouge_sample_poses,
    max_engaged_displacement,
)
from kinematics import Diagnostic


@contextlib.contextmanager
def trimesh_engine() -> Iterator[None]:
    """Pin ``inside_test.ENGINE`` to trimesh (a no-op before the module exists)."""

    try:
        import inside_test
    except ImportError:
        yield
        return
    with unittest.mock.patch.object(inside_test, "ENGINE", "trimesh"):
        yield


# -- resampling ---------------------------------------------------------------


def _interpolate(first: Mapping[str, float], second: Mapping[str, float], u: float) -> dict[str, float]:
    return {
        key: float(first[key]) + u * (float(second[key]) - float(first[key]))
        for key in ("r", "theta", "h", "phi")
    }


def _subdivide(first, second, depth, limit, config, out) -> None:
    displacement = max_engaged_displacement(first, second, config)
    if displacement <= limit or depth >= 11:
        out.append(dict(second))
        return
    midpoint = _interpolate(first, second, 0.5)
    _subdivide(first, midpoint, depth + 1, limit, config, out)
    _subdivide(midpoint, second, depth + 1, limit, config, out)


def reference_resample_path(
    joints: Sequence[Mapping[str, float]],
    rapid_flags: Sequence[bool],
    stages: Sequence[str],
    config: Mapping[str, Any],
    max_frames: int | None = None,
) -> tuple[list[dict[str, float]], list[bool], list[str]]:
    """The recursive adaptive bisection, exactly as it was before the rewrite."""

    if not joints:
        return [], [], []
    tool = config["tool"]
    cut_limit = 0.5 * (
        float(tool["blade_thickness_mm"]) + 2.0 * float(tool["melt_kerf_mm"])
    )
    rapid_limit = max(cut_limit, 2.5)
    out_joints: list[dict[str, float]] = [dict(joints[0])]
    out_rapid: list[bool] = [False]
    out_stage: list[str] = [stages[0]]
    for index in range(1, len(joints)):
        pieces: list[dict[str, float]] = []
        limit = rapid_limit if rapid_flags[index] else cut_limit
        _subdivide(joints[index - 1], joints[index], 0, limit, config, pieces)
        for piece in pieces:
            out_joints.append(piece)
            out_rapid.append(bool(rapid_flags[index]))
            out_stage.append(stages[index])
        if max_frames is not None and len(out_joints) > max_frames:
            raise FrameCapExceededError(len(out_joints), max_frames)
    return out_joints, out_rapid, out_stage


# -- gouge scan ---------------------------------------------------------------


def reference_detect_gouges_detailed(
    mesh: Any,
    frames: Sequence[Mapping[str, Any]],
    stages: Sequence[str],
    config: Mapping[str, Any],
    on_progress: Callable[[float, str], None] | None = None,
) -> GougeReport:
    """The per-pose scan, exactly as it was before batching."""

    report = _local_reporter(on_progress, "Gouge check")
    report(0.0)
    allowance = float(config["stock"].get("finish_allowance_mm", 1.5))
    bounds = np.asarray(mesh.bounds, dtype=np.float64)
    events: list[dict[str, Any]] = []
    run: dict[str, Any] | None = None
    previous: int | None = None
    deepest: tuple[float, np.ndarray] | None = None

    poses = gouge_sample_poses(frames, stages)
    total = len(poses)
    progress_stride = max(1, total // 20)
    for position, pose in enumerate(poses):
        if position % progress_stride == 0:
            report(position / total)
        index = int(pose["frame"])
        stage = str(pose["stage"])
        stride = GOUGE_STRIDE_BY_STAGE.get(stage)
        hit = _gouge_at_pose(mesh, pose, config, allowance, bounds)
        if hit is None:
            if run is not None:
                events.append(run)
                run = None
            previous = index
            continue

        depth, sample, surface = hit
        if deepest is None or depth > deepest[0]:
            deepest = (depth, sample)
        continues = (
            run is not None
            and previous is not None
            and stride is not None
            and index - previous == stride
            and run["stage"] == stage
        )
        if continues:
            run["frame_range"][1] = index
            run["samples"] += 1
        else:
            if run is not None:
                events.append(run)
            run = {
                "code": "GOUGE",
                "frame_range": [index, index],
                "stage": stage,
                "samples": 1,
                "joints": dict(pose["joints"]),
                "pose": _pose_of(
                    {
                        "tip_xyz_wax": pose["tip_xyz_wax"],
                        "tool_axis_wax": pose["tool_axis_wax"],
                    }
                ),
                "deepest_sample_xyz_wax": [round(float(v), 5) for v in sample],
                "surface_point_xyz_wax": [round(float(v), 5) for v in surface],
                "depth_mm": round(depth, 4),
                "excess_mm": round(depth - allowance, 4),
            }
        if depth > float(run["depth_mm"]):
            run["depth_mm"] = round(depth, 4)
            run["excess_mm"] = round(depth - allowance, 4)
            run["joints"] = dict(pose["joints"])
            run["pose"] = _pose_of(
                {
                    "tip_xyz_wax": pose["tip_xyz_wax"],
                    "tool_axis_wax": pose["tool_axis_wax"],
                }
            )
            run["deepest_sample_xyz_wax"] = [round(float(v), 5) for v in sample]
            run["surface_point_xyz_wax"] = [round(float(v), 5) for v in surface]
        previous = index

    if run is not None:
        events.append(run)
    diagnostics: list[Diagnostic] = []
    if deepest is not None:
        diagnostics.append(_gouge_diagnostic(deepest[0], deepest[1], allowance))
    report(1.0)
    return GougeReport(diagnostics=diagnostics, events=events)


def buried_frames(
    frames: Sequence[Mapping[str, Any]],
    mesh: Any,
    block: int = 40,
    period: int = 6,
    depth_mm: float = 6.0,
) -> list[dict[str, Any]]:
    """Copies of ``frames`` with blocks of ``block`` cutting frames driven into the mesh.

    Every ``period``-th block is buried: the tip moves ``depth_mm`` toward the mesh
    centroid, so consecutive sampled poses (stride 4 / 50) hit together and form runs
    with gaps between them. The path is otherwise untouched.
    """

    centre = np.asarray(mesh.bounds, dtype=np.float64).mean(axis=0)
    out: list[dict[str, Any]] = []
    for index, frame in enumerate(frames):
        copy = dict(frame)
        if (index // block) % period == 0 and not frame["is_rapid"]:
            tip = np.asarray(frame["tip_xyz_wax"], dtype=np.float64)
            direction = centre - tip
            norm = float(np.linalg.norm(direction)) or 1.0
            copy["tip_xyz_wax"] = tuple(float(v) for v in tip + direction / norm * depth_mm)
        out.append(copy)
    return out

"""Engaged-corner displacement, sweep length and the frame-cap resampler."""

from __future__ import annotations

import math
from typing import Any, Callable, Mapping, Sequence

import numpy as np

import kinematics
import tool_model

from .errors import FrameCapExceededError
from .joints import _fk_frame, _frame_pose
from .progress import _local_reporter


def max_engaged_displacement(
    first: Mapping[str, Any],
    second: Mapping[str, Any],
    config: Mapping[str, Any],
) -> float:
    """Exact max displacement over the eight heated-region corners.

    The corners are fixed in the tool frame, so comparing corresponding corners
    between the two poses bounds every point of the blade under the linear
    joint interpolation.
    """

    a = tool_model.heated_corners(_frame_pose(first, config), config)
    b = tool_model.heated_corners(_frame_pose(second, config), config)
    return float(np.max(np.linalg.norm(b - a, axis=1)))


def sweep_length(
    first: Mapping[str, Any],
    second: Mapping[str, Any],
    config: Mapping[str, Any],
) -> float:
    """Conservative swept path length for a segment (bounds every blade point)."""

    a = _fk_frame(first, config)
    b = _fk_frame(second, config)
    dtheta = float(second["theta"]) - float(first["theta"])
    r_scale = max(abs(a.r_s), abs(b.r_s))
    path = math.sqrt(
        (b.r_s - a.r_s) ** 2
        + (r_scale * dtheta) ** 2
        + (b.z_s - a.z_s) ** 2
    )
    axis_delta = np.linalg.norm(
        np.asarray(b.tool_axis_wax) - np.asarray(a.tool_axis_wax)
    )
    thickness = float(tool_model._tool(config)["blade_thickness_mm"])
    return float(path + thickness * axis_delta)


#: Input segments bisected per vectorised pass. Progress is reported, and the frame
#: cap checked, once per pass.
RESAMPLE_CHUNK_SEGMENTS = 512
#: Deepest bisection (the recursion's own cap): a segment yields at most 2**11 pieces.
RESAMPLE_MAX_DEPTH = 11
#: Live bisection nodes allowed in one pass; a pass that exceeds it is split in half.
RESAMPLE_MAX_FRONTIER = 262_144

#: Cumulative workload counters (the phase probe diffs them per phase).
RESAMPLE_STATS: dict[str, float] = {
    "input_segments": 0,
    "output_frames": 0,
    "endpoint_fk_evaluations": 0,
    "max_depth": 0,
    "segments_at_depth_cap": 0,
}


class _FrontierTooLarge(Exception):
    """A resampling pass would hold more than ``RESAMPLE_MAX_FRONTIER`` live nodes."""


def _joint_corners(joints: np.ndarray, config: Mapping[str, Any]) -> np.ndarray:
    """Heated-region corners ``(n, 8, 3)`` of ``(r, theta, h, phi)`` rows.

    The same chain as ``_frame_pose`` -> ``tool_model.heated_corners``: forward
    kinematics to the reference point, the tool frame at ``(theta, phi)``, then the
    eight blade corners. Bit-identical to it row by row.
    """

    fk = kinematics.forward_kinematics_batch(
        joints[:, 0], joints[:, 1], joints[:, 2], joints[:, 3], config
    )
    RESAMPLE_STATS["endpoint_fk_evaluations"] += len(joints)
    return tool_model.heated_corners_batch(fk.tip_xyz_wax, joints[:, 1], joints[:, 3], config)


def _bisect_segments(
    table: np.ndarray,
    corner_table: np.ndarray,
    first: int,
    stop: int,
    limits: np.ndarray,
    config: Mapping[str, Any],
) -> tuple[np.ndarray, np.ndarray]:
    """Resample input segments ``first .. stop - 1`` (segment ``k`` joins joints ``k-1, k``).

    Returns ``(rows, counts)``: the right end of every emitted piece, ``(L, 4)`` as
    ``(r, theta, h, phi)``, in the order the recursive bisection emitted them, and the
    number of pieces per segment. One tree level is processed at a time:

    * a node is a leaf when the largest corner displacement between its ends is within
      the segment's limit, or at depth ``RESAMPLE_MAX_DEPTH``;
    * the others split at ``first + 0.5 * (second - first)``;
    * each unique endpoint's corners are computed once (children share the midpoint);
    * a leaf's left-to-right position is its path bits left-aligned to the maximum
      depth, so sorting leaves by ``(segment, key)`` is the recursion's depth-first order.
    """

    count = stop - first
    owner = np.arange(count, dtype=np.int64)
    segment = np.arange(first, stop, dtype=np.int64)
    left = table[segment - 1]
    right = table[segment]
    corners_left = corner_table[segment - 1]
    corners_right = corner_table[segment]
    segment_limits = limits[segment]
    path = np.zeros(count, dtype=np.int64)

    leaf_owner: list[np.ndarray] = []
    leaf_key: list[np.ndarray] = []
    leaf_row: list[np.ndarray] = []
    depth = 0
    while True:
        RESAMPLE_STATS["max_depth"] = max(RESAMPLE_STATS["max_depth"], depth)
        if depth == RESAMPLE_MAX_DEPTH:
            RESAMPLE_STATS["segments_at_depth_cap"] += len(owner)
        displacement = np.linalg.norm(corners_right - corners_left, axis=2).max(axis=1)
        done = displacement <= segment_limits[owner]
        if depth >= RESAMPLE_MAX_DEPTH:
            done = np.ones(len(owner), dtype=bool)
        if done.any():
            leaf_owner.append(owner[done])
            leaf_key.append(path[done] << (RESAMPLE_MAX_DEPTH - depth))
            leaf_row.append(right[done])
        if done.all():
            break
        split = ~done
        left, right = left[split], right[split]
        corners_left, corners_right = corners_left[split], corners_right[split]
        owner, path = owner[split], path[split]
        middle = left + 0.5 * (right - left)
        corners_middle = _joint_corners(middle, config)
        left, right = np.concatenate((left, middle)), np.concatenate((middle, right))
        corners_left = np.concatenate((corners_left, corners_middle))
        corners_right = np.concatenate((corners_middle, corners_right))
        owner = np.concatenate((owner, owner))
        path = np.concatenate((path << 1, (path << 1) | 1))
        depth += 1
        if len(owner) > RESAMPLE_MAX_FRONTIER and count > 1:
            raise _FrontierTooLarge

    owners = np.concatenate(leaf_owner)
    keys = np.concatenate(leaf_key)
    rows = np.concatenate(leaf_row)
    order = np.lexsort((keys, owners))
    return rows[order], np.bincount(owners, minlength=count)


def _bisect_range(
    table: np.ndarray,
    corner_table: np.ndarray,
    first: int,
    stop: int,
    limits: np.ndarray,
    config: Mapping[str, Any],
) -> tuple[np.ndarray, np.ndarray]:
    """:func:`_bisect_segments`, halving the range if a pass would hold too many nodes."""

    try:
        return _bisect_segments(table, corner_table, first, stop, limits, config)
    except _FrontierTooLarge:
        middle = (first + stop) // 2
        rows_a, counts_a = _bisect_range(table, corner_table, first, middle, limits, config)
        rows_b, counts_b = _bisect_range(table, corner_table, middle, stop, limits, config)
        return np.concatenate((rows_a, rows_b)), np.concatenate((counts_a, counts_b))


def resample_path(
    joints: Sequence[Mapping[str, float]],
    rapid_flags: Sequence[bool],
    stages: Sequence[str],
    config: Mapping[str, Any],
    max_frames: int | None = None,
    on_progress: Callable[[float, str], None] | None = None,
) -> tuple[list[dict[str, float]], list[bool], list[str]]:
    """Adaptively subdivide until the heated-region corner bound is satisfied.

    Each input segment is bisected at its midpoint until the largest displacement of
    the eight heated-region corners between the two ends is within the limit (half the
    kerf-inflated blade thickness for a cut, at least 2.5 mm for a rapid), to a depth of
    ``RESAMPLE_MAX_DEPTH``. The output is exactly what the original recursive bisection
    produced (``tests/_reference.py`` keeps that implementation as the oracle); it is
    computed one tree level at a time over arrays, in passes of
    ``RESAMPLE_CHUNK_SEGMENTS`` input segments.

    ``max_frames`` fails early: the resampled count is checked after each pass, so a
    path over ``api.max_frames`` raises before the rest of the path (and the
    trajectory) is materialised. The error carries the count the recursive version
    reached at the first segment that crossed the cap.

    Local progress is reported after every pass (``0.0`` first, ``1.0`` last): a pass
    takes a fraction of a second, which also bounds cancellation latency.
    """

    report = _local_reporter(on_progress, "Resampling")
    report(0.0)
    if not joints:
        report(1.0)
        return [], [], []
    tool = config["tool"]
    cut_limit = 0.5 * (
        float(tool["blade_thickness_mm"]) + 2.0 * float(tool["melt_kerf_mm"])
    )
    # Rapids traverse clearance/safe planes where nothing is being cut. They
    # still need enough samples for collision checks, but not the blade's cut
    # fidelity: 2.5 mm also bounds the 1.2 mm blade corners between samples.
    rapid_limit = max(cut_limit, 2.5)

    out_joints: list[dict[str, float]] = [dict(joints[0])]
    out_rapid: list[bool] = [False]
    out_stage: list[str] = [stages[0]]

    segments = len(joints) - 1
    RESAMPLE_STATS["input_segments"] += segments
    if segments == 0:
        report(1.0)
        return out_joints, out_rapid, out_stage

    table = np.array(
        [
            (float(j["r"]), float(j["theta"]), float(j["h"]), float(j["phi"]))
            for j in joints
        ],
        dtype=np.float64,
    )
    corner_table = _joint_corners(table, config)
    rapid = np.array([bool(flag) for flag in rapid_flags], dtype=bool)
    # limits[k] belongs to segment k (joints k-1 -> k); index 0 is unused.
    limits = np.where(rapid, rapid_limit, cut_limit)
    stage_array = np.empty(len(stages), dtype=object)
    stage_array[:] = list(stages)

    done = 0
    while done < segments:
        first = done + 1
        stop = min(segments, done + RESAMPLE_CHUNK_SEGMENTS) + 1
        rows, counts = _bisect_range(table, corner_table, first, stop, limits, config)
        if max_frames is not None:
            running = len(out_joints) + np.cumsum(counts)
            over = np.flatnonzero(running > max_frames)
            if len(over):
                raise FrameCapExceededError(int(running[over[0]]), max_frames)
        pieces = [
            {"r": r, "theta": t, "h": h, "phi": p} for r, t, h, p in rows.tolist()
        ]
        # The last piece of every segment ends at the original joint: keep it as given.
        for segment, position in zip(
            range(first, stop), (np.cumsum(counts) - 1).tolist()
        ):
            pieces[position] = dict(joints[segment])
        out_joints.extend(pieces)
        out_rapid.extend(np.repeat(rapid[first:stop], counts).tolist())
        out_stage.extend(np.repeat(stage_array[first:stop], counts).tolist())
        done = stop - 1
        report(done / segments)
    RESAMPLE_STATS["output_frames"] += len(out_joints)
    report(1.0)
    return out_joints, out_rapid, out_stage

"""Sampled gouge detection over the finishing and link pose sets."""

from __future__ import annotations

import math
from typing import Any, Callable, Iterable, Iterator, Mapping, Sequence

import numpy as np
import trimesh

import inside_test
import tool_model
from kinematics import Diagnostic, DiagnosticCollector

from .collision_log import _joints_of, _pose_of
from .progress import _local_reporter
from .results import GougeReport


def _pose_for_axis(
    tip: Sequence[float],
    axis: Sequence[float],
    theta: float,
    config: Mapping[str, Any],
) -> tool_model.ToolPose:
    """Rebuild the tool frame from a tip, an axis and an azimuth."""

    e_r = np.array([math.cos(theta), math.sin(theta), 0.0])
    u = np.asarray(axis, dtype=np.float64)
    u = u / (float(np.linalg.norm(u)) or 1.0)
    phi = math.atan2(-float(u @ e_r), -float(u[2]))
    return tool_model.tool_pose(tip, theta, phi, config)


#: Sampling strides of the GOUGE pose set, in frames.
GOUGE_FINISHING_STRIDE = 4
GOUGE_LINK_STRIDE = 50
GOUGE_STRIDE_BY_STAGE = {
    "finishing": GOUGE_FINISHING_STRIDE,
    "roughing_link": GOUGE_LINK_STRIDE,
    "finishing_link": GOUGE_LINK_STRIDE,
}


def _heated_gouge_samples(
    pose: tool_model.ToolPose, config: Mapping[str, Any]
) -> np.ndarray:
    """Corners, face centres, edge midpoints and centreline of the blade box.

    A GOUGE report must not understate the deepest burial, so the sample set is
    a superset of the corner/centre samples used by the tests.
    """

    tool = config["tool"]
    thickness = float(tool["blade_thickness_mm"])
    width = float(tool["blade_width_mm"])
    length = float(tool.get("heated_length_mm", tool["blade_length_mm"]))
    half_t, half_w = 0.5 * thickness, 0.5 * width
    tip, a_n, a_w, u = pose.tip_xyz, pose.a_n, pose.a_w, pose.u

    def point(n: float, w: float, s: float) -> np.ndarray:
        return tip + n * a_n + w * a_w - s * u

    points: list[np.ndarray] = []
    # 8 corners
    for n in (-half_t, half_t):
        for w in (-half_w, half_w):
            for s in (0.0, length):
                points.append(point(n, w, s))
    # 6 face centres
    for n in (-half_t, half_t):
        points.append(point(n, 0.0, 0.5 * length))
    for w in (-half_w, half_w):
        points.append(point(0.0, w, 0.5 * length))
    points.append(point(0.0, 0.0, 0.0))
    points.append(point(0.0, 0.0, length))
    # 12 edge midpoints
    for n in (-half_t, half_t):
        for w in (-half_w, half_w):
            points.append(point(n, w, 0.5 * length))
        for s in (0.0, length):
            points.append(point(n, 0.0, s))
    for w in (-half_w, half_w):
        for s in (0.0, length):
            points.append(point(0.0, w, s))
    # centreline
    for fraction in (0.25, 0.5, 0.75):
        points.append(point(0.0, 0.0, fraction * length))
    return np.asarray(points)



def gouge_sample_poses(
    frames: Sequence[Mapping[str, Any]], stages: Sequence[str]
) -> list[dict[str, Any]]:
    """Poses checked for GOUGE, with the frame they came from.

    Finishing cuts are sampled every ``GOUGE_FINISHING_STRIDE`` resampled
    frames (the resampling bound is <= 1 mm) and non-rapid link stages every
    ``GOUGE_LINK_STRIDE``. The tests use this same selection, so a reported
    depth can never understate what a test measures on it.  Each entry carries
    the source ``frame`` index, ``stage`` and ``joints`` so the collision log
    can group consecutive samples back into frame ranges.
    """

    poses: list[dict[str, Any]] = []
    for index, (frame, stage) in enumerate(zip(frames, stages)):
        if frame["is_rapid"]:
            continue
        if stage == "finishing":
            if index % GOUGE_FINISHING_STRIDE:
                continue
        elif stage in ("roughing_link", "finishing_link"):
            if index % GOUGE_LINK_STRIDE:
                continue
        else:
            continue
        poses.append(
            {
                "frame": index,
                "stage": stage,
                "joints": _joints_of(frame),
                "tip_xyz_wax": frame["tip_xyz_wax"],
                "tool_axis_wax": frame["tool_axis_wax"],
                "theta": frame["theta_s"],
            }
        )
    return poses


def _gouge_at_pose(
    mesh: trimesh.Trimesh,
    pose: Mapping[str, Any],
    config: Mapping[str, Any],
    allowance: float,
    bounds: np.ndarray | None = None,
) -> tuple[float, np.ndarray, np.ndarray] | None:
    """Deepest heated-sample burial of one pose, or ``None`` when it clears.

    Returns ``(depth_mm, deepest_sample_xyz_wax, surface_point_xyz_wax)``.  The
    surface point is the projection of the deepest sample onto the target, so a
    logged event carries the actual contact geometry.
    """

    tip = np.asarray(pose["tip_xyz_wax"], dtype=np.float64)
    axis = np.asarray(pose["tool_axis_wax"], dtype=np.float64)
    theta = float(pose.get("theta", 0.0))
    frame = _pose_for_axis(tip, axis, theta, config)
    samples = _heated_gouge_samples(frame, config)
    # Cheap rejects: a pose whose heated-region AABB misses the mesh cannot
    # gouge it. Then test a set shrunk inward by 0.1 mm: a pose with no shrunken
    # sample inside is at most 0.1 mm buried, far below the allowance, so only
    # genuine penetrations pay for a signed distance.
    if bounds is None:
        bounds = np.asarray(mesh.bounds, dtype=np.float64)
    margin = 1e-6
    if np.any(samples.min(axis=0) > bounds[1] + margin) or np.any(
        samples.max(axis=0) < bounds[0] - margin
    ):
        return None
    centre = samples.mean(axis=0)
    offsets = samples - centre
    lengths = np.linalg.norm(offsets, axis=1)
    shrunken = samples - 0.1 * offsets / np.where(lengths == 0.0, 1.0, lengths)[:, None]
    if not bool(inside_test.contains(mesh, shrunken).any()):
        return None
    signed = np.asarray(mesh.nearest.signed_distance(samples), dtype=np.float64)
    index = int(np.argmax(signed))
    depth = float(signed[index])
    if depth <= allowance:
        return None
    surface = np.asarray(mesh.nearest.on_surface(samples[index : index + 1])[0][0])
    return depth, samples[index], surface


#: Sampled poses whose heated-region samples are generated and inside-tested together.
#: Progress is reported (and cancellation honoured) once per chunk.
GOUGE_CHUNK_POSES = 1024


def _gouge_local_table(config: Mapping[str, Any]) -> np.ndarray:
    """Blade-local ``(n, w, s)`` of the 29 gouge samples, in ``_heated_gouge_samples`` order.

    The same operands (``0.0`` literals included) as that function, so
    ``tip + n a_n + w a_w - s u`` over this table reproduces its samples bit for bit.
    """

    tool = config["tool"]
    thickness = float(tool["blade_thickness_mm"])
    width = float(tool["blade_width_mm"])
    length = float(tool.get("heated_length_mm", tool["blade_length_mm"]))
    half_t, half_w = 0.5 * thickness, 0.5 * width
    rows: list[tuple[float, float, float]] = []
    for n in (-half_t, half_t):  # 8 corners
        for w in (-half_w, half_w):
            for s in (0.0, length):
                rows.append((n, w, s))
    for n in (-half_t, half_t):  # 6 face centres
        rows.append((n, 0.0, 0.5 * length))
    for w in (-half_w, half_w):
        rows.append((0.0, w, 0.5 * length))
    rows.append((0.0, 0.0, 0.0))
    rows.append((0.0, 0.0, length))
    for n in (-half_t, half_t):  # 12 edge midpoints
        for w in (-half_w, half_w):
            rows.append((n, w, 0.5 * length))
        for s in (0.0, length):
            rows.append((n, 0.0, s))
    for w in (-half_w, half_w):
        for s in (0.0, length):
            rows.append((0.0, w, s))
    for fraction in (0.25, 0.5, 0.75):  # centreline
        rows.append((0.0, 0.0, fraction * length))
    return np.asarray(rows, dtype=np.float64)


def _shrink_samples(samples: np.ndarray) -> np.ndarray:
    """Each pose's ``(29, 3)`` samples moved 0.1 mm toward their centroid, for ``(P, 29, 3)``.

    The batched form of the shrink in :func:`_gouge_at_pose` (same operands and order,
    so it is bit-identical to it per pose; ``TestBatchedGougeEquivalence`` pins that).
    """

    centre = samples.mean(axis=1)
    offsets = samples - centre[:, None, :]
    lengths = np.linalg.norm(offsets, axis=2)
    return samples - 0.1 * offsets / np.where(lengths == 0.0, 1.0, lengths)[:, :, None]


def _gouge_pose_samples(
    poses: Sequence[Mapping[str, Any]],
    config: Mapping[str, Any],
    table: np.ndarray,
) -> np.ndarray:
    """Heated-region samples ``(P, 29, 3)`` of every pose, equal to ``_heated_gouge_samples``.

    Frames come from the scalar :func:`_pose_for_axis`; the samples are
    ``((tip + n a_n) + w a_w) - s u`` over the local table, the scalar function's operand
    order, so each pose's block is bit-identical to ``_heated_gouge_samples(frame)``.
    """

    count = len(poses)
    tips = np.empty((count, 3))
    a_n = np.empty((count, 3))
    a_w = np.empty((count, 3))
    u = np.empty((count, 3))
    for index, pose in enumerate(poses):
        frame = _pose_for_axis(
            np.asarray(pose["tip_xyz_wax"], dtype=np.float64),
            np.asarray(pose["tool_axis_wax"], dtype=np.float64),
            float(pose.get("theta", 0.0)),
            config,
        )
        tips[index], a_n[index], a_w[index], u[index] = (
            frame.tip_xyz, frame.a_n, frame.a_w, frame.u,
        )
    return (
        tips[:, None, :]
        + table[None, :, 0, None] * a_n[:, None, :]
        + table[None, :, 1, None] * a_w[:, None, :]
        - table[None, :, 2, None] * u[:, None, :]
    )


def _gouge_candidates(
    mesh: trimesh.Trimesh,
    poses: Sequence[Mapping[str, Any]],
    config: Mapping[str, Any],
    bounds: np.ndarray,
    table: np.ndarray,
) -> list[np.ndarray | None]:
    """Per pose: its heated samples if its inward-shrunk samples touch the mesh, else ``None``.

    The cheap rejects of :func:`_gouge_at_pose`, for a whole chunk at once: a pose
    whose heated-region box misses the mesh bounds cannot gouge it, and a pose with no
    sample inside after shrinking every sample inward by 0.1 mm is at most 0.1 mm
    buried, far below the allowance. One inside test covers the chunk. Frames come from
    the scalar :func:`_pose_for_axis`, and every array expression keeps the scalar
    operand order, so the samples equal ``_heated_gouge_samples`` bit for bit.
    """

    count = len(poses)
    samples = _gouge_pose_samples(poses, config, table)
    margin = 1e-6
    rejected = (samples.min(axis=1) > bounds[1] + margin).any(axis=1) | (
        samples.max(axis=1) < bounds[0] - margin
    ).any(axis=1)
    result: list[np.ndarray | None] = [None] * count
    alive = np.flatnonzero(~rejected)
    if len(alive) == 0:
        return result
    shrunken = _shrink_samples(samples[alive])
    touching = (
        inside_test.contains(mesh, shrunken.reshape(-1, 3))
        .reshape(len(alive), -1)
        .any(axis=1)
    )
    for position, hit in zip(alive.tolist(), touching.tolist()):
        if hit:
            result[position] = samples[position]
    return result


def _gouge_depth(
    mesh: trimesh.Trimesh, samples: np.ndarray, allowance: float
) -> tuple[float, np.ndarray, np.ndarray] | None:
    """Deepest heated-sample burial of one candidate pose, or ``None`` within the allowance.

    Returns ``(depth_mm, deepest_sample_xyz_wax, surface_point_xyz_wax)``: exactly the
    tail of :func:`_gouge_at_pose`, with the fast sign test inside ``signed_distance``.
    """

    signed = inside_test.signed_distance(mesh, samples)
    index = int(np.argmax(signed))
    depth = float(signed[index])
    if depth <= allowance:
        return None
    surface = np.asarray(mesh.nearest.on_surface(samples[index : index + 1])[0][0])
    return depth, samples[index], surface


def _scan_gouges(
    mesh: trimesh.Trimesh,
    poses: Sequence[Mapping[str, Any]],
    config: Mapping[str, Any],
    allowance: float,
    report: Callable[[float], None] | None = None,
) -> Iterator[tuple[Mapping[str, Any], tuple[float, np.ndarray, np.ndarray] | None]]:
    """Yield ``(pose, hit)`` in order; ``hit`` is what :func:`_gouge_at_pose` returned.

    Poses are processed in chunks of ``GOUGE_CHUNK_POSES``: one batched prefilter, then
    exact signed distance only for the poses whose shrunken samples touch the mesh.
    ``report(fraction)`` runs at the start of every chunk, so progress and cooperative
    cancellation (an exception raised by ``report``) happen at chunk boundaries.
    """

    bounds = np.asarray(mesh.bounds, dtype=np.float64)
    table = _gouge_local_table(config)
    total = len(poses)
    chunk = max(1, int(GOUGE_CHUNK_POSES))
    for start in range(0, total, chunk):
        if report is not None:
            report(start / total)
        part = poses[start : start + chunk]
        for pose, samples in zip(
            part, _gouge_candidates(mesh, part, config, bounds, table)
        ):
            yield pose, (
                None if samples is None else _gouge_depth(mesh, samples, allowance)
            )


def _gouge_diagnostic(depth: float, location: np.ndarray, allowance: float) -> Diagnostic:
    return Diagnostic(
        code="GOUGE",
        severity="warning",
        message=(
            f"heated blade is {depth:.3f} mm inside the target "
            f"(allowance {allowance:.3f} mm) near {np.round(location, 3).tolist()}"
        ),
        value=depth,
    )


def detect_gouges(
    mesh: trimesh.Trimesh,
    poses: Iterable[Mapping[str, Any]],
    config: Mapping[str, Any],
) -> list[Diagnostic]:
    """Report the deepest heated-region burial in the target.

    Uses the full corner/face/edge/centreline sample set and emits the maximum
    depth across all poses, so the reported value cannot understate a burial a
    test can measure on the same geometry.
    """

    allowance = float(config["stock"].get("finish_allowance_mm", 1.5))
    collector = DiagnosticCollector()
    deepest: tuple[float, np.ndarray] | None = None
    for _pose, hit in _scan_gouges(mesh, list(poses), config, allowance):
        if hit is None:
            continue
        depth, location, _surface = hit
        if deepest is None or depth > deepest[0]:
            deepest = (depth, location)
    if deepest is not None:
        depth, location = deepest
        collector.extend([_gouge_diagnostic(depth, location, allowance)])
    return collector.as_list()


def detect_gouges_detailed(
    mesh: trimesh.Trimesh,
    frames: Sequence[Mapping[str, Any]],
    stages: Sequence[str],
    config: Mapping[str, Any],
    on_progress: Callable[[float, str], None] | None = None,
) -> GougeReport:
    """Run-grouped ``GOUGE`` events over the ``gouge_sample_poses`` set.

    Consecutive *sampled* frames of the same stage whose indices differ by that
    stage's stride are one run (``GOUGE_FINISHING_STRIDE`` / ``GOUGE_LINK_STRIDE``);
    a clear sample, a stage change or a gap closes it.  The single worst-depth
    diagnostic :func:`detect_gouges` emits is produced here too, from the same
    scan, so the toolpath reports the same number either way.

    Poses are scanned in chunks of ``GOUGE_CHUNK_POSES`` (see :func:`_scan_gouges`);
    local progress is reported at the start of every chunk.
    """

    report = _local_reporter(on_progress, "Gouge check")
    report(0.0)
    allowance = float(config["stock"].get("finish_allowance_mm", 1.5))
    events: list[dict[str, Any]] = []
    run: dict[str, Any] | None = None
    previous: int | None = None
    deepest: tuple[float, np.ndarray] | None = None

    poses = gouge_sample_poses(frames, stages)
    for pose, hit in _scan_gouges(
        mesh, poses, config, allowance, report=report
    ):
        index = int(pose["frame"])
        stage = str(pose["stage"])
        stride = GOUGE_STRIDE_BY_STAGE.get(stage)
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

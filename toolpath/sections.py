"""Target surface sampling and true planar section polylines."""

from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np
import trimesh
from trimesh import intersections as trimesh_intersections

from .joints import EPS


# ---------------------------------------------------------------------------
# Target surface sampling
# ---------------------------------------------------------------------------


def radial_profiles(
    mesh: trimesh.Trimesh,
    thetas: Sequence[float],
    z_probes: Sequence[float],
) -> np.ndarray:
    """Outer target radius for every (theta, z) probe via axial rays."""

    origins = []
    directions = []
    for theta in thetas:
        e_r = np.array([math.cos(theta), math.sin(theta), 0.0])
        for z in z_probes:
            origins.append([0.0, 0.0, float(z)])
            directions.append(e_r)
    origins_arr = np.asarray(origins)
    directions_arr = np.asarray(directions)
    profile = np.zeros(len(origins), dtype=np.float64)
    if len(mesh.faces) == 0:
        return profile.reshape(len(thetas), len(z_probes))
    locations, index_ray, _ = mesh.ray.intersects_location(
        origins_arr, directions_arr, multiple_hits=True
    )
    for point, ray_index in zip(locations, index_ray):
        radius = float(math.hypot(point[0], point[1]))
        profile[int(ray_index)] = max(profile[int(ray_index)], radius)
    return profile.reshape(len(thetas), len(z_probes))


def shadow_radius(
    profile: np.ndarray, theta_index: int, z_probe_index: int, allowance: float
) -> float:
    """Top-down shadow ``max_{z' >= z} (r_target + allowance)``."""

    above = profile[theta_index, z_probe_index:]
    if above.size == 0:
        return 0.0
    return float(np.max(above) + allowance)

def _vkey(point: Sequence[float], quantum: float = 1e-6) -> tuple[int, int, int]:
    """Hash a slice endpoint; ``mesh_plane`` returns shared vertices exactly."""

    return (
        int(round(float(point[0]) / quantum)),
        int(round(float(point[1]) / quantum)),
        int(round(float(point[2]) / quantum)),
    )


def _chain_loops(
    segments: np.ndarray,
    normals: list[tuple[float, float]],
) -> list[tuple[list[np.ndarray], list[tuple[float, float]], bool]]:
    """Chain slice segments into runs by shared endpoints.

    Returns ``(points, point_normals, closed)`` per run, where ``point_normals``
    is the intersected face's planar normal carried per vertex (outward, from
    the face normal).  A run that returns to its start is closed; its start
    point is not repeated.
    """

    records: list[tuple[tuple[int, int, int], tuple[int, int, int]]] = []
    for first, second in segments:
        key_a, key_b = _vkey(first), _vkey(second)
        if key_a != key_b:
            records.append((key_a, key_b))
    if not records:
        return []

    adjacency: dict[tuple[int, int, int], list[int]] = {}
    for segment_id, (key_a, key_b) in enumerate(records):
        adjacency.setdefault(key_a, []).append(segment_id)
        adjacency.setdefault(key_b, []).append(segment_id)

    visited: set[int] = set()

    def walk(start_key: tuple[int, int, int], first: int) -> tuple[
        list[np.ndarray], list[tuple[float, float]], bool
    ]:
        points: list[np.ndarray] = [np.asarray(segments[first, 0], dtype=np.float64)]
        carried: list[tuple[float, float]] = [normals[first]]
        key = start_key
        segment_id: int | None = first
        closed = False
        while segment_id is not None and segment_id not in visited:
            visited.add(segment_id)
            key_a, key_b = records[segment_id]
            exit_key = key_b if key_a == key else key_a
            point = np.asarray(
                segments[segment_id, 1] if key_a == key else segments[segment_id, 0],
                dtype=np.float64,
            )
            if exit_key == start_key:
                closed = True
                break
            points.append(point)
            carried.append(normals[segment_id])
            key = exit_key
            following = [s for s in adjacency.get(key, []) if s not in visited]
            segment_id = following[0] if following else None
        return points, carried, closed

    loops = []
    for key in sorted(k for k, ids in adjacency.items() if len(ids) == 1):
        for segment_id in adjacency[key]:
            if segment_id not in visited:
                loops.append(walk(key, segment_id))
    for segment_id in range(len(records)):
        if segment_id not in visited:
            loops.append(walk(records[segment_id][0], segment_id))
    return loops


def _clip_band(
    points: list[np.ndarray],
    normals: list[tuple[float, float]],
    z_lo: float,
    z_hi: float,
) -> list[tuple[list[np.ndarray], list[tuple[float, float]]]]:
    """Clip ``(r, z)`` points to ``r >= 0`` and ``z in [z_lo, z_hi]``.

    Implements the half-plane clip: each segment is trimmed to the band and
    every crossing is interpolated (its normal too), so no output sample lies
    outside the band - neither the plinth foot at ``z < z_lo`` nor the
    ``theta + pi`` half at ``r < 0``.  Returns open pieces; a closed input is
    returned whole only when it never leaves the band.
    """

    def inside(value: np.ndarray) -> bool:
        return float(value[0]) >= 0.0 and z_lo - 1e-9 <= float(value[1]) <= z_hi + 1e-9

    def crossing_parameters(first: np.ndarray, second: np.ndarray) -> list[float]:
        delta = second - first
        parameters = []
        # Radius (axis 0) can only be bounded by r = 0; z (axis 1) only by the
        # band.  Crossing every axis with every bound is wrong: it fabricates a
        # crossing at r = z_lo on any horizontal segment (e.g. a top face).
        for axis, bounds in ((0, (0.0,)), (1, (z_lo, z_hi))):
            if abs(float(delta[axis])) <= EPS:
                continue
            for bound in bounds:
                t = (bound - float(first[axis])) / float(delta[axis])
                if 0.0 < t < 1.0:
                    parameters.append(t)
        return sorted(parameters)

    def mix_normal(first: tuple[float, float], second: tuple[float, float], t: float):
        return (
            first[0] + t * (second[0] - first[0]),
            first[1] + t * (second[1] - first[1]),
        )

    pieces: list[tuple[list[np.ndarray], list[tuple[float, float]]]] = []
    current_points: list[np.ndarray] = []
    current_normals: list[tuple[float, float]] = []

    def push(value: np.ndarray, normal: tuple[float, float]) -> None:
        if current_points and float(np.linalg.norm(current_points[-1] - value)) <= 1e-9:
            current_points[-1] = value
            current_normals[-1] = normal
            return
        current_points.append(value)
        current_normals.append(normal)

    def close() -> None:
        nonlocal current_points, current_normals
        if len(current_points) >= 2:
            pieces.append((current_points, current_normals))
        current_points, current_normals = [], []

    order = list(range(len(points)))
    for index, next_index in zip(order, order[1:]):
        first, second = points[index], points[next_index]
        first_normal, second_normal = normals[index], normals[next_index]
        parameters = crossing_parameters(first, second)
        # Split the segment into sub-stretches at every band crossing and keep
        # those whose midpoint is inside: each kept stretch starts and ends on
        # an interpolated boundary point, never on an out-of-band sample.
        stops = [0.0, *parameters, 1.0]
        for t_start, t_end in zip(stops, stops[1:]):
            middle = first + 0.5 * (t_start + t_end) * (second - first)
            if not inside(middle):
                continue
            start_value = first + t_start * (second - first)
            end_value = first + t_end * (second - first)
            if not current_points:
                push(start_value, mix_normal(first_normal, second_normal, t_start))
            push(end_value, mix_normal(first_normal, second_normal, t_end))
            if t_end < 1.0 or not inside(second):
                close()
    close()
    return pieces


def _split_closed_loop(points: list[np.ndarray]) -> list[list[int]]:
    """Index runs for the two bottom-to-top halves of a closed loop.

    The loop is cut at a lowest and a highest vertex (outermost on ties), but
    which tied vertex is chosen is *measured*, not assumed: both arcs are
    walked and the pair with the fewest strict descents wins.  A flat cut plane
    that climbs toward the axis (a top face, ``r 15 -> 0``) is a tie rather
    than a descent, and only one arc of each flat plane remains, so the closing
    edge is never cut twice.  Both halves share the split vertices.
    """

    if len(points) < 3:
        return []
    lowest = min(float(point[1]) for point in points)
    highest = max(float(point[1]) for point in points)
    if highest - lowest <= 1e-9:
        return []
    souths = [i for i, p in enumerate(points) if float(p[1]) <= lowest + 1e-9]
    norths = [i for i, p in enumerate(points) if float(p[1]) >= highest - 1e-9]

    def arc(start: int, stop: int) -> list[int]:
        run = [start]
        index = start
        while index != stop:
            index = (index + 1) % len(points)
            run.append(index)
        return run

    def descents(run: list[int]) -> int:
        return sum(
            1
            for first, second in zip(run, run[1:])
            if float(points[second][1]) < float(points[first][1]) - 1e-9
        )

    best: tuple[int, int, list[int], list[int]] | None = None
    for south in souths:
        for north in norths:
            if south == north:
                continue
            first, second = arc(south, north), arc(north, south)
            # Worst-case descent count, then prefer the longer short arc so a
            # degenerate one-vertex leg is never chosen.
            score = (max(descents(first), descents(second)), -min(len(first), len(second)))
            if best is None or score < (best[0], best[1]):
                best = (score[0], score[1], first, second)
    if best is None:
        return []
    return [run for run in (best[2], best[3]) if len(run) >= 2]


def _resample(
    points: list[np.ndarray],
    normals: list[tuple[float, float]],
    step: float,
    e_r: np.ndarray,
) -> list[dict[str, Any]]:
    """Resample a 2D ``(r, z)`` polyline at arc-length ``step``."""

    def sample(value: np.ndarray, normal: tuple[float, float]) -> dict[str, Any]:
        radius = float(value[0])
        return {
            "point": radius * e_r + np.array([0.0, 0.0, float(value[1])]),
            "radius": radius,
            "z": float(value[1]),
            "n_r": float(normal[0]),
            "n_z": float(normal[1]),
        }

    out = [sample(points[0], normals[0])]
    carry = 0.0
    for index, (first, second) in enumerate(zip(points, points[1:])):
        length = float(np.linalg.norm(second - first))
        if length <= EPS:
            continue
        travelled = step - carry
        while travelled < length - EPS:
            t = travelled / length
            normal = (
                normals[index][0] + t * (normals[index + 1][0] - normals[index][0]),
                normals[index][1] + t * (normals[index + 1][1] - normals[index][1]),
            )
            # A linear blend between two face normals shortens the vector; keep
            # every emitted normal unit length.
            magnitude = math.hypot(normal[0], normal[1]) or 1.0
            out.append(
                sample(first + t * (second - first), (normal[0] / magnitude, normal[1] / magnitude))
            )
            travelled += step
        carry = max(0.0, length - (travelled - step))
    out.append(sample(points[-1], normals[-1]))
    return out


def section_polylines(
    mesh: trimesh.Trimesh,
    theta: float,
    z_min: float,
    z_max: float,
    step: float = 2.0,
) -> list[list[dict[str, Any]]]:
    """Ordered ``r-Z`` contour polylines on the half-plane at ``theta``.

    The plane normal is ``e_theta = (-sin theta, cos theta, 0)`` through the
    platter axis, so every point lies exactly on ``theta`` with its own radius
    (multi-valued overhangs are preserved).

    ``mesh_plane`` segments are chained into loops by shared endpoints.  Each
    loop becomes ``(r, z)`` with ``r = p . e_r`` and is clipped to ``r >= 0``
    (the ``theta + pi`` half belongs to another slice) and to
    ``z in [z_min + 1.5, z_max]`` (the plinth foot is seating geometry),
    interpolating at every crossing.  A closed loop is split at its lowest and
    highest points, so every returned polyline runs bottom-to-top; each is then
    resampled at arc-length ``step``.

    Each point carries ``point`` (wax XYZ), ``radius``, ``z`` and
    ``n_r``/``n_z`` - the intersected triangle's outward normal expanded in
    ``(e_r, e_z)`` and re-normalised, which feeds :func:`finishing_phi`.
    Splitting into cut runs (and rejecting unreachable points) belongs to
    :func:`build_finishing`, not to this helper.
    """

    normal = np.array([-math.sin(theta), math.cos(theta), 0.0])
    e_r = np.array([math.cos(theta), math.sin(theta), 0.0])
    segments, faces = trimesh_intersections.mesh_plane(
        mesh=mesh,
        plane_normal=normal,
        plane_origin=[0.0, 0.0, 0.0],
        return_faces=True,
    )
    if segments is None or len(segments) == 0:
        return []
    segments = np.asarray(segments, dtype=np.float64).reshape(-1, 2, 3)
    faces = np.asarray(faces, dtype=np.int64).reshape(-1)
    step = max(float(step), 0.1)
    z_lo = float(z_min) + 1.5
    z_hi = float(z_max)

    face_normals = np.asarray(mesh.face_normals, dtype=np.float64)
    planar_normals: list[tuple[float, float]] = []
    for index in range(len(segments)):
        raw_r = float(face_normals[int(faces[index])] @ e_r) if index < len(faces) else 0.0
        raw_z = float(face_normals[int(faces[index])][2]) if index < len(faces) else 1.0
        magnitude = math.hypot(raw_r, raw_z)
        if magnitude < 1e-6:
            delta = segments[index, 1] - segments[index, 0]
            radial = float(delta @ e_r)
            axial = float(delta[2])
            magnitude = max(math.hypot(radial, axial), EPS)
            raw_r, raw_z = -axial, radial
        planar_normals.append((raw_r / magnitude, raw_z / magnitude))

    polylines: list[list[dict[str, Any]]] = []
    for loop, carried, closed in _chain_loops(segments, planar_normals):
        flat = [np.array([float(point @ e_r), float(point[2])]) for point in loop]
        inside = [
            float(value[0]) >= 0.0 and z_lo - 1e-9 <= float(value[1]) <= z_hi + 1e-9
            for value in flat
        ]
        pieces: list[tuple[list[np.ndarray], list[tuple[float, float]]]] = []
        if closed and all(inside):
            # An untouched island (e.g. the needle): both halves run
            # bottom-to-top, so split it at its low and high points.
            for half in _split_closed_loop(flat) or [list(range(len(flat)))]:
                if len(half) >= 2:
                    pieces.append(
                        ([flat[index] for index in half], [carried[index] for index in half])
                    )
        elif closed:
            # A loop that crosses a boundary is clipped, never split, so the
            # discarded r < 0 / z < z_lo half cannot influence the result.
            # Start the walk at an outside vertex so the in-band arc is kept
            # whole instead of being cut at the chain's arbitrary start.
            first_outside = inside.index(False)
            rotated = list(range(first_outside, len(flat))) + list(range(0, first_outside + 1))
            points = [flat[index] for index in rotated]
            normals = [carried[index] for index in rotated]
            pieces = _clip_band(points, normals, z_lo, z_hi)
        else:
            pieces = _clip_band(flat, carried, z_lo, z_hi)
        for piece, piece_normals in pieces:
            if len(piece) < 2:
                continue
            if float(piece[-1][1]) < float(piece[0][1]):
                piece = list(reversed(piece))
                piece_normals = list(reversed(piece_normals))
            polylines.append(_resample(piece, piece_normals, step, e_r))

    polylines.sort(key=lambda line: (line[0]["z"], line[0]["radius"]))
    return polylines


def section_contour(
    mesh: trimesh.Trimesh,
    theta: float,
    z_min: float,
    z_max: float,
    sample_step_mm: float = 2.0,
) -> list[dict[str, Any]]:
    """Flat view of :func:`section_polylines` for callers that want one list.

    Kept for API compatibility (tests and profiling import it).  Finishing uses
    the ordered polylines directly, because a flat list loses which points may
    be joined by a cut.
    """

    return [
        point
        for line in section_polylines(mesh, theta, z_min, z_max, sample_step_mm)
        for point in line
    ]

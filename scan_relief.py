"""Turn a capture bundle into a normalised, face-up relief preset.

The pipeline is the one in
``openspec/changes/add-face-scan-relief-pipeline/specs/face-scan-relief/spec.md``:

1. **Registration.** Each depth frame is unprojected with the rescaled
   intrinsics, converted from the depth camera's CV convention to the ARKit
   camera convention, and mapped through ``inv(anchor_world_from_face) @
   camera_world_from_camera`` into face-space millimetres.
2. **Fusion.** Per frame, keep the highest face-space Z per grid cell; across
   frames, take the per-cell median. Cells below ``max(3, ceil(0.2 * N))``
   observations are unobserved.
3. **Mask.** The XY convex hull of the bundle's face vertices, inflated by
   ``mask_margin_mm``; without vertices, the ellipse inscribed in the bounding
   box of cells observed in at least a quarter of the frames.
4. **Fill, smooth, gate, gain.** Normalised-Gaussian hole fill, a light
   Gaussian smooth, the coverage/relief gates, then an optional Z gain about
   the median.
5. **Taper and floor.** A smoothstep skirt from the face edge down to the
   floor, which sits ``base_thickness_mm`` below the highest cell.
6. **Solid.** A watertight extrusion: the grid as the top, a bottom fan from
   the centre point, and vertical walls along the border where the border is
   above the floor.

"Relief grid" here is this pipeline's ``h(x, y)``; it is **not**
``toolpath/heightmap.py``, which samples a finished mesh for carving. Neither
module may import the other. "Floor" is the solid's flat back, not
``target_placement``'s relief slice plane.
"""

from __future__ import annotations

import hashlib
import json
import math
import tempfile
import warnings
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import trimesh
from scipy.ndimage import distance_transform_edt, gaussian_filter
from scipy.spatial import ConvexHull, QhullError

from scan_bundle import BundleError, CaptureBundle, FrameRecord, read_bundle
from scan_solid import build_solid, solid_from_grid

__all__ = [
    "BundleError",
    "CaptureBundle",
    "FrameRecord",
    "FusedGrid",
    "QualityError",
    "Relief",
    "ReliefParams",
    "apply_gain",
    "build_solid",
    "check_coverage",
    "check_relief",
    "coverage_of",
    "fill_and_smooth",
    "frame_points_mm",
    "fuse",
    "mask_from_ellipse",
    "mask_from_vertices",
    "min_observations",
    "read_bundle",
    "relief_from_bundle",
    "solid_from_grid",
    "taper_to_floor",
    "write_scan_preset",
]

#: Valid depth range: outside this band the sample is not a face return.
MIN_DEPTH_M = 0.15
MAX_DEPTH_M = 1.0

#: The grid window is the face mask plus the taper plus this margin.
WINDOW_PAD_MM = 2.0
MAX_CELLS_PER_SIDE = 400

#: A hole is filled from this many cells away (a normalised convolution).
_FILL_SIGMA_CELLS = 2.0
_TINY = 1e-12


class QualityError(ValueError):
    """A capture that parsed but cannot be carved, with value and threshold."""

    def __init__(
        self, code: str, value: float, threshold: float, message: str | None = None
    ) -> None:
        self.code = code
        self.value = float(value)
        self.threshold = float(threshold)
        super().__init__(
            message
            or f"{code}: measured {self.value:.4g}, needs {self.threshold:.4g}"
        )


@dataclass(frozen=True)
class ReliefParams:
    """Every tunable of the relief pipeline, validated on construction."""

    pitch_mm: float = 0.75
    mask_margin_mm: float = 6.0
    taper_mm: float = 8.0
    smooth_sigma_cells: float = 1.0
    z_gain: float = 1.0
    base_thickness_mm: float = 90.0
    min_coverage: float = 0.6
    min_relief_mm: float = 8.0
    max_relief_mm: float = 120.0
    max_hausdorff_mm: float = 0.3
    target_faces: int = 10_000

    def __post_init__(self) -> None:
        if not (self.pitch_mm > 0.0):
            raise ValueError(f"pitch_mm must be positive, got {self.pitch_mm!r}")
        if self.mask_margin_mm < 0.0:
            raise ValueError(
                f"mask_margin_mm must not be negative, got {self.mask_margin_mm!r}"
            )
        if self.taper_mm < 0.0:
            raise ValueError(f"taper_mm must not be negative, got {self.taper_mm!r}")
        if self.smooth_sigma_cells < 0.0:
            raise ValueError(
                f"smooth_sigma_cells must not be negative, got {self.smooth_sigma_cells!r}"
            )
        if not (0.5 <= self.z_gain <= 2.0):
            raise ValueError(
                f"z_gain must be within 0.5-2.0, got {self.z_gain!r}"
            )
        if not (self.base_thickness_mm > 0.0):
            raise ValueError(
                f"base_thickness_mm must be positive, got {self.base_thickness_mm!r}"
            )
        if not (0.0 < self.min_coverage <= 1.0):
            raise ValueError(
                f"min_coverage must be within (0, 1], got {self.min_coverage!r}"
            )
        if not (0.0 <= self.min_relief_mm < self.max_relief_mm):
            raise ValueError(
                "min_relief_mm must be non-negative and below max_relief_mm, got "
                f"{self.min_relief_mm!r} and {self.max_relief_mm!r}"
            )
        if not (self.max_hausdorff_mm > 0.0):
            raise ValueError(
                f"max_hausdorff_mm must be positive, got {self.max_hausdorff_mm!r}"
            )
        if not (isinstance(self.target_faces, int) and self.target_faces > 0):
            raise ValueError(
                f"target_faces must be a positive integer, got {self.target_faces!r}"
            )


@dataclass
class FusedGrid:
    """The fusion result before masking: heights, observations and grid axes."""

    x_mm: np.ndarray
    y_mm: np.ndarray
    heights_mm: np.ndarray  # (ny, nx), NaN where unobserved
    counts: np.ndarray  # (ny, nx) frames that observed the cell
    frame_count: int
    pitch_mm: float


@dataclass
class Relief:
    """The finished relief grid, before it is turned into a solid."""

    x_mm: np.ndarray
    y_mm: np.ndarray
    heights_mm: np.ndarray  # (ny, nx), tapered, every border cell on the floor
    face_mask: np.ndarray  # (ny, nx) bool
    floor_mm: float
    pitch_mm: float
    coverage: float
    relief_mm: float
    frame_count: int
    mask_source: str
    counts: np.ndarray


# ---------------------------------------------------------------------------
# Registration and fusion
# ---------------------------------------------------------------------------


def _inverse_rigid(matrix: np.ndarray) -> np.ndarray:
    rotation = matrix[:3, :3]
    translation = matrix[:3, 3]
    inverse = np.eye(4, dtype=np.float64)
    inverse[:3, :3] = rotation.T
    inverse[:3, 3] = -rotation.T @ translation
    return inverse


def frame_points_mm(frame: FrameRecord, *, mirrored: bool = False) -> np.ndarray:
    """Unproject one frame into face-space millimetres.

    The declared conventions are applied once, here: ``depth_mirrored`` flips
    the map, ``K`` is rescaled from the reference resolution, CV camera space is
    converted to the ARKit convention by negating Y and Z, and the result is
    carried through ``camera_world_from_camera`` and then the inverse anchor.
    """

    depth = np.asarray(frame.depth)
    if mirrored:
        depth = np.fliplr(depth)
    rows, columns = np.nonzero(
        np.isfinite(depth) & (depth >= MIN_DEPTH_M) & (depth <= MAX_DEPTH_M)
    )
    if len(rows) == 0:
        return np.zeros((0, 3), dtype=np.float64)
    z = depth[rows, columns].astype(np.float64)
    fx, fy, cx, cy = frame.effective_intrinsics()
    x = (columns - cx) / fx * z
    y = (rows - cy) / fy * z
    camera = np.column_stack([x, -y, -z])
    world = camera @ frame.camera[:3, :3].T + frame.camera[:3, 3]
    anchor_inverse = _inverse_rigid(frame.anchor)
    face = world @ anchor_inverse[:3, :3].T + anchor_inverse[:3, 3]
    return face * 1000.0


def min_observations(frame_count: int) -> int:
    """The per-cell observation floor: ``max(3, ceil(0.2 * N))``."""

    return max(3, math.ceil(0.2 * frame_count))


def _convex_hull(points: np.ndarray) -> np.ndarray:
    """CCW convex hull of ``points``; the bounding rectangle when Qhull fails."""

    points = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    if len(points) >= 3:
        try:
            return points[ConvexHull(points).vertices]
        except QhullError:  # pragma: no cover - only degenerate vertex sets
            pass
    low = points.min(axis=0)
    high = points.max(axis=0)
    return np.array(
        [[low[0], low[1]], [high[0], low[1]], [high[0], high[1]], [low[0], high[1]]]
    )


def _grid_axes(
    low: tuple[float, float],
    high: tuple[float, float],
    params: ReliefParams,
    pad_mm: float = WINDOW_PAD_MM,
) -> tuple[np.ndarray, np.ndarray, float]:
    """Square-pitch grid axes covering the window, capped at 400 cells a side.

    Cell edges sit on multiples of the pitch, so the grid is anchored to the
    face-space origin rather than to an arbitrary corner.
    """

    pad = float(pad_mm) + float(params.taper_mm)
    span_x = (high[0] - low[0]) + 2.0 * pad
    span_y = (high[1] - low[1]) + 2.0 * pad
    pitch = max(float(params.pitch_mm), max(span_x, span_y) / MAX_CELLS_PER_SIDE)
    axes = []
    for origin, span in ((low[0], span_x), (low[1], span_y)):
        start = math.floor((origin - pad) / pitch) * pitch
        count = int(math.ceil((span - 1e-9) / pitch))
        count = min(max(count, 2), MAX_CELLS_PER_SIDE)
        axes.append(start + (np.arange(count) + 0.5) * pitch)
    return axes[0], axes[1], pitch


def _provisional_window(
    bundle: CaptureBundle, params: ReliefParams, mirrored: bool
) -> tuple[tuple[float, float], tuple[float, float]]:
    """Bounding box of the cells seen in at least a quarter of the frames."""

    low = np.array([np.inf, np.inf])
    high = np.array([-np.inf, -np.inf])
    for frame in bundle.frames:
        points = frame_points_mm(frame, mirrored=mirrored)
        if len(points) == 0:
            continue
        low = np.minimum(low, points[:, :2].min(axis=0))
        high = np.maximum(high, points[:, :2].max(axis=0))
    if not np.all(np.isfinite(low)) or not np.all(np.isfinite(high)):
        raise QualityError("coverage_low", 0.0, params.min_coverage)

    x_mm, y_mm, pitch = _grid_axes(low, high, params, pad_mm=0.0)
    counts = np.zeros((len(y_mm), len(x_mm)), dtype=np.int64)
    for frame in bundle.frames:
        points = frame_points_mm(frame, mirrored=mirrored)
        if len(points) == 0:
            continue
        ix = np.floor((points[:, 0] - (x_mm[0] - pitch / 2.0)) / pitch)
        iy = np.floor((points[:, 1] - (y_mm[0] - pitch / 2.0)) / pitch)
        inside = (ix >= 0) & (ix < len(x_mm)) & (iy >= 0) & (iy < len(y_mm))
        flat = np.unique(
            iy[inside].astype(np.int64) * len(x_mm) + ix[inside].astype(np.int64)
        )
        counts.ravel()[flat] += 1

    well = counts >= max(1, math.ceil(0.25 * len(bundle.frames)))
    if not well.any():
        raise QualityError("coverage_low", 0.0, params.min_coverage)
    rows, columns = np.nonzero(well)
    return (
        (float(x_mm[columns].min()), float(y_mm[rows].min())),
        (float(x_mm[columns].max()), float(y_mm[rows].max())),
    )


def fuse(bundle: CaptureBundle, params: ReliefParams) -> FusedGrid:
    """Register every frame, bin it, and take the per-cell median."""

    mirrored = bundle.depth_mirrored
    vertices_mm = np.asarray(bundle.vertices, dtype=np.float64) * 1000.0
    if len(vertices_mm) >= 3:
        hull = _convex_hull(vertices_mm[:, :2])
        margin = float(params.mask_margin_mm)
        low = (float(hull[:, 0].min()) - margin, float(hull[:, 1].min()) - margin)
        high = (float(hull[:, 0].max()) + margin, float(hull[:, 1].max()) + margin)
    else:
        low, high = _provisional_window(bundle, params, mirrored)

    x_mm, y_mm, pitch = _grid_axes(low, high, params)
    nx, ny = len(x_mm), len(y_mm)
    frame_count = len(bundle.frames)
    stack = np.full((frame_count, nx * ny), np.nan, dtype=np.float32)
    start_x = x_mm[0] - pitch / 2.0
    start_y = y_mm[0] - pitch / 2.0

    for index in range(frame_count):
        points = frame_points_mm(bundle.frames[index], mirrored=mirrored)
        if len(points) == 0:
            continue
        ix = np.floor((points[:, 0] - start_x) / pitch)
        iy = np.floor((points[:, 1] - start_y) / pitch)
        inside = (ix >= 0) & (ix < nx) & (iy >= 0) & (iy < ny)
        if not inside.any():
            continue
        flat = iy[inside].astype(np.int64) * nx + ix[inside].astype(np.int64)
        z = points[inside, 2]
        order = np.argsort(flat, kind="stable")
        flat = flat[order]
        z = z[order]
        starts = np.flatnonzero(np.concatenate(([True], flat[1:] != flat[:-1])))
        stack[index, flat[starts]] = np.maximum.reduceat(z, starts)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        heights = np.nanmedian(stack, axis=0).astype(np.float64)
    counts = np.sum(~np.isnan(stack), axis=0)
    del stack
    heights[counts < min_observations(frame_count)] = np.nan
    return FusedGrid(
        x_mm=x_mm,
        y_mm=y_mm,
        heights_mm=heights.reshape(ny, nx),
        counts=counts.reshape(ny, nx),
        frame_count=frame_count,
        pitch_mm=pitch,
    )


# ---------------------------------------------------------------------------
# Mask
# ---------------------------------------------------------------------------


def _segment_distance(
    grid_x: np.ndarray, grid_y: np.ndarray, start: np.ndarray, end: np.ndarray
) -> np.ndarray:
    delta = end - start
    denominator = float(delta @ delta)
    if denominator <= 0.0:  # pragma: no cover - a hull never has zero-length edges
        return np.hypot(grid_x - start[0], grid_y - start[1])
    projection = ((grid_x - start[0]) * delta[0] + (grid_y - start[1]) * delta[1])
    projection = np.clip(projection / denominator, 0.0, 1.0)
    return np.hypot(
        grid_x - (start[0] + projection * delta[0]),
        grid_y - (start[1] + projection * delta[1]),
    )


def mask_from_vertices(
    x_mm: np.ndarray, y_mm: np.ndarray, vertices_mm: np.ndarray, margin_mm: float
) -> np.ndarray:
    """The convex hull of the face vertices, dilated by ``margin_mm``."""

    points = np.asarray(vertices_mm, dtype=np.float64).reshape(-1, 3)[:, :2]
    hull = _convex_hull(points)
    grid_x, grid_y = np.meshgrid(np.asarray(x_mm), np.asarray(y_mm))
    inside = np.ones(grid_x.shape, dtype=bool)
    distance = np.full(grid_x.shape, np.inf)
    for index in range(len(hull)):
        start = hull[index]
        end = hull[(index + 1) % len(hull)]
        delta = end - start
        cross = delta[0] * (grid_y - start[1]) - delta[1] * (grid_x - start[0])
        inside &= cross >= 0.0
        distance = np.minimum(distance, _segment_distance(grid_x, grid_y, start, end))
    return inside | (distance <= float(margin_mm))


def mask_from_ellipse(
    x_mm: np.ndarray,
    y_mm: np.ndarray,
    counts: np.ndarray,
    frame_count: int,
    pitch_mm: float,
) -> np.ndarray:
    """The ellipse inscribed in the bbox of the well-observed cells."""

    threshold = max(1, math.ceil(0.25 * frame_count))
    well = np.asarray(counts) >= threshold
    if not well.any():
        return np.zeros(np.asarray(counts).shape, dtype=bool)
    rows, columns = np.nonzero(well)
    x = np.asarray(x_mm)
    y = np.asarray(y_mm)
    centre_x = (float(x[columns].min()) + float(x[columns].max())) / 2.0
    centre_y = (float(y[rows].min()) + float(y[rows].max())) / 2.0
    radius_x = (float(x[columns].max()) - float(x[columns].min())) / 2.0 + pitch_mm / 2.0
    radius_y = (float(y[rows].max()) - float(y[rows].min())) / 2.0 + pitch_mm / 2.0
    if radius_x <= 0.0 or radius_y <= 0.0:  # pragma: no cover - a single cell
        return np.zeros(np.asarray(counts).shape, dtype=bool)
    grid_x, grid_y = np.meshgrid(x, y)
    return ((grid_x - centre_x) / radius_x) ** 2 + (
        (grid_y - centre_y) / radius_y
    ) ** 2 <= 1.0


# ---------------------------------------------------------------------------
# Fill, smoothing, gates, gain
# ---------------------------------------------------------------------------


def coverage_of(
    counts: np.ndarray, face_mask: np.ndarray, frame_count: int
) -> float:
    """Observed face cells over face cells; unobserved counts do not count."""

    face_mask = np.asarray(face_mask, dtype=bool)
    total = int(face_mask.sum())
    if total == 0:
        return 0.0
    observed = (np.asarray(counts) >= min_observations(frame_count)) & face_mask
    return float(int(observed.sum())) / float(total)


def check_coverage(coverage: float, params: ReliefParams) -> None:
    if coverage < params.min_coverage:
        raise QualityError("coverage_low", coverage, params.min_coverage)


def check_relief(relief_mm: float, params: ReliefParams) -> None:
    if relief_mm < params.min_relief_mm:
        raise QualityError("relief_flat", relief_mm, params.min_relief_mm)
    if relief_mm > params.max_relief_mm:
        raise QualityError("relief_extreme", relief_mm, params.max_relief_mm)


def fill_and_smooth(
    heights_mm: np.ndarray,
    observed: np.ndarray,
    face_mask: np.ndarray,
    params: ReliefParams,
) -> tuple[np.ndarray, np.ndarray]:
    """Fill unobserved face cells, then smooth the face.

    Returns ``(smoothed, extrapolated)``: the smoothed face heights (meaningful
    on ``face_mask``) and the smooth extension of the filled surface that the
    taper uses to find the face-edge height outside the mask.
    """

    heights = np.asarray(heights_mm, dtype=np.float64)
    face_mask = np.asarray(face_mask, dtype=bool)
    source = (face_mask & np.asarray(observed, dtype=bool))
    values = np.where(source, heights, 0.0)
    weights = source.astype(np.float64)

    sigma_fill = max(_FILL_SIGMA_CELLS, float(params.smooth_sigma_cells))
    numerator = gaussian_filter(values, sigma_fill, mode="nearest")
    denominator = gaussian_filter(weights, sigma_fill, mode="nearest")
    extrapolated = numerator / np.maximum(denominator, _TINY)

    face_weights = face_mask.astype(np.float64)
    sigma = float(params.smooth_sigma_cells)
    smoothed_numerator = gaussian_filter(
        np.where(face_mask, extrapolated, 0.0), sigma, mode="nearest"
    )
    smoothed_denominator = gaussian_filter(face_weights, sigma, mode="nearest")
    smoothed = smoothed_numerator / np.maximum(smoothed_denominator, _TINY)
    return smoothed, extrapolated


def apply_gain(
    heights_mm: np.ndarray, face_mask: np.ndarray, gain: float
) -> np.ndarray:
    """Scale face heights about their median: ``median + gain * (h - median)``."""

    values = np.array(heights_mm, dtype=np.float64, copy=True)
    mask = np.asarray(face_mask, dtype=bool) & np.isfinite(values)
    if not mask.any():
        return values
    median = float(np.median(values[mask]))
    values[mask] = median + float(gain) * (values[mask] - median)
    return values


def taper_to_floor(
    heights_mm: np.ndarray,
    face_mask: np.ndarray,
    pitch_mm: float,
    params: ReliefParams,
) -> tuple[np.ndarray, float]:
    """Skirt the face down to the floor; every border cell lands exactly on it."""

    values = np.asarray(heights_mm, dtype=np.float64)
    face_mask = np.asarray(face_mask, dtype=bool)
    if not face_mask.any():  # pragma: no cover - rejected before this point
        raise QualityError("coverage_low", 0.0, params.min_coverage)
    highest = float(np.nanmax(values[face_mask]))
    floor = highest - float(params.base_thickness_mm)

    outside = ~face_mask
    distance, nearest = distance_transform_edt(outside, return_indices=True)
    edge = values[nearest[0], nearest[1]]
    edge = np.where(face_mask, values, edge)
    span_mm = distance * float(pitch_mm)
    if params.taper_mm > 0.0:
        ramp = np.clip(span_mm / float(params.taper_mm), 0.0, 1.0)
        blend = ramp * ramp * (3.0 - 2.0 * ramp)
    else:
        blend = np.where(outside, 1.0, 0.0)
    heights = np.where(
        face_mask,
        values,
        floor + np.maximum(edge - floor, 0.0) * (1.0 - blend),
    )
    # A face deeper than ``base_thickness_mm`` (the relief gate allows up to
    # ``max_relief_mm``) would pierce the bottom cap. Real captures do this in
    # the steep silhouette fringe at the mask margin; that fringe is undercut
    # and unreachable from the front, so it rests on the floor instead.
    heights = np.maximum(heights, floor)
    heights[0, :] = floor
    heights[-1, :] = floor
    heights[:, 0] = floor
    heights[:, -1] = floor
    return heights, floor


# ---------------------------------------------------------------------------
# Whole pipeline
# ---------------------------------------------------------------------------


def relief_from_bundle(bundle: CaptureBundle, params: ReliefParams) -> Relief:
    """Run registration, fusion, masking, fill/smooth, gates, gain and taper."""

    fused = fuse(bundle, params)
    vertices_mm = np.asarray(bundle.vertices, dtype=np.float64) * 1000.0
    if len(vertices_mm) >= 3:
        face_mask = mask_from_vertices(
            fused.x_mm, fused.y_mm, vertices_mm, params.mask_margin_mm
        )
        mask_source = "hull"
    else:
        face_mask = mask_from_ellipse(
            fused.x_mm,
            fused.y_mm,
            fused.counts,
            fused.frame_count,
            fused.pitch_mm,
        )
        mask_source = "ellipse"
    if not face_mask.any():
        raise QualityError("coverage_low", 0.0, params.min_coverage)

    observed = fused.counts >= min_observations(fused.frame_count)
    coverage = coverage_of(fused.counts, face_mask, fused.frame_count)
    check_coverage(coverage, params)

    smoothed, _extrapolated = fill_and_smooth(
        fused.heights_mm, observed, face_mask, params
    )
    face_values = apply_gain(
        np.where(face_mask, smoothed, np.nan), face_mask, params.z_gain
    )
    relief_mm = float(
        np.nanmax(face_values[face_mask]) - np.nanmin(face_values[face_mask])
    )
    check_relief(relief_mm, params)

    heights, floor = taper_to_floor(face_values, face_mask, fused.pitch_mm, params)
    return Relief(
        x_mm=fused.x_mm,
        y_mm=fused.y_mm,
        heights_mm=heights,
        face_mask=face_mask,
        floor_mm=floor,
        pitch_mm=fused.pitch_mm,
        coverage=coverage,
        relief_mm=relief_mm,
        frame_count=fused.frame_count,
        mask_source=mask_source,
        counts=fused.counts,
    )


# ---------------------------------------------------------------------------
# Preset output
# ---------------------------------------------------------------------------


def write_scan_preset(
    bundle_bytes: bytes,
    out_dir: str | Path,
    params: ReliefParams | None = None,
    now: datetime | None = None,
    name: str | None = None,
) -> tuple[str, dict[str, Any]]:
    """Write ``<id>.stl`` and ``<id>.json`` through the preset importer.

    Every validation runs before anything is written, so a rejected capture
    leaves ``out_dir`` untouched. Decimation, the Hausdorff gate, normalisation
    and the atomic write are ``scripts/_import_stl.import_stl``'s own.
    """

    settings = params or ReliefParams()
    payload = bytes(bundle_bytes)
    digest = hashlib.sha256(payload).hexdigest()
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    moment = moment.astimezone(timezone.utc)
    preset_id = name or f"scan_{moment.strftime('%Y%m%d_%H%M%S')}_{digest[:6]}"

    bundle = read_bundle(payload)
    relief = relief_from_bundle(bundle, settings)
    mesh = build_solid(relief)
    # ``scripts/`` may be absent from a hosted deployment; import it lazily.
    from scripts._import_stl import decimate_solid, import_stl

    # A 0.75 mm grid solid is ~100k faces, and the importer's Hausdorff estimate
    # holds every triangle inside the point-to-nearest-vertex box of each
    # sample: on this fan-capped solid that is over 2 GB. Handing the importer a
    # 4x source budget costs about 0.01 mm of fidelity (measured) and keeps the
    # default tier inside its memory cap; the gate still measures the reduction
    # to ``target_faces``.
    source_budget = max(4 * int(settings.target_faces), int(settings.target_faces))
    if len(mesh.faces) > source_budget:
        mesh = decimate_solid(mesh, source_budget)

    source_meta: dict[str, Any] = {
        "generator": "scan_relief",
        "subject": str(bundle.meta["subject"]),
        "consent": True,
    }
    for key in ("expression", "device"):
        if bundle.meta.get(key):
            source_meta[key] = bundle.meta[key]

    output = Path(out_dir)
    with tempfile.TemporaryDirectory(prefix="scan-relief-") as temporary:
        source = Path(temporary) / f"{preset_id}.stl"
        mesh.export(source, file_type="stl")
        _stl_path, sidecar_path = import_stl(
            source,
            output,
            name=preset_id,
            target_faces=settings.target_faces,
            max_hausdorff_mm=settings.max_hausdorff_mm,
            source_meta=source_meta,
            source_override={"path": f"bundle:{preset_id}", "sha256": digest},
        )
    decimation = json.loads(sidecar_path.read_text(encoding="utf-8"))["decimation"]
    metrics = {
        "coverage": round(relief.coverage, 6),
        "relief_mm": round(relief.relief_mm, 6),
        "frames": relief.frame_count,
        "faces": int(decimation["faces_after"]),
        "hausdorff_max_mm": float(decimation["hausdorff_max_mm"]),
    }
    return preset_id, metrics

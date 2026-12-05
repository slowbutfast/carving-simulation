"""Top-anchored relief placement of a normalized preset onto the live stock.

A normalized preset (``presets/<name>.stl`` plus its ``.json`` sidecar) is raw
size and seated on the origin: its XY footprint bbox is centred and its back is
on ``z = 0``. The placed target the generator carves depends on the stock the
user has configured, so it cannot be baked into the file. :func:`place_target`
turns the normalized mesh into that target:

1. translate XY so ``axis_xy_mm`` lies on the orbit axis
2. fit-scale the footprint to the stock footprint shrunk by ``fit_margin_mm``
3. anchor the highest point at ``H_stock_mm - top_margin_mm``
4. slice and cap at ``z_floor = z_top - relief_depth_mm``

The floor slice is a manifold boolean against the half-space above ``z_floor``:
the installed trimesh renamed ``intersections.slice_plane`` to
``slice_mesh_plane`` and its ``cap=True`` path needs shapely, which this project
does not depend on. The result is the same capped, watertight solid.

Placement is pure: it never mutates its inputs and reports what it did.
"""

from __future__ import annotations

from typing import Any, Mapping

import numpy as np
import trimesh
from scipy.spatial import ConvexHull, QhullError

import kinematics
import stock_geometry

#: The only placement mode this change defines.
PLACEMENT_MODE_TOP_ANCHORED = "top_anchored"

#: Placement defaults, mirrored by the sidecar the importer writes.
DEFAULT_RELIEF_DEPTH_MM = 35.0
DEFAULT_TOP_MARGIN_MM = 0.5
DEFAULT_AXIS_XY_MM = [0.0, 0.0]

#: Bisection iterations for the footprint fit (~1e-19 relative precision).
_FIT_ITERATIONS = 64
#: Refuse to scale a degenerate or absurdly small footprint without bound.
_MAX_FIT_SCALE = 1.0e6


class PlacementInvalid(ValueError):
    """``PLACEMENT_INVALID``: the placement cannot produce a valid target."""

    def __init__(
        self,
        message: str,
        *,
        axis: str | None = None,
        value: float | None = None,
    ) -> None:
        super().__init__(message)
        self.diagnostic = kinematics.Diagnostic(
            code="PLACEMENT_INVALID",
            severity="error",
            message=message,
            axis=axis,
            value=value,
        )


def _hull_xy(points: np.ndarray) -> np.ndarray:
    """Convex hull of the XY footprint (all points when Qhull cannot hull)."""

    if len(points) <= 3:
        return points
    try:
        return points[ConvexHull(points).vertices]
    except QhullError:  # pragma: no cover - only degenerate, collinear meshes
        return points


def _fits(hull: np.ndarray, scale: float, stock: Mapping[str, Any], margin: float) -> bool:
    """True when every hull point scaled by ``scale`` stays in the footprint."""

    scaled = np.column_stack([hull * float(scale), np.zeros(len(hull))])
    return bool(np.all(stock_geometry.stock_contains_points(scaled, stock, allowance=margin)))


def fit_scale(
    mesh: trimesh.Trimesh,
    stock: Mapping[str, Any],
    placement: Mapping[str, Any],
) -> float:
    """Largest uniform scale that keeps the offset footprint inside the stock.

    Only the XY footprint bounds the scale: the relief-floor slice discards
    whatever lies below ``z_floor``, so the model's height is not a bound.
    Containment goes through ``stock_geometry`` (the single branching point for
    the stock shape), evaluated on the projected convex hull at ``z = 0``.
    """

    axis = np.asarray(
        placement.get("axis_xy_mm") or DEFAULT_AXIS_XY_MM, dtype=np.float64
    ).reshape(2)
    fit_margin = placement.get("fit_margin_mm")
    if fit_margin is None:
        fit_margin = stock.get("finish_allowance_mm", 0.0)
    margin = float(fit_margin)

    xy = np.asarray(mesh.vertices, dtype=np.float64)[:, :2] - axis
    if len(xy) == 0:
        raise PlacementInvalid("target mesh has no vertices to place", axis="scale")
    hull = _hull_xy(xy)
    radius = float(np.max(np.hypot(hull[:, 0], hull[:, 1])))
    if not np.isfinite(radius) or radius <= 0.0:
        raise PlacementInvalid(
            "target mesh has no XY footprint to fit", axis="scale"
        )

    high = 1.0
    while _fits(hull, high, stock, margin):
        high *= 2.0
        if high > _MAX_FIT_SCALE * max(1.0, radius):
            raise PlacementInvalid(
                "fitted scale is unbounded; the target footprint is degenerate",
                axis="scale",
            )
    low = 0.0
    for _ in range(_FIT_ITERATIONS):
        middle = 0.5 * (low + high)
        if _fits(hull, middle, stock, margin):
            low = middle
        else:
            high = middle
    if low <= 0.0:
        raise PlacementInvalid(
            "fit scale is zero; the stock is too small for the target footprint",
            axis="scale",
            value=low,
        )
    return float(low)


def _slice_and_cap(placed: trimesh.Trimesh, z_floor: float) -> trimesh.Trimesh:
    """Keep the part of ``placed`` above ``z_floor`` and cap it watertight."""

    low, high = placed.bounds
    height = float(high[2]) - float(z_floor)
    if height <= 0.0:
        raise PlacementInvalid(
            "relief depth leaves no target above the floor", axis="relief_depth_mm"
        )
    half_xy = float(np.max(np.abs(placed.vertices[:, :2]))) + 1.0
    margin = max(1.0, 0.01 * height)
    cutter = trimesh.creation.box(
        extents=(2.0 * half_xy, 2.0 * half_xy, height + margin)
    )
    # The cutter's bottom face lies exactly on z_floor; its side faces are well
    # outside the target footprint, so only the floor plane cuts the mesh.
    cutter.apply_translation([0.0, 0.0, float(z_floor) + (height + margin) / 2.0])
    try:
        sliced = trimesh.boolean.intersection([placed, cutter], engine="manifold")
    except Exception as error:  # pragma: no cover - manifold failures are rare
        raise PlacementInvalid(
            f"could not cap the relief floor: {error}", axis="z_floor"
        ) from error
    if not isinstance(sliced, trimesh.Trimesh) or not sliced.is_watertight:
        raise PlacementInvalid(
            "the relief-floor slice did not produce a watertight solid",
            axis="z_floor",
        )
    return sliced


def place_target(
    mesh: trimesh.Trimesh,
    stock: Mapping[str, Any],
    placement: Mapping[str, Any],
) -> tuple[trimesh.Trimesh, dict[str, Any]]:
    """Place a normalized target and return ``(placed_mesh, report)``."""

    mode = str(placement.get("mode", PLACEMENT_MODE_TOP_ANCHORED))
    if mode != PLACEMENT_MODE_TOP_ANCHORED:
        raise PlacementInvalid(
            f"unsupported placement mode {mode!r}", axis="mode"
        )

    relief_depth = float(
        placement.get("relief_depth_mm", DEFAULT_RELIEF_DEPTH_MM)
    )
    top_margin = float(placement.get("top_margin_mm", DEFAULT_TOP_MARGIN_MM))
    axis = np.asarray(
        placement.get("axis_xy_mm") or DEFAULT_AXIS_XY_MM, dtype=np.float64
    ).reshape(2)

    scale = fit_scale(mesh, stock, placement)

    vertices = np.array(mesh.vertices, dtype=np.float64, copy=True)
    vertices[:, :2] = (vertices[:, :2] - axis) * scale
    vertices[:, 2] = vertices[:, 2] * scale

    z_top = float(stock[stock_geometry.HEIGHT_KEY]) - top_margin
    vertices[:, 2] += z_top - float(np.max(vertices[:, 2]))
    z_floor = z_top - relief_depth
    z_plinth = float(stock["z_plinth_mm"])
    if z_floor < z_plinth:
        raise PlacementInvalid(
            f"z_floor = {z_floor:g} < z_plinth = {z_plinth:g}",
            axis="z_floor",
            value=z_floor,
        )

    placed = trimesh.Trimesh(
        vertices=vertices, faces=np.array(mesh.faces, dtype=np.int64), process=False
    )
    placed = _slice_and_cap(placed, z_floor)

    footprint = placed.extents[:2]
    report = {
        "scale": round(float(scale), 9),
        "z_top": round(float(z_top), 6),
        "z_floor": round(float(z_floor), 6),
        "axis_xy_mm": [round(float(value), 6) for value in axis],
        "footprint_mm": [round(float(value), 6) for value in footprint],
        "relief_depth_mm": round(float(relief_depth), 6),
    }
    return placed, report

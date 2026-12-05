"""Stock geometry: the single Python branching point for cylinder and box stock.

Stock is either a solid cylinder (``R_stock_mm``) or an axis-aligned box
(``X_stock_mm`` x ``Y_stock_mm``). Both span ``z`` in ``[0, H_stock_mm]`` and are
centred on the orbit axis, so every consumer (containment, roughing, links,
clearance, the tilt-check pose) asks this module instead of reading a radius.

``stock_geometry``, ``machine_config`` and ``server_support/models`` are the only
modules that name ``R_stock_mm``, ``X_stock_mm`` or ``Y_stock_mm`` directly;
``tests/test_stock_geometry.py`` enforces that with a structure scan.
"""

from __future__ import annotations

import math
from typing import Any, Iterable, Mapping

import numpy as np
import trimesh

SHAPE_CYLINDER = "cylinder"
SHAPE_BOX = "box"

#: Accepted ``stock.shape`` values, ``cylinder`` first because it is the default.
STOCK_SHAPES = (SHAPE_CYLINDER, SHAPE_BOX)

DEFAULT_SHAPE = SHAPE_CYLINDER

#: Key names this module owns; see the module docstring for who may repeat them.
CYLINDER_RADIUS_KEY = "R_stock_mm"
BOX_DIMENSION_KEYS = ("X_stock_mm", "Y_stock_mm")
HEIGHT_KEY = "H_stock_mm"

#: A cylinder that the tilt-check/pin fixture can measure.
_TRIMESH_CYLINDER_SECTIONS = 96


def stock_shape(stock: Mapping[str, Any]) -> str:
    """The configured stock shape, defaulting to ``"cylinder"`` when absent."""

    shape = stock.get("shape", DEFAULT_SHAPE)
    return str(shape) if shape is not None else DEFAULT_SHAPE


def required_dimensions(shape: str) -> tuple[str, ...]:
    """The positive side dimensions ``shape`` requires (height is shared)."""

    return BOX_DIMENSION_KEYS if shape == SHAPE_BOX else (CYLINDER_RADIUS_KEY,)


def stock_radius_at(azimuth: float, stock: Mapping[str, Any]) -> float:
    """Distance from the orbit axis to the stock wall along ``azimuth``.

    A cylinder returns ``R_stock``. A box returns
    ``min(X/2 / |cos a|, Y/2 / |sin a|)`` with a zero denominator treated as
    infinite, i.e. the distance to the flat face the ray meets.
    """

    if stock_shape(stock) != SHAPE_BOX:
        return float(stock[CYLINDER_RADIUS_KEY])
    half_x = 0.5 * float(stock[BOX_DIMENSION_KEYS[0]])
    half_y = 0.5 * float(stock[BOX_DIMENSION_KEYS[1]])
    cos_a = abs(math.cos(azimuth))
    sin_a = abs(math.sin(azimuth))
    distances = []
    if cos_a > 0.0:
        distances.append(half_x / cos_a)
    if sin_a > 0.0:
        distances.append(half_y / sin_a)
    return min(distances) if distances else math.inf


def stock_circumradius(stock: Mapping[str, Any]) -> float:
    """``max_theta stock_radius_at(theta)``: ``R_stock`` or the box half-diagonal."""

    if stock_shape(stock) != SHAPE_BOX:
        return float(stock[CYLINDER_RADIUS_KEY])
    half_x = 0.5 * float(stock[BOX_DIMENSION_KEYS[0]])
    half_y = 0.5 * float(stock[BOX_DIMENSION_KEYS[1]])
    return math.hypot(half_x, half_y)


def stock_contains_points(
    points: Any,
    stock: Mapping[str, Any],
    allowance: float = 0.0,
) -> np.ndarray:
    """True for every point inside the stock shrunk laterally by ``allowance``.

    ``z`` is never shrunk: the stock is seated on ``z = 0`` and topped at
    ``H_stock_mm``.
    """

    vertices = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    if len(vertices) == 0:
        return np.zeros(0, dtype=bool)
    inside = (vertices[:, 2] >= -1e-6) & (
        vertices[:, 2] <= float(stock[HEIGHT_KEY]) + 1e-6
    )
    if stock_shape(stock) == SHAPE_BOX:
        half_x = 0.5 * float(stock[BOX_DIMENSION_KEYS[0]]) - allowance
        half_y = 0.5 * float(stock[BOX_DIMENSION_KEYS[1]]) - allowance
        inside &= (np.abs(vertices[:, 0]) <= half_x + 1e-6) & (
            np.abs(vertices[:, 1]) <= half_y + 1e-6
        )
    else:
        radius = float(stock[CYLINDER_RADIUS_KEY]) - allowance
        inside &= np.hypot(vertices[:, 0], vertices[:, 1]) <= radius + 1e-6
    return inside


def stock_signed_distance(points: Any, stock: Mapping[str, Any]) -> np.ndarray:
    """Exact Euclidean distance to the stock surface, negative inside."""

    vertices = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    if len(vertices) == 0:
        return np.zeros(0, dtype=np.float64)
    height = float(stock[HEIGHT_KEY])
    if stock_shape(stock) == SHAPE_BOX:
        quartets = (
            np.abs(vertices[:, 0]) - 0.5 * float(stock[BOX_DIMENSION_KEYS[0]]),
            np.abs(vertices[:, 1]) - 0.5 * float(stock[BOX_DIMENSION_KEYS[1]]),
            np.abs(vertices[:, 2] - height / 2.0) - height / 2.0,
        )
        q_x, q_y, q_z = quartets
        outside = np.hypot(
            np.hypot(np.maximum(q_x, 0.0), np.maximum(q_y, 0.0)),
            np.maximum(q_z, 0.0),
        )
        inside = np.minimum(np.maximum(np.maximum(q_x, q_y), q_z), 0.0)
        return outside + inside
    radial = np.hypot(vertices[:, 0], vertices[:, 1]) - float(
        stock[CYLINDER_RADIUS_KEY]
    )
    axial = np.abs(vertices[:, 2] - height / 2.0) - height / 2.0
    return np.minimum(np.maximum(radial, axial), 0.0) + np.hypot(
        np.maximum(radial, 0.0), np.maximum(axial, 0.0)
    )


def stock_violations(
    points: Any,
    stock: Mapping[str, Any],
    allowance: float = 0.0,
) -> list[dict[str, Any]]:
    """Structured containment violations, lateral axis first then ``z``.

    Each entry is ``{"axis", "value", "limit"}``; the ``z`` entry also carries
    the ``min``/``max`` of the point set. ``axis`` is ``"r"`` for a cylinder and
    the offending face (``"x"`` or ``"y"``) for a box.
    """

    vertices = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    if len(vertices) == 0:
        return []
    found: list[dict[str, Any]] = []
    height = float(stock[HEIGHT_KEY])
    if stock_shape(stock) == SHAPE_BOX:
        half_x = 0.5 * float(stock[BOX_DIMENSION_KEYS[0]]) - allowance
        half_y = 0.5 * float(stock[BOX_DIMENSION_KEYS[1]]) - allowance
        excess_x = np.abs(vertices[:, 0]) - half_x
        excess_y = np.abs(vertices[:, 1]) - half_y
        if float(excess_x.max()) >= float(excess_y.max()):
            axis, value, limit = "x", float(np.abs(vertices[:, 0]).max()), half_x
        else:
            axis, value, limit = "y", float(np.abs(vertices[:, 1]).max()), half_y
    else:
        radius = np.hypot(vertices[:, 0], vertices[:, 1])
        axis = "r"
        value = float(radius.max())
        limit = float(stock[CYLINDER_RADIUS_KEY]) - allowance
    if value > limit + 1e-6:
        found.append({"axis": axis, "value": value, "limit": limit})
    top = float(vertices[:, 2].max())
    bottom = float(vertices[:, 2].min())
    if top > height + 1e-6 or bottom < -1e-6:
        found.append(
            {
                "axis": "z",
                "value": top,
                "limit": height,
                "min": bottom,
                "max": top,
            }
        )
    return found


def stock_shape_conflict(
    stock: Mapping[str, Any], provided: Iterable[str]
) -> tuple[str, str] | None:
    """``(key, message)`` for the first shape-consistency problem, else ``None``.

    ``stock`` is the *merged* stock configuration, so the effective shape and the
    dimensions are already resolved; ``provided`` names the keys the request
    actually sent.
    """

    keys = set(provided)
    shape = stock_shape(stock)
    foreign = (
        (CYLINDER_RADIUS_KEY,)
        if shape == SHAPE_BOX
        else BOX_DIMENSION_KEYS
    )
    for key in foreign:
        if key in keys:
            return key, (
                f"stock_cfg.{key} is only valid for "
                f"{'cylinder' if shape == SHAPE_BOX else 'box'} stock; "
                f"the effective stock.shape is {shape!r}"
            )
    for key in required_dimensions(shape):
        value = stock.get(key)
        if value is None:
            return key, f"stock.shape {shape!r} requires {key}"
        if float(value) <= 0.0:
            return key, f"stock.shape {shape!r} requires a positive {key}"
    return None


def stock_trimesh(stock: Mapping[str, Any]) -> trimesh.Trimesh:
    """The stock solid as a mesh, for containment and volume checks."""

    height = float(stock[HEIGHT_KEY])
    if stock_shape(stock) == SHAPE_BOX:
        mesh = trimesh.creation.box(
            extents=(
                float(stock[BOX_DIMENSION_KEYS[0]]),
                float(stock[BOX_DIMENSION_KEYS[1]]),
                height,
            )
        )
    else:
        mesh = trimesh.creation.cylinder(
            radius=float(stock[CYLINDER_RADIUS_KEY]),
            height=height,
            sections=_TRIMESH_CYLINDER_SECTIONS,
        )
    mesh.apply_translation([0.0, 0.0, height / 2.0])
    return mesh

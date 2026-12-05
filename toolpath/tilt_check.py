"""The opening tilt-check sweep: one held pose, stepped through the wrist pitch.

The sweep exists so tilt is visible immediately and so the physical servo can be
checked in open air. It holds the joint pose of a wax point outside and above
the stock and varies only ``phi``, which is exactly what the wrist servo does
alone. A phi-only move is still resampled correctly: the heated region moves.
"""

from __future__ import annotations

import math
from typing import Any, Mapping

import kinematics
import stock_geometry
import tool_model

from .joints import _joint
from .path_builder import PathBuilder

#: A candidate phi this close to the previous point is the same point.
_PHI_TOLERANCE = 1e-12


def phi_schedule(phi_lo: float, phi_hi: float, step_rad: float) -> list[float]:
    """``0 -> phi_lo -> phi_hi -> 0`` in steps of at most ``step_rad``.

    Both limits are included exactly, even when they are not a multiple of the
    step: the last increment of a leg is shortened rather than skipped. A leg
    never re-emits its start point, so the reversals carry no duplicates.
    """

    schedule = [0.0]
    for start, stop in ((0.0, phi_lo), (phi_lo, phi_hi), (phi_hi, 0.0)):
        distance = abs(stop - start)
        direction = 1.0 if stop >= start else -1.0
        count = int(math.floor(distance / step_rad + 1e-9))
        for index in range(1, count + 1):
            candidate = start + direction * index * step_rad
            if abs(candidate - schedule[-1]) > _PHI_TOLERANCE:
                schedule.append(candidate)
        if abs(schedule[-1] - stop) > _PHI_TOLERANCE:
            schedule.append(stop)
    return schedule


def build_tilt_check(
    config: Mapping[str, Any],
    collector: kinematics.DiagnosticCollector | None = None,
) -> PathBuilder:
    """Build the non-rapid ``tilt_check`` sweep for one configuration.

    The sweep pose is the joint pose of wax ``r_s = stock_radius_at(0) +
    retract_clearance_mm + radial_support_extent(0)``, ``theta = 0``, ``z_s =
    H_stock + retract_clearance_mm`` at ``phi = 0``. That pose is converted to a
    joint once; its ``r``, ``theta`` and ``h`` are then held while only ``phi``
    steps. ``stock_radius_at(0)`` is ``R_stock`` for a cylinder and the X face
    for a box, so the sweep stays outside the wall it faces.
    """

    stock = config["stock"]
    clearance = float(stock["retract_clearance_mm"])
    radius = (
        stock_geometry.stock_radius_at(0.0, stock)
        + clearance
        + float(tool_model.radial_support_extent(0.0, config))
    )
    height = float(stock["H_stock_mm"]) + clearance
    base = _joint(radius, 0.0, height, 0.0, config)

    params = config.get("toolpath", {})
    step = math.radians(float(params.get("tilt_check_step_deg", 5.0)))
    phi_lo, phi_hi = (
        math.radians(float(value)) for value in config["limits"]["phi_limits_deg"]
    )

    builder = PathBuilder(config, collector)
    for phi in phi_schedule(phi_lo, phi_hi, step):
        builder.move_joint(
            {
                "r": float(base["r"]),
                "theta": 0.0,
                "h": float(base["h"]),
                "phi": phi,
            },
            stage="tilt_check",
            rapid=False,
        )
    return builder

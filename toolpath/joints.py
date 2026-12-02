"""Joint-space helpers: angles, reachability, joints and forward frames."""

from __future__ import annotations

import math
from typing import Any, Mapping

import numpy as np

import kinematics
import tool_model
from kinematics import Diagnostic, DiagnosticCollector


TAU = 2.0 * math.pi
EPS = 1e-9


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _wrap_angle(angle: float) -> float:
    wrapped = math.fmod(angle + math.pi, TAU)
    if wrapped < 0.0:
        wrapped += TAU
    return wrapped - math.pi


def _reachable_floor(config: Mapping[str, Any]) -> float:
    """Lowest reference-point height the machine can actually reach.

    The stock's seating plinth may sit below the CAD Z-travel minimum; with
    ``phi = 0`` the reference point is ``p`` below the pivot, so the reachable
    floor is ``h_min - p``. Never cut where the machine cannot go.
    """

    stock_floor = float(config["stock"]["z_plinth_mm"])
    h_min = float(config["limits"]["h_limits_mm"][0])
    p = float(config["pivot_to_tip_mm"])
    h2 = float(config["arm_to_pivot_z_mm"])
    return max(stock_floor, h_min - p - h2 + 0.01)


def _theta_grid(step_deg: float, config: Mapping[str, Any] | None = None) -> list[float]:
    """Orbit angles from the configured stop range, at approximately step_deg.

    The upper stop is included: the first implementation used ``range(count)``
    and stopped one step short of ``hi``.
    """

    if config is not None and config.get("limits", {}).get("theta_limits_deg"):
        lo_deg, hi_deg = (float(v) for v in config["limits"]["theta_limits_deg"])
    else:
        lo_deg, hi_deg = -180.0, 180.0
    span = max(1e-6, hi_deg - lo_deg)
    count = max(4, int(round(span / float(step_deg))))
    step = span / count
    return [math.radians(lo_deg + index * step) for index in range(count + 1)]


def _azimuth_passes(
    step_deg: float, config: Mapping[str, Any]
) -> list[tuple[float, float, float]]:
    """Every azimuth around the wax, as ``(azimuth, ring theta, r-sign)``.

    The ring is bounded by the stop block, so azimuths in
    ``(theta_hi, theta_lo + 360)`` cannot be reached with positive ``r_s``.
    They are reached on the far side of the axis: ``theta = azimuth - 180``
    and ``r_s < 0``.
    """

    theta_grid = _theta_grid(step_deg, config)
    passes: list[tuple[float, float, float]] = [
        (theta, theta, 1.0) for theta in theta_grid
    ]
    limits = config.get("limits", {}).get("theta_limits_deg")
    if not limits:
        return passes
    lo_deg, hi_deg = (float(v) for v in limits)
    back_span = (lo_deg + 360.0) - hi_deg
    if back_span <= 1e-9:
        return passes
    count = max(1, int(round(back_span / float(step_deg))))
    step = back_span / count
    for index in range(1, count + 1):
        azimuth_deg = hi_deg + index * step
        if azimuth_deg >= lo_deg + 360.0 - 1e-9:
            continue  # duplicate of the lower stop
        passes.append(
            (
                math.radians(azimuth_deg),
                math.radians(azimuth_deg - 180.0),
                -1.0,
            )
        )
    return passes


def _joint(
    rs: float,
    theta: float,
    zs: float,
    phi: float,
    config: Mapping[str, Any],
    collector: DiagnosticCollector | None = None,
) -> dict[str, float]:
    """Joint tuple for a desired wax-frame tip tip pose.

    Every generated joint is validated against the soft travel limits so an
    out-of-bounds stock/config surfaces ``SOFT_LIMIT_EXCEEDED`` instead of
    silently producing impossible machine coordinates.
    """

    x = float(config["arm_radial_offset_mm"])
    h2 = float(config["arm_to_pivot_z_mm"])
    p = float(config["pivot_to_tip_mm"])
    joint = {
        "r": rs + x + p * math.sin(phi),
        "theta": theta,
        "h": zs + p * math.cos(phi) + h2,
        "phi": phi,
    }
    if collector is not None:
        collector.extend(validate_joint(collector, joint, config))
    return joint


def validate_joint(
    collector: DiagnosticCollector,
    joint: Mapping[str, float],
    config: Mapping[str, Any],
) -> list[Diagnostic]:
    """Return ``SOFT_LIMIT_EXCEEDED`` diagnostics for an out-of-bounds joint."""

    raw = kinematics.validate_joints(
        float(joint["r"]), float(joint["theta"]), float(joint["h"]), float(joint["phi"]), config
    )
    out: list[Diagnostic] = []
    for diag in raw:
        out.append(
            Diagnostic(
                code=diag.code,
                severity=diag.severity,
                message=diag.message,
                axis=diag.axis,
                value=diag.value,
            )
        )
    return out


def _fk_frame(frame: Mapping[str, Any], config: Mapping[str, Any]) -> kinematics.ForwardKinematics:
    return kinematics.forward_kinematics(
        float(frame["r"]),
        float(frame["theta"]),
        float(frame["h"]),
        float(frame["phi"]),
        config,
    )


def _frame_pose(frame: Mapping[str, Any], config: Mapping[str, Any]) -> tool_model.ToolPose:
    fk = _fk_frame(frame, config)
    return tool_model.tool_pose(
        fk.tip_xyz_wax, float(frame["theta"]), float(frame["phi"]), config
    )


def _tip_joint(
    tip: np.ndarray,
    phi: float,
    theta: float,
    config: Mapping[str, Any],
    collector: DiagnosticCollector | None = None,
) -> dict[str, float]:
    """Joint for a wax-frame tip tip pose (inverse of the FK translation)."""

    x = float(config["arm_radial_offset_mm"])
    h2 = float(config["arm_to_pivot_z_mm"])
    p = float(config["pivot_to_tip_mm"])
    cos_t, sin_t = math.cos(theta), math.sin(theta)
    rs = float(tip[0]) * cos_t + float(tip[1]) * sin_t
    return _joint_body(rs, theta, float(tip[2]), phi, x, h2, p, config, collector)


def _joint_body(
    rs: float,
    theta: float,
    zs: float,
    phi: float,
    x: float,
    h2: float,
    p: float,
    config: Mapping[str, Any],
    collector: DiagnosticCollector | None,
) -> dict[str, float]:
    """Raw joint from a wax tip pose (shared by _joint and _tip_joint)."""

    joint = {
        "r": rs + x + p * math.sin(phi),
        "theta": theta,
        "h": zs + p * math.cos(phi) + h2,
        "phi": phi,
    }
    if collector is not None:
        collector.extend(validate_joint(collector, joint, config))
    return joint

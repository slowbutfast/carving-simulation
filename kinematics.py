"""Single-source-of-truth 3-DOF kinematics for the thermal wax carver.

Machine frame (right-handed, ``mm``, ``+Z`` up):
    origin (0, 0, 0) on the orbit axis at the stock seat plane
    theta = 0 when the column lies on machine +X

Wax frame:
    the wax is static; the orbit ring carries the tool, so theta_s = theta.

Joint symbols:
    r      signed radial carriage position (mm) to the fixed wrist axis along
           e_r(theta); negative r places the pivot on the far side of the axis
    theta  orbit-ring angle (rad)
    h      fixed-wrist height above the stock seat plane (mm)

The wrist is fixed at ``phi = 0``: the tool axis is always ``-e_z``. There is no
``phi`` argument anywhere; trajectory frames still carry ``phi = 0.0`` for
payload compatibility.

Dimensions come from ``machine_geometry.json`` (CAD-derived) merged under
``machine_config.json``. All trigonometric work for the viewer lives here.
``tip_xyz_wax`` and ``tool_axis_wax`` are emitted per frame so the Three.js rig
performs none.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import numpy as np

# Re-exported so every existing ``kinematics`` importer keeps working (D4).
from diagnostics import Diagnostic, DiagnosticCollector
from machine_config import (
    CONFIG_PATH,
    GEOMETRY_PATH,
    GEOMETRY_TOOL_KEYS,
    REMOVED_TOOL_KEYS,
    ConfigError,
    _merge_limits,
    _read_json,
    load_config,
    merge_geometry,
    validate_config,
)


MM = 1.0


DEG2RAD = math.pi / 180.0


RAD2DEG = 180.0 / math.pi


def _finite(value: float, name: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite, got {value!r}")
    return number


# ---------------------------------------------------------------------------
# Forward kinematics
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ForwardKinematics:
    theta_s: float
    r_s: float
    z_s: float
    tip_xyz_wax: tuple[float, float, float]
    tool_axis_wax: tuple[float, float, float]


@dataclass
class InverseKinematics:
    r: float
    theta: float
    h: float
    phi: float
    diagnostics: list[Diagnostic] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not any(d.severity == "error" for d in self.diagnostics)


def forward_kinematics(
    r: float,
    theta: float,
    h: float,
    config: Mapping[str, Any],
) -> ForwardKinematics:
    """Evaluate the tool reference point pose in the wax frame.

    ``r``/``h`` are millimetres, ``theta`` radians. The wrist is fixed at
    ``phi = 0``, so the tool axis is ``-e_z`` and the reference point sits ``p``
    below the carriage with no radial pitch term: ``r_s = r - x`` and
    ``z_s = h - p - h2``.
    """

    r = _finite(r, "r")
    theta = _finite(theta, "theta")
    h = _finite(h, "h")

    x = float(config["arm_radial_offset_mm"])
    h2 = float(config["arm_to_pivot_z_mm"])
    p = float(config["pivot_to_tip_mm"])

    theta_s = theta
    r_s = r - x
    z_s = h - p - h2

    cos_t = math.cos(theta_s)
    sin_t = math.sin(theta_s)

    tip = (r_s * cos_t, r_s * sin_t, z_s)
    return ForwardKinematics(
        theta_s=theta_s,
        r_s=r_s,
        z_s=z_s,
        tip_xyz_wax=tip,
        tool_axis_wax=(0.0, 0.0, -1.0),
    )


@dataclass(frozen=True)
class ForwardKinematicsBatch:
    """:class:`ForwardKinematics` for ``n`` joint sets, as arrays."""

    theta_s: np.ndarray  # (n,)
    r_s: np.ndarray  # (n,)
    z_s: np.ndarray  # (n,)
    tip_xyz_wax: np.ndarray  # (n, 3)
    tool_axis_wax: np.ndarray  # (n, 3)


def forward_kinematics_batch(
    r: Any,
    theta: Any,
    h: Any,
    config: Mapping[str, Any],
) -> ForwardKinematicsBatch:
    """Vectorised :func:`forward_kinematics`, bit-identical to it row by row.

    Every expression keeps the scalar function's operation order, and NumPy's
    ``sin``/``cos`` match ``math.sin``/``math.cos`` on this build (pinned by
    ``TestBatchedKinematics``), so the split decisions of the resampler cannot
    differ from the scalar path. Non-finite input raises the same ``ValueError``.
    """

    arrays = []
    for name, value in (("r", r), ("theta", theta), ("h", h)):
        array = np.asarray(value, dtype=np.float64).reshape(-1)
        bad = ~np.isfinite(array)
        if bad.any():
            _finite(float(array[np.flatnonzero(bad)[0]]), name)  # raises ValueError
        arrays.append(array)
    r_a, theta_a, h_a = arrays

    x = float(config["arm_radial_offset_mm"])
    h2 = float(config["arm_to_pivot_z_mm"])
    p = float(config["pivot_to_tip_mm"])

    r_s = r_a - x
    z_s = h_a - p - h2
    cos_t = np.cos(theta_a)
    sin_t = np.sin(theta_a)

    tip = np.stack((r_s * cos_t, r_s * sin_t, z_s), axis=1)
    axis = np.tile(np.array([0.0, 0.0, -1.0]), (len(r_a), 1))
    return ForwardKinematicsBatch(
        theta_s=theta_a.copy(),
        r_s=r_s,
        z_s=z_s,
        tip_xyz_wax=tip,
        tool_axis_wax=axis,
    )


# ---------------------------------------------------------------------------
# Soft limits and inverse kinematics
# ---------------------------------------------------------------------------


def _wrap_deg(angle_deg: float) -> float:
    wrapped = math.fmod(angle_deg + 180.0, 360.0)
    if wrapped < 0.0:
        wrapped += 360.0
    return wrapped - 180.0


def validate_joints(
    r: float,
    theta: float,
    h: float,
    phi: float,
    config: Mapping[str, Any],
) -> list[Diagnostic]:
    """Reject out-of-bounds joints instead of silently clamping them."""

    limits = config["limits"]
    diagnostics: list[Diagnostic] = []

    r_lo, r_hi = (float(v) for v in limits["r_limits_mm"])
    if not (r_lo - 1e-9 <= r <= r_hi + 1e-9):
        diagnostics.append(
            Diagnostic(
                code="SOFT_LIMIT_EXCEEDED",
                severity="error",
                message=f"radial joint r={r:.3f} mm outside [{r_lo}, {r_hi}] mm",
                axis="r",
                value=r,
            )
        )

    h_lo, h_hi = (float(v) for v in limits["h_limits_mm"])
    if not (h_lo - 1e-9 <= h <= h_hi + 1e-9):
        diagnostics.append(
            Diagnostic(
                code="SOFT_LIMIT_EXCEEDED",
                severity="error",
                message=f"vertical joint h={h:.3f} mm outside [{h_lo}, {h_hi}] mm",
                axis="h",
                value=h,
            )
        )

    # The wrist is fixed at phi = 0; any non-zero pitch is a soft-limit
    # violation rather than a clamp. Frames still carry phi = 0.0.
    if abs(float(phi)) > 1e-9:
        diagnostics.append(
            Diagnostic(
                code="SOFT_LIMIT_EXCEEDED",
                severity="error",
                message=f"wrist joint phi={float(phi) * RAD2DEG:.3f} deg must be 0",
                axis="phi",
                value=float(phi) * RAD2DEG,
            )
        )

    theta_limits = limits.get("theta_limits_deg")
    if theta_limits is not None:
        t_lo, t_hi = (float(v) for v in theta_limits)
        theta_deg = _wrap_deg(theta * RAD2DEG)
        if not (t_lo - 1e-9 <= theta_deg <= t_hi + 1e-9):
            diagnostics.append(
                Diagnostic(
                    code="SOFT_LIMIT_EXCEEDED",
                    severity="error",
                    message=(
                        f"rotary joint theta={theta_deg:.3f} deg outside "
                        f"[{t_lo}, {t_hi}] deg"
                    ),
                    axis="theta",
                    value=theta_deg,
                )
            )

    return diagnostics


def inverse_kinematics(
    target: Sequence[float] | Mapping[str, float],
    config: Mapping[str, Any],
    *,
    previous_theta_rad: float | None = None,
) -> InverseKinematics:
    """Solve ``(r, theta, h)`` for a wax tool-reference-point target.

    Closed form: ``r = r_s + x``, ``theta = theta_s``, ``h = z_s + p + h2``. A
    target is also reachable on the far side of the axis at ``(-r, theta + pi)``;
    when both branches are inside the travel, the one whose unwrapped theta is
    nearer the previous pose wins, so the solver never forces a 330-degree orbit
    swing into the stop block. ``phi`` is always 0.
    """

    if isinstance(target, Mapping):
        r_s = _finite(target["r_s"], "r_s")
        theta_s = _finite(target["theta_s"], "theta_s")
        z_s = _finite(target["z_s"], "z_s")
    else:
        r_s, theta_s, z_s = (_finite(v, "target") for v in target)

    x = float(config["arm_radial_offset_mm"])
    h2 = float(config["arm_to_pivot_z_mm"])
    p = float(config["pivot_to_tip_mm"])

    candidates: list[tuple[bool, float, float, float, list[Diagnostic]]] = []
    for sign, theta in ((1.0, theta_s), (-1.0, theta_s + math.pi)):
        r = sign * r_s + x
        h = z_s + p + h2
        diags = validate_joints(r, theta, h, 0.0, config)
        viable = not any(d.severity == "error" for d in diags)
        candidates.append((viable, theta, r, h, diags))

    feasible = [candidate for candidate in candidates if candidate[0]]
    if feasible:
        if previous_theta_rad is None:
            chosen = feasible[0]
        else:
            # Unwrapped theta: a candidate 330 degrees away is farther than one
            # 150 degrees away, even though both wrap to valid angles.
            chosen = min(
                feasible, key=lambda candidate: abs(candidate[1] - previous_theta_rad)
            )
    else:
        chosen = candidates[0]
        for candidate in candidates[1:]:
            for diag in candidate[4]:
                if not any(
                    existing.code == diag.code and existing.axis == diag.axis
                    for existing in chosen[4]
                ):
                    chosen[4].append(diag)

    _, theta, r, h, diagnostics = chosen
    return InverseKinematics(r=r, theta=theta, h=h, phi=0.0, diagnostics=diagnostics)


# ---------------------------------------------------------------------------
# Timing, relative tip speed, singularity
# ---------------------------------------------------------------------------


def _frame_fk(frame: Mapping[str, Any], config: Mapping[str, Any]) -> ForwardKinematics:
    if "tip_xyz_wax" in frame and "r_s" in frame:
        return ForwardKinematics(
            theta_s=float(frame["theta_s"]),
            r_s=float(frame["r_s"]),
            z_s=float(frame["z_s"]),
            tip_xyz_wax=tuple(float(v) for v in frame["tip_xyz_wax"]),  # type: ignore[arg-type]
            tool_axis_wax=tuple(float(v) for v in frame["tool_axis_wax"]),  # type: ignore[arg-type]
        )
    return forward_kinematics(
        float(frame["r"]),
        float(frame["theta"]),
        float(frame["h"]),
        config,
    )


def segment_timing(
    prev_frame: Mapping[str, Any],
    curr_frame: Mapping[str, Any],
    is_rapid: bool,
    config: Mapping[str, Any],
) -> tuple[float, float]:
    """Return ``(dt, v_tip)`` for one sampled segment.

    ``dt = max(ds / feed, max_i |dq_i| / v_max,i)`` and ``v_tip`` is the
    relative wax-frame tip speed including the platter term ``r_s * theta_dot``.
    """

    prev_fk = _frame_fk(prev_frame, config)
    curr_fk = _frame_fk(curr_frame, config)

    dr = float(curr_frame["r"]) - float(prev_frame["r"])
    dtheta = float(curr_frame["theta"]) - float(prev_frame["theta"])
    dh = float(curr_frame["h"]) - float(prev_frame["h"])

    drs = curr_fk.r_s - prev_fk.r_s
    dzs = curr_fk.z_s - prev_fk.z_s
    r_mean = 0.5 * (prev_fk.r_s + curr_fk.r_s)
    ds = math.sqrt(
        drs * drs + (r_mean * dtheta) * (r_mean * dtheta) + dzs * dzs
    )

    feeds = config["feeds"]
    feed = float(feeds["feed_rapid_mm_s"] if is_rapid else feeds["feed_cut_mm_s"])
    v_max = config["v_max"]
    v_r = float(v_max["r_mm_s"])
    v_theta = float(v_max["theta_rad_s"])
    v_h = float(v_max["h_mm_s"])

    dt = max(
        ds / feed if feed > 0 else 0.0,
        abs(dr) / v_r if v_r > 0 else 0.0,
        abs(dtheta) / v_theta if v_theta > 0 else 0.0,
        abs(dh) / v_h if v_h > 0 else 0.0,
    )
    if dt <= 1e-12:
        dt = 1e-12

    theta_dot = dtheta / dt
    v_tip = math.sqrt(
        (drs / dt) ** 2 + (r_mean * theta_dot) ** 2 + (dzs / dt) ** 2
    )
    return dt, v_tip


def build_trajectory(
    joint_path: Sequence[Mapping[str, float]],
    rapid_flags: Sequence[bool],
    config: Mapping[str, Any],
    stages: Sequence[str] | None = None,
) -> tuple[list[dict[str, Any]], list[Diagnostic]]:
    """Attach timestamps, wax-frame vectors, tip speed, and diagnostics.

    Frames always carry ``phi = 0.0`` (the wrist is fixed). ``stages`` optionally
    labels each joint so the ``SLOW_FEED_NEAR_AXIS`` diagnostic can consider
    only the cutting stages (``roughing`` and ``finishing``).
    """

    if len(joint_path) != len(rapid_flags):
        raise ValueError("joint_path and rapid_flags must have equal length")
    if stages is not None and len(stages) != len(joint_path):
        raise ValueError("joint_path and stages must have equal length")
    if not joint_path:
        return [], []

    collector = DiagnosticCollector()
    frames: list[dict[str, Any]] = []
    singularity = config["singularity"]
    r_s_min = float(singularity["r_s_min_mm"])
    theta_warn = float(singularity["theta_dot_warn_rad_s"])

    t = 0.0
    first = joint_path[0]
    first_fk = forward_kinematics(
        float(first["r"]), float(first["theta"]), float(first["h"]), config
    )
    frames.append(
        {
            "t": 0.0,
            "r": float(first["r"]),
            "theta": float(first["theta"]),
            "h": float(first["h"]),
            "phi": 0.0,
            "r_s": first_fk.r_s,
            "theta_s": first_fk.theta_s,
            "z_s": first_fk.z_s,
            "v_tip": 0.0,
            "is_rapid": False,
            "tip_xyz_wax": first_fk.tip_xyz_wax,
            "tool_axis_wax": first_fk.tool_axis_wax,
        }
    )

    for index in range(1, len(joint_path)):
        prev = joint_path[index - 1]
        curr = joint_path[index]
        rapid = bool(rapid_flags[index])
        dt, v_tip = segment_timing(prev, curr, rapid, config)
        t += dt
        fk = forward_kinematics(
            float(curr["r"]), float(curr["theta"]), float(curr["h"]), config
        )
        prev_fk = forward_kinematics(
            float(prev["r"]), float(prev["theta"]), float(prev["h"]), config
        )
        theta_dot = (float(curr["theta"]) - float(prev["theta"])) / dt
        dtheta = float(curr["theta"]) - float(prev["theta"])
        # The crossing test covers r_s = +x -> -x: both endpoints can be far
        # from the axis while the straight segment passes through it.
        crosses = (prev_fk.r_s > 0.0) != (fk.r_s > 0.0)
        inside = min(abs(prev_fk.r_s), abs(fk.r_s)) < r_s_min
        # Judge the singularity on the *required* orbit rate implied by the
        # feed, before v_max_theta_s limits dt. With v_max_theta at 1 rad/s the
        # limited rate can never exceed the 3 rad/s warning threshold, so
        # testing the limited rate would silence the warning permanently.
        feeds = config["feeds"]
        feed = float(feeds["feed_rapid_mm_s"] if rapid else feeds["feed_cut_mm_s"])
        drs = fk.r_s - prev_fk.r_s
        dzs = fk.z_s - prev_fk.z_s
        r_mean = 0.5 * (prev_fk.r_s + fk.r_s)
        ds = math.sqrt(drs * drs + (r_mean * dtheta) ** 2 + dzs * dzs)
        feed_dt = ds / feed if feed > 0.0 else 0.0
        theta_dot_required = dtheta / feed_dt if feed_dt > 1e-12 else 0.0
        if (inside or crosses) and abs(theta_dot_required) > theta_warn:
            collector.add(
                "SINGULARITY_HIGH_THETA_DOT",
                "warning",
                (
                    f"r_s={fk.r_s:.3f} mm < {r_s_min} mm with required "
                    f"theta_dot={theta_dot_required:.3f} rad/s > {theta_warn} rad/s"
                ),
                value=fk.r_s,
                frame=index,
            )
        frames.append(
            {
                "t": t,
                "r": float(curr["r"]),
                "theta": float(curr["theta"]),
                "h": float(curr["h"]),
                "phi": 0.0,
                "r_s": fk.r_s,
                "theta_s": fk.theta_s,
                "z_s": fk.z_s,
                "v_tip": v_tip,
                "is_rapid": rapid,
                "tip_xyz_wax": fk.tip_xyz_wax,
                "tool_axis_wax": fk.tool_axis_wax,
            }
        )

    # Quantify heat build-up near the axis: cutting segments that feed slower
    # than ``slow_feed_fraction`` of the cut feed make the blade dwell. Report
    # their share of the cutting path when it exceeds 1 %.
    slow_fraction = float(config.get("toolpath", {}).get("slow_feed_fraction", 0.5))
    cut_feed = float(config["feeds"]["feed_cut_mm_s"])
    threshold = slow_fraction * cut_feed
    slow_length = 0.0
    cutting_length = 0.0
    slow_r_s: list[float] = []
    for index in range(1, len(frames)):
        current = frames[index]
        if current["is_rapid"]:
            continue
        if stages is not None and stages[index] not in ("roughing", "finishing"):
            continue
        previous = frames[index - 1]
        length = math.sqrt(
            (float(current["r_s"]) - float(previous["r_s"])) ** 2
            + (
                (0.5 * (float(previous["r_s"]) + float(current["r_s"])))
                * (float(current["theta_s"]) - float(previous["theta_s"]))
            )
            ** 2
            + (float(current["z_s"]) - float(previous["z_s"])) ** 2
        )
        cutting_length += length
        if float(current["v_tip"]) < threshold:
            slow_length += length
            slow_r_s.extend(
                [float(previous["r_s"]), float(current["r_s"])]
            )
    if cutting_length > 0.0 and slow_length / cutting_length > 0.01:
        percentage = 100.0 * slow_length / cutting_length
        r_lo, r_hi = min(slow_r_s), max(slow_r_s)
        collector.add(
            "SLOW_FEED_NEAR_AXIS",
            "warning",
            (
                f"{percentage:.2f}% of cutting path feeds slower than "
                f"{slow_fraction:g} x feed_cut near the axis; "
                f"r_s range [{r_lo:.3f}, {r_hi:.3f}] mm"
            ),
            value=percentage,
        )

    return frames, collector.as_list()

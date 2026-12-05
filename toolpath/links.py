"""Clearance link moves shared by the toolpath stages.

``entry_moves`` and ``exit_moves`` approach and leave a cut without the unheated
tool body entering the material.  They moved here from ``finishing.py``
unchanged, so a stage can use them without importing another stage.
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np
import trimesh

import tool_model
from kinematics import DiagnosticCollector
from stock_geometry import stock_circumradius

from .joints import _tip_joint
from .placement import tool_body_penetrates


# ---------------------------------------------------------------------------
# Clearance links
# ---------------------------------------------------------------------------


def _safe_radius(config: Mapping[str, Any], sign: float, phi: float) -> float:
    """Radial standoff that clears the stock on the requested side of the axis.

    The stock wall is at the circumradius on the requested side (``R_stock`` for
    a cylinder, the half-diagonal for a box). On the negative-r side the CAD
    travel ends at ``r_min`` (about -51 mm); the generic
    ``circumradius + clearance + extent`` radius can exceed what the machine can
    reach, so it is clamped to the travel while keeping the stock+retract
    minimum. Callers that must not silently lose clearance use
    :func:`_radial_clearance_ok` and retract vertically instead.
    """

    stock = config["stock"]
    minimum = stock_circumradius(stock) + float(
        stock.get("retract_clearance_mm", 6.0)
    )
    target = minimum + tool_model.radial_support_extent(phi, config)
    if sign >= 0.0:
        return target
    r_min = float(config["limits"]["r_limits_mm"][0])
    return max(minimum, min(target, abs(r_min) - 1.0))


def _radial_clearance_ok(config: Mapping[str, Any], sign: float) -> bool:
    """True when a radial move to the ``phi = 0`` clearance pose is in travel.

    The clearance radius is a stock standoff, not a machine limit: on the
    negative branch of a wide box it sits outside ``r_limits_mm``. A caller that
    finds it unreachable lifts vertically at the current (r, theta), traverses
    above the stock and descends at the destination instead. A cylinder's
    clamped clearance radius is always inside the travel, so its links are
    unchanged.
    """

    radius = _safe_radius(config, sign, 0.0)
    lo, hi = (float(value) for value in config["limits"]["r_limits_mm"])
    joint_r = sign * radius + float(config["arm_radial_offset_mm"])
    return lo - 1e-9 <= joint_r <= hi + 1e-9


def _tool_body_clearance(config: Mapping[str, Any], phi: float = 0.0) -> float:
    """Radial standoff added to the stock so the heated region is clear."""

    return tool_model.radial_support_extent(phi, config)


def _body_clear(
    mesh: trimesh.Trimesh,
    tips: Sequence[np.ndarray],
    axes: Sequence[np.ndarray],
    config: Mapping[str, Any],
    theta: float = 0.0,
) -> bool:
    """True when every sampled pose in the batch clears the mesh."""

    if len(tips) == 0:
        return True
    return not bool(
        np.asarray(
            tool_body_penetrates(mesh, tips, axes, config, [theta] * len(tips))
        ).any()
    )


def _sample_poses(
    tips: list[np.ndarray],
    axis: np.ndarray,
) -> list[np.ndarray]:
    """Sample a list of tips every 1 mm, keeping the pitch (axis) constant."""

    samples: list[np.ndarray] = []
    for first, second in zip(tips, tips[1:]):
        steps = max(1, int(math.ceil(float(np.linalg.norm(second - first)))))
        for index in range(steps):
            samples.append(first + (second - first) * (index / steps))
    if tips:
        samples.append(tips[-1])
    return samples


def _clear_line(length: float, start: np.ndarray, direction: np.ndarray) -> list[np.ndarray]:
    """A straight line of ``length`` mm from ``start`` along ``direction``."""

    return [start + direction * s for s in np.arange(0.0, max(length, 0.0) + 1e-9, 1.0)]


def exit_moves(
    tip: np.ndarray | Sequence[float],
    phi: float,
    theta: float,
    mesh: trimesh.Trimesh,
    config: Mapping[str, Any],
    clearance_target: float,
    collector: DiagnosticCollector,
) -> list[dict[str, float]]:
    """Non-rapid exit from a pitched cut: clear the body, re-pitch, then rise.

    With ``u = -sin(phi) e_r - cos(phi) e_z`` a slide along ``-u`` moves the
    tip ``+s sin(phi)`` radially and ``+s cos(phi)`` upward, so candidate A
    reaches ``clearance_target`` at ``s = (clear - r_tip) / sin(phi)`` when
    ``sin(phi) > 0.05``.  Otherwise (or if A is still buried) candidate B lifts
    to ``H_stock + clearance`` and pulls straight out.

    The first candidate whose poses, sampled every 1 mm, all clear the mesh
    under :func:`tool_body_penetrates` wins.  If neither is clear the point is
    genuinely unreachable: an ``UNREACHABLE_UNDERCUT_AREA`` rejection is
    counted and ``[]`` is returned, so ``build_finishing`` drops the point and
    retries with the previous one.

    The moves are non-rapid links (stage ``finishing_link``) ending vertical
    at the clearance radius and then at the safe plane.
    """

    tip = np.asarray(tip, dtype=np.float64)
    e_r = np.array([math.cos(theta), math.sin(theta), 0.0])
    signed_rs = float(tip[0] * e_r[0] + tip[1] * e_r[1])
    sign = 1.0 if signed_rs >= 0.0 else -1.0
    outward = e_r if signed_rs >= 0.0 else -e_r
    safe_phi = _safe_radius(config, sign, phi)
    safe_zero = _safe_radius(config, sign, 0.0)
    # Tool axis wrist -> tip.  As in kinematics.forward_kinematics (u(phi) =
    # -sin(phi) e_r - cos(phi) e_z), +phi tilts the tip *inward*, so with a
    # negative phi the axis leans outboard and the body runs inboard.
    axis = -math.sin(phi) * e_r - np.array([0.0, 0.0, math.cos(phi)])
    height_stock = float(config["stock"]["H_stock_mm"])
    clearance = float(config["stock"].get("retract_clearance_mm", 6.0))
    safe_z = height_stock + clearance
    p = float(config["pivot_to_tip_mm"])
    r_tip = float(math.hypot(tip[0], tip[1]))

    if not _radial_clearance_ok(config, sign):
        # Vertical exit: the joint cannot hold a radial clearance on this side
        # (a wide box's negative branch), so lift straight up at the cut and
        # re-pitch above the stock instead of sliding out radially.
        lift = max(0.0, safe_z - float(tip[2]))
        start = tip + np.array([0.0, 0.0, min(1.0, lift)])
        column = _clear_line(
            max(0.0, lift - 1.0), start, np.array([0.0, 0.0, 1.0])
        )
        if lift > 0.0 and _body_clear(
            mesh, column, [axis] * len(column), config, theta
        ):
            overhead = np.array([tip[0], tip[1], safe_z])
            return [
                _tip_joint(overhead, phi, theta, config, collector),
                _tip_joint(overhead, 0.0, theta, config, collector),
            ]

    # The tip of a CL pose sits ``tip_r + kerf`` off the surface, i.e. its
    # *heater* is already in contact: a cone flank opens back towards the wrist
    # and lies on the face by construction.  Both candidates therefore skip the
    # first millimetre (that cut has just been made) and must clear from there.
    candidates: list[list[np.ndarray]] = []
    # Candidate 0: horizontal +e_r at constant phi.  Under a wide overhang
    # both the -u slide and a vertical lift rise into the slab, but pulling
    # straight out at the cut height stays under it.  This is tried first.
    if safe_phi > r_tip:
        candidates.append(
            _clear_line(
                safe_phi - r_tip,
                tip + outward * min(1.0, safe_phi - r_tip),
                outward,
            )
        )
    if math.sin(phi) > 0.05:
        # Leaving the cut is -u; with u = -sin(phi) e_r - cos(phi) e_z the
        # radius of the tip and of every body point grows by s sin(phi).
        length = max(0.0, (safe_phi - r_tip) / math.sin(phi))
        candidates.append(_clear_line(length, tip - axis * min(1.0, length), -axis))
    lift = max(0.0, safe_z - float(tip[2]))
    start = tip + np.array([0.0, 0.0, min(1.0, lift)])
    top = tip + np.array([0.0, 0.0, lift])
    radial = max(0.0, safe_zero - float(math.hypot(top[0], top[1])))
    candidates.append(
        _clear_line(max(0.0, lift - 1.0), start, np.array([0.0, 0.0, 1.0]))
        + _clear_line(radial, top, outward)[1:]
    )

    # Candidate A ends pitched at the clearance radius; it re-pitches to
    # vertical there, sinking by ``p (1 - cos phi)``, so that drop must stay
    # clear.  If it buries, candidate B (which ends on the safe plane, clear of
    # everything) is used instead.
    upright = np.array([0.0, 0.0, -1.0])
    for candidate in candidates:
        samples = _sample_poses(candidate, axis)
        if not _body_clear(mesh, samples, [axis] * len(samples), config, theta):
            continue
        clear = candidate[-1]
        r_clear = max(float(math.hypot(clear[0], clear[1])), safe_phi)
        z_clear = float(clear[2])
        # Check the pitched clearance pose against the joint travel before
        # emitting it; at_clear keeps the cut's pitch and is the worst case.
        p = float(config["pivot_to_tip_mm"])
        r_at_clear = sign * r_clear + p * math.sin(phi)
        r_lo, r_hi = (float(v) for v in config["limits"]["r_limits_mm"])
        if not (r_lo - 1e-9 <= r_at_clear <= r_hi + 1e-9):
            continue
        reorient_z = z_clear + p * (1.0 - math.cos(phi))
        reorient = [
            outward * r_clear + np.array([0.0, 0.0, z])
            for z in np.linspace(z_clear, reorient_z, 8)
        ]
        if not _body_clear(mesh, reorient, [upright] * len(reorient), config, theta):
            continue
        # Wax tip poses, not joint radii: _joint would add p sin(phi).
        at_clear = outward * r_clear + np.array([0.0, 0.0, z_clear])
        at_reorient = outward * r_clear + np.array([0.0, 0.0, reorient_z])
        at_safe = outward * safe_zero + np.array([0.0, 0.0, safe_z])
        return [
            _tip_joint(at_clear, phi, theta, config, collector),
            _tip_joint(at_reorient, 0.0, theta, config, collector),
            _tip_joint(at_safe, 0.0, theta, config, collector),
        ]
    collector.add(
        "UNREACHABLE_UNDERCUT_AREA",
        "warning",
        f"no clear exit from the pitched cut at {np.round(tip, 3).tolist()}",
        value=0.0,
    )
    return []


def entry_moves(
    first: Mapping[str, float],
    mesh: trimesh.Trimesh,
    config: Mapping[str, Any],
    clearance_target: float,
    collector: DiagnosticCollector,
) -> list[dict[str, float]]:
    """Approach a run's first cut: descend vertical, pitch in free space, plunge.

    The reverse of :func:`exit_moves`: from the safe plane at the clearance
    radius, descend, pitch to the cut's ``phi`` outside the stock, then slide
    along ``-u`` onto the Contact-Point tip.  All non-rapid links.
    """

    _ = mesh
    theta = float(first["theta"])
    rs = float(first["rs"])
    zs = float(first["zs"])
    phi = float(first["phi"])
    e_r = np.array([math.cos(theta), math.sin(theta), 0.0])
    # Build in wax coordinates, then convert to joints.  ``_joint`` adds
    # ``p sin(phi)`` to r and ``p cos(phi)`` to h, so passing a wax radius
    # straight in would swing the arm out by p sin(phi) (r = 120 for a 75 deg
    # pitch at r = 46) and pitch the tool at the wrong place.
    height_stock = float(config["stock"]["H_stock_mm"])
    clearance = float(config["stock"].get("retract_clearance_mm", 6.0))
    p = float(config["pivot_to_tip_mm"])
    h_min = float(config["limits"]["h_limits_mm"][0])
    tip = np.array([rs * math.cos(theta), rs * math.sin(theta), zs])
    sign = 1.0 if rs >= 0.0 else -1.0
    outward = e_r if rs >= 0.0 else -e_r
    # Pitching about the pivot at the cut height can drop the pivot below the
    # CAD Z-travel minimum (h = z + p cos(phi)). Pitch at the lowest height
    # that keeps h valid, then slide down to the contact.
    pitch_z = max(zs, h_min - p * math.cos(phi) + 1.0)
    pitch_z = min(pitch_z, height_stock + clearance)
    if not _radial_clearance_ok(config, sign):
        # Vertical entry: the joint cannot hold the clearance radius on this
        # side, so stay above the stock and descend onto the run vertically.
        overhead = np.array([tip[0], tip[1], height_stock + clearance])
        return [
            _tip_joint(overhead, 0.0, theta, config, collector),
            _tip_joint(overhead, phi, theta, config, collector),
            _tip_joint(tip, phi, theta, config, collector),
        ]
    # Pitch outside the stock: the reference point sits at the clearance radius
    # while the wrist rotates, then the tool slides onto the contact point.
    ref = outward * _safe_radius(config, sign, phi) + np.array([0.0, 0.0, pitch_z])
    pitched = _tip_joint(ref, phi, theta, config, collector)
    return [
        _tip_joint(
            outward * _safe_radius(config, sign, 0.0)
            + np.array([0.0, 0.0, height_stock + clearance]),
            0.0,
            theta,
            config,
            collector,
        ),
        _tip_joint(ref, 0.0, theta, config, collector),
        pitched,
        _tip_joint(tip, phi, theta, config, collector),
    ]


"""Stage 2: r-Z undercut finishing."""

from __future__ import annotations

import math
from typing import Any, Callable, Mapping, Sequence

import numpy as np
import trimesh

import kinematics
import tool_model
from kinematics import DiagnosticCollector

from .joints import EPS, TAU, _azimuth_passes, _joint, _reachable_floor, _tip_joint, _wrap_angle
from .placement import finishing_phi, tool_body_penetrates
from .progress import _local_reporter
from .sections import section_polylines


# ---------------------------------------------------------------------------
# Stage 2: r-Z undercut finishing
# ---------------------------------------------------------------------------


def _safe_radius(config: Mapping[str, Any], sign: float, phi: float) -> float:
    """Radial standoff that clears the stock on the requested side of the axis.

    On the negative-r side the CAD travel ends at ``r_min`` (about -51 mm), so
    the generic ``R + clearance + extent`` radius can exceed what the machine
    can reach. Clamp it to the travel while keeping the stock+retract minimum.
    """

    stock = config["stock"]
    minimum = float(stock["R_stock_mm"]) + float(
        stock.get("retract_clearance_mm", 6.0)
    )
    target = minimum + tool_model.radial_support_extent(phi, config)
    if sign >= 0.0:
        return target
    r_min = float(config["limits"]["r_limits_mm"][0])
    return max(minimum, min(target, abs(r_min) - 1.0))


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


def build_finishing(
    mesh: trimesh.Trimesh,
    config: Mapping[str, Any],
    params: Mapping[str, Any],
    diagnostics: DiagnosticCollector,
    theta_start: float,
    unreachable_samples: list[dict[str, Any]] | None = None,
    on_progress: Callable[[float, str], None] | None = None,
) -> tuple[list[dict[str, float]], list[bool], list[str], int, float]:
    """Undercut-capable finishing, composed from the unit-tested helpers.

    Per slice: :func:`section_polylines` -> batch ``finishing_phi`` +
    :func:`cutter_location` + FK axis -> one :func:`tool_body_penetrates`
    pre-filter -> split each polyline into runs of *consecutive accepted*
    points.  A rejected point ends a run and is never bridged: every run gets
    its own :func:`entry_moves`, its cuts and its :func:`exit_moves`.
    Rejected points are counted into ``UNREACHABLE_UNDERCUT_AREA`` and, when
    ``unreachable_samples`` is given, appended there as ``theta_deg``/``z_mm``/
    ``required_phi_deg`` so the collision log can summarise the dead zone.

    Local progress is reported once per slice: 75% of a ``demo`` run happens in
    this loop, so it must be the dominant part of the global bar.
    """

    report = _local_reporter(on_progress, "Finishing")
    report(0.0)
    stock = config["stock"]
    radius_stock = float(stock["R_stock_mm"])
    z_plinth = _reachable_floor(config)
    height_stock = float(stock["H_stock_mm"])
    clearance = float(params["rapid_clearance_mm"])
    # Rapid clearance must cover the heated region at any wrist pitch, so use
    # the largest support extent over the configured phi range.
    phi_lo, phi_hi = (math.radians(float(v)) for v in config["limits"]["phi_limits_deg"])
    extent = max(
        tool_model.radial_support_extent(phi_lo, config),
        tool_model.radial_support_extent(phi_hi, config),
        tool_model.radial_support_extent(0.0, config),
    )
    clearance_target = radius_stock + clearance + extent
    safe_zs = height_stock + clearance
    # The polyline step honours the preset (never the azimuth grid).
    step = float(params["finish_z_step_mm"])
    search_step = math.radians(float(params.get("finish_phi_search_step_deg", 5.0)))
    max_candidates = int(math.ceil((phi_hi - phi_lo) / search_step)) + 1
    offsets = [0]
    for index in range(1, max_candidates + 1):
        offsets.extend((index, -index))

    joints: list[dict[str, float]] = []
    rapid: list[bool] = []
    stages: list[str] = []
    total_points = 0
    unreachable_points = 0

    def link(move: Mapping[str, float]) -> None:
        joints.append(dict(move))
        rapid.append(False)
        stages.append("finishing_link")

    slices = _azimuth_passes(float(params["theta_step_deg"]), config)
    joints.append(
        _joint(clearance_target, slices[0][1], safe_zs, 0.0, config, diagnostics)
    )
    rapid.append(True)
    stages.append("finishing")

    for slice_index, (azimuth, theta_emit, branch) in enumerate(slices):
        report(slice_index / len(slices))
        e_r_tool = np.array([math.cos(theta_emit), math.sin(theta_emit), 0.0])
        polylines = section_polylines(mesh, azimuth % TAU, z_plinth, height_stock, step)
        if not polylines:
            continue

        # 1. Contact points and their phi_ideal placement.
        pose_of: dict[int, dict[str, Any]] = {}
        flat: list[dict[str, Any]] = []

        def place(item: dict[str, Any], phi: float) -> None:
            point = item["point"]
            normal = item["normal"]
            tip = tool_model.place_on_contact(
                point["point"],
                normal,
                tool_model.tool_pose(point["point"], theta_emit, phi, config),
                config,
            )
            item["phi"] = phi
            item["tip"] = tip
            item["axis"] = np.array(
                [
                    -math.sin(phi) * math.cos(theta_emit),
                    -math.sin(phi) * math.sin(theta_emit),
                    -math.cos(phi),
                ]
            )
            item["rs"] = float(tip[0] * e_r_tool[0] + tip[1] * e_r_tool[1])
            item["zs"] = float(tip[2])
            # A contact whose support-function CL lands on the far side of the
            # axis does not belong to this slice's branch. Emitting it at this
            # theta would place the tool on the wrong side of the axis; reject
            # it instead of searching every pitch for it.
            if item["rs"] * branch < 0.0:
                item["valid"] = False
                return
            p = float(config["pivot_to_tip_mm"])
            joint_diags = kinematics.validate_joints(
                item["rs"] + p * math.sin(phi),
                theta_emit,
                item["zs"] + p * math.cos(phi),
                phi,
                config,
            )
            item["valid"] = not any(d.severity == "error" for d in joint_diags)
            # The approach/reorient happens at the clearance radius with the
            # same pitch. A cut whose pitch cannot also be held at clearance is
            # not reachable by this machine, so reject it here instead of
            # emitting an out-of-travel link. Use the tip's actual side: a
            # near-axis CL can cross the axis even on a positive-azimuth slice.
            sign_actual = 1.0 if item["rs"] >= 0.0 else -1.0
            r_clear = (
                sign_actual * _safe_radius(config, sign_actual, phi)
                + p * math.sin(phi)
            )
            r_min, r_max = (float(v) for v in config["limits"]["r_limits_mm"])
            if not (r_min - 1e-9 <= r_clear <= r_max + 1e-9):
                item["valid"] = False

        for line in polylines:
            for point in line:
                total_points += 1
                n_r_azimuth = float(point["n_r"])
                n_z = float(point["n_z"])
                # The world normal is the same whichever side of the axis the
                # tool sits on; only its projection into the tool's own e_r
                # changes sign for the negative-r branch.
                e_r_azimuth = np.array(
                    [math.cos(azimuth), math.sin(azimuth), 0.0]
                )
                normal = n_r_azimuth * e_r_azimuth + n_z * np.array([0.0, 0.0, 1.0])
                magnitude = float(np.linalg.norm(normal)) or 1.0
                n_r_tool = branch * n_r_azimuth
                phi_ideal, _ = finishing_phi(n_r_tool, n_z, config)
                item: dict[str, Any] = {
                    "point": point,
                    "normal": normal / magnitude,
                    "phi_ideal": phi_ideal,
                    "accepted": False,
                }
                item["floor"] = float(point["point"][2]) < z_plinth - EPS
                pose_of[id(point)] = item
                flat.append(item)

        # 2. Search phi candidates ordered from phi_ideal, with early exit:
        #    batch every still-blocked point at one candidate, keep the first
        #    candidate that clears each point.
        pending = [item for item in flat if not item["floor"]]
        for offset in offsets:
            if not pending:
                break
            batch: list[dict[str, Any]] = []
            for item in pending:
                phi = min(max(item["phi_ideal"] + offset * search_step, phi_lo), phi_hi)
                if offset and abs(phi - item["phi_ideal"]) < 1e-12:
                    continue  # clamped: this candidate adds nothing
                place(item, phi)
                if float(item["tip"][2]) < z_plinth - EPS or not item["valid"]:
                    continue
                batch.append(item)
            if not batch:
                continue
            penetrated = np.asarray(
                tool_body_penetrates(
                    mesh,
                    [item["tip"] for item in batch],
                    [item["axis"] for item in batch],
                    config,
                    [theta_emit] * len(batch),
                ),
                dtype=bool,
            )
            for item, blocked in zip(batch, penetrated):
                if not blocked:
                    item["accepted"] = True
            pending = [item for item in pending if not item["accepted"]]
        unreachable_points += sum(1 for item in flat if not item["accepted"])
        if unreachable_samples is not None:
            for item in flat:
                if item["accepted"]:
                    continue
                unreachable_samples.append(
                    {
                        "theta_deg": round(
                            math.degrees(_wrap_angle(theta_emit)), 4
                        ),
                        "z_mm": round(float(item["point"]["z"]), 4),
                        "required_phi_deg": round(
                            math.degrees(float(item["phi_ideal"])), 4
                        ),
                    }
                )

        # 3. Runs of consecutive accepted points, per polyline.  A rejected
        #    point ends a run; runs are never bridged by a straight cut.
        for line in polylines:
            runs: list[list[dict[str, Any]]] = []
            current: list[dict[str, Any]] = []
            for point in line:
                item = pose_of[id(point)]
                if not item["accepted"]:
                    if current:
                        runs.append(current)
                        current = []
                    continue
                current.append(item)
            if current:
                runs.append(current)

            for run in runs:
                first = run[0]
                entry = entry_moves(
                    {"theta": theta_emit, "rs": first["rs"], "zs": first["zs"], "phi": first["phi"]},
                    mesh,
                    config,
                    clearance_target,
                    diagnostics,
                )
                if not entry:
                    unreachable_points += len(run)
                    continue
                for move in entry:
                    link(move)
                for item in run:
                    joints.append(
                        _joint(item["rs"], theta_emit, item["zs"], item["phi"], config, diagnostics)
                    )
                    rapid.append(False)
                    stages.append("finishing")
                last = run[-1]
                exit_ = exit_moves(
                    last["tip"], last["phi"], theta_emit, mesh, config, clearance_target, diagnostics
                )
                if not exit_:
                    # The run cannot be left safely; drop its end point (counted
                    # unreachable) rather than driving the body back through.
                    joints.pop()
                    rapid.pop()
                    stages.pop()
                    unreachable_points += 1
                    continue
                for move in exit_:
                    link(move)

        # Reposition to the positive clearance plane at the over-stock safe
        # height. The segment may cross the axis, but only at z = H + clearance,
        # so it is a safe rapid (the rapid-clearance test accepts an over-stock
        # z regardless of radial position).
        joints.append(_joint(clearance_target, theta_emit, safe_zs, 0.0, config, diagnostics))
        rapid.append(True)
        stages.append("finishing")

    percentage = 0.0 if total_points == 0 else 100.0 * unreachable_points / total_points
    report(1.0)
    return joints, rapid, stages, total_points, percentage

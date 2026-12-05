"""Stage 2: r-Z undercut finishing."""

from __future__ import annotations

import math
from typing import Any, Callable, Mapping

import numpy as np
import trimesh

import kinematics
import stock_geometry
import tool_model
from kinematics import DiagnosticCollector

from .joints import EPS, TAU, _azimuth_passes, _reachable_floor, _wrap_angle
from .links import (
    _body_clear,
    _clear_line,
    _safe_radius,
    _sample_poses,
    _tool_body_clearance,
    entry_moves,
    exit_moves,
)
from .path_builder import PathBuilder
from .placement import finishing_phi, tool_body_penetrates
from .progress import _local_reporter
from .sections import section_polylines


# ---------------------------------------------------------------------------
# Stage 2: r-Z undercut finishing
# ---------------------------------------------------------------------------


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
    radius_stock = stock_geometry.stock_circumradius(stock)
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

    builder = PathBuilder(config, diagnostics)
    total_points = 0
    unreachable_points = 0

    slices = _azimuth_passes(float(params["theta_step_deg"]), config)
    builder.move(clearance_target, slices[0][1], safe_zs, 0.0, stage="finishing", rapid=True)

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
                builder.extend_joints(entry, stage="finishing_link", rapid=False)
                for item in run:
                    builder.move(
                        item["rs"],
                        theta_emit,
                        item["zs"],
                        item["phi"],
                        stage="finishing",
                        rapid=False,
                    )
                last = run[-1]
                exit_ = exit_moves(
                    last["tip"], last["phi"], theta_emit, mesh, config, clearance_target, diagnostics
                )
                if not exit_:
                    # The run cannot be left safely; drop its end point (counted
                    # unreachable) rather than driving the body back through.
                    builder.pop_last()
                    unreachable_points += 1
                    continue
                builder.extend_joints(exit_, stage="finishing_link", rapid=False)

        # Reposition to the positive clearance plane at the over-stock safe
        # height. The segment may cross the axis, but only at z = H + clearance,
        # so it is a safe rapid (the rapid-clearance test accepts an over-stock
        # z regardless of radial position).
        builder.move(clearance_target, theta_emit, safe_zs, 0.0, stage="finishing", rapid=True)

    percentage = 0.0 if total_points == 0 else 100.0 * unreachable_points / total_points
    report(1.0)
    joints, rapid, stages = builder.as_lists()
    return joints, rapid, stages, total_points, percentage

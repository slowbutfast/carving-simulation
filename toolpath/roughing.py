"""Stage 1: fixed-wrist relief roughing.

Z-levels terrace the stock down to the relief floor. At level ``L`` a position is
cuttable when the drop-cut height plus the finishing allowance clears ``L`` and
the stock still has wax there. Rings run from the stock circumradius inward,
serpentine, with vertical links between runs; a pole pass clears the disk at the
axis. Plunges descend only into columns that the previous level already cut.
"""

from __future__ import annotations

import math
from typing import Any, Callable, Mapping, Sequence

import numpy as np
import trimesh

import stock_geometry
from kinematics import DiagnosticCollector

from . import heightmap as heightmap_module
from . import links
from . import stock_model as stock_model_module
from .path_builder import PathBuilder
from .progress import _local_reporter


def _blade_half(config: Mapping[str, Any]) -> float:
    tool = config["tool"]
    return 0.5 * float(tool["blade_thickness_mm"]) + float(tool["melt_kerf_mm"])


def r_ring_min(config: Mapping[str, Any]) -> float:
    tool = config["tool"]
    return 0.5 * float(tool["blade_width_mm"]) + float(tool["melt_kerf_mm"])


def _ring_passes(
    radius: float,
    config: Mapping[str, Any],
    arc_step: float,
) -> list[tuple[float, float, float]]:
    """``(azimuth, theta, sign)`` samples for one ring radius.

    The +r branch covers the configured theta stops; the back wedge (the azimuth
    gap behind the stops) is reached on the -r branch where ``|r|`` is inside the
    negative travel.
    """

    limits = config["limits"]["theta_limits_deg"]
    lo_deg, hi_deg = (float(v) for v in limits)
    span = math.radians(hi_deg - lo_deg)
    min_step = math.radians(2.0)
    count = max(2, int(math.ceil(max(radius, 1e-6) * span / arc_step)))
    count = min(count, max(2, int(math.ceil(span / min_step))))
    step = span / count
    passes = [
        (math.radians(lo_deg) + index * step, math.radians(lo_deg) + index * step, 1.0)
        for index in range(count + 1)
    ]
    r_min = float(config["limits"]["r_limits_mm"][0])
    if radius <= abs(r_min) + 1e-9:
        back_span = math.radians(lo_deg + 360.0 - hi_deg)
        back_count = max(2, int(math.ceil(radius * back_span / arc_step)))
        back_count = min(back_count, max(2, int(math.ceil(back_span / min_step))))
        back_step = back_span / back_count
        for index in range(back_count + 1):
            azimuth = math.radians(hi_deg) + index * back_step
            passes.append((azimuth, azimuth - math.pi, -1.0))
    return passes


def _available_runs(
    ordered: Sequence[tuple[float, float, float]],
    active: Sequence[bool],
) -> list[list[int]]:
    runs: list[list[int]] = []
    for index, cut in enumerate(active):
        if not cut:
            continue
        if (
            runs
            and index == runs[-1][-1] + 1
            and ordered[index][2] == ordered[runs[-1][-1]][2]
        ):
            runs[-1].append(index)
        else:
            runs.append([index])
    return runs


def _last_pose(builder: PathBuilder, config: Mapping[str, Any], default):
    if not builder.joints:
        return default
    joint = builder.joints[-1]
    zs = float(joint["h"]) - float(config["pivot_to_tip_mm"]) - float(
        config["arm_to_pivot_z_mm"]
    )
    return (builder._wax_rs(joint), float(joint["theta"]), zs)


def _leading_true(mask: np.ndarray) -> int:
    """Length of the leading run of ``True`` in ``mask``."""

    if mask.size == 0:
        return 0
    if not bool(mask[0]):
        return 0
    false_index = np.flatnonzero(~mask)
    return int(false_index[0]) if false_index.size else int(mask.size)


def _emit_gated_run(
    builder: PathBuilder,
    model: stock_model_module.StockModel,
    config: Mapping[str, Any],
    ordered: Sequence[tuple[float, float, float]],
    run: Sequence[int],
    level: float,
    sign: float,
    ring_radius: float,
    z_safe: float,
    home: tuple[float, float, float],
) -> int:
    """Emit the shaft-clear prefix of a run, stamp it, and retest once.

    A blocked sample in the middle is left for a deeper level (which sees it as
    uncut wax and narrows automatically). One retest lets a just-stamped
    neighbour uncover the immediately following sample.
    """

    emitted = 0
    start = 0
    passes = 0
    while start < len(run) and passes < 2:
        remaining = run[start:]
        rs = np.full(len(remaining), sign * ring_radius)
        thetas = np.array([ordered[index][1] for index in remaining])
        clear = model.clears(rs, thetas, np.full(len(remaining), level))
        if not bool(clear[0]):
            break
        count = _leading_true(clear)
        prefix = remaining[:count]
        links.vertical_link(
            builder,
            _last_pose(builder, config, home),
            (sign * ring_radius, ordered[prefix[0]][1], level),
            z_safe=z_safe,
            stage="roughing_link",
        )
        for index in prefix:
            theta = ordered[index][1]
            builder.move(
                sign * ring_radius,
                theta,
                level,
                0.0,
                stage="roughing",
                rapid=False,
            )
            model.stamp(sign * ring_radius, theta, level)
        emitted += count
        start += count
        passes += 1
    return emitted


def build_roughing(
    mesh: trimesh.Trimesh,
    config: Mapping[str, Any],
    params: Mapping[str, Any],
    collector: DiagnosticCollector | None = None,
    on_progress: Callable[[float, str], None] | None = None,
    heightmap: heightmap_module.Heightmap | None = None,
    stock_model: stock_model_module.StockModel | None = None,
) -> tuple[list[dict[str, float]], list[bool], list[str], float]:
    """Return joints, rapid flags, stages and the final unwrapped theta."""

    report = _local_reporter(on_progress, "Roughing")
    report(0.0)
    diagnostics = collector if collector is not None else DiagnosticCollector()
    stock = config["stock"]
    height_stock = float(stock["H_stock_mm"])
    z_floor = heightmap_module.relief_floor(config)
    allowance = float(stock["finish_allowance_mm"])
    clearance = float(
        params.get("rapid_clearance_mm", stock.get("retract_clearance_mm", 6.0))
    )
    z_safe = height_stock + clearance
    circum = stock_geometry.stock_circumradius(stock)
    blade_half = _blade_half(config)
    r_min_ring = r_ring_min(config)
    stepdown = max(1e-6, float(params["rough_stepdown_mm"]))
    stepover = max(0.25, float(params["rough_stepover_mm"]))
    arc_step = float(config.get("toolpath", {}).get("finish_arc_step_mm", 0.5))

    hm = heightmap if heightmap is not None else heightmap_module.build(
        mesh, config, z_floor
    )
    model = (
        stock_model
        if stock_model is not None
        else stock_model_module.build(config, hm)
    )

    top_level = height_stock - stepdown
    levels: list[float] = []
    level = top_level
    while level > z_floor + 1e-9:
        levels.append(float(level))
        level -= stepdown
    levels.append(float(z_floor))

    # Ring radii from the outside in, always ending at the smallest ring.
    outer = circum + blade_half
    radii: list[float] = []
    radius = outer
    while radius > r_min_ring + 1e-9:
        radii.append(float(radius))
        radius -= stepover
    radii.append(float(r_min_ring))

    builder = PathBuilder(config, diagnostics)
    home = (circum + clearance, 0.0, z_safe)

    for level_index, current_level in enumerate(levels):
        report(level_index / max(1, len(levels)))

        pole_positions_r = [0.0, 0.5 * r_min_ring, r_min_ring]
        pole_positions_t = [0.0, math.pi / 2.0, math.pi, -math.pi / 2.0]
        pole_r_grid, pole_t_grid = np.meshgrid(
            np.asarray(pole_positions_r), np.asarray(pole_positions_t), indexing="ij"
        )
        pole_r_flat = pole_r_grid.reshape(-1)
        pole_t_flat = pole_t_grid.reshape(-1)
        pole_drop = float(
            np.max(hm.drop_cut(pole_r_flat, pole_t_flat))
        )
        at_floor = current_level <= z_floor + 1e-9
        pole_cuttable = (
            pole_drop <= z_floor + 1e-9
            if at_floor
            else pole_drop + allowance <= current_level + 1e-9
        )

        for ring_index, ring_radius in enumerate(radii):
            ordered = _ring_passes(ring_radius, config, arc_step)
            if ring_index % 2 == 1:
                ordered = list(reversed(ordered))
            rs = np.array([sign * ring_radius for _a, _t, sign in ordered])
            thetas = np.array([theta for _a, theta, _s in ordered])
            drops = hm.drop_cut(rs, thetas)
            active = []
            for index, (azimuth, theta, sign) in enumerate(ordered):
                joint_r = sign * ring_radius + float(config["arm_radial_offset_mm"])
                r_lo, r_hi = (float(v) for v in config["limits"]["r_limits_mm"])
                in_travel = r_lo - 1e-9 <= joint_r <= r_hi + 1e-9
                wall = stock_geometry.stock_radius_at(azimuth, stock)
                has_wax = ring_radius <= wall + blade_half + 1e-6
                if at_floor:
                    clear = drops[index] <= z_floor + 1e-9
                else:
                    clear = drops[index] + allowance <= current_level + 1e-9
                active.append(bool(in_travel and has_wax and clear))
            for run in _available_runs(ordered, active):
                sign = ordered[run[0]][2]
                _emit_gated_run(
                    builder,
                    model,
                    config,
                    ordered,
                    run,
                    current_level,
                    sign,
                    ring_radius,
                    z_safe,
                    home,
                )

        if pole_cuttable:
            pole_step = math.radians(2.0)
            count = int(round(math.pi / pole_step))
            pole_thetas = np.array(
                [-math.pi / 2.0 + index * pole_step for index in range(count + 1)]
            )
            clear = model.clears(
                np.zeros(pole_thetas.shape), pole_thetas, np.full(pole_thetas.shape, current_level)
            )
            leading = _leading_true(clear)
            if leading > 0:
                links.vertical_link(
                    builder,
                    _last_pose(builder, config, home),
                    (0.0, float(pole_thetas[0]), current_level),
                    z_safe=z_safe,
                    stage="roughing_link",
                )
                for index in range(leading):
                    theta = float(pole_thetas[index])
                    builder.move(0.0, theta, current_level, 0.0, stage="roughing", rapid=False)
                    model.stamp(0.0, theta, current_level)

    links.vertical_link(
        builder,
        _last_pose(builder, config, home),
        (home[0], home[1], z_safe),
        z_safe=z_safe,
        stage="roughing_link",
    )
    report(1.0)
    joints, rapid, stages = builder.as_lists()
    return joints, rapid, stages, float(builder.last_theta)


__all__ = ["build_roughing", "r_ring_min"]

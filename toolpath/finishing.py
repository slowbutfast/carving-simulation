"""Stage 2: fixed-wrist polar finishing.

Serpentine rings follow the relief at ``finish_stepover_mm``. The tip rides at
``max(drop_cut, z_floor)``; short off-target gaps are bridged at the floor, long
ones split the run. The back wedge is covered on the -r branch, and a pole pass
clears the disk at the axis. All links are vertical.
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
from .roughing import _blade_half, _last_pose, _leading_true, _ring_passes, r_ring_min


def _target_runs(
    thetas: np.ndarray,
    on_target: np.ndarray,
    radius: float,
    bridge: float,
) -> list[list[int]]:
    """Index runs of on-target samples, joining gaps <= ``bridge`` mm of arc."""

    target_runs: list[list[int]] = []
    for index, inside in enumerate(on_target):
        if not inside:
            continue
        if target_runs and index == target_runs[-1][-1] + 1:
            target_runs[-1].append(index)
        else:
            target_runs.append([index])
    if not target_runs:
        return []
    merged: list[list[int]] = [list(target_runs[0])]
    for run in target_runs[1:]:
        previous = merged[-1]
        gap = abs(float(thetas[run[0]]) - float(thetas[previous[-1]])) * radius
        if gap <= bridge + 1e-9:
            previous.extend(range(previous[-1] + 1, run[-1] + 1))
        else:
            merged.append(list(run))
    return merged


def _emit_ring(
    builder: PathBuilder,
    *,
    radius: float,
    sign: float,
    thetas: np.ndarray,
    drops: np.ndarray,
    z_floor: float,
    bridge: float,
    z_safe: float,
    home,
    config: Mapping[str, Any],
    model: stock_model_module.StockModel,
) -> tuple[int, np.ndarray]:
    """Emit one branch's runs, skipping shaft-blocked samples.

    Returns ``(cuts, cleared)`` where ``cleared`` marks the ``thetas`` that were
    emitted. A blocked sample splits the run with a vertical link; the suffix is
    re-tested against the now-smaller ``W``.
    """

    on_target = drops >= z_floor + 0.05
    runs = _target_runs(thetas, on_target, radius, bridge)
    cleared = np.zeros(len(thetas), dtype=bool)
    cuts = 0
    for run in runs:
        start = 0
        while start < len(run):
            remaining = run[start:]
            rs = np.full(len(remaining), sign * radius)
            th = np.array([float(thetas[index]) for index in remaining])
            zs = np.maximum(np.array([float(drops[index]) for index in remaining]), z_floor)
            pose_clear = model.clears(rs, th, zs)
            if not bool(pose_clear[0]):
                next_clear = np.flatnonzero(pose_clear)
                if next_clear.size == 0:
                    break
                start += int(next_clear[0])
                continue
            count = _leading_true(pose_clear)
            if count > 1:
                margin = float(
                    config.get("toolpath", {}).get("shaft_lateral_margin_mm", 0.0)
                )
                segment_clear = model.clears_segments(
                    rs[:count],
                    th[:count],
                    zs[:count],
                    margin,
                    pose_clear=pose_clear[:count],
                )
                count = _leading_true(segment_clear)
            prefix = remaining[:count]
            links.vertical_link(
                builder,
                _last_pose(builder, config, home),
                (sign * radius, float(thetas[prefix[0]]), float(zs[0])),
                z_safe=z_safe,
                stage="finishing_link",
            )
            for offset, index in enumerate(prefix):
                z = float(zs[offset])
                builder.move(
                    sign * radius,
                    float(thetas[index]),
                    z,
                    0.0,
                    stage="finishing",
                    rapid=False,
                )
                model.stamp(sign * radius, float(thetas[index]), z)
                cleared[index] = True
                cuts += 1
            start += count
    return cuts, cleared


def _back_wedge_percent(
    mesh: trimesh.Trimesh,
    config: Mapping[str, Any],
    z_floor: float,
) -> float:
    """Surface share in the azimuth gap beyond the reachable -r wedge."""

    if not len(mesh.faces):
        return 0.0
    lo_deg, hi_deg = (float(v) for v in config["limits"]["theta_limits_deg"])
    r_min = abs(float(config["limits"]["r_limits_mm"][0]))
    centres = np.asarray(mesh.triangles_center, dtype=np.float64)
    areas = np.asarray(mesh.area_faces, dtype=np.float64)
    above = centres[:, 2] > float(z_floor)
    total = float(areas[above].sum())
    if total <= 0.0:
        return 0.0
    azimuth = np.degrees(np.arctan2(centres[:, 1], centres[:, 0])) % 360.0
    radius = np.hypot(centres[:, 0], centres[:, 1])
    wedge = above & (azimuth > hi_deg) & (azimuth < lo_deg + 360.0) & (radius > r_min)
    return 100.0 * float(areas[wedge].sum()) / total


def build_finishing(
    mesh: trimesh.Trimesh,
    config: Mapping[str, Any],
    params: Mapping[str, Any],
    diagnostics: DiagnosticCollector,
    theta_start: float = 0.0,
    unreachable_samples: list[dict[str, Any]] | None = None,
    on_progress: Callable[[float, str], None] | None = None,
    heightmap: heightmap_module.Heightmap | None = None,
    stock_model: stock_model_module.StockModel | None = None,
) -> tuple[list[dict[str, float]], list[bool], list[str], int, float]:
    """Return joints, rapid flags, stages, cut points and unreachable percent."""

    del theta_start, unreachable_samples
    report = _local_reporter(on_progress, "Finishing")
    report(0.0)
    stock = config["stock"]
    height_stock = float(stock["H_stock_mm"])
    z_floor = heightmap_module.relief_floor(config)
    clearance = float(
        params.get("rapid_clearance_mm", stock.get("retract_clearance_mm", 6.0))
    )
    z_safe = height_stock + clearance
    circum = stock_geometry.stock_circumradius(stock)
    blade_half = _blade_half(config)
    r_min_ring = r_ring_min(config)
    stepover = max(0.25, float(params["finish_stepover_mm"]))
    arc_step = float(config.get("toolpath", {}).get("finish_arc_step_mm", 0.5))
    bridge = float(config.get("toolpath", {}).get("finish_bridge_mm", 8.0))

    hm = heightmap if heightmap is not None else heightmap_module.build(
        mesh, config, z_floor
    )
    model = (
        stock_model
        if stock_model is not None
        else stock_model_module.build(config, hm)
    )

    if len(mesh.vertices):
        footprint = float(np.max(np.hypot(mesh.vertices[:, 0], mesh.vertices[:, 1])))
    else:  # pragma: no cover - defensive
        footprint = circum
    outer = min(circum + blade_half, footprint + blade_half)
    outer = max(outer, r_min_ring)
    radii: list[float] = []
    radius = outer
    while radius > r_min_ring + 1e-9:
        radii.append(float(radius))
        radius -= stepover
    radii.append(float(r_min_ring))

    builder = PathBuilder(config, diagnostics)
    home = (circum + clearance, 0.0, z_safe)
    builder.move(home[0], home[1], z_safe, 0.0, stage="finishing_link", rapid=True)

    cuts = 0
    blocked_area = 0.0
    target_area = 0.0

    def accumulate_thetas(cleared, drops, thetas, radius):
        nonlocal blocked_area, target_area
        on_target = drops >= z_floor + 0.05
        if len(thetas) < 2:
            return
        spacing = abs(float(thetas[-1]) - float(thetas[0])) / (len(thetas) - 1)
        weights = np.full(len(thetas), abs(float(radius)) * spacing)
        target_area += float(weights[on_target].sum())
        blocked_area += float(weights[on_target & ~cleared].sum())

    for ring_index, ring_radius in enumerate(radii):
        report(0.5 * ring_index / max(1, len(radii)))
        ordered = _ring_passes(ring_radius, config, arc_step)
        plus = [(theta, sign) for _a, theta, sign in ordered if sign > 0.0]
        if ring_index % 2 == 1:
            plus = list(reversed(plus))
        if plus:
            thetas = np.array([theta for theta, _sign in plus])
            drops = hm.drop_cut(np.full(thetas.shape, ring_radius), thetas)
            new_cuts, cleared = _emit_ring(
                builder,
                radius=ring_radius,
                sign=1.0,
                thetas=thetas,
                drops=drops,
                z_floor=z_floor,
                bridge=bridge,
                z_safe=z_safe,
                home=home,
                config=config,
                model=model,
            )
            cuts += new_cuts
            accumulate_thetas(cleared, drops, thetas, ring_radius)
        back = [(theta, sign) for _a, theta, sign in ordered if sign < 0.0]
        if back:
            back_thetas = np.array([theta for theta, _sign in back])
            if ring_index % 2 == 1:
                back_thetas = back_thetas[::-1]
            back_drops = hm.drop_cut(np.full(back_thetas.shape, -ring_radius), back_thetas)
            new_cuts, cleared = _emit_ring(
                builder,
                radius=ring_radius,
                sign=-1.0,
                thetas=back_thetas,
                drops=back_drops,
                z_floor=z_floor,
                bridge=bridge,
                z_safe=z_safe,
                home=home,
                config=config,
                model=model,
            )
            cuts += new_cuts
            accumulate_thetas(cleared, back_drops, back_thetas, -ring_radius)

    # Pole pass: sweep theta by 180 degrees at r = 0.
    pole_r = np.linspace(0.0, r_min_ring, 4)
    pole_t = np.linspace(-math.pi, math.pi, 9)
    grid_r, grid_t = np.meshgrid(pole_r, pole_t, indexing="ij")
    pole_z = max(
        float(np.max(hm.drop_cut(grid_r.reshape(-1), grid_t.reshape(-1)))),
        z_floor,
    )
    pole_step = math.radians(2.0)
    pole_count = int(round(math.pi / pole_step))
    pole_thetas = np.array(
        [-math.pi / 2.0 + index * pole_step for index in range(pole_count + 1)]
    )
    pole_clear = model.clears(
        np.zeros(pole_thetas.shape), pole_thetas, np.full(pole_thetas.shape, pole_z)
    )
    leading = _leading_true(pole_clear)
    if leading > 0:
        links.vertical_link(
            builder,
            _last_pose(builder, config, home),
            (0.0, float(pole_thetas[0]), pole_z),
            z_safe=z_safe,
            stage="finishing_link",
        )
        for index in range(leading):
            theta = float(pole_thetas[index])
            builder.move(0.0, theta, pole_z, 0.0, stage="finishing", rapid=False)
            model.stamp(0.0, theta, pole_z)
            cuts += 1

    residual = heightmap_module.pole_residual(mesh, hm, r_min_ring)
    diagnostics.add(
        "POLE_RESIDUAL",
        "info",
        (
            f"target height range inside the {r_min_ring:g} mm pole disk is "
            f"{residual:.3f} mm; the pole pass cannot carve it"
        ),
        value=residual,
    )

    wedge_percent = _back_wedge_percent(mesh, config, z_floor)
    if wedge_percent > 1e-9:
        diagnostics.add(
            "BACK_WEDGE_UNREACHED",
            "warning",
            (
                f"{wedge_percent:.2f}% of target surface lies in the back wedge "
                f"beyond {abs(float(config['limits']['r_limits_mm'][0])):g} mm"
            ),
            value=wedge_percent,
        )

    if target_area > 0.0:
        blocked_percent = 100.0 * blocked_area / target_area
        if blocked_percent > 1e-9:
            diagnostics.add(
                "SHAFT_BLOCKED_AREA",
                "warning",
                (
                    f"{blocked_percent:.2f}% of target surface above the floor "
                    "could not be reached: the unheated shaft does not clear the "
                    "remaining wax"
                ),
                value=blocked_percent,
            )

    unreachable_percent, unreachable = heightmap_module.unreachable_percent(
        mesh, hm, z_floor
    )
    del unreachable

    links.vertical_link(
        builder,
        _last_pose(builder, config, home),
        (home[0], home[1], z_safe),
        z_safe=z_safe,
        stage="finishing_link",
    )
    report(1.0)
    joints, rapid, stages = builder.as_lists()
    return joints, rapid, stages, cuts, unreachable_percent


__all__ = ["build_finishing"]

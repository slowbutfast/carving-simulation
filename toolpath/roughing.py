"""Stage 1: shadow-aware cylindrical roughing."""

from __future__ import annotations

from typing import Any, Callable, Mapping

import numpy as np
import trimesh

import tool_model
from kinematics import DiagnosticCollector

from .joints import TAU, _azimuth_passes, _reachable_floor, _theta_grid
from .path_builder import PathBuilder
from .progress import _local_reporter
from .sections import radial_profiles


# ---------------------------------------------------------------------------
# Stage 1: shadow-aware roughing
# ---------------------------------------------------------------------------


def _level_shadow(
    wedge_profile: np.ndarray,
    probe_index: int,
    allowance: float,
) -> np.ndarray:
    """Per-azimuth top-down shadow at one probe height, plus the allowance.

    The widest profile from the probe height upward, so a pass can never clip an
    overhang above the cut. The 0.3 mm keeps the unheated flank off the surface
    it just left.
    """

    return np.max(wedge_profile[:, probe_index:], axis=1) + allowance + 0.3


def _emit_ring_runs(
    builder: PathBuilder,
    *,
    radius: float,
    ordered: list[tuple[float, float, float]],
    active: list[int],
    level: float,
    phi: float,
    clearance_radius: float,
    height_stock: float,
    clearance: float,
    stage: str,
) -> None:
    """Emit one radius's serpentine cuts and the links between their runs.

    ``active`` holds the indices into ``ordered`` whose shadow the radius clears;
    consecutive indices on the same branch form one run.  Link moves use
    ``f"{stage}_link"``, so a future tilted pass keeps its own stage names.
    """

    link_stage = f"{stage}_link"
    runs: list[list[int]] = []
    for index in active:
        same_branch = (
            runs
            and index == runs[-1][-1] + 1
            and ordered[index][2] == ordered[runs[-1][-1]][2]
        )
        if same_branch:
            runs[-1].append(index)
        else:
            runs.append([index])

    for run in runs:
        new_sign = float(ordered[run[0]][2])
        start_theta = ordered[run[0]][1]
        if (
            abs(start_theta - builder.last_theta) > 1e-9
            or new_sign != builder.last_sign
        ):
            # Link out on the current branch, then either traverse at the same
            # level (same branch) or lift above the stock and change sides there
            # before descending on the new branch.
            from_theta = builder.last_theta
            from_sign = builder.last_sign
            builder.move(
                from_sign * clearance_radius,
                from_theta,
                level,
                phi,
                stage=link_stage,
                rapid=False,
            )
            if new_sign != from_sign:
                safe_zs = height_stock + clearance
                builder.move(
                    from_sign * clearance_radius,
                    from_theta,
                    safe_zs,
                    phi,
                    stage=link_stage,
                    rapid=True,
                )
                builder.move(
                    from_sign * clearance_radius,
                    start_theta,
                    safe_zs,
                    phi,
                    stage=link_stage,
                    rapid=True,
                )
                builder.move(
                    new_sign * clearance_radius,
                    start_theta,
                    safe_zs,
                    phi,
                    stage=link_stage,
                    rapid=True,
                )
                builder.move(
                    new_sign * clearance_radius,
                    start_theta,
                    level,
                    phi,
                    stage=link_stage,
                    rapid=False,
                )
            else:
                builder.move(
                    new_sign * clearance_radius,
                    start_theta,
                    level,
                    phi,
                    stage=link_stage,
                    rapid=True,
                )
            builder.move(
                new_sign * radius,
                start_theta,
                level,
                phi,
                stage=link_stage,
                rapid=False,
            )
        for index in run:
            _azimuth, theta_value, sign = ordered[index]
            builder.move(
                sign * radius,
                theta_value,
                level,
                phi,
                stage=stage,
                rapid=False,
            )


def build_roughing(
    mesh: trimesh.Trimesh,
    config: Mapping[str, Any],
    params: Mapping[str, Any],
    collector: DiagnosticCollector | None = None,
    on_progress: Callable[[float, str], None] | None = None,
) -> tuple[list[dict[str, float]], list[bool], list[str], float]:
    """Returns joints, rapid flags, stages, and the final unwrapped theta.

    Passes run along theta at constant r. The blade's radial support extent is
    added to the shadow, so the heated region (not just the reference point)
    stays outside the material. Radial repositioning moves are
    ``roughing_link`` transitions, not cuts, so the cutting moves themselves are
    all slice-direction theta passes.

    Local progress is reported once per Z level.
    """

    report = _local_reporter(on_progress, "Roughing")
    report(0.0)
    diagnostics = collector if collector is not None else DiagnosticCollector()
    stock = config["stock"]
    radius_stock = float(stock["R_stock_mm"])
    height_stock = float(stock["H_stock_mm"])
    z_plinth = _reachable_floor(config)
    allowance = float(stock["finish_allowance_mm"])
    clearance = float(params["rapid_clearance_mm"])
    reach = tool_model.radial_support_extent(0.0, config)
    clearance_radius = radius_stock + clearance + reach
    stepdown = max(1.0, float(params["rough_stepdown_mm"]))
    stepover = max(float(params["rough_stepover_mm"]), 0.25)
    passes = _azimuth_passes(float(params["theta_step_deg"]), config)

    z_probes = np.arange(z_plinth, height_stock + 1e-6, 1.0)
    if z_probes.size == 0 or z_probes[-1] < height_stock - 1e-6:
        z_probes = np.append(z_probes, height_stock)
    # Sample the shadow at a much finer azimuth than the cutting pass so a
    # chord between two coarse angles can never clip a localized nose/brow.
    shadow_theta_deg = min(5.0, float(params["theta_step_deg"]) / 3.0)
    shadow_thetas = _theta_grid(shadow_theta_deg)
    shadow_profile = radial_profiles(mesh, shadow_thetas, z_probes)
    fine_per_coarse = max(
        1,
        (len(shadow_thetas) - 1)
        // max(1, len(_theta_grid(float(params["theta_step_deg"]), config)) - 1),
    )
    shadow_count = len(shadow_thetas) - 1  # the grid repeats its endpoints
    fine_step = TAU / shadow_count
    span = fine_per_coarse + 2
    wedge_profile = np.empty_like(shadow_profile)
    for center in range(len(shadow_thetas)):
        columns = [
            shadow_profile[(center + offset) % len(shadow_thetas)]
            for offset in range(-span, span + 1)
        ]
        wedge_profile[center] = np.maximum.reduce(columns)

    top_level = height_stock - stepdown
    levels = list(np.arange(top_level, z_plinth - 1e-6, -stepdown))
    if not levels:
        levels = [height_stock]
    if abs(levels[-1] - z_plinth) > 1e-6:
        levels.append(z_plinth)

    phi = 0.0
    builder = PathBuilder(config, diagnostics)

    # Establish a safe home outside the stock and the blade's radial extent.
    builder.move(
        clearance_radius, 0.0, height_stock, phi, stage="roughing_link", rapid=True
    )

    for level_index, level in enumerate(levels):
        level = float(level)
        report(level_index / len(levels))
        if level_index > 0:
            builder.move(
                builder.last_sign * clearance_radius,
                builder.last_theta,
                level,
                phi,
                stage="roughing_link",
                rapid=True,
            )
        probe_index = int(np.searchsorted(z_probes, level, side="right")) - 1
        probe_index = max(0, min(probe_index, len(z_probes) - 1))
        level_shadow_by_center = _level_shadow(wedge_profile, probe_index, allowance)
        lowest_shadow = float(np.min(level_shadow_by_center))
        lowest = max(0.0, lowest_shadow + reach)
        radii = list(np.arange(radius_stock + reach, lowest - 1e-6, -stepover))
        if not radii or radii[-1] > lowest + 1e-6:
            radii.append(lowest)
        radii = [float(r) for r in radii]

        for radius_index, radius in enumerate(radii):
            # Serpentine: alternate the sweep direction so the next (smaller)
            # radius starts where the previous one ended. Without this, every
            # radius pays a 340-degree traverse back to the arc start, which
            # dominates the frame count.
            ordered = passes if radius_index % 2 == 0 else list(reversed(passes))
            ring_shadows = []
            shadow_lo = shadow_thetas[0]
            for azimuth, _theta, _sign in ordered:
                center = int(
                    round(((azimuth - shadow_lo) % TAU) / fine_step)
                ) % shadow_count
                ring_shadows.append(float(level_shadow_by_center[center]))
            active = [
                index
                for index, shadow in enumerate(ring_shadows)
                if radius >= shadow + reach - 1e-6
            ]
            if not active:
                continue
            _emit_ring_runs(
                builder,
                radius=radius,
                ordered=ordered,
                active=active,
                level=level,
                phi=phi,
                clearance_radius=clearance_radius,
                height_stock=height_stock,
                clearance=clearance,
                stage="roughing",
            )

        # Link out at the current azimuth (and branch) before the next level.
        builder.move(
            builder.last_sign * clearance_radius,
            builder.last_theta,
            level,
            phi,
            stage="roughing_link",
            rapid=False,
        )

    report(1.0)
    joints, rapid, stages = builder.as_lists()
    return joints, rapid, stages, float(builder.last_theta)

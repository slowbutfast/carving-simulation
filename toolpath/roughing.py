"""Stage 1: shadow-aware cylindrical roughing."""

from __future__ import annotations

from typing import Any, Callable, Mapping

import numpy as np
import trimesh

import tool_model
from kinematics import DiagnosticCollector

from .joints import TAU, _azimuth_passes, _joint, _reachable_floor, _theta_grid
from .progress import _local_reporter
from .sections import radial_profiles


# ---------------------------------------------------------------------------
# Stage 1: shadow-aware roughing
# ---------------------------------------------------------------------------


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

    joints: list[dict[str, float]] = []
    rapid: list[bool] = []
    stages: list[str] = []
    theta_base = 0.0
    last_theta = 0.0
    last_sign = 1.0

    # Establish a safe home outside the stock and the blade's radial extent.
    joints.append(_joint(clearance_radius, 0.0, height_stock, 0.0, config, diagnostics))
    rapid.append(True)
    stages.append("roughing_link")

    for level_index, level in enumerate(levels):
        level = float(level)
        report(level_index / len(levels))
        if level_index > 0:
            joints.append(
                _joint(
                    last_sign * clearance_radius,
                    last_theta,
                    level,
                    0.0,
                    config,
                    diagnostics,
                )
            )
            rapid.append(True)
            stages.append("roughing_link")
        probe_index = int(np.searchsorted(z_probes, level, side="right")) - 1
        probe_index = max(0, min(probe_index, len(z_probes) - 1))
        level_shadow_by_center = (
            np.max(wedge_profile[:, probe_index:], axis=1) + allowance + 0.3
        )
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
                if abs(start_theta - last_theta) > 1e-9 or new_sign != last_sign:
                    # Link out on the current branch, then either traverse at
                    # the same level (same branch) or lift above the stock and
                    # change sides there before descending on the new branch.
                    joints.append(
                        _joint(
                            last_sign * clearance_radius,
                            last_theta,
                            level,
                            0.0,
                            config,
                            diagnostics,
                        )
                    )
                    rapid.append(False)
                    stages.append("roughing_link")
                    if new_sign != last_sign:
                        safe_zs = height_stock + clearance
                        joints.append(
                            _joint(
                                last_sign * clearance_radius,
                                last_theta,
                                safe_zs,
                                0.0,
                                config,
                                diagnostics,
                            )
                        )
                        rapid.append(True)
                        stages.append("roughing_link")
                        joints.append(
                            _joint(
                                last_sign * clearance_radius,
                                start_theta,
                                safe_zs,
                                0.0,
                                config,
                                diagnostics,
                            )
                        )
                        rapid.append(True)
                        stages.append("roughing_link")
                        joints.append(
                            _joint(
                                new_sign * clearance_radius,
                                start_theta,
                                safe_zs,
                                0.0,
                                config,
                                diagnostics,
                            )
                        )
                        rapid.append(True)
                        stages.append("roughing_link")
                        joints.append(
                            _joint(
                                new_sign * clearance_radius,
                                start_theta,
                                level,
                                0.0,
                                config,
                                diagnostics,
                            )
                        )
                        rapid.append(False)
                        stages.append("roughing_link")
                        last_sign = new_sign
                    else:
                        joints.append(
                            _joint(
                                new_sign * clearance_radius,
                                start_theta,
                                level,
                                0.0,
                                config,
                                diagnostics,
                            )
                        )
                        rapid.append(True)
                        stages.append("roughing_link")
                    joints.append(
                        _joint(
                            new_sign * radius,
                            start_theta,
                            level,
                            0.0,
                            config,
                            diagnostics,
                        )
                    )
                    rapid.append(False)
                    stages.append("roughing_link")
                for index in run:
                    _azimuth, theta_value, sign = ordered[index]
                    joints.append(
                        _joint(
                            sign * radius,
                            theta_value,
                            level,
                            0.0,
                            config,
                            diagnostics,
                        )
                    )
                    rapid.append(False)
                    stages.append("roughing")
                    last_theta = theta_value
                    last_sign = float(sign)
            theta_base = last_theta

        # Link out at the current azimuth (and branch) before the next level.
        joints.append(
            _joint(
                last_sign * clearance_radius,
                last_theta,
                level,
                0.0,
                config,
                diagnostics,
            )
        )
        rapid.append(False)
        stages.append("roughing_link")

    report(1.0)
    return joints, rapid, stages, float(last_theta)

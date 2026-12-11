"""Public entry point: :func:`generate_synthetic_carve_path`."""

from __future__ import annotations

from typing import Any, Callable, Mapping

import numpy as np
import trimesh

import kinematics
import tool_model
from kinematics import DiagnosticCollector

from .collision_log import CollisionEventLog, _collision_log_header, _joints_of, _max_events_per_code, _pose_of, _unreachable_event
from .errors import FrameCapExceededError
from .progress import _PHASE_WEIGHTS, _local_reporter
from .results import ToolpathResult
from . import collision_log as collision_log_module
from . import finishing, gouges, heightmap, resample, roughing, sdf_audit, stock_model


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def _annotate_soft_limit_runs(
    collector: DiagnosticCollector, runs: list[dict[str, Any]]
) -> None:
    """Point each axis' top ``SOFT_LIMIT_EXCEEDED`` at its worst located run.

    The collector keeps the first message and a count per ``code:axis``; this
    rewrites that one message (and adds ``context``) once the joint post-pass
    knows the stage, the joint range and the worst pose.  ``count`` is kept.
    """

    by_axis: dict[str, list[dict[str, Any]]] = {}
    for event in runs:
        by_axis.setdefault(event["axis"], []).append(event)
    for axis, axis_runs in by_axis.items():
        worst = max(axis_runs, key=lambda event: event["overshoot"])
        joints = worst["joints"]
        unit = "deg" if axis in ("theta", "phi") else "mm"
        first, last = worst["joint_range"]
        collector.annotate(
            "SOFT_LIMIT_EXCEEDED",
            axis,
            (
                f"{axis} axis {worst['value']:.3f} {unit} violates the "
                f"{worst['side']} bound {worst['bound']:.3f} {unit} at "
                f"{worst['stage']} joints {first}-{last}; worst at joint "
                f"{worst['joint_index']}: r={joints['r_mm']:.3f} mm, "
                f"theta={joints['theta_deg']:.3f} deg, h={joints['h_mm']:.3f} mm, "
                f"phi={joints['phi_deg']:.3f} deg"
            ),
            {
                "stage": worst["stage"],
                "joint_range": [first, last],
                "runs": len(axis_runs),
                "worst": {
                    "joint_index": worst["joint_index"],
                    "value": worst["value"],
                    "bound": worst["bound"],
                    "overshoot": worst["overshoot"],
                    "joints": joints,
                    "wax": worst["wax"],
                },
            },
        )


def generate_synthetic_carve_path(
    mesh: trimesh.Trimesh,
    config: Mapping[str, Any] | None = None,
    preset: str = "demo",
    on_progress: Callable[[str, float, str], None] | None = None,
) -> ToolpathResult:
    """Generate the full two-stage synthetic toolpath and its diagnostics.

    ``on_progress(phase, global_fraction, message)`` receives global progress in
    ``[0.01, 0.98]``. The phase functions report local ``[0.0, 1.0]`` fractions
    and `_PHASE_WEIGHTS` is the single table that turns them into those global
    fractions; ``server.py`` owns ``sculpt`` (0.00 -> 0.01) and ``encode``
    (0.98 -> 1.00). A ``JobCancelled`` raised from the callback aborts at the
    next loop boundary.
    """

    cfg = kinematics.load_config(config) if config is not None else kinematics.load_config()
    if preset not in cfg["presets"]:
        raise ValueError(f"unknown preset {preset!r}; expected one of {list(cfg['presets'])}")

    def phase_sink(phase: str) -> Callable[[float, str], None]:
        """Local fraction -> global fraction, through the weight table."""

        low, high = _PHASE_WEIGHTS[phase]

        def report(fraction: float, message: str) -> None:
            if on_progress is None:
                return
            clamped = min(max(float(fraction), 0.0), 1.0)
            on_progress(phase, low + (high - low) * clamped, message)

        return report

    params = dict(cfg["toolpath"])
    params.update(cfg["presets"][preset])
    params["rapid_clearance_mm"] = float(
        cfg["stock"].get("retract_clearance_mm", params.get("rapid_clearance_mm", 6.0))
    )

    log = CollisionEventLog(_max_events_per_code(cfg))
    collector = DiagnosticCollector()

    # One Cartesian heightmap under both stages: the face-up relief is a
    # heightfield, and the drop-cut height is the only target query either stage
    # needs.
    z_floor = heightmap.relief_floor(cfg)
    surface = heightmap.build(mesh, cfg, z_floor)
    # One in-process stock field, shared by roughing then finishing in emission
    # order: each stage only cuts where its unheated silhouette clears the wax
    # the previous stage and run have already removed.
    wax_model = stock_model.build(cfg, surface)

    rough_joints, rough_rapid, rough_stage, _rough_last_theta = roughing.build_roughing(
        mesh,
        cfg,
        params,
        collector,
        on_progress=phase_sink("roughing"),
        heightmap=surface,
        stock_model=wax_model,
    )
    unreachable_samples: list[dict[str, Any]] = []
    (
        finish_joints,
        finish_rapid,
        finish_stage,
        _finish_points,
        unreachable_percent,
    ) = finishing.build_finishing(
        mesh,
        cfg,
        params,
        collector,
        0.0,
        unreachable_samples,
        on_progress=phase_sink("finishing"),
        heightmap=surface,
        stock_model=wax_model,
    )
    _, unreachable_samples = heightmap.unreachable_percent(mesh, surface, z_floor)

    joints = rough_joints + finish_joints
    rapid_flags = rough_rapid + finish_rapid
    stages = rough_stage + finish_stage

    if any(diag.severity == "error" for diag in collector.as_list()):
        # An out-of-bounds joint or stock already makes the path unproducible;
        # don't spend minutes resampling (and trip the frame cap) to say so.
        # No trajectory exists, so the frame post-pass has nothing to check; the
        # joint post-pass locates the violating runs instead, and the top
        # diagnostic per axis is rewritten to name its stage, range and pose.
        # Progress simply stops here: every fraction emitted so far is in range
        # and monotonic, and no later phase is announced.
        joint_runs = collision_log_module.soft_limit_joint_runs(joints, stages, cfg)
        for event in joint_runs:
            log.add_run(event["code"], event, weight=event["overshoot"])
        _annotate_soft_limit_runs(collector, joint_runs)
        collision_log = _collision_log_header(log, preset, 0)
        return ToolpathResult(
            frames=[],
            diagnostics=collector.as_list(),
            preset=preset,
            unreachable_percent=unreachable_percent,
            collision_events=collision_log["events"],
            collision_log=collision_log,
        )

    max_frames = int(cfg.get("api", {}).get("max_frames", 250_000))
    joints, rapid_flags, stages = resample.resample_path(
        joints,
        rapid_flags,
        stages,
        cfg,
        max_frames=max_frames,
        on_progress=phase_sink("resample"),
    )

    if len(joints) > max_frames:
        # Fail loudly instead of truncating mid-stock with the tool buried.
        raise FrameCapExceededError(len(joints), max_frames)

    trajectory = _local_reporter(phase_sink("trajectory"), "Trajectory")
    trajectory(0.0)
    frames, trajectory_diagnostics = kinematics.build_trajectory(
        joints, rapid_flags, cfg, stages
    )
    for frame, stage in zip(frames, stages):
        frame["stage"] = stage

    collector.extend(trajectory_diagnostics)

    # Vectorised post-pass: build_trajectory only validates what it builds and
    # the collector deduplicates by `code:axis`, so re-check every emitted frame
    # and log the exact out-of-travel frame ranges.
    for event in collision_log_module.soft_limit_runs(frames, cfg):
        log.add_run(event["code"], event, weight=event["value"])
    trajectory(1.0)

    if unreachable_percent > 0.0:
        collector.add(
            "UNREACHABLE_UNDERCUT_AREA",
            "warning",
            (
                f"{unreachable_percent:.2f}% of target surface area is hidden from "
                f"a vertical tool (overhang undersides)"
            ),
            value=unreachable_percent,
        )
        log.add_run(
            "UNREACHABLE_UNDERCUT_AREA",
            _unreachable_event(unreachable_samples, cfg, unreachable_percent),
            weight=unreachable_percent,
        )

    # Gouge checks run over every finishing cut pose, derived from the FK of
    # the frames actually emitted (not from pre-resampling target points).
    # Link stages are checked too (PATCH-02), sampled as defined by
    # `gouge_sample_poses`; the tests use the same selection.  The same scan
    # groups the sampled poses back into run-grouped GOUGE events.
    gouge_report = gouges.detect_gouges_detailed(
        mesh, frames, stages, cfg, on_progress=phase_sink("gouges")
    )
    for diag in gouge_report.diagnostics:
        collector.extend([diag])
    for event in gouge_report.events:
        log.add_run(event["code"], event, weight=event["depth_mm"])

    # Feed-direction diagnostics over every cutting segment (roughing theta
    # passes and finishing cuts). Link moves, the tilt-check sweep and rapids
    # are not cuts.
    broadside_length = 0.0
    cutting_length = 0.0
    first_offending: int | None = None
    open_run: dict[str, Any] | None = None

    def close_broadside_run() -> None:
        nonlocal open_run
        if open_run is None:
            return
        event = {
            key: value for key, value in open_run.items() if not key.startswith("_")
        }
        log.add_run(event["code"], event, weight=float(event["length_mm"]))
        open_run = None

    feed = _local_reporter(phase_sink("feed_class"), "Feed check")
    feed(0.0)
    feed_total = max(1, len(frames) - 1)
    feed_stride = max(1, feed_total // 20)

    for index in range(1, len(frames)):
        if index < feed_total and index % feed_stride == 0:
            feed(0.5 * (index / feed_total))
        current = frames[index]
        if current["is_rapid"] or current["stage"] not in ("roughing", "finishing"):
            close_broadside_run()
            continue
        previous = frames[index - 1]
        direction = np.asarray(current["tip_xyz_wax"]) - np.asarray(
            previous["tip_xyz_wax"]
        )
        length = float(np.linalg.norm(direction))
        if length <= 1e-12:
            close_broadside_run()
            continue
        pose = tool_model.tool_pose(
            current["tip_xyz_wax"], current["theta_s"], current["phi"], cfg
        )
        kind = tool_model.feed_class(direction, pose, cfg)
        cutting_length += length
        if kind != "broadside":
            close_broadside_run()
            continue
        broadside_length += length
        if first_offending is None:
            first_offending = index
        if (
            open_run is not None
            and open_run["_last_frame"] == index - 1
            and open_run["stage"] == current["stage"]
        ):
            open_run["frame_range"][1] = index
            open_run["length_mm"] = round(open_run["length_mm"] + length, 4)
            if length > open_run["_worst_length"]:
                open_run["_worst_length"] = length
                open_run["joints"] = _joints_of(current)
                open_run["pose"] = _pose_of(current)
        else:
            close_broadside_run()
            open_run = {
                "code": "BLADE_BROADSIDE_FEED",
                "frame_range": [index, index],
                "stage": current["stage"],
                "length_mm": round(length, 4),
                "joints": _joints_of(current),
                "pose": _pose_of(current),
                "_last_frame": index,
                "_worst_length": length,
            }
        open_run["_last_frame"] = index
    close_broadside_run()
    audit_hit = sdf_audit.audit_trajectory(
        frames,
        cfg,
        on_progress=lambda frac, _msg: feed(0.5 + 0.5 * frac),
    )
    if audit_hit is not None:
        pose = audit_hit["pose"]
        collector.add(
            audit_hit["code"],
            "error",
            (
                f"Volumetric SDF collision at frame {audit_hit['frame']} "
                f"({audit_hit['body']}) · {audit_hit['stage']} · "
                f"r {pose['r']:.2f} θ {pose['theta']:.2f} "
                f"h {pose['h']:.2f} φ {pose['phi']:.2f} · "
                f"sdf {audit_hit['sdf_mm']:.2f}"
            ),
            value=audit_hit["sdf_mm"],
            frame=audit_hit["frame"],
            context={
                "body": audit_hit["body"],
                "stage": audit_hit["stage"],
                "pose": pose,
            },
        )
        log.add_run(
            audit_hit["code"],
            {
                "code": audit_hit["code"],
                "body": audit_hit["body"],
                "frame_range": [audit_hit["frame"], audit_hit["frame"]],
                "frames": 1,
                "worst_frame": audit_hit["frame"],
                "worst_sdf_mm": audit_hit["sdf_mm"],
                "stage": audit_hit["stage"],
                "pose": pose,
            },
            weight=abs(float(audit_hit["sdf_mm"])),
        )
    feed(1.0)
    if broadside_length > 0.0 and cutting_length > 0.0:
        fraction = broadside_length / cutting_length
        collector.add(
            "BLADE_BROADSIDE_FEED",
            "warning",
            (
                f"{100.0 * fraction:.2f}% of cutting path length feeds the 6 mm "
                f"blade face broadside; first offending frame {first_offending}"
            ),
            value=100.0 * fraction,
            frame=first_offending,
        )

    rough_count = sum(1 for stage in stages if stage == "roughing")
    finish_count = sum(1 for stage in stages if stage == "finishing")
    collision_log = _collision_log_header(log, preset, len(frames))
    return ToolpathResult(
        frames=frames,
        diagnostics=collector.as_list(),
        preset=preset,
        roughing_frames=rough_count,
        finishing_frames=finish_count,
        unreachable_percent=unreachable_percent,
        rapid_frames=sum(1 for flag in rapid_flags if flag),
        collision_events=collision_log["events"],
        collision_log=collision_log,
    )

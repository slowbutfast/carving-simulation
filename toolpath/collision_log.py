"""Structured collision event log and the soft-limit post-pass."""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np

import kinematics


# ---------------------------------------------------------------------------
# Structured collision event log
# ---------------------------------------------------------------------------

#: Default cap on the runs kept per collision code (runs, not frames).
MAX_EVENTS_PER_CODE = 200


class CollisionEventLog:
    """Structured collision runs, capped per code by the deepest/worst runs.

    ``DiagnosticCollector`` in ``kinematics.py`` deliberately stays as it is: it
    deduplicates by ``code:axis`` and keeps a count, which is exactly what the
    summary panel needs but throws away the frame ranges and joint geometry a
    toolpath debugger needs.  This log keeps one entry per *run* instead, and
    when a code overflows ``max_events_per_code`` it drops the shallowest runs
    so the surviving sample is the worst of the path.
    """

    def __init__(self, max_events_per_code: int = MAX_EVENTS_PER_CODE) -> None:
        self.max_events_per_code = max(1, int(max_events_per_code))
        self._runs: dict[str, list[tuple[float, int, dict[str, Any]]]] = {}
        self._order = 0

    def add_run(
        self, code: str, event: dict[str, Any], *, weight: float
    ) -> dict[str, Any]:
        """Record one run; ``weight`` decides what survives an overflow."""

        bucket = self._runs.setdefault(code, [])
        bucket.append((float(weight), self._order, event))
        self._order += 1
        return event

    def as_dict(self) -> dict[str, Any]:
        events: list[dict[str, Any]] = []
        codes: dict[str, dict[str, Any]] = {}
        for code, bucket in self._runs.items():
            ranked = sorted(bucket, key=lambda item: (-item[0], item[1]))
            kept = sorted(
                ranked[: self.max_events_per_code], key=lambda item: item[1]
            )
            codes[code] = {
                "runs": len(kept),
                "truncated": len(kept) < len(ranked),
                "dropped": len(ranked) - len(kept),
            }
            events.extend(item[2] for item in kept)
        events.sort(
            key=lambda event: (
                (event.get("frame_range") or [0, 0])[0],
                str(event.get("code")),
            )
        )
        return {
            "max_events_per_code": self.max_events_per_code,
            "codes": codes,
            "events": events,
        }


def _joints_of(frame: Mapping[str, Any]) -> dict[str, float]:
    """Machine joints of a frame, in the units a debugger reads them in."""

    return {
        "r_mm": round(float(frame["r"]), 4),
        "theta_deg": round(math.degrees(float(frame["theta"])), 4),
        "h_mm": round(float(frame["h"]), 4),
        "phi_deg": round(math.degrees(float(frame["phi"])), 4),
    }


def _pose_of(frame: Mapping[str, Any]) -> dict[str, list[float]]:
    """Wax-frame tool pose of a frame."""

    return {
        "tip_xyz_wax": [round(float(v), 5) for v in frame["tip_xyz_wax"]],
        "tool_axis_wax": [round(float(v), 6) for v in frame["tool_axis_wax"]],
    }


def _max_events_per_code(config: Mapping[str, Any]) -> int:
    """``logging.max_events_per_code`` from the configuration, with a default."""

    logging_cfg = config.get("logging") or {}
    try:
        return int(logging_cfg.get("max_events_per_code", MAX_EVENTS_PER_CODE))
    except (TypeError, ValueError):
        return MAX_EVENTS_PER_CODE


def _collision_log_header(
    log: CollisionEventLog,
    preset: str,
    frames: int,
    target_placement: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """The toolpath's collision log payload (the HTTP envelope is the server's)."""

    payload = log.as_dict()
    payload.update({"preset": preset, "frames": int(frames)})
    if target_placement is not None:
        payload["target_placement"] = dict(target_placement)
    return payload


def _unreachable_event(
    samples: Sequence[Mapping[str, float]],
    config: Mapping[str, Any],
    percent: float,
) -> dict[str, Any]:
    """Summary of the surface points no wrist pitch can reach."""

    def span(key: str) -> list[float] | None:
        if not samples:
            return None
        values = [float(sample[key]) for sample in samples]
        return [round(min(values), 4), round(max(values), 4)]

    limits = config["limits"]["phi_limits_deg"]
    return {
        "code": "UNREACHABLE_UNDERCUT_AREA",
        "frame_range": None,
        "count": len(samples),
        "percent": round(float(percent), 4),
        "z_range_mm": span("z_mm"),
        "theta_deg_range": span("theta_deg"),
        "required_phi_deg_range": span("required_phi_deg"),
        "phi_limits_deg": [float(limits[0]), float(limits[1])],
    }


def _degrees_wrapped(radians: np.ndarray) -> np.ndarray:
    """Radians -> degrees wrapped into ``[-180, 180)`` like ``validate_joints``."""

    degrees = np.degrees(radians)
    return np.mod(degrees + 180.0, 360.0) - 180.0


#: Limited axes in reporting order, with the ``config["limits"]`` key of each.
_AXIS_LIMITS = (
    ("r", "r_limits_mm"),
    ("h", "h_limits_mm"),
    ("phi", "phi_limits_deg"),
    ("theta", "theta_limits_deg"),
)


def _limit_columns(items: Sequence[Mapping[str, Any]]) -> dict[str, np.ndarray]:
    """One float column per limited axis, in the unit its limit uses."""

    count = len(items)
    return {
        "r": np.fromiter((float(item["r"]) for item in items), np.float64, count),
        "h": np.fromiter((float(item["h"]) for item in items), np.float64, count),
        "phi": np.degrees(
            np.fromiter((float(item["phi"]) for item in items), np.float64, count)
        ),
        "theta": _degrees_wrapped(
            np.fromiter((float(item["theta"]) for item in items), np.float64, count)
        ),
    }


def _group_keys(labels: Sequence[Any] | None) -> np.ndarray | None:
    """Integer keys that split a run wherever its stage (or any label) changes."""

    if labels is None:
        return None
    keys: dict[Any, int] = {}
    values = np.empty(len(labels), dtype=np.int64)
    for index, label in enumerate(labels):
        key = keys.get(label)
        if key is None:
            key = len(keys)
            keys[label] = key
        values[index] = key
    return values


def _split_on_key(
    start: int, stop: int, keys: np.ndarray | None
) -> list[tuple[int, int]]:
    """Cut one ``[start, stop)`` violation range at each key change."""

    if keys is None or stop - start <= 1:
        return [(start, stop)]
    segment = keys[start:stop]
    breaks = (np.flatnonzero(segment[1:] != segment[:-1]) + start + 1).tolist()
    bounds = [start, *breaks, stop]
    return list(zip(bounds[:-1], bounds[1:]))


def _violation_runs(
    columns: Mapping[str, np.ndarray],
    limits: Mapping[str, Any],
    keys: np.ndarray | None = None,
):
    """Yield one tuple per maximal violation run, side by side.

    Each tuple is ``(axis, side, low, high, bound, start, stop, exceed)`` where
    ``side`` is the violated bound (``"low"``/``"high"``), ``start``/``stop`` are
    the half-open index range, and ``exceed`` is the overshoot column so the
    caller can pick the worst member.  Runs are split where ``keys`` changes.
    """

    for axis, limit_key in _AXIS_LIMITS:
        bounds = limits.get(limit_key)
        if bounds is None:
            continue
        low, high = (float(value) for value in bounds)
        column = columns[axis]
        for side, bound, exceed in (
            ("low", low, low - column),
            ("high", high, column - high),
        ):
            mask = exceed > 1e-9
            if not bool(mask.any()):
                continue
            padded = np.concatenate(([False], mask, [False]))
            edges = np.flatnonzero(padded[1:] != padded[:-1])
            for run_start, run_stop in zip(edges[::2], edges[1::2]):
                for start, stop in _split_on_key(
                    int(run_start), int(run_stop), keys
                ):
                    yield axis, side, low, high, bound, start, stop, exceed


def soft_limit_runs(
    frames: Sequence[Mapping[str, Any]], config: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """``SOFT_LIMIT_EXCEEDED`` runs over emitted frames (success path).

    ``kinematics.build_trajectory`` only validates the joints it builds, and
    ``DiagnosticCollector`` collapses repeats into one ``code:axis`` entry.  This
    post-pass re-checks every emitted frame against the same limits with numpy
    masks and groups contiguous offending frames, so the log carries the exact
    frame ranges for an agent to replay.
    """

    if len(frames) == 0:
        return []
    columns = _limit_columns(frames)
    keys = _group_keys([frame.get("stage") for frame in frames])
    events: list[dict[str, Any]] = []
    for axis, side, low, high, _bound, start, stop, exceed in _violation_runs(
        columns, config["limits"], keys
    ):
        window = exceed[start:stop]
        worst = start + int(np.argmax(window))
        frame = frames[worst]
        event: dict[str, Any] = {
            "code": "SOFT_LIMIT_EXCEEDED",
            "axis": axis,
            "side": side,
            "frame_range": [start, stop - 1],
            "value": round(float(window.max()), 4),
            "limit": [low, high],
            "joints": _joints_of(frame),
        }
        stage = frame.get("stage")
        if stage is not None:
            event["stage"] = str(stage)
        events.append(event)
    return events


def soft_limit_joint_runs(
    joints: Sequence[Mapping[str, Any]],
    stages: Sequence[str],
    config: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """``SOFT_LIMIT_EXCEEDED`` runs over the pre-resample joints (error path).

    On a generation error no frames exist, so ``soft_limit_runs`` has nothing to
    look at.  This pass re-validates the joint list the generators built and
    reports contiguous runs by ``(axis, stage, side)``, with the worst run
    member's pose and wax-frame position, so a rerun names the failure exactly.
    """

    count = len(joints)
    if count == 0:
        return []
    columns = _limit_columns(joints)
    keys = _group_keys(stages)
    events: list[dict[str, Any]] = []
    for axis, side, low, high, bound, start, stop, exceed in _violation_runs(
        columns, config["limits"], keys
    ):
        window = exceed[start:stop]
        worst = start + int(np.argmax(window))
        joint = joints[worst]
        fk = kinematics.forward_kinematics(
            float(joint["r"]),
            float(joint["theta"]),
            float(joint["h"]),
            float(joint["phi"]),
            config,
        )
        events.append(
            {
                "code": "SOFT_LIMIT_EXCEEDED",
                "axis": axis,
                "stage": str(stages[worst]),
                "side": side,
                "frame_range": None,
                "joint_range": [start, stop - 1],
                "joint_index": worst,
                "bound": bound,
                "limits": [low, high],
                "value": round(float(columns[axis][worst]), 4),
                "overshoot": round(float(window.max()), 4),
                "joints": _joints_of(joint),
                "wax": {
                    "r_s_mm": round(float(fk.r_s), 4),
                    "z_s_mm": round(float(fk.z_s), 4),
                },
            }
        )
    return events

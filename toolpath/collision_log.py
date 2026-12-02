"""Structured collision event log and the soft-limit post-pass."""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np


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
    log: CollisionEventLog, preset: str, frames: int
) -> dict[str, Any]:
    """The toolpath's collision log payload (the HTTP envelope is the server's)."""

    payload = log.as_dict()
    payload.update({"preset": preset, "frames": int(frames)})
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


def soft_limit_runs(
    frames: Sequence[Mapping[str, Any]], config: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """``SOFT_LIMIT_EXCEEDED`` runs, from one vectorised pass over all frames.

    ``kinematics.build_trajectory`` only validates the joints it builds, and
    ``DiagnosticCollector`` collapses repeats into one ``code:axis`` entry.  This
    post-pass re-checks every emitted frame against the same limits with numpy
    masks and groups contiguous offending frames, so the log carries the exact
    frame ranges for an agent to replay.
    """

    count = len(frames)
    if count == 0:
        return []
    values = {
        "r": np.fromiter((float(f["r"]) for f in frames), np.float64, count),
        "h": np.fromiter((float(f["h"]) for f in frames), np.float64, count),
        "phi": np.degrees(
            np.fromiter((float(f["phi"]) for f in frames), np.float64, count)
        ),
        "theta": _degrees_wrapped(
            np.fromiter((float(f["theta"]) for f in frames), np.float64, count)
        ),
    }
    limits = config["limits"]
    checks = (
        ("r", values["r"], limits["r_limits_mm"]),
        ("h", values["h"], limits["h_limits_mm"]),
        ("phi", values["phi"], limits["phi_limits_deg"]),
        ("theta", values["theta"], limits.get("theta_limits_deg")),
    )
    events: list[dict[str, Any]] = []
    for axis, column, bounds in checks:
        if bounds is None:
            continue
        low, high = (float(v) for v in bounds)
        exceed = np.maximum(low - column, column - high)
        mask = exceed > 1e-9
        if not bool(mask.any()):
            continue
        padded = np.concatenate(([False], mask, [False]))
        edges = np.flatnonzero(padded[1:] != padded[:-1])
        for start, stop in zip(edges[::2], edges[1::2]):
            window = exceed[int(start) : int(stop)]
            worst = int(start) + int(np.argmax(window))
            frame = frames[worst]
            event: dict[str, Any] = {
                "code": "SOFT_LIMIT_EXCEEDED",
                "axis": axis,
                "frame_range": [int(start), int(stop) - 1],
                "value": round(float(window.max()), 4),
                "limit": [low, high],
                "joints": _joints_of(frame),
            }
            stage = frame.get("stage")
            if stage is not None:
                event["stage"] = str(stage)
            events.append(event)
    return events

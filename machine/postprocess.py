"""Turn a float64 joint-space trajectory into a G93 G-code program.

The program never moves diagonally from home: it raises X/Y at the home height,
then lowers Z to ``frames[0]``. Every later frame becomes one line — ``G0`` for a
rapid, ``G1`` with ``F = 60 / dt`` for a cut, ``G4`` for a held frame with no
axis change (so a ``G1`` is never emitted without axis words, GRBL ``error:26``).

The input is the frame list ``kinematics.build_trajectory`` returns, serialised
by ``scripts/export_frames.py``. A server ``/result`` payload (with ``columns``)
is refused: its ``t`` is float32, which loses the per-frame ``dt`` precision that
inverse-time feed depends on.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

SERVO_SETTLE_S = 0.2
WORD_EPSILON = 0.0005
PHI_EPSILON = 1e-9

RAD2DEG = 180.0 / math.pi


class PostprocessError(ValueError):
    """The trajectory cannot be turned into a program, or the payload is wrong."""


@dataclass
class PostResult:
    lines: list[str]
    line_to_frame: dict[int, int]
    planned_seconds: float


def _value(leaf: Any) -> Any:
    return leaf["value"] if isinstance(leaf, Mapping) else leaf


def _neutral(config: Mapping[str, Any], calibration: Mapping[str, Any] | None) -> float:
    servo = config["machine"]["servo"]
    value = servo.get("neutral_s")
    if calibration:
        if "servo_neutral_s" in calibration:
            value = calibration["servo_neutral_s"]
        elif isinstance(calibration.get("servo"), Mapping):
            value = calibration["servo"].get("neutral_s", value)
    if value is None:
        raise PostprocessError(
            "machine.servo.neutral_s is null; run machine.calibrate before post-processing"
        )
    return float(value)


def _z_s(frame: Mapping[str, Any], config: Mapping[str, Any]) -> float:
    if "z_s" in frame:
        return float(frame["z_s"])
    phi = float(frame["phi"])
    pivot = float(config["pivot_to_tip_mm"])
    arm_z = float(config["arm_to_pivot_z_mm"])
    return float(frame["h"]) - pivot * math.cos(phi) - arm_z


def _check_limits(frame: Mapping[str, Any], index: int, config: Mapping[str, Any]) -> None:
    limits = config["limits"]
    r_lo, r_hi = (float(v) for v in limits["r_limits_mm"])
    h_lo, h_hi = (float(v) for v in limits["h_limits_mm"])
    r = float(frame["r"])
    h = float(frame["h"])
    theta_deg = float(frame["theta"]) * RAD2DEG
    t_lo, t_hi = (float(v) for v in limits["theta_limits_deg"])
    if not (r_lo - 1e-9 <= r <= r_hi + 1e-9):
        raise PostprocessError(
            f"frame {index}: joint r={r:.3f} mm is outside [{r_lo}, {r_hi}] mm"
        )
    if not (h_lo - 1e-9 <= h <= h_hi + 1e-9):
        raise PostprocessError(
            f"frame {index}: joint h={h:.3f} mm is outside [{h_lo}, {h_hi}] mm"
        )
    if not (t_lo - 1e-9 <= theta_deg <= t_hi + 1e-9):
        raise PostprocessError(
            f"frame {index}: joint theta={theta_deg:.3f} deg is outside "
            f"[{t_lo}, {t_hi}] deg"
        )


def _rapid_seconds(
    previous: Mapping[str, Any], current: Mapping[str, Any], config: Mapping[str, Any]
) -> float:
    v_max = config["v_max"]
    dr = float(current["r"]) - float(previous["r"])
    dtheta = float(current["theta"]) - float(previous["theta"])
    dh = float(current["h"]) - float(previous["h"])
    return max(
        abs(dr) / float(v_max["r_mm_s"]) if float(v_max["r_mm_s"]) else 0.0,
        abs(dtheta) / float(v_max["theta_rad_s"]) if float(v_max["theta_rad_s"]) else 0.0,
        abs(dh) / float(v_max["h_mm_s"]) if float(v_max["h_mm_s"]) else 0.0,
    )


def _axis_words(last: dict[str, float], current: Mapping[str, Any]) -> list[str]:
    """Words that move from the position last written, updating it in place."""

    words: list[str] = []
    r = float(current["r"])
    r_word = f"{r:.3f}"
    if abs(r - last["X"]) >= WORD_EPSILON:
        words.append(f"X{r_word}")
        last["X"] = float(r_word)
    theta_deg = float(current["theta"]) * RAD2DEG
    theta_word = f"{theta_deg:.3f}"
    if abs(theta_deg - last["Y"]) >= WORD_EPSILON:
        words.append(f"Y{theta_word}")
        last["Y"] = float(theta_word)
    h = float(current["h"])
    h_word = f"{h:.3f}"
    if abs(h - last["Z"]) >= WORD_EPSILON:
        words.append(f"Z{h_word}")
        last["Z"] = float(h_word)
    return words


def _format_neutral(neutral: float) -> str:
    if float(neutral).is_integer():
        return str(int(neutral))
    return f"{neutral:.3f}"


def postprocess(
    frames: Sequence[Mapping[str, Any]],
    config: Mapping[str, Any],
    calibration: Mapping[str, Any] | None = None,
) -> PostResult:
    """Build the program and the line -> source-frame map."""

    if not frames:
        raise PostprocessError("the trajectory is empty")

    neutral = _neutral(config, calibration)
    stock_height = float(config["stock"]["H_stock_mm"])
    first_z = _z_s(frames[0], config)
    if first_z < stock_height:
        raise PostprocessError(
            f"frame 0: z_s={first_z:.3f} mm is below the stock top "
            f"({stock_height:.3f} mm); the approach is a rapid"
        )

    for index, frame in enumerate(frames):
        if abs(float(frame["phi"])) > PHI_EPSILON:
            raise PostprocessError(
                f"frame {index}: phi={float(frame['phi']):.6f} is non-zero; "
                "tilt is not supported until nostril-tilt"
            )
        _check_limits(frame, index, config)

    lines: list[str] = ["G21 G90 G93 G54", f"M3 S{_format_neutral(neutral)}", f"G4 P{SERVO_SETTLE_S:.3f}"]
    line_to_frame: dict[int, int] = {}
    planned = 0.0

    first = frames[0]
    last = {
        "X": float(f"{float(first['r']):.3f}"),
        "Y": float(f"{float(first['theta']) * RAD2DEG:.3f}"),
        "Z": float(f"{float(first['h']):.3f}"),
    }
    lines.append(f"G0 X{last['X']:.3f} Y{last['Y']:.3f}")
    line_to_frame[len(lines)] = 0
    lines.append(f"G0 Z{last['Z']:.3f}")
    line_to_frame[len(lines)] = 0

    for index in range(1, len(frames)):
        previous = frames[index - 1]
        current = frames[index]
        dt = float(current["t"]) - float(previous["t"])
        words = _axis_words(last, current)
        is_rapid = bool(current.get("is_rapid", False))
        if is_rapid:
            if not words:
                continue  # a rapid with no change is dropped
            lines.append("G0 " + " ".join(words))
            line_to_frame[len(lines)] = index
            planned += _rapid_seconds(previous, current, config)
        elif words:
            if dt <= 0.0:
                raise PostprocessError(
                    f"frame {index}: a G1 segment has dt={dt:.6g} (must be positive)"
                )
            lines.append("G1 " + " ".join(words) + f" F{60.0 / dt:.6f}")
            line_to_frame[len(lines)] = index
            planned += dt
        elif dt > 0.0:
            lines.append(f"G4 P{dt:.3f}")
            line_to_frame[len(lines)] = index
            planned += dt
        # otherwise: a non-rapid frame with no change and dt <= 0 is dropped.

    lines.extend(["M5", "G94", "M2"])
    return PostResult(lines, line_to_frame, planned)


def _frames_from_payload(payload: Any) -> list[Mapping[str, Any]]:
    if isinstance(payload, Mapping):
        if "columns" in payload:
            raise PostprocessError(
                "refusing the server /result payload: its t column is float32, "
                "which loses per-frame dt precision for G93; use "
                "scripts/export_frames.py to write float64 frames"
            )
        if "frames" in payload:
            payload = payload["frames"]
        else:
            raise PostprocessError(
                "frames JSON must be a list, or an object with a 'frames' list"
            )
    if not isinstance(payload, list):
        raise PostprocessError("frames JSON must be a list of frame objects")
    return payload


def _cli(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Post-process float64 frames to G93 G-code.")
    parser.add_argument("frames")
    parser.add_argument("-o", "--out", required=True)
    parser.add_argument("--config", default=None)
    parser.add_argument("--calibration", default=None)
    args = parser.parse_args(argv)

    try:
        payload = json.loads(Path(args.frames).read_text(encoding="utf-8"))
        frames = _frames_from_payload(payload)
        import machine_config

        config = (
            machine_config.load_config(args.config)
            if args.config
            else machine_config.load_config()
        )
        calibration = None
        if args.calibration:
            calibration = json.loads(Path(args.calibration).read_text(encoding="utf-8"))
        result = postprocess(frames, config, calibration=calibration)
    except (PostprocessError, OSError, ValueError) as exc:
        print(f"machine.postprocess: {exc}", file=sys.stderr)
        return 2

    Path(args.out).write_text("\n".join(result.lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())

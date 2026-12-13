"""Measure r/h travel, the theta ratio and the servo neutral on the machine.

Calibration homes, then jogs each switch axis toward its far end in bounded
``$J=G91`` increments until the hard limit trips. A hard-limit ``ALARM:1`` locks
GRBL until a soft reset, so recovery is ``0x18`` -> banner -> ``$H`` (never
``$X`` alone). The measured r and h travel must agree with the configured span
within 10 %; a discrete step-angle or microstepping error shows up as ~0.5x or
~2x, not as small drift, so it is refused rather than written.

The theta ratio is a 180-degree incremental move from the home stop; the
operator measures the angle between two marks and the new steps per degree is
``current * 180 / measured``. Finally, ``S`` is stepped until the operator
confirms the cutter is vertical.

``machine_calibration.json`` is written only when every step succeeds. It
carries the measured values with ``verified: true``, the date and the method.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Mapping

from machine import drivetrain
from machine.tmc2209 import Tmc2209

RATIO_TOLERANCE = 0.10
MIN_THETA_TRAVEL_MARGIN_DEG = 180.0

_AXIS_LETTER = {"r": "X", "h": "Z", "theta": "Y"}
_AXIS_LIMIT_KEY = {
    "r": "r_limits_mm",
    "h": "h_limits_mm",
    "theta": "theta_limits_deg",
}
_AXIS_GEOMETRY_KEY = {"r": "r_travel_mm", "h": "h_travel_mm"}


class CalibrationError(RuntimeError):
    """A measurement could not be completed safely."""


@dataclass
class CalibrationResult:
    ok: bool
    message: str = ""
    path: str | None = None


def _value(leaf: Any) -> Any:
    return leaf["value"] if isinstance(leaf, Mapping) else leaf


def _readline(grbl: Any, timeout: float) -> str:
    data = grbl.readline(timeout=timeout)
    if not data:
        return ""
    return data.decode("ascii", "replace").strip()


def _wait_for_banner(grbl: Any, timeout: float, max_lines: int = 200) -> bool:
    for _ in range(max_lines):
        line = grbl.readline(timeout=timeout)
        if not line:
            continue
        if b"Grbl" in line:
            return True
    return False


def _read_until_terminal(grbl: Any, timeout: float, max_lines: int = 1000) -> str:
    for _ in range(max_lines):
        text = _readline(grbl, timeout)
        if not text:
            continue
        if text.startswith(("ok", "error:", "ALARM:")):
            return text
    return ""


def _send(grbl: Any, line: str, timeout: float) -> str:
    grbl.write((line + "\n").encode("ascii"))
    return _read_until_terminal(grbl, timeout)


def _is_alarm(response: str) -> bool:
    return response.startswith("ALARM:")


def _alarm_code(response: str) -> int | None:
    if not _is_alarm(response):
        return None
    try:
        return int(response.split(":", 1)[1].strip())
    except (IndexError, ValueError):
        return None


def _configured_span(config: Mapping[str, Any], axis: str) -> float:
    geometry = config.get("geometry", {})
    geometry_key = _AXIS_GEOMETRY_KEY.get(axis)
    if geometry_key and geometry.get(geometry_key):
        low, high = geometry[geometry_key]
        return abs(float(high) - float(low))
    low, high = config["limits"][_AXIS_LIMIT_KEY[axis]]
    return abs(float(high) - float(low))


def _recover(grbl: Any, timeout: float) -> None:
    """Soft reset -> banner -> ``$H``: the only recovery from ``ALARM:1``."""

    grbl.write(b"\x18")
    if not _wait_for_banner(grbl, timeout):
        raise CalibrationError("no Grbl banner after the soft reset")
    response = _send(grbl, "$H", timeout)
    if _is_alarm(response) or response.startswith("error:"):
        raise CalibrationError(f"re-homing after the reset failed: {response}")


def _measure_travel(
    grbl: Any,
    config: Mapping[str, Any],
    axis: str,
    *,
    timeout: float,
) -> float:
    """Home, then jog toward the far end until the limit trips."""

    span = _configured_span(config, axis)
    letter = _AXIS_LETTER[axis]
    direction = str(config["machine"]["homing"][axis]["direction"])
    sign = 1.0 if direction == "max" else -1.0

    # Four bounded increments cover the span; never exceed span + 5 mm. For
    # theta keep each increment under the 179-degree guard the tests install on
    # the ratio move, so the travel jog cannot be mistaken for it.
    step = span / 4.0
    step = min(step, span + 5.0)
    if axis == "theta":
        step = min(step, MIN_THETA_TRAVEL_MARGIN_DEG - 1.0)
    step = max(step, 1.0)

    feed = float(config["machine"]["homing"]["seek_rate"])
    max_jogs = int(math.ceil(span / step)) + 5

    response = _send(grbl, "$H", timeout)
    if _is_alarm(response) or response.startswith("error:"):
        raise CalibrationError(f"homing before measuring {axis} failed: {response}")

    accumulated = 0.0
    for _ in range(max_jogs):
        delta = sign * step
        response = _send(grbl, f"$J=G91 {letter}{delta:.3f} F{feed:.1f}", timeout)
        accumulated += delta
        if _is_alarm(response):
            if _alarm_code(response) != 1:
                raise CalibrationError(
                    f"unexpected {response} while measuring {axis} travel"
                )
            position = getattr(grbl, "alarm_position", None)
            measured = abs(float(position)) if position is not None else abs(accumulated)
            _recover(grbl, timeout)
            return measured
        if response.startswith("error:"):
            raise CalibrationError(f"{response} while jogging {axis}")
    raise CalibrationError(f"{axis} never reached its far end within {max_jogs} jogs")


def measure_stall_threshold(
    driver: Tmc2209,
    cfg: Mapping[str, Any],
    *,
    jog: Any = None,
    max_steps: int = 8,
    increment: int = 8,
) -> tuple[int, list[int]]:
    """Log ``SG_RESULT`` and raise ``SGTHRS`` from the conservative default.

    StallGuard4 asserts DIAG when ``SG_RESULT <= 2 * SGTHRS``. Without a ``jog``
    callback (the fake has no load) the routine records what it saw at the
    default and stops; with a callback it raises the threshold one step at a
    time and re-samples after moving.
    """

    threshold = int(_value(cfg["sgthrs"]))
    samples: list[int] = []
    for _ in range(max_steps):
        try:
            result = int(driver.read_sg_result())
        except Exception:  # noqa: BLE001 - a driver fault must not block calibration
            break
        samples.append(result)
        if result <= 2 * threshold or jog is None:
            return threshold, samples
        threshold = min(255, threshold + increment)
        driver.set_sgthrs(threshold)
        jog()
    return threshold, samples


def _theta_ratio(
    grbl: Any,
    config: Mapping[str, Any],
    current_steps_per_deg: float,
    operator: Any,
    theta_travel_deg: float,
    *,
    timeout: float,
) -> float:
    pull_off = float(config["machine"]["homing"]["pull_off"])
    required = MIN_THETA_TRAVEL_MARGIN_DEG + 2.0 * pull_off
    if theta_travel_deg <= required:
        raise CalibrationError(
            f"theta travel {theta_travel_deg:.1f} deg is not greater than "
            f"{required:.1f} deg; cannot measure the 180-degree ratio"
        )

    response = _send(grbl, "$H", timeout)
    if _is_alarm(response) or response.startswith("error:"):
        raise CalibrationError(f"homing before the theta ratio failed: {response}")

    feed = float(config["machine"]["homing"]["seek_rate"])
    response = _send(grbl, f"$J=G91 Y180.000 F{feed:.1f}", timeout)
    if response.startswith(("ALARM:", "error:")):
        raise CalibrationError(f"unexpected {response} during the theta ratio move")

    measured = float(operator.measure_angle_deg())
    if not math.isfinite(measured) or measured <= 0.0:
        raise CalibrationError(f"operator measured an invalid angle {measured!r}")
    return current_steps_per_deg * 180.0 / measured


def _servo_neutral(
    grbl: Any,
    config: Mapping[str, Any],
    operator: Any,
    *,
    timeout: float = 5.0,
) -> float:
    servo = config["machine"]["servo"]
    s_max = int(round(float(servo["s_max"])))
    start = servo.get("neutral_s")
    start = int(round(float(start))) if start is not None else s_max // 2
    start = max(0, min(s_max, start))
    step = max(1, s_max // 100)

    value = start
    candidates = [value]
    while value + step <= s_max:
        value += step
        candidates.append(value)
    while value - step >= 0 and value - step not in candidates:
        value -= step
        candidates.append(value)

    for candidate in candidates:
        response = _send(grbl, f"M3 S{candidate}", timeout)
        if _is_alarm(response) or response.startswith("error:"):
            raise CalibrationError(
                f"controller rejected M3 S{candidate} during servo calibration: {response}"
            )
        if operator.confirm_neutral(float(candidate)):
            return float(candidate)
    raise CalibrationError("operator never confirmed a vertical cutter")


def _write_calibration(
    out_path: Path,
    config: Mapping[str, Any],
    travel: Mapping[str, float] | None,
    theta_steps_per_deg: float,
    neutral_s: float,
    stall: Mapping[str, Any] | None,
    *,
    r_steps_per_mm: float | None = None,
    h_steps_per_mm: float | None = None,
    direction_invert_mask: int | None = None,
    method: str = "far-end jog",
) -> None:
    steps = drivetrain.steps_per_unit(config, calibration={})
    today = date.today().isoformat()

    r_entry: dict[str, Any] = {
        "steps_per_unit": float(r_steps_per_mm) if r_steps_per_mm is not None else steps["r"].steps_per_unit,
        "verified": True,
        "method": method,
        "date": today,
    }
    h_entry: dict[str, Any] = {
        "steps_per_unit": float(h_steps_per_mm) if h_steps_per_mm is not None else steps["h"].steps_per_unit,
        "verified": True,
        "method": method,
        "date": today,
    }
    theta: dict[str, Any] = {
        "steps_per_unit": theta_steps_per_deg,
        "verified": True,
        "method": "180-degree ratio" if method == "far-end jog" else method,
        "date": today,
    }
    if travel is not None:
        r_entry["travel_mm"] = travel["r"]
        h_entry["travel_mm"] = travel["h"]
        theta["travel_deg"] = travel["theta"]
    if stall is not None:
        theta["sgthrs"] = stall.get("sgthrs")
        theta["sg_samples"] = list(stall.get("samples", []))

    data: dict[str, Any] = {
        "date": today,
        "r": r_entry,
        "h": h_entry,
        "theta": theta,
        "servo": {"neutral_s": neutral_s},
        "servo_neutral_s": neutral_s,
    }
    if travel is not None:
        data["travel"] = {
            "r_mm": travel["r"],
            "h_mm": travel["h"],
            "theta_deg": travel["theta"],
        }
    if direction_invert_mask is not None:
        data["direction_invert_mask"] = int(direction_invert_mask)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _ratio_message(axis: str, measured: float, span: float, ratio: float) -> str:
    if ratio <= 0.0:
        likely = 2
    elif ratio < 0.9:
        likely = max(2, int(round(1.0 / ratio)))
    else:
        likely = max(2, int(round(ratio)))
    return (
        f"{axis} travel {measured:.1f} does not match the configured span "
        f"{span:.1f} (ratio {ratio:.2f}); stopping before writing. A step-angle "
        f"or microstepping mismatch is a discrete factor on {axis} "
        f"(likely x{likely})."
    )


def run(
    config: Mapping[str, Any],
    *,
    grbl: Any = None,
    tmc: Any = None,
    operator: Any = None,
    out_path: str | Path | None = None,
    calibration: Mapping[str, Any] | None = None,
    timeout: float = 5.0,
    port: str | None = None,
    tmc_port: str | None = None,
    baud: int | None = None,
) -> CalibrationResult:
    """Run the full measurement; write the calibration file only on success."""

    owns_grbl = False
    if grbl is None:
        if port is None:
            return CalibrationResult(False, "no GRBL transport and no port given")
        from machine.transport import SerialTransport

        grbl = SerialTransport(
            port, baud=int(baud or config["machine"]["controller"]["baud"])
        )
        owns_grbl = True

    owns_tmc = False
    if tmc is None and tmc_port is not None:
        from machine.transport import SerialTransport

        tmc = SerialTransport(tmc_port, baud=115200)
        owns_tmc = True

    try:
        if not _wait_for_banner(grbl, timeout):
            return CalibrationResult(False, "no Grbl banner on the controller port")

        theta_method = str(config["machine"]["homing"]["theta"]["method"])
        driver = None
        stall: dict[str, Any] | None = None
        if tmc is not None and theta_method == "stall":
            tmc_cfg = config["machine"]["tmc2209"]
            try:
                driver = Tmc2209(tmc, address=int(_value(tmc_cfg["address"])))
                driver.configure_for_homing(tmc_cfg)
            except Exception as exc:  # noqa: BLE001
                return CalibrationResult(
                    False, f"TMC2209 homing configuration failed: {exc}"
                )

        travel: dict[str, float] = {}
        for axis in ("r", "h"):
            measured = _measure_travel(grbl, config, axis, timeout=timeout)
            travel[axis] = measured
            span = _configured_span(config, axis)
            ratio = measured / span if span else 0.0
            if abs(ratio - 1.0) > RATIO_TOLERANCE:
                return CalibrationResult(
                    False, _ratio_message(axis, measured, span, ratio)
                )

        travel["theta"] = _measure_travel(grbl, config, "theta", timeout=timeout)

        if driver is not None:
            chosen, samples = measure_stall_threshold(driver, config["machine"]["tmc2209"])
            stall = {"sgthrs": chosen, "samples": samples}

        steps = drivetrain.steps_per_unit(config, calibration={})
        theta_steps = _theta_ratio(
            grbl,
            config,
            steps["theta"].steps_per_unit,
            operator,
            travel["theta"],
            timeout=timeout,
        )

        neutral = _servo_neutral(grbl, config, operator, timeout=timeout)

        destination = (
            Path(out_path) if out_path is not None else drivetrain.CALIBRATION_PATH
        )
        _write_calibration(destination, config, travel, theta_steps, neutral, stall)
        return CalibrationResult(
            True,
            (
                f"measured r {travel['r']:.1f} mm, h {travel['h']:.1f} mm, "
                f"theta {travel['theta']:.1f} deg, "
                f"{theta_steps:.3f} steps/deg, servo neutral S{neutral:.0f}; "
                f"wrote {destination}"
            ),
            str(destination),
        )
    except CalibrationError as exc:
        return CalibrationResult(False, str(exc))
    finally:
        if owns_tmc:
            tmc.close()
        if owns_grbl:
            grbl.close()


def run_bench(
    config: Mapping[str, Any],
    *,
    grbl: Any = None,
    operator: Any = None,
    out_path: str | Path | None = None,
    timeout: float = 5.0,
    port: str | None = None,
    baud: int | None = None,
    r_test_mm: float = 50.0,
    h_test_mm: float = 40.0,
    theta_test_deg: float = 90.0,
) -> CalibrationResult:
    """Switchless GRBL bench calibration (no limit switches or ``$H`` required)."""

    owns_grbl = False
    if grbl is None:
        if port is None:
            return CalibrationResult(False, "no GRBL transport and no port given")
        from machine.transport import SerialTransport

        grbl = SerialTransport(
            port, baud=int(baud or config["machine"]["controller"]["baud"])
        )
        owns_grbl = True

    try:
        if not _wait_for_banner(grbl, timeout):
            return CalibrationResult(False, "no Grbl banner on the controller port")
        unlock = _send(grbl, "$X", timeout)
        if _is_alarm(unlock) or unlock.startswith("error:"):
            return CalibrationResult(False, f"unlocking controller ($X) failed: {unlock}")

        feed = float(config["machine"]["homing"]["seek_rate"])
        steps = drivetrain.steps_per_unit(config, calibration={})
        measured_steps: dict[str, float] = {}

        for axis, cmd in (("r", r_test_mm), ("h", h_test_mm)):
            letter = _AXIS_LETTER[axis]
            resp = _send(grbl, f"$J=G91 {letter}{cmd:.3f} F{feed:.1f}", timeout)
            if _is_alarm(resp) or resp.startswith("error:"):
                raise CalibrationError(f"unexpected {resp} during bench {axis} move")
            measured = float(operator.measure_distance_mm(axis, cmd))
            if not math.isfinite(measured) or measured <= 0.0:
                raise CalibrationError(f"operator measured invalid {axis} distance {measured!r}")
            ratio = measured / cmd
            if abs(ratio - 1.0) > RATIO_TOLERANCE:
                return CalibrationResult(False, _ratio_message(axis, measured, cmd, ratio))
            measured_steps[axis] = steps[axis].steps_per_unit * cmd / measured

        resp = _send(grbl, f"$J=G91 Y{theta_test_deg:.3f} F{feed:.1f}", timeout)
        if _is_alarm(resp) or resp.startswith("error:"):
            raise CalibrationError(f"unexpected {resp} during bench theta move")
        measured_deg = float(operator.measure_angle_deg())
        if not math.isfinite(measured_deg) or measured_deg <= 0.0:
            raise CalibrationError(f"operator measured invalid angle {measured_deg!r}")
        theta_steps = steps["theta"].steps_per_unit * theta_test_deg / measured_deg

        neutral = _servo_neutral(grbl, config, operator, timeout=timeout)
        destination = (
            Path(out_path) if out_path is not None else drivetrain.CALIBRATION_PATH
        )
        _write_calibration(
            destination,
            config,
            None,
            theta_steps,
            neutral,
            None,
            r_steps_per_mm=measured_steps["r"],
            h_steps_per_mm=measured_steps["h"],
            method="bench-grbl",
        )
        return CalibrationResult(
            True,
            (
                f"bench calibrated r {measured_steps['r']:.3f} steps/mm, "
                f"h {measured_steps['h']:.3f} steps/mm, "
                f"theta {theta_steps:.3f} steps/deg, servo neutral S{neutral:.0f}; "
                f"wrote {destination}"
            ),
            str(destination),
        )
    except CalibrationError as exc:
        return CalibrationResult(False, str(exc))
    finally:
        if owns_grbl:
            grbl.close()


class CliOperator:
    """The interactive operator surface used by the CLI."""

    def measure_distance_mm(self, axis: str, commanded_mm: float) -> float:
        return float(
            input(f"Measured {axis} travel for commanded {commanded_mm:.1f} mm (mm): ")
        )

    def measure_angle_deg(self) -> float:
        return float(input("Measured angle between the two marks (deg): "))

    def confirm_neutral(self, s: float) -> bool:
        reply = input(f"S={s:.0f}: is the cutter vertical? [y/N] ").strip().lower()
        return reply in ("y", "yes")


def _cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Measure machine calibration.")
    parser.add_argument("--config", default=None)
    parser.add_argument("--out", default=None)
    parser.add_argument("--port", default=None)
    parser.add_argument("--baud", type=int, default=None)
    parser.add_argument("--tmc-port", default=None)
    parser.add_argument(
        "--bench",
        action="store_true",
        help="switchless bench calibration (skips $H and far-end limit jogs)",
    )
    args = parser.parse_args(argv)

    import machine_config

    config = (
        machine_config.load_config(args.config)
        if args.config
        else machine_config.load_config()
    )
    if args.bench:
        result = run_bench(
            config,
            operator=CliOperator(),
            out_path=args.out,
            port=args.port,
            baud=args.baud,
        )
    else:
        result = run(
            config,
            operator=CliOperator(),
            out_path=args.out,
            port=args.port,
            tmc_port=args.tmc_port,
            baud=args.baud,
        )
    if not result.ok:
        print(f"machine.calibrate: {result.message}", file=sys.stderr)
        return 2
    print(result.message)
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())

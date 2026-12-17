"""Generate the GRBL ``$`` settings from the one machine configuration.

Pure generation: ``(config, calibration) -> [(n, value, source, verified)]``.
The step-rate feasibility gate refuses a ``v_max`` that would ask the Uno for
more steps per second than it can emit, naming the axis, the required rate and
the ceiling. ``render``/``write`` add the per-line source comment. The ``--apply``
CLI writes each setting to a transport and asks for confirmation; it is the only
place a sender is allowed to change controller settings.
"""

from __future__ import annotations

import argparse
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from machine import drivetrain

RAD2DEG = 180.0 / math.pi

AXIS_SETTINGS = {
    "r": ("X", 100, 110, 120, 130),
    "theta": ("Y", 101, 111, 121, 131),
    "h": ("Z", 102, 112, 122, 132),
}

_INT_KEYS = frozenset({3, 5, 20, 21, 22, 23, 26, 32})


class StepRateError(ValueError):
    """A ``v_max`` axis asks for more steps per second than the controller emits."""


@dataclass(frozen=True)
class Setting:
    n: int
    value: float
    source: str
    verified: bool


def _value(leaf: Any) -> Any:
    return leaf["value"] if isinstance(leaf, Mapping) else leaf


def _format_value(setting: Setting) -> str:
    if setting.n in _INT_KEYS:
        return str(int(round(setting.value)))
    return f"{setting.value:.3f}"


def _travel(config: Mapping[str, Any], calibration: Mapping[str, Any]) -> dict[str, tuple[float, str, bool]]:
    measured = calibration.get("travel") if isinstance(calibration, Mapping) else None
    measured = measured if isinstance(measured, Mapping) else {}
    geometry = config.get("geometry", {})
    result: dict[str, tuple[float, str, bool]] = {}
    for axis, geometry_key, calibration_key in (
        ("r", "r_travel_mm", "r_mm"),
        ("h", "h_travel_mm", "h_mm"),
    ):
        if calibration_key in measured:
            result[axis] = (
                float(measured[calibration_key]),
                "machine_calibration.json (measured)",
                True,
            )
        else:
            span = geometry.get(geometry_key)
            if span is None:
                raise StepRateError(
                    f"{axis}: no travel span in geometry or calibration for ${AXIS_SETTINGS[axis][4]}"
                )
            lo, hi = (float(v) for v in span)
            result[axis] = (hi - lo, f"geometry.{geometry_key}", False)
    theta_limits = config["limits"]["theta_limits_deg"]
    if "theta_deg" in measured:
        result["theta"] = (
            float(measured["theta_deg"]),
            "machine_calibration.json (measured)",
            True,
        )
    else:
        lo, hi = (float(v) for v in theta_limits)
        result["theta"] = (hi - lo, "limits.theta_limits_deg", False)
    return result


def generate(
    config: Mapping[str, Any],
    calibration: Mapping[str, Any] | str | Path | None = None,
    *,
    bench: bool = False,
) -> list[Setting]:
    """Build the ``$`` settings for ``config``, refusing an infeasible step rate."""

    if calibration is None:
        overlay = drivetrain.load_calibration()
    elif isinstance(calibration, Mapping):
        overlay = calibration
    else:
        overlay = drivetrain.load_calibration(calibration)

    steps = drivetrain.steps_per_unit(config, calibration=overlay)
    v_max = config["v_max"]
    controller = config["machine"]["controller"]
    ceiling = float(controller["max_step_rate_hz"])

    rates = {
        "r": float(v_max["r_mm_s"]),
        "theta": float(v_max["theta_rad_s"]) * RAD2DEG,
        "h": float(v_max["h_mm_s"]),
    }
    for axis in ("r", "theta", "h"):
        required = rates[axis] * steps[axis].steps_per_unit
        if required > ceiling:
            raise StepRateError(
                f"{axis}: required step rate {required:.0f} steps/s exceeds the "
                f"{ceiling:.0f} Hz ceiling (v_max x steps/unit)"
            )

    travel = _travel(config, overlay)
    homing = config["machine"]["homing"]
    drivetrain_cfg = config["machine"]["drivetrain"]

    settings: list[Setting] = []

    def add(n: int, value: float, source: str, verified: bool) -> None:
        settings.append(Setting(n, float(value), source, verified))

    for axis in ("r", "theta", "h"):
        _letter, n_steps, n_rate, n_accel, n_travel = AXIS_SETTINGS[axis]
        add(n_steps, steps[axis].steps_per_unit, steps[axis].source, steps[axis].verified)
        add(
            n_rate,
            rates[axis] * 60.0,
            f"v_max.{'theta_rad_s' if axis == 'theta' else axis + '_mm_s'} converted",
            steps[axis].verified,
        )
        accel_leaf = drivetrain_cfg[axis]["accel"]
        add(
            n_accel,
            float(_value(accel_leaf)),
            f"machine.drivetrain.{axis}.accel",
            bool(accel_leaf.get("verified", False)) if isinstance(accel_leaf, Mapping) else False,
        )
        value, source, verified = travel[axis]
        add(n_travel, value, source, verified)

    if isinstance(overlay, Mapping) and overlay.get("direction_invert_mask") is not None:
        mask = int(overlay["direction_invert_mask"])
        if not (0 <= mask <= 7):
            raise ValueError(f"direction_invert_mask must be in 0..7; got {mask}")
        add(3, mask, "machine_calibration.json (measured)", True)

    add(5, 0, "machine.homing: normally-open switches, internal pull-ups", True)
    if bench:
        add(20, 0, "bench mode: soft limits off until limit switches are wired", True)
        add(21, 0, "bench mode: hard limits off until limit switches are wired", True)
        add(22, 0, "bench mode: homing disabled until limit switches are wired", True)
    else:
        add(20, 1, "machine.homing: soft limits after homing", True)
        add(21, 1, "machine.homing: hard limits on the far-end switches", True)
        add(22, 1, "machine.homing: homing enabled", True)

    homing_mask = 0
    for bit, axis in enumerate(("r", "theta", "h")):
        if homing[axis]["direction"] == "min":
            homing_mask |= 1 << bit
    add(23, homing_mask, "machine.homing.<axis>.direction", True)
    add(24, float(homing["feed_rate"]), "machine.homing.feed_rate", False)
    add(25, float(homing["seek_rate"]), "machine.homing.seek_rate", False)
    add(26, float(homing["debounce_ms"]), "machine.homing.debounce_ms", False)
    add(27, float(homing["pull_off"]), "machine.homing.pull_off", False)
    add(
        32,
        0,
        "spindle mode: laser mode drops the servo PWM on G0 and idle; $32=0 holds it",
        True,
    )

    settings.sort(key=lambda item: item.n)
    return settings


def render(settings: Sequence[Setting]) -> str:
    """One ``$n=value  ; source (verified: ...)`` line per setting."""

    lines = []
    for setting in settings:
        lines.append(
            f"${setting.n}={_format_value(setting)}  ; {setting.source} "
            f"(verified: {'true' if setting.verified else 'false'})"
        )
    return "\n".join(lines) + "\n"


def write(settings: Sequence[Setting], path: str | Path) -> None:
    Path(path).write_text(render(settings), encoding="utf-8")


def apply(
    settings: Sequence[Setting],
    transport: Any,
    *,
    confirm: Callable[[Setting], bool] | None = None,
    timeout: float = 5.0,
) -> None:
    """Echo, confirm and write each setting over an injected transport."""

    for setting in settings:
        line = f"${setting.n}={_format_value(setting)}"
        if confirm is not None and not confirm(setting):
            raise RuntimeError(f"operator declined {line}")
        transport.write((line + "\n").encode("ascii"))
        reply = transport.readline(timeout=timeout)
        if not reply.startswith(b"ok"):
            raise RuntimeError(f"GRBL rejected {line}: {reply!r}")


def _cli(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate or apply GRBL settings.")
    parser.add_argument("--config", default=None)
    parser.add_argument("--calibration", default=None)
    parser.add_argument("-o", "--out", default=None)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--port", default=None)
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--yes", action="store_true", help="apply without prompting")
    parser.add_argument(
        "--bench",
        action="store_true",
        help="generate switchless bench settings ($20=0, $21=0, $22=0)",
    )
    args = parser.parse_args(argv)

    import machine_config

    config = machine_config.load_config(args.config) if args.config else machine_config.load_config()
    settings = generate(config, calibration=args.calibration, bench=args.bench)
    if args.apply:
        if not args.port:
            parser.error("--apply requires --port")
        # The real transport imports pyserial lazily (Section 4).
        from machine.transport import SerialTransport  # type: ignore[attr-defined]

        transport = SerialTransport(args.port, baud=args.baud)
        try:
            confirm = None
            if not args.yes:
                def confirm(setting: Setting) -> bool:  # type: ignore[no-redef]
                    print(
                        f"${setting.n}={_format_value(setting)}  ; {setting.source} "
                        f"(verified: {setting.verified})"
                    )
                    return input("apply? [y/N] ").strip().lower() in ("y", "yes")

            apply(settings, transport, confirm=confirm)
        finally:
            transport.close()
    elif args.out:
        write(settings, args.out)
    else:
        print(render(settings), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())

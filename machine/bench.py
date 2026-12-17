"""Interactive switchless bench calibration and diagnostics for Uno R4 WiFi.

Talks over any :class:`~machine.transport.Transport` to
``machine/firmware/sketches/bench_calibrate/bench_calibrate.ino`` (115200 baud)
so the user can verify 1/8 microstepping, determine GRBL's ``$3`` direction
invert bitmask, measure steps/unit with a ruler/protractor, check pure-UART
``SG_RESULT`` stall behavior, and map servo microsecond pulse width directly to
GRBL ``servo.neutral_s`` — all without limit switches wired yet.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Mapping, Sequence

from machine import drivetrain

RATIO_TOLERANCE = 0.10
AXIS_TO_LETTER = {"r": "X", "theta": "Y", "h": "Z"}
AXIS_DIRECTION_HINT = {
    "r": "outward (away from spindle center)",
    "theta": "away from the orbit stop block",
    "h": "upward (lifting cutter clear of stock)",
}


class BenchError(RuntimeError):
    """A bench protocol or measurement step failed."""


@dataclass
class BenchResult:
    ok: bool
    message: str = ""
    path: str | None = None
    data: dict[str, Any] | None = None


def servo_us_to_s(us: float, servo_cfg: Mapping[str, Any]) -> float:
    """Convert a measured servo pulse width (µs) to GRBL's ``S`` word."""

    pulse_min = float(servo_cfg["pulse_min_us"])
    pulse_max = float(servo_cfg["pulse_max_us"])
    s_max = float(servo_cfg["s_max"])
    if not math.isfinite(us) or us < pulse_min or us > pulse_max:
        raise BenchError(
            f"servo pulse {us!r} us is outside [{pulse_min:.0f}, {pulse_max:.0f}] us"
        )
    return s_max * (us - pulse_min) / (pulse_max - pulse_min)


def direction_mask_from_flags(inverted: Mapping[str, bool]) -> int:
    """Pack ``r`` (bit 0), ``theta`` (bit 1), ``h`` (bit 2) into GRBL ``$3``."""

    mask = 0
    for bit, axis in enumerate(("r", "theta", "h")):
        if bool(inverted.get(axis, False)):
            mask |= 1 << bit
    return mask


def calibrated_steps_per_unit(
    current: float,
    commanded: float,
    measured: float,
    *,
    axis: str,
    check_ratio: bool = True,
) -> float:
    """Compute calibrated steps/unit, refusing discrete ×2/×4 mismatches."""

    if not math.isfinite(measured) or measured <= 0.0:
        raise BenchError(f"invalid measured travel for {axis}: {measured!r}")
    if not math.isfinite(commanded) or commanded <= 0.0:
        raise BenchError(f"invalid commanded travel for {axis}: {commanded!r}")
    ratio = measured / commanded
    if check_ratio and abs(ratio - 1.0) > RATIO_TOLERANCE:
        likely = max(2, int(round(1.0 / ratio if ratio < 0.9 else ratio)))
        raise BenchError(
            f"{axis} measured {measured:.2f} vs commanded {commanded:.2f} "
            f"(ratio {ratio:.2f}); refusing to write. Check motor step angle "
            f"or TMC2209 microstep jumpers (likely x{likely} mismatch)."
        )
    return float(current) * float(commanded) / float(measured)


class BenchClient:
    """Typed client for ``bench_calibrate.ino`` over a ``Transport``."""

    def __init__(self, transport: Any, timeout: float = 10.0) -> None:
        self.transport = transport
        self.timeout = float(timeout)

    def _readline(self, timeout: float | None = None) -> str:
        raw = self.transport.readline(
            timeout=self.timeout if timeout is None else timeout
        )
        if not raw:
            return ""
        return raw.decode("ascii", "replace").strip()

    def wait_for_banner(self, max_lines: int = 10) -> str:
        banner = ""
        for _ in range(max_lines):
            line = self._readline(timeout=0.35)
            if not line:
                break
            if "CarverBench" in line:
                banner = line
            elif line == "ok" and banner:
                return banner
        if banner:
            return banner
        # Uno R4 WiFi doesn't always auto-reset on serial open: probe with PING.
        if self.ping():
            return "CarverBench (already running)"
        raise BenchError("no CarverBench banner or PONG received from Uno R4 WiFi")

    def command(self, line: str, max_lines: int = 200) -> list[str]:
        self.transport.write((line.strip() + "\n").encode("ascii"))
        replies: list[str] = []
        for _ in range(max_lines):
            text = self._readline()
            if not text:
                continue
            if text == "ok":
                return replies
            if text.startswith("err:"):
                raise BenchError(f"bench controller rejected {line!r}: {text}")
            replies.append(text)
        raise BenchError(f"timed out waiting for ok after {line!r}")

    def ping(self) -> bool:
        return any(line == "PONG" for line in self.command("PING"))

    def enable(self, on: bool) -> None:
        self.command(f"EN {1 if on else 0}")

    def set_direction(self, letter: str, inverted: bool) -> None:
        self.command(f"DIR {letter.upper()} {1 if inverted else 0}")

    def step(self, letter: str, microsteps: int) -> None:
        self.command(f"STEP {letter.upper()} {int(microsteps)}")

    def revs(self, letter: str, revolutions: float) -> None:
        self.command(f"REV {letter.upper()} {revolutions:.4f}")

    def set_speed(self, max_speed: float, accel: float) -> None:
        self.command(f"SPEED {max_speed:.1f} {accel:.1f}")

    def set_servo_us(self, us: int) -> int:
        replies = self.command(f"SERVOUS {int(us)}")
        for line in replies:
            if line.startswith("SERVOUS "):
                return int(line.split()[1])
        return int(us)

    def read_sg(self) -> tuple[int, int]:
        info = self.read_sg_info()
        return info["sg"], info["ver"]

    def read_sg_info(self) -> dict[str, int]:
        replies = self.command("SG")
        for line in replies:
            if line.startswith("SG="):
                tokens = dict(tok.split("=", 1) for tok in line.split() if "=" in tok)
                return {
                    "sg": int(tokens["SG"]),
                    "ver": int(tokens.get("VER", "0x0"), 16),
                    "rms": int(tokens.get("RMS", "600")),
                    "moving": int(tokens.get("MOV", "0")),
                }
        raise BenchError(f"unexpected SG response: {replies!r}")

    def read_limits(self) -> dict[str, int]:
        replies = self.command("LIMITS")
        for line in replies:
            if line.startswith("LIMITS "):
                parts = line.split()[1:]
                return {k: int(v) for k, v in (item.split("=", 1) for item in parts)}
        raise BenchError(f"unexpected LIMITS response: {replies!r}")

    def stall_test(
        self, speed: float, threshold: int, max_steps: int, rms_ma: int
    ) -> dict[str, int]:
        replies = self.command(
            f"STALLTEST {speed:.1f} {int(threshold)} {int(max_steps)} {int(rms_ma)}"
        )
        for line in replies:
            if line.startswith("STALL "):
                tokens = line.split()
                out = {"stalled": int(tokens[1])}
                for tok in tokens[2:]:
                    if "=" in tok:
                        k, v = tok.split("=", 1)
                        out[k.lower()] = int(v)
                return out
        raise BenchError(f"unexpected STALLTEST response: {replies!r}")

    def stop(self) -> None:
        self.transport.write(b"\x18")


class CliBenchOperator:
    """Interactive terminal operator prompts for ``machine.bench calibrate``."""

    def confirm_revolution(self, axis: str, letter: str) -> bool:
        reply = (
            input(
                f"[{axis}/{letter}] Did the motor shaft complete exactly 1 full "
                "360° revolution? [y/N] "
            )
            .strip()
            .lower()
        )
        return reply in ("y", "yes")

    def confirm_direction(self, axis: str, letter: str, expected: str) -> bool:
        reply = (
            input(f"[{axis}/{letter}] Did +{letter} move {expected}? [y/N] ")
            .strip()
            .lower()
        )
        return reply in ("y", "yes")

    def measure_travel(self, axis: str, commanded: float, unit: str) -> float:
        return float(
            input(
                f"[{axis}] Commanded {commanded:.1f} {unit}. "
                f"Enter actual measured {unit}: "
            )
        )

    def choose_servo_neutral_us(
        self, client: BenchClient, start_us: int, min_us: int, max_us: int
    ) -> int:
        us = max(min_us, min(max_us, start_us))
        client.set_servo_us(us)
        print(
            "Adjust servo pulse (µs): enter an integer (e.g. 1500), "
            "+/-delta (e.g. +20 or -5), or 'ok' when cutter is vertical."
        )
        while True:
            raw = input(f"Servo at {us} us [ok / +/-N / us]: ").strip().lower()
            if raw in ("ok", "y", "yes", ""):
                return us
            if raw.startswith(("+", "-")):
                us = max(min_us, min(max_us, us + int(raw)))
            else:
                us = max(min_us, min(max_us, int(raw)))
            us = client.set_servo_us(us)


def run_calibration(
    config: Mapping[str, Any],
    *,
    transport: Any = None,
    operator: Any = None,
    out_path: str | Path | None = None,
    port: str | None = None,
    baud: int | None = None,
    timeout: float = 15.0,
    r_test_mm: float = 50.0,
    h_test_mm: float = 40.0,
    theta_test_deg: float = 90.0,
    skip_rev_check: bool = False,
) -> BenchResult:
    """Run switchless bench calibration and write ``machine_calibration.json``."""

    owns_transport = False
    if transport is None:
        if port is None:
            return BenchResult(False, "no transport and no --port given")
        from machine.transport import SerialTransport

        transport = SerialTransport(
            port,
            baud=int(baud or config["machine"]["controller"]["baud"]),
            timeout=timeout,
        )
        owns_transport = True

    try:
        client = BenchClient(transport, timeout=timeout)
        client.wait_for_banner()
        if not client.ping():
            return BenchResult(False, "bench controller failed PING handshake")
        client.enable(True)

        # 1. Verify 1/8 microstepping (1,600 microsteps == 1 full shaft rev)
        if not skip_rev_check:
            for axis in ("r", "theta", "h"):
                letter = AXIS_TO_LETTER[axis]
                client.revs(letter, 1.0)
                if not operator.confirm_revolution(axis, letter):
                    return BenchResult(
                        False,
                        f"{axis} ({letter}) did not complete 1 full rev in 1600 microsteps; "
                        "verify zero MS1/MS2 jumpers (1/8) and 1.8° motor step angle.",
                    )

        # 2. Check positive direction polarity -> GRBL $3 bitmask
        inverted: dict[str, bool] = {}
        for axis in ("r", "theta", "h"):
            letter = AXIS_TO_LETTER[axis]
            client.set_direction(letter, False)
            client.step(letter, 400)
            ok_dir = operator.confirm_direction(axis, letter, AXIS_DIRECTION_HINT[axis])
            if not ok_dir:
                client.set_direction(letter, True)
                client.step(letter, 400)
                inverted[axis] = True
            else:
                inverted[axis] = False
        dir_mask = direction_mask_from_flags(inverted)

        # 3. Switchless ruler/protractor steps/unit measurement
        derived = drivetrain.steps_per_unit(config, calibration={})
        measured_steps: dict[str, float] = {}
        tests = (
            ("r", r_test_mm, "mm", True),
            ("h", h_test_mm, "mm", True),
            ("theta", theta_test_deg, "deg", False),
        )
        for axis, commanded, unit, check_ratio in tests:
            letter = AXIS_TO_LETTER[axis]
            current = derived[axis].steps_per_unit
            steps_to_send = int(round(commanded * current))
            client.step(letter, steps_to_send)
            measured = float(operator.measure_travel(axis, commanded, unit))
            measured_steps[axis] = calibrated_steps_per_unit(
                current, commanded, measured, axis=axis, check_ratio=check_ratio
            )

        # 4. Servo neutral pulse calibration (µs -> GRBL S)
        servo_cfg = config["machine"]["servo"]
        min_us = int(round(float(servo_cfg["pulse_min_us"])))
        max_us = int(round(float(servo_cfg["pulse_max_us"])))
        mid_us = (min_us + max_us) // 2
        neutral_us = int(operator.choose_servo_neutral_us(client, mid_us, min_us, max_us))
        neutral_s = servo_us_to_s(neutral_us, servo_cfg)

        # 5. Pure-UART TMC2209 health snapshot (non-fatal if bench without Y UART)
        uart_info: dict[str, Any] = {}
        try:
            sg_val, ver = client.read_sg()
            uart_info = {"uart_version": f"0x{ver:02X}", "idle_sg": sg_val}
        except BenchError:
            uart_info = {}

        today = date.today().isoformat()
        data: dict[str, Any] = {
            "date": today,
            "direction_invert_mask": dir_mask,
            "r": {
                "steps_per_unit": measured_steps["r"],
                "verified": True,
                "method": "bench-accelstepper",
                "date": today,
            },
            "h": {
                "steps_per_unit": measured_steps["h"],
                "verified": True,
                "method": "bench-accelstepper",
                "date": today,
            },
            "theta": {
                "steps_per_unit": measured_steps["theta"],
                "verified": True,
                "method": "bench-accelstepper",
                "date": today,
                **uart_info,
            },
            "servo": {"neutral_s": neutral_s, "neutral_us": neutral_us},
            "servo_neutral_s": neutral_s,
        }
        destination = (
            Path(out_path) if out_path is not None else drivetrain.CALIBRATION_PATH
        )
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        return BenchResult(
            True,
            (
                f"bench calibrated r={measured_steps['r']:.3f} steps/mm, "
                f"h={measured_steps['h']:.3f} steps/mm, "
                f"theta={measured_steps['theta']:.3f} steps/deg, "
                f"$3={dir_mask}, servo={neutral_us} us (S{neutral_s:.1f}); "
                f"wrote {destination}"
            ),
            str(destination),
            data,
        )
    except BenchError as exc:
        return BenchResult(False, str(exc))
    finally:
        if owns_transport:
            transport.close()


def _run_shell(port: str, baud: int) -> int:
    from machine.transport import SerialTransport

    transport = SerialTransport(port, baud=baud, timeout=5.0)
    try:
        client = BenchClient(transport, timeout=5.0)
        print(client.wait_for_banner())
        print("Type bench commands (PING, STATUS, REV X 1, SERVOUS 1500, SG, LIMITS, STOP) or 'quit'.")
        while True:
            try:
                cmd = input("bench> ").strip()
            except EOFError:
                break
            except KeyboardInterrupt:
                client.stop()
                print("\n[STOP sent]")
                continue
            if not cmd:
                continue
            if cmd.lower() in ("quit", "exit"):
                break
            try:
                for reply in client.command(cmd):
                    print(reply)
                print("ok")
            except BenchError as exc:
                print(exc, file=sys.stderr)
    finally:
        transport.close()
    return 0


def _cli(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Uno R4 WiFi switchless bench calibration & diagnostics."
    )
    sub = parser.add_subparsers(dest="action", required=True)

    cal = sub.add_parser("calibrate", help="run guided switchless bench calibration")
    cal.add_argument("--port", required=True)
    cal.add_argument("--baud", type=int, default=115200)
    cal.add_argument("--config", default=None)
    cal.add_argument("--out", default=None)
    cal.add_argument("--skip-rev-check", action="store_true")

    sh = sub.add_parser("shell", help="interactive bench command shell")
    sh.add_argument("--port", required=True)
    sh.add_argument("--baud", type=int, default=115200)

    lim = sub.add_parser("limits", help="read X/Y/Z limit pin states")
    lim.add_argument("--port", required=True)
    lim.add_argument("--baud", type=int, default=115200)

    stall = sub.add_parser("stall", help="run pure-UART Y stall probe")
    stall.add_argument("--port", required=True)
    stall.add_argument("--baud", type=int, default=115200)
    stall.add_argument("--speed", type=float, default=2600.0)
    stall.add_argument("--threshold", type=int, default=140)
    stall.add_argument("--max-steps", type=int, default=4800)
    stall.add_argument("--rms-ma", type=int, default=400)

    args = parser.parse_args(argv)
    if args.action == "shell":
        return _run_shell(args.port, args.baud)

    if args.action in ("limits", "stall"):
        from machine.transport import SerialTransport

        transport = SerialTransport(args.port, baud=args.baud, timeout=10.0)
        try:
            client = BenchClient(transport, timeout=10.0)
            client.wait_for_banner()
            if args.action == "limits":
                print(client.read_limits())
            else:
                print(
                    client.stall_test(
                        args.speed, args.threshold, args.max_steps, args.rms_ma
                    )
                )
        finally:
            transport.close()
        return 0

    import machine_config

    config = (
        machine_config.load_config(args.config)
        if args.config
        else machine_config.load_config()
    )
    result = run_calibration(
        config,
        operator=CliBenchOperator(),
        out_path=args.out,
        port=args.port,
        baud=args.baud,
        skip_rev_check=args.skip_rev_check,
    )
    if not result.ok:
        print(f"machine.bench: {result.message}", file=sys.stderr)
        return 2
    print(result.message)
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())

"""Stream a post-processed program to GRBL: check, home, then stream.

The order is deliberate and asserted by the tests:

1. wait for the ``Grbl 1.1`` banner;
2. read ``$$`` and compare it with the generated settings, refusing on any
   mismatch *before* anything moves;
3. refuse while ``$100``-``$102`` are still unverified estimates (unless
   ``allow_unverified``);
4. for stall homing, configure the TMC2209 and verify each write;
5. send ``$H`` and wait for ``ok``;
6. restore the TMC2209 run current;
7. send ``G10 L20 P1`` so work coordinates equal joint coordinates;
8. require an explicit heater confirmation;
9. stream with GRBL character counting, keeping at most
   ``rx_buffer_bytes - 1`` unacknowledged bytes.

Any ``error:``/``ALARM:`` stops the stream: the sender writes a feed hold
(``!``) and a soft reset (``0x18``) and reports the GRBL code, the program line
and its source frame.
"""

from __future__ import annotations

import argparse
import sys
from collections import deque
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence

from machine import grbl_settings
from machine.tmc2209 import Tmc2209

#: Settings GRBL prints as integers (matches ``FakeGrbl``'s formatting).
_INT_SETTINGS = frozenset({3, 5, 20, 21, 22, 23, 26, 32})

#: Axis names for the ``$100``-``$102`` unverified gate.
STEP_SETTINGS = {100: "r", 101: "theta", 102: "h"}


@dataclass
class RunResult:
    ok: bool
    alarm_code: str | None = None
    failed_line: int | None = None
    failed_frame: int | None = None
    lines_sent: int = 0
    message: str = ""


def _value(leaf: Any) -> Any:
    return leaf["value"] if isinstance(leaf, Mapping) else leaf


def _format_setting(n: int, value: object) -> str:
    if n in _INT_SETTINGS:
        return str(int(round(float(value))))
    return f"{float(value):.3f}"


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


def _read_settings(grbl: Any, timeout: float) -> dict[int, str]:
    """Send ``$$`` and return ``{$n: formatted-value}`` up to the ``ok``."""

    grbl.write(b"$$\n")
    reported: dict[int, str] = {}
    for _ in range(2000):
        text = _readline(grbl, timeout)
        if not text:
            continue
        if text.startswith("$"):
            body = text[1:]
            if "=" in body:
                key_text, value_text = body.split("=", 1)
                try:
                    reported[int(key_text)] = value_text.strip()
                except ValueError:
                    continue
        elif text.startswith("ok"):
            return reported
        elif text.startswith(("error:", "ALARM:")):
            return reported
    return reported


def _compare_settings(
    reported: Mapping[int, str], generated: Sequence[grbl_settings.Setting]
) -> list[str]:
    differences: list[str] = []
    for setting in generated:
        expected = _format_setting(setting.n, setting.value)
        actual = reported.get(setting.n)
        if actual is None:
            differences.append(f"${setting.n}: controller is missing it (generated {expected})")
        elif actual != expected:
            differences.append(f"${setting.n}: controller {actual}, generated {expected}")
    return differences


def _travel_anchor(config: Mapping[str, Any]) -> str:
    """``G10 L20 P1`` words that make work coordinates equal joint coordinates.

    r homes to its outer (+X) stop, h to the top (+Z) stop and theta to its
    minimum stop, so the absolute far ends come from ``config["limits"]``; the
    measured *spans* in ``machine_calibration.json`` drive ``$130``-``$132``
    (via ``grbl_settings``), not these anchor points. The pull-off is subtracted
    on r/h and added on theta.
    """

    limits = config["limits"]
    r_hi = float(limits["r_limits_mm"][1])
    h_hi = float(limits["h_limits_mm"][1])
    theta_lo = float(limits["theta_limits_deg"][0])

    pull_off = float(config["machine"]["homing"]["pull_off"])
    return (
        f"G10 L20 P1 X{r_hi - pull_off:.3f} "
        f"Y{theta_lo + pull_off:.3f} Z{h_hi - pull_off:.3f}"
    )


def _classify(response: str) -> str | None:
    if response.startswith("error:"):
        return "error"
    if response.startswith("ALARM:"):
        return "alarm"
    return None


def _safe_stop(grbl: Any) -> None:
    """Feed hold, then soft reset: the only escape from a hard-limit alarm."""

    try:
        grbl.write(b"!")
    finally:
        grbl.write(b"\x18")


def _stream(
    grbl: Any,
    program: Any,
    limit: int,
    timeout: float,
) -> RunResult:
    lines = list(program.lines)
    line_to_frame = dict(getattr(program, "line_to_frame", {}) or {})

    pending: deque[tuple[int, int]] = deque()  # (byte length, 1-based line number)
    pending_bytes = 0
    sent = 0

    def drain_one() -> tuple[str, int] | None:
        nonlocal pending_bytes
        if not pending:
            return None
        response = _readline(grbl, timeout)
        if not response:
            # Nothing arrived; keep the entry so the caller retries.
            return ("", pending[0][1])
        length, line_number = pending.popleft()
        pending_bytes -= length
        return response, line_number

    def fail(response: str, line_number: int) -> RunResult:
        _safe_stop(grbl)
        frame = line_to_frame.get(line_number)
        message = (
            f"{response} at program line {line_number}"
            f" (source frame {frame}); stopped with ! and 0x18"
        )
        return RunResult(
            ok=False,
            alarm_code=response if response.startswith("ALARM:") else None,
            failed_line=line_number,
            failed_frame=frame,
            lines_sent=sent,
            message=message,
        )

    while sent < len(lines):
        line = lines[sent]
        length = len(line.encode("ascii")) + 1
        while pending and pending_bytes + length > limit:
            drained = drain_one()
            if drained is None:
                break
            response, line_number = drained
            if _classify(response):
                return fail(response, line_number)
        grbl.write(line.encode("ascii") + b"\n")
        pending.append((length, sent + 1))
        pending_bytes += length
        sent += 1

    while pending:
        drained = drain_one()
        if drained is None:
            break
        response, line_number = drained
        if _classify(response):
            return fail(response, line_number)

    return RunResult(
        ok=True,
        lines_sent=sent,
        message=f"streamed {sent} line(s) with at most {limit} unacknowledged bytes",
    )


def send(
    config: Mapping[str, Any],
    program: Any,
    *,
    grbl: Any = None,
    tmc: Any = None,
    dry_run: bool = False,
    yes_heater_ready: bool = False,
    allow_unverified: bool = False,
    heater_confirm: Callable[[], bool] | None = None,
    calibration: Mapping[str, Any] | None = None,
    port: str | None = None,
    baud: int | None = None,
    timeout: float = 5.0,
) -> RunResult:
    """Run ``program`` on GRBL in the spec's order; never move before checking."""

    owns_grbl = False
    if grbl is None:
        if port is None:
            return RunResult(False, message="no GRBL transport and no port given")
        from machine.transport import SerialTransport

        grbl = SerialTransport(
            port, baud=int(baud or config["machine"]["controller"]["baud"])
        )
        owns_grbl = True

    try:
        if not _wait_for_banner(grbl, timeout):
            return RunResult(False, message="no Grbl banner on the controller port")

        try:
            generated = grbl_settings.generate(config, calibration=calibration)
        except ValueError as exc:
            return RunResult(False, message=f"settings generation refused: {exc}")

        reported = _read_settings(grbl, timeout)
        differences = _compare_settings(reported, generated)
        if differences:
            return RunResult(
                ok=False,
                message=(
                    "controller settings differ from the generated file; refusing "
                    "before homing: " + "; ".join(differences)
                ),
            )

        unverified = [
            STEP_SETTINGS[setting.n]
            for setting in generated
            if setting.n in STEP_SETTINGS and not setting.verified
        ]
        if unverified and not allow_unverified:
            return RunResult(
                ok=False,
                message=(
                    "refusing to stream: $100-$102 are unverified estimates for "
                    + ", ".join(unverified)
                    + "; run machine.calibrate or pass --allow-unverified"
                ),
            )

        theta_method = config["machine"]["homing"]["theta"]["method"]
        driver = None
        if not dry_run and tmc is not None and theta_method == "stall":
            tmc_cfg = config["machine"]["tmc2209"]
            try:
                driver = Tmc2209(tmc, address=int(_value(tmc_cfg["address"])))
                driver.configure_for_homing(tmc_cfg)
            except Exception as exc:  # noqa: BLE001 - report the driver failure
                return RunResult(
                    ok=False,
                    message=f"TMC2209 homing configuration failed before $H: {exc}",
                )

        homing = _read_until_terminal_after(grbl, "$H", timeout)
        if _classify(homing):
            return RunResult(
                ok=False,
                alarm_code=homing if homing.startswith("ALARM:") else None,
                message=f"homing failed: {homing}",
            )

        if driver is not None:
            try:
                driver.restore_run_current(config["machine"]["tmc2209"])
            except Exception as exc:  # noqa: BLE001
                return RunResult(False, message=f"restoring run current failed: {exc}")

        g10 = _travel_anchor(config)
        response = _read_until_terminal_after(grbl, g10, timeout)
        if _classify(response):
            return RunResult(
                ok=False,
                alarm_code=response if response.startswith("ALARM:") else None,
                message=f"setting the work offset failed: {response}",
            )

        if not yes_heater_ready:
            confirmed = bool(heater_confirm()) if heater_confirm is not None else False
            if not confirmed:
                return RunResult(
                    ok=False,
                    message=(
                        "heater is not confirmed at temperature; refusing to stream "
                        "program lines (pass --yes-heater-ready or confirm when prompted)"
                    ),
                )

        limit = int(config["machine"]["controller"]["rx_buffer_bytes"]) - 1
        return _stream(grbl, program, limit, timeout)
    finally:
        if owns_grbl:
            grbl.close()


def _read_until_terminal_after(grbl: Any, line: str, timeout: float) -> str:
    grbl.write((line + "\n").encode("ascii"))
    return _read_until_terminal(grbl, timeout)


def _cli(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stream a G-code program to GRBL.")
    parser.add_argument("program", help="a .nc program from machine.postprocess")
    parser.add_argument("--config", default=None)
    parser.add_argument("--calibration", default=None)
    parser.add_argument("--port", default=None)
    parser.add_argument("--baud", type=int, default=None)
    parser.add_argument("--tmc-port", default=None)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "emulate a controller loaded with the generated settings; a dry run "
            "does not read or compare against a real controller's $$"
        ),
    )
    parser.add_argument("--yes-heater-ready", action="store_true")
    parser.add_argument("--allow-unverified", action="store_true")
    args = parser.parse_args(argv)

    import json
    from pathlib import Path

    import machine_config
    from machine import drivetrain

    config = (
        machine_config.load_config(args.config)
        if args.config
        else machine_config.load_config()
    )
    lines = Path(args.program).read_text(encoding="utf-8").splitlines()
    # The CLI cannot recover the line -> frame map from a plain .nc; report None.
    program = type("Program", (), {"lines": lines, "line_to_frame": {}})()

    calibration = drivetrain.load_calibration(args.calibration)
    grbl = None
    tmc = None
    try:
        if args.dry_run:
            from machine.transport import FakeGrbl

            # A dry run has no controller to read ``$$`` from, so the emulator
            # reports the settings the generator expects (as the tests do).
            # The real ``--port`` branch below still compares against hardware.
            try:
                generated = grbl_settings.generate(
                    config, calibration=calibration or None
                )
            except ValueError as exc:
                print(f"machine.sender: settings generation refused: {exc}", file=sys.stderr)
                return 2
            grbl = FakeGrbl(settings={setting.n: setting.value for setting in generated})
        elif args.port:
            from machine.transport import SerialTransport

            grbl = SerialTransport(
                args.port, baud=int(args.baud or config["machine"]["controller"]["baud"])
            )
        if args.tmc_port:
            from machine.transport import SerialTransport

            tmc = SerialTransport(args.tmc_port, baud=115200)

        result = send(
            config,
            program,
            grbl=grbl,
            tmc=tmc,
            dry_run=args.dry_run,
            yes_heater_ready=args.yes_heater_ready,
            allow_unverified=args.allow_unverified,
            calibration=calibration or None,
            port=args.port,
            baud=args.baud,
        )
    finally:
        for transport in (grbl, tmc):
            if transport is not None:
                transport.close()

    if not result.ok:
        print(f"machine.sender: {result.message}", file=sys.stderr)
        return 2
    print(result.message)
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())

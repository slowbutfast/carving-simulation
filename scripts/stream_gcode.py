"""Stream an MPos G-code program to carver_r4 with safety guards.

Safety guards:
- Active Uno R4 probe ($I) before any motion.
- Mandatory $# check confirming [G54:0.000,0.000,0.000].
- Refuses G10 coordinate-offset writes inside MPos programs (which shift WCO under --no-home).
- Runs $H by default (Z->Z+, X->X-, manual Y=0 stop-block zero with $144=2); pass --no-home
  only when the machine is already homed and Y has not been moved by hand.
- 300 s drain timeout on M2 (60 s on other lines) for slow multi-segment buffers.
- Ctrl-C sends immediate feed-hold + soft reset (! + 0x18).

Usage:
    .venv/bin/python scripts/stream_gcode.py --program logs/patterns/bowl_sunburst_HOT.nc
    .venv/bin/python scripts/stream_gcode.py --no-home --program logs/rim/rim_trace.nc
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

import serial

G10_RE = re.compile(r"\bG10\b", re.IGNORECASE)


def read_until_terminal(ser: serial.Serial, timeout: float = 30.0) -> tuple[str, list[str]]:
    deadline = time.monotonic() + timeout
    info: list[str] = []
    while time.monotonic() < deadline:
        raw = ser.readline()
        if not raw:
            continue
        line = raw.decode("ascii", "replace").strip()
        if not line:
            continue
        if line == "ok" or line.startswith(("error:", "ALARM:")):
            return line, info
        info.append(line)
    return "TIMEOUT", info


def send_cmd(ser: serial.Serial, cmd: str, timeout: float = 30.0) -> tuple[str, list[str]]:
    ser.write((cmd + "\n").encode("ascii"))
    ser.flush()
    return read_until_terminal(ser, timeout=timeout)


def emergency_stop(ser: serial.Serial) -> None:
    try:
        ser.write(b"!\x18")
        ser.flush()
    except Exception:
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", default="/dev/cu.usbmodemF0F5BD52BC702")
    parser.add_argument("--program", required=True, help="Path to MPos .nc G-code file")
    parser.add_argument("--no-home", action="store_true", help="Skip $H (assume already homed)")
    parser.add_argument(
        "--allow-g10",
        action="store_true",
        help="Allow G10 offset writes in the program (unsafe with --no-home)",
    )
    args = parser.parse_args(argv)

    raw_lines = Path(args.program).read_text(encoding="utf-8").splitlines()
    items: list[tuple[str, str | None]] = []
    pending_note: str | None = None
    for raw in raw_lines:
        ln = raw.strip()
        if not ln:
            continue
        if ln.startswith(";"):
            low = ln.lower()
            if "center check" in low or "level " in low or "amplitude " in low or ln.startswith("; ----"):
                pending_note = ln
            continue
        code = ln.split(";", 1)[0].strip()
        if not code:
            continue
        if G10_RE.search(code) and not args.allow_g10:
            print(
                f"REFUSED: {args.program} contains G10 ({code!r}), which shifts WCO on --no-home. "
                "Strip G10 or pass --allow-g10 explicitly.",
                file=sys.stderr,
            )
            return 2
        items.append((code, pending_note))
        pending_note = None

    with serial.Serial(args.port, 115200, timeout=0.25) as ser:
        time.sleep(0.4)
        ser.reset_input_buffer()

        # Active Uno R4 probe ($I)
        term, info = send_cmd(ser, "$I", timeout=3.0)
        if term != "ok":
            print(f"Failed $I probe: {term} ({info})", file=sys.stderr)
            return 2
        print(f"Connected: {' | '.join(info)}")

        # Mandatory G54=0 guard before any motion
        term, info = send_cmd(ser, "$#", timeout=3.0)
        g54_txt = " | ".join(info)
        if term != "ok" or "[G54:0.000,0.000,0.000]" not in g54_txt:
            print(f"REFUSED: G54 offset is not zero ({term}: {g54_txt})", file=sys.stderr)
            return 2
        print(f"Verified G54: {g54_txt}")

        try:
            if not args.no_home:
                print("Homing ($H — Z->Z+, X->X-, Y manual zero at current mark)...")
                term, info = send_cmd(ser, "$H", timeout=60.0)
                for msg in info:
                    print(f"  {msg}")
                if term != "ok":
                    print(f"Homing failed: {term}", file=sys.stderr)
                    return 2

            term, info = send_cmd(ser, "?", timeout=3.0)
            print(f"Start status: {' '.join(info)}")

            total = len(items)
            t0 = time.monotonic()
            for idx, (line, note) in enumerate(items, 1):
                if note:
                    elapsed = time.monotonic() - t0
                    print(f"  >>> ({elapsed:6.1f}s) {note}", flush=True)
                line_timeout = 300.0 if line.upper().startswith("M2") else 60.0
                term, info = send_cmd(ser, line, timeout=line_timeout)
                if term != "ok":
                    print(f"\nSTOPPED at line {idx}/{total} ({line!r}): {term} {info}", file=sys.stderr)
                    emergency_stop(ser)
                    return 2
                if idx == 1 or idx % 100 == 0 or idx == total:
                    elapsed = time.monotonic() - t0
                    print(f"  [{idx:6d}/{total}] ({elapsed:6.1f}s) {line}", flush=True)

            term, info = send_cmd(ser, "?", timeout=3.0)
            print(f"Done in {time.monotonic() - t0:.1f}s! Final status: {' '.join(info)}")
            return 0
        except KeyboardInterrupt:
            print("\nCtrl-C -> E-STOP (! + 0x18)!", file=sys.stderr)
            emergency_stop(ser)
            return 130


if __name__ == "__main__":
    raise SystemExit(main())

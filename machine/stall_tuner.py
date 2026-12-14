"""Flicker-free live terminal HUD for ``bench_stall_uart.ino``.

Parses live ``SG=... thresh=... rms_mA=... spd=...`` telemetry from
``machine/firmware/sketches/bench_stall_uart/bench_stall_uart.ino`` and renders
an in-place terminal dashboard (zero scrolling) with a live SG bar meter,
threshold marker, min/avg/max stats, stall counter, single-keypress tuning, and
a ``:`` prompt for exact values.

Imports ``pyserial`` lazily via ``machine.transport.SerialTransport`` so tests
run without hardware or ``pyserial``.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Sequence

SG_MAX = 510
METER_WIDTH = 50

_TELEMETRY_RE = re.compile(
    r"SG=(\d+)(?:\s+avgSG=(\d+))?(?:\s+win=(\d+))?\s+thresh=(\d+)\s+rms_mA=(\d+)"
    r"(?:\s+spd=(\d+(?:\.\d+)?))?(?:\s+ver=(0x[0-9A-Fa-f]+))?"
)
_THRESH_RE = re.compile(r"SG_TRIP_THRESHOLD\s*=\s*(\d+)")
_RMS_RE = re.compile(r"RMS current\s*=\s*(\d+)")
_SPD_RE = re.compile(r"Speed\s*=\s*(\d+(?:\.\d+)?)")
_WIN_RE = re.compile(r"Avg window\s*=\s*(\d+)")


@dataclass
class StallTunerState:
    port_label: str
    running: bool = True
    direction: str = "FORWARD (+)"
    sg: int | None = None
    avg_sg: int | None = None
    window_ms: int = 250
    sg_min: int | None = None
    sg_max: int | None = None
    threshold: int = 180
    rms_ma: int = 600
    speed: float = 2600.0
    stalls: int = 0
    uart_status: str = "connecting..."
    last_event: str = "Waiting for bench_stall_uart telemetry..."
    _recent: deque[int] = field(default_factory=lambda: deque(maxlen=20))

    @property
    def sg_avg(self) -> float | None:
        if not self._recent:
            return None
        return sum(self._recent) / len(self._recent)

    def reset_stats(self) -> None:
        self.sg_min = self.sg
        self.sg_max = self.sg
        self.stalls = 0
        self._recent.clear()
        if self.sg is not None:
            self._recent.append(self.sg)
        self.last_event = "Reset min/max/avg and stall counter."


class StallTuner:
    """State machine & transport controller for ``bench_stall_uart.ino``."""

    def __init__(self, transport: Any, *, port_label: str = "transport") -> None:
        self.transport = transport
        self.state = StallTunerState(port_label=port_label)

    def send_raw(self, text: str) -> None:
        self.transport.write((text.strip() + "\n").encode("ascii"))

    def consume_line(self, raw_line: str) -> bool:
        """Parse one serial line from ``bench_stall_uart.ino``; return True if handled."""

        line = raw_line.strip()
        if not line:
            return False

        m = _TELEMETRY_RE.search(line)
        if m:
            sg = int(m.group(1))
            self.state.sg = sg
            self.state.avg_sg = int(m.group(2)) if m.group(2) is not None else None
            if m.group(3) is not None:
                self.state.window_ms = int(m.group(3))
            self.state.threshold = int(m.group(4))
            self.state.rms_ma = int(m.group(5))
            if m.group(6) is not None:
                self.state.speed = float(m.group(6))
            ver_hex = m.group(7)
            if ver_hex is not None:
                ver_int = int(ver_hex, 16)
                if ver_int == 0x21:
                    self.state.uart_status = "OK (0x21)"
                else:
                    self.state.uart_status = f"FAIL ({ver_hex}) - check D0/D1!"
            else:
                self.state.uart_status = "OK (0x21)"
            self.state.sg_min = sg if self.state.sg_min is None else min(self.state.sg_min, sg)
            self.state.sg_max = sg if self.state.sg_max is None else max(self.state.sg_max, sg)
            self.state._recent.append(sg)
            self.state.running = True
            return True

        if "STALL DETECTED" in line:
            self.state.stalls += 1
            if "FORWARD" in line:
                self.state.direction = "FORWARD (+)"
            elif "REVERSE" in line:
                self.state.direction = "REVERSE (-)"
            self.state.last_event = line
            return True

        if line == "PAUSED":
            self.state.running = False
            self.state.last_event = "Motor PAUSED"
            return True
        if line == "RESUMED":
            self.state.running = True
            self.state.last_event = "Motor RESUMED"
            return True

        if "UART OK" in line:
            self.state.uart_status = "OK (0x21)"
            self.state.last_event = line
            return True
        if "UART FAILED" in line:
            self.state.uart_status = line
            self.state.last_event = line
            return True

        tm = _THRESH_RE.search(line)
        if tm:
            self.state.threshold = int(tm.group(1))
            self.state.last_event = line
            return True

        cm = _RMS_RE.search(line)
        if cm:
            self.state.rms_ma = int(cm.group(1))
            self.state.last_event = line
            return True

        sm = _SPD_RE.search(line)
        if sm:
            self.state.speed = float(sm.group(1))
            self.state.last_event = line
            return True

        wm = _WIN_RE.search(line)
        if wm:
            self.state.window_ms = int(wm.group(1))
            self.state.last_event = line
            return True

        self.state.last_event = line
        return True

    def drain_serial(self, max_lines: int = 8) -> int:
        count = 0
        for _ in range(max_lines):
            raw = self.transport.readline(timeout=0.02)
            if not raw:
                break
            text = raw.decode("ascii", "replace")
            if self.consume_line(text):
                count += 1
        return count

    def set_threshold(self, value: int) -> None:
        clamped = max(1, min(SG_MAX, int(value)))
        self.state.threshold = clamped
        self.send_raw(str(clamped))
        self.state.last_event = f"Sent threshold -> {clamped}"

    def set_speed(self, steps_s: float) -> None:
        clamped = max(400.0, min(6000.0, float(steps_s)))
        self.state.speed = clamped
        self.send_raw(f"f {clamped:.0f}")
        self.state.last_event = f"Sent speed -> {clamped:.0f} steps/s"

    def set_current(self, rms_ma: int) -> None:
        clamped = max(150, min(1500, int(rms_ma)))
        self.state.rms_ma = clamped
        self.send_raw(f"c {clamped}")
        self.state.last_event = f"Sent current -> {clamped} mA RMS"

    def set_window_ms(self, window_ms: int) -> None:
        clamped = max(30, min(600, int(window_ms)))
        self.state.window_ms = clamped
        self.send_raw(f"w {clamped}")
        self.state.last_event = f"Sent avg window -> {clamped} ms"

    def handle_key(self, key: str) -> bool:
        """Handle one live keypress; return ``False`` to quit."""

        if key in ("\x1b", "\x03", "q", "Q"):
            return False
        if key in (" ", "s", "S"):
            self.send_raw("s")
            self.state.running = not self.state.running
            self.state.last_event = "Toggled pause/resume"
        elif key in ("+", "="):
            self.set_threshold(self.state.threshold + 10)
        elif key in ("-", "_"):
            self.set_threshold(self.state.threshold - 10)
        elif key == "}":
            self.set_threshold(self.state.threshold + 1)
        elif key == "{":
            self.set_threshold(self.state.threshold - 1)
        elif key == "]":
            self.set_speed(self.state.speed + 100.0)
        elif key == "[":
            self.set_speed(self.state.speed - 100.0)
        elif key in ("c", "C"):
            self.set_current(self.state.rms_ma + 50)
        elif key in ("v", "V"):
            self.set_current(self.state.rms_ma - 50)
        elif key in (".", ">"):
            self.set_window_ms(self.state.window_ms + 30)
        elif key in (",", "<"):
            self.set_window_ms(self.state.window_ms - 30)
        elif key in ("r", "R"):
            self.state.reset_stats()
        else:
            self.state.last_event = f"Unknown key {key!r} (press Q or Esc to quit)"
        return True

    def execute_command(self, raw: str) -> None:
        """Execute an exact value entered at the ``:`` prompt."""

        text = raw.strip()
        if not text:
            return
        parts = text.split()
        head = parts[0].lower()
        if head in ("f", "spd", "speed") and len(parts) == 2:
            self.set_speed(float(parts[1]))
        elif head in ("c", "curr", "ma") and len(parts) == 2:
            self.set_current(int(round(float(parts[1]))))
        elif head in ("w", "win", "window") and len(parts) == 2:
            self.set_window_ms(int(round(float(parts[1]))))
        elif head == "s":
            self.send_raw("s")
        elif head.isdigit():
            self.set_threshold(int(head))
        else:
            self.send_raw(text)
            self.state.last_event = f"Sent raw: {text}"


def render_meter(sg: int | None, threshold: int, width: int = METER_WIDTH) -> tuple[str, str]:
    """Render an ASCII SG bar with a ``|`` marker at ``threshold``."""

    thr_pos = max(0, min(width - 1, int(round((threshold / SG_MAX) * (width - 1)))))
    fill = 0 if sg is None else max(0, min(width, int(round((sg / SG_MAX) * width))))
    chars = []
    for i in range(width):
        if i == thr_pos:
            chars.append("|")
        elif i < fill:
            chars.append("#")
        else:
            chars.append(".")
    bar = "[" + "".join(chars) + "]"
    pointer = " " * (thr_pos + 1) + f"^ thr={threshold}"
    return bar, pointer


def render_hud(tuner: StallTuner, *, clear_screen: bool = False) -> str:
    st = tuner.state
    prefix = "\033[2J\033[H" if clear_screen else "\033[H"
    state_str = f"RUNNING ({st.direction})" if st.running else "PAUSED"
    sg_str = f"{st.sg:3d}" if st.sg is not None else "---"
    min_str = f"{st.sg_min:3d}" if st.sg_min is not None else "---"
    max_str = f"{st.sg_max:3d}" if st.sg_max is not None else "---"
    shown_avg = st.avg_sg if st.avg_sg is not None else (int(round(st.sg_avg)) if st.sg_avg is not None else None)
    avg_str = f"{shown_avg:3d}" if shown_avg is not None else "---"
    bar, pointer = render_meter(shown_avg if shown_avg is not None else st.sg, st.threshold)
    flag = " [BELOW THR!]" if (shown_avg is not None and shown_avg < st.threshold) else ""

    lines = [
        "====================================================================",
        f"  THETA PURE-UART STALL TUNER   [{st.port_label}]",
        "====================================================================",
        f"  State:      {state_str:<26} UART: {st.uart_status}",
        f"  Avg SG:     {avg_str} / {SG_MAX} ({st.window_ms:3d} ms avg)  |  Raw={sg_str}  min={min_str}  max={max_str}{flag}",
        f"  Meter:      {bar}",
        f"              {pointer}",
        f"  Settings:   Thr={st.threshold:<3d} | Win={st.window_ms:3d}ms | Spd={st.speed:4.0f} st/s | Curr={st.rms_ma:4d} mA",
        f"  Stalls:     {st.stalls}",
        "--------------------------------------------------------------------",
        "  + / -   : Threshold +/-10     |  ] / [   : Speed +/-100 steps/s",
        "  } / {   : Threshold +/-1      |  C / V   : Current +/-50 mA RMS",
        "  . / ,   : Avg window +/-30ms  |  SPACE   : Pause / Resume",
        "  R       : Reset stats         |  :       : Exact (180, w 300, f 2500)",
        "  Q / Esc : Quit",
        "--------------------------------------------------------------------",
        f"  Event:  {st.last_event}",
    ]
    return prefix + "\n".join(f"{line}\033[K" for line in lines) + "\n"


def run_interactive(tuner: StallTuner) -> int:
    import os
    import select
    import termios
    import tty

    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    first = True
    try:
        tty.setraw(fd)
        while True:
            tuner.drain_serial()
            sys.stdout.write(render_hud(tuner, clear_screen=first).replace("\n", "\r\n"))
            sys.stdout.flush()
            first = False

            ready, _, _ = select.select([fd], [], [], 0.06)
            if not ready:
                continue
            key = os.read(fd, 1).decode("latin1", "ignore")
            try:
                if key == ":":
                    termios.tcsetattr(fd, termios.TCSADRAIN, old)
                    sys.stdout.write("\nEnter value (e.g. 180, f 2500, c 400, s): ")
                    sys.stdout.flush()
                    tuner.execute_command(input())
                    first = True
                    tty.setraw(fd)
                elif not tuner.handle_key(key):
                    break
            except ValueError as exc:
                tuner.state.last_event = f"Invalid input: {exc}"
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        sys.stdout.write("\nExiting stall tuner.\n")
        sys.stdout.flush()
    return 0


def _cli(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Flicker-free live terminal HUD for bench_stall_uart.ino."
    )
    parser.add_argument("--port", required=True, help="serial port (e.g. /dev/cu.usbmodem...)")
    parser.add_argument("--baud", type=int, default=115200)
    args = parser.parse_args(argv)

    from machine.transport import SerialTransport

    transport = SerialTransport(args.port, baud=args.baud, timeout=0.05)
    try:
        tuner = StallTuner(transport, port_label=args.port)
        return run_interactive(tuner)
    finally:
        transport.close()


if __name__ == "__main__":
    raise SystemExit(_cli())

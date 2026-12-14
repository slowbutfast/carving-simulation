"""Transport seam for the machine-control slice, plus its test doubles.

Production code only ever talks to a :class:`Transport`: ``write`` a datagram,
``readline`` the next reply, ``close`` the link. The real ``SerialTransport``
(lazy ``import serial``) lands with the sender; every test uses :class:`FakeGrbl`
or :class:`FakeTmc2209`, so the default tier needs neither ``pyserial`` nor a
serial port.

The fakes are deliberately small emulators of the two peers on the machine:

* :class:`FakeGrbl` speaks GRBL 1.1's line protocol (banner, ``$$``, ``$H``,
  ``$J=``, ``$X``, ``G10``), models the boot alarm state and the hard-limit
  lock, injects ``error:``/``ALARM:`` at a chosen program line, alarms at a
  configurable far-end position per axis, asserts the 128-byte RX budget and
  keeps a byte-complete log of everything the host sent.
* :class:`FakeTmc2209` is the single-wire UART peer: a register file, an 8-bit
  ``IFCNT`` writable start value, droppable writes and an optional echo of the
  bytes the host sent.
"""

from __future__ import annotations

from collections import deque
from typing import Protocol, runtime_checkable

__all__ = ["Transport", "SerialTransport", "FakeGrbl", "FakeTmc2209", "FakeBenchArduino"]


@runtime_checkable
class Transport(Protocol):
    """The only seam between host code and a peer."""

    def write(self, data: bytes) -> None: ...

    def readline(self, timeout: float | None = None) -> bytes: ...

    def close(self) -> None: ...


# ---------------------------------------------------------------------------
# Real serial transport
# ---------------------------------------------------------------------------


class SerialTransport:
    """A ``pyserial``-backed transport.

    ``import serial`` is deliberately inside ``__init__``: the default test tier
    must import every ``machine`` module without ``pyserial`` installed, and only
    a real run ever opens a port.
    """

    def __init__(self, port: str, baud: int = 115200, timeout: float = 5.0) -> None:
        import serial  # lazy: the only pyserial import in the package

        self._serial = serial.Serial(port=port, baudrate=baud, timeout=timeout)
        try:
            self._serial.reset_input_buffer()
        except AttributeError:  # some pyserial-compatible shims lack it
            pass

    def write(self, data: bytes) -> None:
        self._serial.write(bytes(data))
        flush = getattr(self._serial, "flush", None)
        if flush is not None:
            flush()

    def readline(self, timeout: float | None = None) -> bytes:
        if timeout is None:
            return bytes(self._serial.readline())
        previous = self._serial.timeout
        self._serial.timeout = timeout
        try:
            return bytes(self._serial.readline())
        finally:
            self._serial.timeout = previous

    def read(self, size: int, timeout: float | None = None) -> bytes:
        if timeout is None:
            return bytes(self._serial.read(size))
        previous = self._serial.timeout
        self._serial.timeout = timeout
        try:
            return bytes(self._serial.read(size))
        finally:
            self._serial.timeout = previous

    def close(self) -> None:
        self._serial.close()


# ---------------------------------------------------------------------------
# GRBL fake
# ---------------------------------------------------------------------------

#: Keys GRBL prints as integers rather than three-decimal floats.
_INT_SETTINGS = frozenset({0, 1, 2, 3, 4, 5, 6, 10, 13, 20, 21, 22, 23, 26, 31, 32})

#: The default ``$$`` for transport-only tests, equal to
#: ``grbl_settings.generate(load_config())`` on the committed configuration.
#: ``tests/test_machine_transport.py`` pins that equality so the pair cannot
#: drift again; sender tests pass the generator's own settings.
DEFAULT_GRBL_SETTINGS: dict[int, float] = {
    5: 0.0,
    20: 1.0,
    21: 1.0,
    22: 1.0,
    23: 2.0,
    24: 100.0,
    25: 1000.0,
    26: 250.0,
    27: 1.0,
    32: 0.0,
    100: 40.0,
    101: 118.66666666666667,
    102: 400.0,
    110: 3600.0,
    111: 3437.746770784939,
    112: 900.0,
    120: 200.0,
    121: 90.0,
    122: 50.0,
    130: 186.0,
    131: 340.0,
    132: 160.4909,
}

_RX_BUFFER_BYTES = 128
_RX_LIMIT = _RX_BUFFER_BYTES - 1


def _format_setting(key: int, value: object) -> str:
    if key in _INT_SETTINGS:
        return str(int(float(value)))
    return f"{float(value):.3f}"


class FakeGrbl:
    """A line-protocol emulator of GRBL 1.1 on an Arduino Uno.

    Unknown behaviour is intentionally *not* guessed: only the commands the
    machine-control slice relies on are modelled, so a test that reaches an
    unexpected command fails loudly instead of passing by accident.
    """

    BANNER = b"Grbl 1.1f ['$' for help]\r\n"

    def __init__(
        self,
        *,
        settings: dict[int, object] | None = None,
        fail_at_line: int | None = None,
        fail_response: str | bytes | None = None,
        alarm_positions: dict[str, float] | None = None,
    ) -> None:
        source = DEFAULT_GRBL_SETTINGS if settings is None else settings
        self.settings = {int(key): value for key, value in source.items()}
        self.fail_at_line = fail_at_line
        if fail_response is None:
            self.fail_response = b""
        elif isinstance(fail_response, str):
            self.fail_response = fail_response.encode("ascii")
        else:
            self.fail_response = bytes(fail_response)
        self.alarm_positions = {
            str(axis).upper(): float(position)
            for axis, position in (alarm_positions or {}).items()
        }

        # Byte-complete record of everything the host wrote.
        self.byte_log = bytearray()
        self.lines: list[str] = []
        self._line = bytearray()

        # Response segments: (raw reply bytes, length of the line that caused it).
        self._segments: deque[tuple[bytes, int]] = deque()
        self._current = bytearray()

        # Character-counting accounting.
        self.unacked_bytes = 0
        self.max_unacked = 0
        self.rx_overrun = False

        # State machine.
        self.state = "alarm"  # HOMING_INIT_LOCK: power-up alarm until $H/$X.
        self.hard_limit_locked = False
        self.position = {"X": 0.0, "Y": 0.0, "Z": 0.0}
        self.travel = {"X": 0.0, "Y": 0.0, "Z": 0.0}
        self.work_offset = {"X": 0.0, "Y": 0.0, "Z": 0.0}
        self.alarm_axis: str | None = None
        self.alarm_position: float | None = None
        self.feed_hold = False
        self.resets = 0
        self.program_line = 0
        self._counting = False

        self._segments.append((self.BANNER, 0))

    # -- Transport -----------------------------------------------------------

    def write(self, data: bytes) -> None:
        for byte in bytes(data):
            self.byte_log.append(byte)
            if byte == 0x18:  # soft reset
                self._reset()
            elif byte == ord("!"):
                self.feed_hold = True
            elif byte == ord("?"):
                self._segments.append((self._status_report(), 0))
            elif byte == 0x0A:  # end of line
                line = bytes(self._line)
                self._line.clear()
                self.lines.append(line.decode("ascii", "replace"))
                self._process_line(line)
            elif byte == 0x0D:
                continue
            else:
                self._line.append(byte)

    def readline(self, timeout: float | None = None) -> bytes:
        if not self._current:
            while self._segments and not self._current:
                response, line_length = self._segments.popleft()
                self.unacked_bytes = max(0, self.unacked_bytes - line_length)
                self._current.extend(response)
        if not self._current:
            return b""
        newline = self._current.find(b"\n")
        if newline < 0:
            out = bytes(self._current)
            self._current.clear()
            return out
        out = bytes(self._current[: newline + 1])
        del self._current[: newline + 1]
        return out

    def close(self) -> None:
        return None

    # -- helpers used by tests ----------------------------------------------

    def assert_rx_accounting(self) -> None:
        if self.rx_overrun or self.max_unacked > _RX_LIMIT:
            raise AssertionError(
                "RX buffer overrun: "
                f"{self.max_unacked} unacknowledged byte(s) exceeds {_RX_LIMIT}"
            )

    def inject_alarm(self, code: int = 1) -> None:
        """Enter the hard-limit alarm the way the limit ISR does."""

        self.state = "alarm"
        self.hard_limit_locked = True
        self._segments.append((f"ALARM:{code}\r\n".encode("ascii"), 0))

    # -- internals -----------------------------------------------------------

    def _reset(self) -> None:
        self.resets += 1
        self._line.clear()
        self._segments.clear()
        self._current.clear()
        self.unacked_bytes = 0
        self.state = "alarm"
        self.hard_limit_locked = False
        self.position = {"X": 0.0, "Y": 0.0, "Z": 0.0}
        self.travel = {"X": 0.0, "Y": 0.0, "Z": 0.0}
        self.alarm_axis = None
        self.alarm_position = None
        self.feed_hold = False
        # The program-line ordinal is *not* cleared: a soft reset (0x18) run in
        # response to an alarm must not erase which program line caused it.
        self._counting = False
        self._segments.append((self.BANNER, 0))

    def _status_report(self) -> bytes:
        report = (
            f"<{'Idle' if self.state == 'idle' else 'Alarm'}"
            f"|MPos:{self.position['X']:.3f},{self.position['Y']:.3f},"
            f"{self.position['Z']:.3f}|FS:0,0>\r\n"
        )
        return report.encode("ascii")

    def _ack(self, response: bytes, line: bytes | None) -> None:
        length = 0 if line is None else len(line) + 1
        self.unacked_bytes += length
        self.max_unacked = max(self.max_unacked, self.unacked_bytes)
        if self.unacked_bytes > _RX_LIMIT:
            self.rx_overrun = True
        self._segments.append((response, length))

    def _process_line(self, line: bytes) -> None:
        text = line.decode("ascii", "replace").strip()
        if not text:
            self._ack(b"ok\r\n", line)
            return

        # A hard-limit alarm blocks every line but the serial reset/status,
        # matching protocol.c's critical-event loop (only EXEC_RESET escapes).
        if self.hard_limit_locked:
            self._ack(b"error:9\r\n", line)
            return

        if text.startswith("$"):
            self._system_command(text, line)
            return

        # Program lines: count from G21, the post-processor's preamble head.
        if text.startswith("G21"):
            self._counting = True
            self.program_line = 1
        elif self._counting:
            self.program_line += 1

        if (
            self._counting
            and self.fail_at_line is not None
            and self.program_line == self.fail_at_line
            and self.fail_response
        ):
            if self.fail_response.startswith(b"ALARM:"):
                self.state = "alarm"
                self.hard_limit_locked = True
            self._ack(self.fail_response + b"\r\n", line)
            return

        if text.startswith("G10"):
            self._parse_g10(text)
        self._ack(b"ok\r\n", line)

    def _system_command(self, text: str, line: bytes) -> None:
        if text == "$$":
            body = "".join(
                f"${key}={_format_setting(key, value)}\r\n"
                for key, value in sorted(self.settings.items())
            )
            self._ack(body.encode("ascii") + b"ok\r\n", line)
        elif text == "$H":
            self.state = "idle"
            self.position = {"X": 0.0, "Y": 0.0, "Z": 0.0}
            self.travel = {"X": 0.0, "Y": 0.0, "Z": 0.0}
            self._ack(b"ok\r\n", line)
        elif text == "$X":
            self.state = "idle"
            self._ack(b"ok\r\n", line)
        elif text.startswith("$J="):
            self._jog(text[3:], line)
        elif text in ("$G", "$I", "$N", "$#"):
            self._ack(b"ok\r\n", line)
        else:
            self._ack(b"error:3\r\n", line)

    def _jog(self, body: str, line: bytes) -> None:
        compact = body.replace(" ", "").upper()
        incremental = "G91" in compact
        for axis in ("X", "Y", "Z"):
            index = compact.find(axis)
            if index < 0:
                continue
            value_text = compact[index + 1 :]
            for stop in ("X", "Y", "Z", "F", "G", "M"):
                stop_index = value_text.find(stop)
                if stop_index >= 0:
                    value_text = value_text[:stop_index]
            try:
                value = float(value_text)
            except ValueError:
                self._ack(b"error:20\r\n", line)
                return
            delta = value if incremental else value - self.position[axis]
            travel = self.travel[axis] + delta
            far = self.alarm_positions.get(axis)
            if far is not None and abs(travel) >= far:
                signed = far if travel >= 0 else -far
                self.travel[axis] = signed
                self.position[axis] = signed
                self.alarm_axis = axis
                self.alarm_position = signed
                self.state = "alarm"
                self.hard_limit_locked = True
                self._ack(b"ALARM:1\r\n", line)
                return
            self.travel[axis] = travel
            self.position[axis] = travel
        self._ack(b"ok\r\n", line)

    def _parse_g10(self, text: str) -> None:
        compact = text.replace(" ", "").upper()
        for axis in ("X", "Y", "Z"):
            index = compact.find(axis)
            if index < 0:
                continue
            value_text = compact[index + 1 :]
            for stop in ("X", "Y", "Z", "P", "L"):
                stop_index = value_text.find(stop)
                if stop_index >= 0:
                    value_text = value_text[:stop_index]
            try:
                self.work_offset[axis] = float(value_text)
            except ValueError:
                continue


# ---------------------------------------------------------------------------
# TMC2209 fake
# ---------------------------------------------------------------------------

_SYNC = 0x05


def _crc8(data: bytes) -> int:
    """TMC2209 CRC8-ATM: polynomial 0x07, initial 0, LSB first."""

    crc = 0
    for byte in data:
        current = byte
        for _ in range(8):
            if ((crc >> 7) ^ (current & 0x01)) & 0x01:
                crc = ((crc << 1) ^ 0x07) & 0xFF
            else:
                crc = (crc << 1) & 0xFF
            current >>= 1
    return crc


class FakeTmc2209:
    """The single-wire UART peer: a register file with an 8-bit write counter."""

    def __init__(
        self,
        *,
        registers: dict[int, int] | None = None,
        ifcnt: int = 0,
        drop_writes: object = (),
        echo: bool = False,
    ) -> None:
        self.registers = {int(key): int(value) & 0xFFFFFFFF for key, value in (registers or {}).items()}
        self.ifcnt = int(ifcnt) & 0xFF
        self.registers[0x02] = self.ifcnt
        self.drop_writes = set(drop_writes)
        self.echo = echo

        self.byte_log = bytearray()
        self.write_log: list[tuple[int, int]] = []
        self._in = bytearray()
        self._out = bytearray()

    # -- Transport -----------------------------------------------------------

    def write(self, data: bytes) -> None:
        self.byte_log.extend(data)
        self._in.extend(data)
        while self._drain_one():
            pass

    def read(self, size: int, timeout: float | None = None) -> bytes:
        out = bytes(self._out[:size])
        del self._out[:size]
        return out

    def readline(self, timeout: float | None = None) -> bytes:
        out = bytes(self._out)
        self._out.clear()
        return out

    def close(self) -> None:
        return None

    # -- internals -----------------------------------------------------------

    def _drain_one(self) -> bool:
        if len(self._in) < 4:
            return False
        is_write = bool(self._in[2] & 0x80)
        needed = 8 if is_write else 4
        if len(self._in) < needed:
            return False
        frame = bytes(self._in[:needed])
        del self._in[:needed]

        if self.echo:
            self._out.extend(frame)

        register = frame[2] & 0x7F
        if is_write:
            value = int.from_bytes(frame[3:7], "big")
            if register not in self.drop_writes:
                self.registers[register] = value & 0xFFFFFFFF
                self.write_log.append((register, value))
                # IFCNT counts every successful write datagram and wraps at 8 bits.
                self.ifcnt = (self.ifcnt + 1) & 0xFF
                self.registers[0x02] = self.ifcnt
        else:
            value = self.registers.get(register, 0) & 0xFFFFFFFF
            reply = bytes([_SYNC, 0xFF, register]) + value.to_bytes(4, "big")
            reply += bytes([_crc8(reply)])
            self._out.extend(reply)
        return True


# ---------------------------------------------------------------------------
# Bench-calibration Arduino fake (matches bench_calibrate.ino)
# ---------------------------------------------------------------------------


class FakeBenchArduino:
    """Line-protocol emulator of ``bench_calibrate.ino`` on Arduino Uno R4 WiFi."""

    BANNER = b"CarverBench 1.0 [UnoR4 TMC2209 1/8, SERVO D13, UART Serial1]\r\n"

    def __init__(
        self,
        *,
        uart_ok: bool = True,
        sg_value: int = 260,
        stall_steps: int = 1200,
        stall_sg: int = 12,
        limit_states: dict[str, int] | None = None,
    ) -> None:
        self.uart_ok = uart_ok
        self.sg_value = int(sg_value)
        self.stall_steps = int(stall_steps)
        self.stall_sg = int(stall_sg)
        self.limit_states = {"X": 1, "Y": 1, "Z": 1, **(limit_states or {})}

        self.enabled = True
        self.positions = {"X": 0, "Y": 0, "Z": 0}
        self.inverted = {"X": False, "Y": False, "Z": False}
        self.max_speed = 1200.0
        self.accel = 1200.0
        self.theta_rms_ma = 600
        self.servo_us = 1500
        self.lines: list[str] = []
        self._line = bytearray()
        self._out: deque[bytes] = deque([self.BANNER, b"ok\r\n"])

    def write(self, data: bytes) -> None:
        for byte in bytes(data):
            if byte == 0x18:
                self._out.append(b"STOPPED\r\nok\r\n")
            elif byte == 0x0A:
                line = self._line.decode("ascii", "replace").strip()
                self._line.clear()
                self.lines.append(line)
                self._handle(line)
            elif byte != 0x0D:
                self._line.append(byte)

    def readline(self, timeout: float | None = None) -> bytes:
        if not self._out:
            return b""
        chunk = self._out.popleft()
        nl = chunk.find(b"\n")
        if nl >= 0 and nl + 1 < len(chunk):
            self._out.appendleft(chunk[nl + 1 :])
            return chunk[: nl + 1]
        return chunk

    def close(self) -> None:
        return None

    def _emit(self, text: str) -> None:
        self._out.append(text.encode("ascii"))

    def _handle(self, line: str) -> None:
        if not line:
            self._emit("ok\r\n")
            return
        parts = line.split()
        cmd = parts[0].upper()
        if cmd == "PING":
            self._emit("PONG\r\nok\r\n")
        elif cmd == "STATUS":
            mask = (int(self.inverted["X"]) | (int(self.inverted["Y"]) << 1)
                    | (int(self.inverted["Z"]) << 2))
            self._emit(
                f"EN={int(self.enabled)} POS={self.positions['X']},"
                f"{self.positions['Y']},{self.positions['Z']} INV={mask} "
                f"SPEED={self.max_speed:.1f} ACCEL={self.accel:.1f} "
                f"SERVOUS={self.servo_us} UART={int(self.uart_ok)}\r\nok\r\n"
            )
        elif cmd == "EN" and len(parts) == 2:
            self.enabled = parts[1] != "0"
            self._emit("ok\r\n")
        elif cmd == "DIR" and len(parts) == 3 and parts[1].upper() in self.inverted:
            self.inverted[parts[1].upper()] = parts[2] != "0"
            self._emit("ok\r\n")
        elif cmd == "STEP" and len(parts) == 3 and parts[1].upper() in self.positions:
            axis = parts[1].upper()
            delta = int(round(float(parts[2])))
            self.positions[axis] += delta
            self._emit(f"DONE {axis} {self.positions[axis]}\r\nok\r\n")
        elif cmd == "JOG" and len(parts) == 3 and parts[1].upper() in self.positions:
            axis = parts[1].upper()
            delta = int(round(float(parts[2])))
            self.positions[axis] += delta
            self._emit("ok\r\n")
        elif cmd == "REV" and len(parts) == 3 and parts[1].upper() in self.positions:
            axis = parts[1].upper()
            delta = int(round(float(parts[2]) * 1600.0))
            self.positions[axis] += delta
            self._emit(f"DONE {axis} {self.positions[axis]}\r\nok\r\n")
        elif cmd == "SPEED" and len(parts) == 3:
            self.max_speed = float(parts[1])
            self.accel = float(parts[2])
            self._emit("ok\r\n")
        elif cmd == "SERVOUS" and len(parts) == 2:
            self.servo_us = max(500, min(2500, int(round(float(parts[1])))))
            self._emit(f"SERVOUS {self.servo_us}\r\nok\r\n")
        elif cmd == "SERVO" and len(parts) == 2:
            deg = max(0.0, min(270.0, float(parts[1])))
            self.servo_us = int(round(500.0 + (deg / 270.0) * 2000.0))
            self._emit(f"SERVOUS {self.servo_us}\r\nok\r\n")
        elif cmd == "SG":
            ver = 0x21 if self.uart_ok else 0x00
            self._emit(f"SG={self.sg_value} VER=0x{ver:02X} RMS={self.theta_rms_ma} MOV=0\r\nok\r\n")
        elif cmd == "CURR" and len(parts) == 2:
            if not self.uart_ok:
                self._emit("err:uart_unavailable\r\n")
            else:
                self.theta_rms_ma = max(150, min(1200, int(round(float(parts[1])))))
                self._emit(f"CURR {self.theta_rms_ma}\r\nok\r\n")
        elif cmd == "SGTHR" and len(parts) == 2:
            thr = max(1, min(510, int(round(float(parts[1])))))
            self._emit(f"SGTHR {thr}\r\nok\r\n")
        elif cmd == "STALLTEST" and len(parts) >= 4:
            if not self.uart_ok:
                self._emit("err:uart_unavailable\r\n")
            else:
                stalled = 1 if self.stall_steps <= int(parts[3]) else 0
                steps = min(self.stall_steps, int(parts[3]))
                self._emit(f"STALL {stalled} STEPS={steps} SG={self.stall_sg}\r\nok\r\n")
        elif cmd == "LIMITS":
            ls = self.limit_states
            self._emit(f"LIMITS X={ls['X']} Y={ls['Y']} Z={ls['Z']}\r\nok\r\n")
        elif cmd in ("STOP", "HELP", "SWEEP"):
            self._emit("ok\r\n")
        else:
            self._emit(f"err:unknown_cmd:{cmd}\r\n")

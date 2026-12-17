"""Live keyboard and command-line manual jog controller for the carver.

Auto-detects whether the connected Uno R4 WiFi is running
``bench_calibrate.ino`` (``CarverBench`` banner) or ``carver_r4.ino``
(``Grbl 1.1`` banner) and gives single-keypress nudging on X (``r``), Y
(``theta``), Z (``h``), and the D13 tilt servo, plus a ``:`` prompt for exact
moves and Spacebar E-STOP (``0x18``).

Imports ``pyserial`` lazily via ``machine.transport.SerialTransport`` so tests
run against ``FakeBenchArduino`` / ``FakeGrbl`` without hardware.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from machine import drivetrain, safety
from machine.bench import BenchClient, BenchError, servo_us_to_s

STEP_PRESETS: tuple[tuple[float, float, int], ...] = (
    (0.5, 1.0, 5),     # [1] fine
    (2.0, 5.0, 20),    # [2] medium (default)
    (10.0, 15.0, 50),  # [3] coarse
    (25.0, 45.0, 100), # [4] large
)
SPEED_PRESETS: tuple[float, ...] = (600.0, 1200.0, 2600.0, 4000.0, 6000.0)
BENCH_ACCEL_MULTIPLIER = 2.5


class JogError(RuntimeError):
    """A controller command failed during manual jogging."""


@dataclass
class JogState:
    mode: str  # "bench" or "grbl"
    port_label: str
    preset_index: int = 1
    speed_index: int = 2
    pos_x: float = 0.0
    pos_y: float = 0.0
    pos_z: float = 0.0
    servo_us: int = safety.DEFAULT_ENVELOPE.servo_vertical_us
    motors_enabled: bool = True
    soft_bounds_enabled: bool = False
    x_anchored: bool = False
    z_anchored: bool = False
    theta_rms_ma: int = 600
    sg_threshold: int = 140
    sg_watch: bool = True
    y_moving: bool = False
    last_sg: int | None = None
    min_sg: int | None = None
    uart_ver: int | None = None
    last_info: str = "Ready."

    @property
    def linear_step_mm(self) -> float:
        return STEP_PRESETS[self.preset_index][0]

    @property
    def theta_step_deg(self) -> float:
        return STEP_PRESETS[self.preset_index][1]

    @property
    def servo_step_us(self) -> int:
        return STEP_PRESETS[self.preset_index][2]

    @property
    def speed(self) -> float:
        return SPEED_PRESETS[self.speed_index]


class JogController:
    """Protocol-agnostic manual jog driver over any ``Transport``."""

    def __init__(
        self,
        transport: Any,
        config: Mapping[str, Any],
        *,
        port_label: str = "transport",
        timeout: float = 10.0,
        calibration: Mapping[str, Any] | str | None = None,
    ) -> None:
        self.transport = transport
        self.config = config
        self.timeout = float(timeout)
        self.steps = drivetrain.steps_per_unit(config, calibration=calibration)
        self.servo_cfg = config["machine"]["servo"]
        cal_dict = (
            calibration
            if isinstance(calibration, Mapping)
            else drivetrain.load_calibration(calibration)
        )
        self.envelope = safety.load_envelope(cal_dict)
        self.min_us = self.envelope.servo_outward_us
        self.max_us = self.envelope.servo_inward_us

        mode, banner = self._detect_firmware()
        self.mode = mode
        self.banner = banner
        self.bench = BenchClient(transport, timeout=timeout) if mode == "bench" else None
        self.state = JogState(mode=mode, port_label=port_label)

        if mode == "grbl":
            # Unlock boot alarm if homing is enabled so bench jogs work immediately.
            self._grbl_cmd("$X")
            self.state.sg_watch = False
        elif self.bench is not None:
            self.bench.enable(True)
            self.bench.set_speed(
                self.state.speed, self.state.speed * BENCH_ACCEL_MULTIPLIER
            )
            try:
                self.poll_sg_only()
            except BenchError:
                pass

    def _readline(self, timeout: float | None = None) -> str:
        raw = self.transport.readline(
            timeout=self.timeout if timeout is None else timeout
        )
        if not raw:
            return ""
        return raw.decode("ascii", "replace").strip()

    def _detect_firmware(self) -> tuple[str, str]:
        # 1. Check for an immediate boot banner (fresh reset or test fakes).
        for _ in range(4):
            line = self._readline(timeout=0.25)
            if not line:
                break
            if "CarverBench" in line:
                self._readline(timeout=0.25)
                return "bench", line
            if "Grbl" in line:
                return "grbl", line

        # 2. Uno R4 WiFi doesn't always auto-reset on serial open: actively probe!
        self.transport.write(b"PING\n")
        for _ in range(6):
            line = self._readline(timeout=0.4)
            if not line:
                break
            if "CarverBench" in line or line == "PONG":
                self._readline(timeout=0.25)
                return "bench", "CarverBench (probed via PING)"
            if "Grbl" in line:
                return "grbl", line
            if line.startswith("error:"):
                # GRBL/carver_r4 rejects PING with error: -> confirm via $I.
                self.transport.write(b"$I\n")
                for _ in range(6):
                    info = self._readline(timeout=0.4)
                    if "VER:" in info or info == "ok":
                        return "grbl", info or "Grbl (probed)"
                return "grbl", "Grbl (probed)"

        # 3. Fallback GRBL status/info probe (in case controller was in GRBL alarm).
        self.transport.write(b"$I\n")
        for _ in range(6):
            line = self._readline(timeout=0.4)
            if not line:
                break
            if "VER:" in line or "Grbl" in line or line == "ok":
                return "grbl", line

        raise JogError(
            "no CarverBench or Grbl reply received; verify bench_calibrate or "
            "carver_r4 is flashed on this port at 115200 baud"
        )

    def _grbl_cmd(self, line: str) -> list[str]:
        self.transport.write((line.strip() + "\n").encode("ascii"))
        replies: list[str] = []
        for _ in range(200):
            text = self._readline()
            if not text:
                continue
            if text == "ok":
                return replies
            if text.startswith(("error:", "ALARM:")):
                raise JogError(f"GRBL rejected {line!r}: {text}")
            replies.append(text)
        raise JogError(f"timed out waiting for GRBL reply to {line!r}")

    def jog_axis(self, axis: str, delta: float) -> str:
        """Move ``r`` (X, mm), ``theta`` (Y, deg), or ``h`` (Z, mm) by ``delta``."""

        axis_map = {"x": "r", "r": "r", "y": "theta", "theta": "theta", "z": "h", "h": "h"}
        key = axis_map.get(axis.lower())
        if key is None:
            raise JogError(f"unknown axis {axis!r}")
        letter = {"r": "X", "theta": "Y", "h": "Z"}[key]

        if self.state.soft_bounds_enabled:
            next_x = self.state.pos_x + (delta if key == "r" else 0.0)
            next_z = self.state.pos_z + (delta if key == "h" else 0.0)
            err = safety.check_relative_pose(
                next_x,
                next_z,
                self.state.servo_us,
                self.envelope,
                check_x=(key == "r" and self.state.x_anchored),
                check_z=(key == "h" and self.state.z_anchored),
            )
            if err is not None:
                self.state.last_info = f"SOFT LIMIT BLOCKED: {err}"
                return self.state.last_info

        if self.mode == "bench":
            assert self.bench is not None
            microsteps = int(round(delta * self.steps[key].steps_per_unit))
            if microsteps == 0:
                self.state.last_info = f"{letter} delta too small (<1 microstep)"
                return self.state.last_info
            try:
                # Non-blocking JOG returns ok immediately so rapid taps blend smoothly.
                self.bench.command(f"JOG {letter} {microsteps}")
            except BenchError as exc:
                msg = str(exc)
                if "err:limit_" in msg:
                    self.state.last_info = (
                        f"LIMIT HIT on {letter} ({key}) — blocked! Jog opposite direction to back off."
                    )
                    return self.state.last_info
                if "unknown_cmd" in msg:
                    # Backwards fallback if older bench_calibrate sketch is flashed.
                    self.bench.step(letter, microsteps)
                else:
                    raise JogError(msg) from exc
        else:
            self._grbl_cmd(f"$J=G91 {letter}{delta:.3f} F{self.state.speed:.1f}")

        if key == "r":
            self.state.pos_x += delta
            unit = "mm"
        elif key == "theta":
            self.state.pos_y += delta
            unit = "deg"
        else:
            self.state.pos_z += delta
            unit = "mm"
        self.state.last_info = f"Moved {letter} ({key}) {delta:+.2f} {unit}"
        return self.state.last_info

    def set_servo_us(self, us: int) -> str:
        clamped = self.envelope.clamp_servo_us(int(us))
        if self.state.soft_bounds_enabled and self.state.x_anchored:
            err = safety.check_relative_pose(
                self.state.pos_x,
                self.state.pos_z,
                clamped,
                self.envelope,
                check_x=True,
                check_z=False,
            )
            if err is not None:
                self.state.last_info = f"SERVO BLOCKED: {err}"
                return self.state.last_info
        s_val = servo_us_to_s(clamped, self.servo_cfg)
        if self.mode == "bench":
            assert self.bench is not None
            try:
                clamped = self.bench.set_servo_us(clamped)
            except BenchError as exc:
                raise JogError(str(exc)) from exc
        else:
            self._grbl_cmd(f"M3 S{s_val:.1f}")
        self.state.servo_us = clamped
        self.state.last_info = f"Servo -> {clamped} us (S{s_val:.1f})"
        return self.state.last_info

    def nudge_servo(self, delta_us: int) -> str:
        return self.set_servo_us(self.state.servo_us + delta_us)

    def set_speed_index(self, index: int) -> str:
        self.state.speed_index = max(0, min(len(SPEED_PRESETS) - 1, index))
        if self.mode == "bench":
            assert self.bench is not None
            self.bench.set_speed(
                self.state.speed, self.state.speed * BENCH_ACCEL_MULTIPLIER
            )
        self.state.last_info = f"Speed -> {self.state.speed:.0f}"
        return self.state.last_info

    def toggle_motors(self) -> str:
        if self.mode != "bench":
            self.state.last_info = "Motor enable toggle is bench_calibrate only"
            return self.state.last_info
        assert self.bench is not None
        self.state.motors_enabled = not self.state.motors_enabled
        self.bench.enable(self.state.motors_enabled)
        self.state.last_info = f"Motors {'ENABLED' if self.state.motors_enabled else 'DISABLED'}"
        return self.state.last_info

    def estop(self) -> str:
        self.transport.write(b"\x18")
        self.state.last_info = "E-STOP (0x18) sent!"
        return self.state.last_info

    def poll_status(self) -> str:
        if self.mode == "bench":
            assert self.bench is not None
            sg, ver = self.bench.read_sg()
            lim = self.bench.read_limits()
            self.state.last_sg = sg
            self.state.uart_ver = ver
            self.state.min_sg = sg if self.state.min_sg is None else min(self.state.min_sg, sg)
            self.state.last_info = (
                f"UART=0x{ver:02X} SG={sg} (min={self.state.min_sg}) "
                f"RMS={self.state.theta_rms_ma}mA Limits(X={lim.get('X')},Y={lim.get('Y')},Z={lim.get('Z')})"
            )
            return self.state.last_info
        self.transport.write(b"?")
        status = self._readline()
        self.state.last_info = status or "No status reply"
        return self.state.last_info

    def poll_sg_only(self) -> int | None:
        """Fast non-intrusive SG_RESULT sample used by Live SG Watch."""

        if self.mode != "bench" or self.bench is None:
            return None
        info = self.bench.read_sg_info()
        sg = info["sg"]
        self.state.last_sg = sg
        self.state.uart_ver = info["ver"]
        self.state.y_moving = bool(info["moving"])
        if self.state.y_moving:
            self.state.min_sg = sg if self.state.min_sg is None else min(self.state.min_sg, sg)
        return sg

    def set_theta_current_ma(self, ma: int) -> str:
        if self.mode != "bench" or self.bench is None:
            self.state.last_info = "Live RMS current adjustment is bench_calibrate only"
            return self.state.last_info
        clamped = max(150, min(1200, int(ma)))
        replies = self.bench.command(f"CURR {clamped}")
        for line in replies:
            if line.startswith("CURR "):
                clamped = int(line.split()[1])
        self.state.theta_rms_ma = clamped
        self.state.last_info = f"Theta TMC2209 current -> {clamped} mA RMS"
        return self.state.last_info

    def set_sg_threshold(self, value: int) -> str:
        clamped = max(1, min(510, int(value)))
        if self.mode == "bench" and self.bench is not None:
            replies = self.bench.command(f"SGTHR {clamped}")
            for line in replies:
                if line.startswith("SGTHR "):
                    clamped = int(line.split()[1])
        else:
            self._grbl_cmd(f"$140={clamped}")
        self.state.sg_threshold = clamped
        self.state.last_info = f"Theta stall threshold -> {clamped}"
        return self.state.last_info

    def run_stall_probe(
        self, threshold: int | None = None, max_steps: int = 4800, speed: float = 2600.0
    ) -> str:
        if self.mode != "bench" or self.bench is None:
            self.state.last_info = "Stall probe is bench_calibrate only (use $H on carver_r4)"
            return self.state.last_info
        thr = self.state.sg_threshold if threshold is None else int(threshold)
        res = self.bench.stall_test(speed, thr, max_steps, self.state.theta_rms_ma)
        self.state.last_sg = res.get("sg")
        self.state.last_info = (
            f"StallTest @{self.state.theta_rms_ma}mA (thr={thr}): "
            f"stalled={res.get('stalled')} steps={res.get('steps')} SG={res.get('sg')}"
        )
        return self.state.last_info

    def handle_key(self, key: str) -> bool:
        """Process one keypress; return ``False`` to quit."""

        if key in ("\x1b", "\x03", "k", "K"):
            return False
        if key == " ":
            self.estop()
            return True
        if key in ("1", "2", "3", "4"):
            self.state.preset_index = int(key) - 1
            self.state.last_info = (
                f"Preset [{key}]: linear={self.state.linear_step_mm} mm, "
                f"theta={self.state.theta_step_deg} deg, servo={self.state.servo_step_us} us"
            )
            return True
        if key == "[":
            self.set_speed_index(self.state.speed_index - 1)
            return True
        if key == "]":
            self.set_speed_index(self.state.speed_index + 1)
            return True
        if key in ("a", "A", "LEFT"):
            self.jog_axis("r", -self.state.linear_step_mm)
        elif key in ("d", "D", "RIGHT"):
            self.jog_axis("r", self.state.linear_step_mm)
        elif key in ("j", "J"):
            self.jog_axis("theta", -self.state.theta_step_deg)
        elif key in ("l", "L"):
            self.jog_axis("theta", self.state.theta_step_deg)
        elif key in ("w", "W", "UP"):
            self.jog_axis("h", self.state.linear_step_mm)
        elif key in ("s", "S", "DOWN"):
            self.jog_axis("h", -self.state.linear_step_mm)
        elif key in ("q", "Q"):
            self.nudge_servo(-self.state.servo_step_us)
        elif key in ("e", "E"):
            self.nudge_servo(self.state.servo_step_us)
        elif key in ("c", "C"):
            self.set_servo_us(self.envelope.servo_vertical_us)
        elif key in ("b", "B"):
            self.state.soft_bounds_enabled = not self.state.soft_bounds_enabled
            state_txt = "ON" if self.state.soft_bounds_enabled else "OFF"
            self.state.last_info = (
                f"Soft safety limits {state_txt} "
                f"(Z>={self.envelope.safe_z_min_mm:.0f}mm, "
                f"X<=r_max({self.envelope.safe_r_max_mm(self.state.servo_us):.0f}mm))"
            )
        elif key in ("m", "M"):
            self.toggle_motors()
        elif key in ("p", "P"):
            self.poll_status()
        elif key in ("g", "G"):
            self.state.sg_watch = not self.state.sg_watch
            if self.state.sg_watch:
                self.state.min_sg = None
                self.poll_sg_only()
                self.state.last_info = "Live SG Watch ON (spin Y with J/L or :rev y 5 to watch SG drop)"
            else:
                self.state.last_info = "Live SG Watch OFF"
        elif key in ("-", "_"):
            self.set_theta_current_ma(self.state.theta_rms_ma - 100)
        elif key in ("+", "="):
            self.set_theta_current_ma(self.state.theta_rms_ma + 100)
        elif key in (",", "<"):
            self.set_sg_threshold(self.state.sg_threshold - 10)
        elif key in (".", ">"):
            self.set_sg_threshold(self.state.sg_threshold + 10)
        elif key in ("t", "T"):
            self.run_stall_probe()
        else:
            self.state.last_info = f"Unknown key {key!r} (press K or Esc to quit)"
        return True

    def execute_command(self, raw: str) -> str:
        """Execute an exact text command entered at the ``:`` prompt."""

        text = raw.strip()
        if not text:
            return self.state.last_info
        parts = text.split()
        cmd = parts[0].lower()

        if cmd in ("x", "r", "y", "theta", "z", "h") and len(parts) == 2:
            return self.jog_axis(cmd, float(parts[1]))
        if cmd == "us" and len(parts) == 2:
            return self.set_servo_us(int(round(float(parts[1]))))
        if cmd == "deg" and len(parts) == 2:
            deg = max(0.0, min(float(self.servo_cfg["range_deg"]), float(parts[1])))
            us = int(round(self.min_us + (deg / float(self.servo_cfg["range_deg"])) * (self.max_us - self.min_us)))
            return self.set_servo_us(us)
        if cmd == "s" and len(parts) == 2:
            s_val = max(0.0, min(float(self.servo_cfg["s_max"]), float(parts[1])))
            us = int(round(self.min_us + (s_val / float(self.servo_cfg["s_max"])) * (self.max_us - self.min_us)))
            return self.set_servo_us(us)
        if cmd == "rev" and len(parts) == 3 and self.mode == "bench":
            assert self.bench is not None
            # Use non-blocking JOG so Live SG Watch can print SG while Y spins!
            steps = int(round(float(parts[2]) * 1600.0))
            self.bench.command(f"JOG {parts[1].upper()} {steps}")
            self.state.last_info = f"Spinning {parts[1].upper()} by {float(parts[2]):+.2f} rev ({steps:+d} steps)"
            return self.state.last_info
        if cmd == "curr" and len(parts) == 2:
            return self.set_theta_current_ma(int(round(float(parts[1]))))
        if cmd in ("thr", "thresh", "sgthr") and len(parts) == 2:
            return self.set_sg_threshold(int(round(float(parts[1]))))
        if cmd == "stall":
            thr = int(parts[1]) if len(parts) >= 2 else self.state.sg_threshold
            max_st = int(parts[2]) if len(parts) >= 3 else 4800
            spd = float(parts[3]) if len(parts) >= 4 else 2600.0
            return self.run_stall_probe(threshold=thr, max_steps=max_st, speed=spd)
        if cmd == "zero":
            self.state.pos_x = self.state.pos_y = self.state.pos_z = 0.0
            self.state.x_anchored = True
            self.state.z_anchored = True
            self.state.soft_bounds_enabled = True
            if self.mode == "grbl":
                self._grbl_cmd("G10 L20 P1 X0 Y0 Z0")
            self.state.last_info = (
                "Zeroed at X-/Z+ switches (0,0,0) — soft limits ARMED "
                f"(Z>={self.envelope.safe_z_min_mm:.0f}mm, "
                f"X<={self.envelope.safe_r_max_mm(self.state.servo_us):.0f}mm)"
            )
            return self.state.last_info
        if cmd == "zerox":
            self.state.pos_x = 0.0
            self.state.x_anchored = True
            self.state.soft_bounds_enabled = True
            self.state.last_info = "Anchored X=0 at X- switch (X soft limit ARMED)"
            return self.state.last_info
        if cmd == "zeroz":
            self.state.pos_z = 0.0
            self.state.z_anchored = True
            self.state.soft_bounds_enabled = True
            self.state.last_info = (
                f"Anchored Z=0 at Z+ top switch (Z floor >= {self.envelope.safe_z_min_mm:.0f} mm ARMED)"
            )
            return self.state.last_info
        if cmd == "home" and self.mode == "grbl":
            self._grbl_cmd("$H")
            self.state.pos_x = self.state.pos_y = self.state.pos_z = 0.0
            self.state.last_info = "Homed ($H)"
            return self.state.last_info
        if cmd == "raw" and len(parts) >= 2:
            raw_cmd = text.split(None, 1)[1]
            replies = self.bench.command(raw_cmd) if self.mode == "bench" and self.bench else self._grbl_cmd(raw_cmd)
            self.state.last_info = " | ".join(replies) if replies else "ok"
            return self.state.last_info
        raise JogError(
            f"unrecognized command {text!r} (try: x 10, y -15, z 5, us 1500, deg 135, s 500, rev y 1, zero, raw <cmd>)"
        )


def render_hud(ctrl: JogController, *, clear_screen: bool = False) -> str:
    st = ctrl.state
    s_val = servo_us_to_s(st.servo_us, ctrl.servo_cfg)
    p_min = float(ctrl.servo_cfg["pulse_min_us"])
    p_max = float(ctrl.servo_cfg["pulse_max_us"])
    deg = (st.servo_us - p_min) / (p_max - p_min) * float(ctrl.servo_cfg["range_deg"])
    unit_spd = "steps/s" if st.mode == "bench" else "units/min"
    motor_str = "ON" if st.motors_enabled else "OFF"
    r_max_now = ctrl.envelope.safe_r_max_mm(st.servo_us)
    bounds_str = (
        f"ARMED (X<=+{r_max_now:.0f}mm, Z>={ctrl.envelope.safe_z_min_mm:.0f}mm)"
        if st.soft_bounds_enabled
        else "off (run :zero at X-/Z+ or press B)"
    )
    prefix = "\033[2J\033[H" if clear_screen else "\033[H"
    sg_str = f"{st.last_sg:3d}" if st.last_sg is not None else "---"
    min_str = f"{st.min_sg:3d}" if st.min_sg is not None else "---"
    ver_str = f"0x{st.uart_ver:02X}" if st.uart_ver is not None else "----"
    watch_str = "LIVE" if st.sg_watch else "off "
    if not st.y_moving:
        sg_flag = " (idle)"
    elif st.last_sg is not None and st.last_sg < st.sg_threshold:
        sg_flag = " [STALL!]"
    else:
        sg_flag = " (moving)"
    lines = [
        "====================================================================",
        f"  CARVER MANUAL JOG   [{st.mode} | {st.port_label}]",
        "====================================================================",
        f"  Pos:    X(r)={st.pos_x:+8.2f} mm   Y(th)={st.pos_y:+8.2f} deg   Z(h)={st.pos_z:+8.2f} mm",
        f"  Bounds: {bounds_str}",
        f"  Servo:  {st.servo_us:4d} us   (S={s_val:5.1f} / {deg:5.1f} deg)   Motors: {motor_str}",
        f"  Theta:  SG={sg_str} (min={min_str}, thr={st.sg_threshold}) [{watch_str}] UART={ver_str}  {st.theta_rms_ma:4d} mA{sg_flag}",
        f"  Step:   [{st.preset_index + 1}] X/Z={st.linear_step_mm:g} mm | Y={st.theta_step_deg:g} deg | Servo={st.servo_step_us} us",
        f"  Speed:  {st.speed:.0f} {unit_spd}",
        "--------------------------------------------------------------------",
        "  A/D or <-/-> : X (r)  - / +  |  1 2 3 4 : Step size (fine->coarse)",
        "  J / L        : Y (th) - / +  |  [ / ]   : Speed slower / faster",
        "  W/S or Up/Dn : Z (h)  + / -  |  - / +   : Theta torque (mA +/-100)",
        "  Q / E        : Servo  - / +  |  , / .   : SG threshold -/+10",
        "  C / M        : Down(1560)/Mot|  G / T   : Live SG Watch / StallTest",
        "  B / P        : Bounds / Poll |  :       : Cmd (zero, zerox, zeroz)",
        "  SPACE        : E-STOP (0x18) |  K / Esc : Quit",
        "--------------------------------------------------------------------",
        f"  Status: {st.last_info}",
    ]
    return prefix + "\n".join(f"{line}\033[K" for line in lines) + "\n"


def _read_single_key(fd: int, timeout: float | None = None) -> str | None:
    import os
    import select

    if timeout is not None:
        ready, _, _ = select.select([fd], [], [], timeout)
        if not ready:
            return None

    ch = os.read(fd, 1).decode("latin1", "ignore")
    if ch == "\x1b":
        # Distinguish Escape keypress vs arrow-key ANSI sequence (\x1b[A/B/C/D).
        ready, _, _ = select.select([fd], [], [], 0.02)
        if ready:
            seq = os.read(fd, 2).decode("latin1", "ignore")
            arrows = {"[A": "UP", "[B": "DOWN", "[C": "RIGHT", "[D": "LEFT"}
            return arrows.get(seq, "\x1b")
    # Drop extra buffered key-repeats so releasing a held key stops promptly.
    while True:
        ready, _, _ = select.select([fd], [], [], 0.0)
        if not ready:
            break
        os.read(fd, 1)
    return ch


def run_interactive(ctrl: JogController) -> int:
    import termios
    import tty

    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    first = True
    try:
        tty.setraw(fd)
        while True:
            sys.stdout.write(render_hud(ctrl, clear_screen=first).replace("\n", "\r\n"))
            sys.stdout.flush()
            first = False
            poll_timeout = 0.12 if ctrl.state.sg_watch else None
            key = _read_single_key(fd, timeout=poll_timeout)
            if key is None:
                try:
                    ctrl.poll_sg_only()
                except (JogError, BenchError) as exc:
                    ctrl.state.last_info = f"SG poll error: {exc}"
                continue
            try:
                if key == ":":
                    termios.tcsetattr(fd, termios.TCSADRAIN, old)
                    sys.stdout.write(
                        "\nCommand (x 10, y -15, z 5, rev y 5, curr 800, stall 110, us 1700, zero): "
                    )
                    sys.stdout.flush()
                    line = input()
                    ctrl.execute_command(line)
                    first = True
                    tty.setraw(fd)
                else:
                    if not ctrl.handle_key(key):
                        break
            except (JogError, BenchError, ValueError) as exc:
                ctrl.state.last_info = f"ERROR: {exc}"
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        sys.stdout.write("\nExiting manual jog.\n")
        sys.stdout.flush()
    return 0


def _cli(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Live keyboard & command manual jog controller for Uno R4 WiFi."
    )
    parser.add_argument("--port", required=True, help="serial port (e.g. /dev/cu.usbmodem...)")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--config", default=None)
    parser.add_argument("--calibration", default=None)
    args = parser.parse_args(argv)

    import machine_config
    from machine.transport import SerialTransport

    config = (
        machine_config.load_config(args.config)
        if args.config
        else machine_config.load_config()
    )
    transport = SerialTransport(args.port, baud=args.baud, timeout=10.0)
    try:
        ctrl = JogController(
            transport,
            config,
            port_label=args.port,
            calibration=args.calibration,
        )
        return run_interactive(ctrl)
    except JogError as exc:
        print(f"machine.jog: {exc}", file=sys.stderr)
        return 2
    finally:
        transport.close()


if __name__ == "__main__":
    raise SystemExit(_cli())

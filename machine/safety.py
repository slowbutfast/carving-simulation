"""Measured physical safety envelope & coupled (r, servo) limit enforcement.

All raw measurements are anchored to physical limit switches on the Uno R4 WiFi
rig (recorded 2026-12-14):

- Servo MG90D-270 (500..2500 us = 0..270 deg, S0..S1000):
    * Flat outward:   820 us  (S160.0 /  43.2 deg)
    * Vertical down: 1560 us  (S530.0 / 143.1 deg)
    * Flat inward:   2240 us  (S870.0 / 234.9 deg)
- Height Z(h) from top Z+ switch (Z_Home_Switch), tip pointing down (1560 us):
    * Baseplate contact (~0 mm clearance): -104.0 mm
    * Enforced safe floor (4.0 mm headroom): -100.0 mm
- Radius X(r) from inner X- switch (Switch_SS-5GL:1):
    * Tip flat outward (820 us):  +172.0 mm -> safe max +168.0 mm (4.0 mm headroom)
    * Tip flat inward  (2240 us): +150.0 mm -> safe max +146.0 mm (4.0 mm headroom)
    * Intermediate servo angles interpolate linearly between 168.0 mm and 146.0 mm.

Isolated module: stdlib only, zero imports from ``serial``, ``toolpath``, or ``server``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping


@dataclass(frozen=True)
class SafetyEnvelope:
    """Measured physical extremes plus safety headroom (all distances in mm)."""

    # Raw measured switch-anchored extremes
    z_baseplate_from_top_mm: float = -104.0
    r_max_outward_from_xmin_mm: float = 172.0
    r_max_inward_from_xmin_mm: float = 150.0

    # Measured servo orientations (microseconds, 500..2500 us = S0..S1000)
    servo_outward_us: int = 820
    servo_vertical_us: int = 1560
    servo_inward_us: int = 2240

    # Safety headroom applied inside each physical extreme
    z_headroom_mm: float = 4.0
    r_headroom_mm: float = 4.0

    @property
    def safe_z_min_mm(self) -> float:
        """Lowest safe Z coordinate relative to the top Z+ limit switch."""

        return self.z_baseplate_from_top_mm + self.z_headroom_mm

    @property
    def safe_z_max_mm(self) -> float:
        """Top Z+ switch anchor."""

        return 0.0

    @property
    def safe_r_min_mm(self) -> float:
        """Inner X- switch anchor."""

        return 0.0

    @property
    def safe_r_max_outward_mm(self) -> float:
        return self.r_max_outward_from_xmin_mm - self.r_headroom_mm

    @property
    def safe_r_max_inward_mm(self) -> float:
        return self.r_max_inward_from_xmin_mm - self.r_headroom_mm

    def safe_r_max_mm(self, servo_us: float) -> float:
        """Interpolated safe X(r) maximum from X- switch for ``servo_us``."""

        lo_us = float(self.servo_outward_us)
        hi_us = float(self.servo_inward_us)
        t = (float(servo_us) - lo_us) / (hi_us - lo_us)
        t = max(0.0, min(1.0, t))
        return (
            self.safe_r_max_outward_mm * (1.0 - t)
            + self.safe_r_max_inward_mm * t
        )

    def clamp_servo_us(self, us: int) -> int:
        return max(self.servo_outward_us, min(self.servo_inward_us, int(us)))


DEFAULT_ENVELOPE = SafetyEnvelope()


def load_envelope(calibration: Mapping[str, Any] | None = None) -> SafetyEnvelope:
    """Build a :class:`SafetyEnvelope`, overlaying ``calibration['safety_envelope']``."""

    if not calibration or not isinstance(calibration.get("safety_envelope"), Mapping):
        return DEFAULT_ENVELOPE
    raw = calibration["safety_envelope"]
    base = DEFAULT_ENVELOPE
    return SafetyEnvelope(
        z_baseplate_from_top_mm=float(
            raw.get("z_baseplate_from_top_mm", base.z_baseplate_from_top_mm)
        ),
        r_max_outward_from_xmin_mm=float(
            raw.get("r_max_outward_from_xmin_mm", base.r_max_outward_from_xmin_mm)
        ),
        r_max_inward_from_xmin_mm=float(
            raw.get("r_max_inward_from_xmin_mm", base.r_max_inward_from_xmin_mm)
        ),
        servo_outward_us=int(raw.get("servo_outward_us", base.servo_outward_us)),
        servo_vertical_us=int(raw.get("servo_vertical_us", base.servo_vertical_us)),
        servo_inward_us=int(raw.get("servo_inward_us", base.servo_inward_us)),
        z_headroom_mm=float(raw.get("z_headroom_mm", base.z_headroom_mm)),
        r_headroom_mm=float(raw.get("r_headroom_mm", base.r_headroom_mm)),
    )


def check_servo_us(us: float, env: SafetyEnvelope = DEFAULT_ENVELOPE) -> str | None:
    """Return an error reason if ``us`` lies outside the measured safe servo span."""

    if us < env.servo_outward_us or us > env.servo_inward_us:
        return (
            f"servo {us:.0f} us outside safe mechanical range "
            f"[{env.servo_outward_us}..{env.servo_inward_us}] us"
        )
    return None


def check_relative_pose(
    x_from_xmin_mm: float,
    z_from_ztop_mm: float,
    servo_us: float,
    env: SafetyEnvelope = DEFAULT_ENVELOPE,
    *,
    check_x: bool = True,
    check_z: bool = True,
) -> str | None:
    """Validate a switch-anchored ``(X, Z, servo_us)`` pose against ``env``.

    Returns ``None`` if safe, or a descriptive refusal string naming the bound.
    """

    servo_err = check_servo_us(servo_us, env)
    if servo_err is not None:
        return servo_err

    if check_z:
        if z_from_ztop_mm < env.safe_z_min_mm - 1e-6:
            return (
                f"Z={z_from_ztop_mm:.2f} mm breaches baseplate safety floor "
                f"({env.safe_z_min_mm:.1f} mm from Z+ switch; "
                f"raw baseplate {env.z_baseplate_from_top_mm:.1f} mm + "
                f"{env.z_headroom_mm:.1f} mm headroom)"
            )
        if z_from_ztop_mm > env.safe_z_max_mm + 1e-6:
            return (
                f"Z={z_from_ztop_mm:+.2f} mm exceeds top Z+ switch anchor "
                f"({env.safe_z_max_mm:.1f} mm)"
            )

    if check_x:
        r_max = env.safe_r_max_mm(servo_us)
        if x_from_xmin_mm < env.safe_r_min_mm - 1e-6:
            return (
                f"X={x_from_xmin_mm:.2f} mm is past inner X- switch anchor "
                f"({env.safe_r_min_mm:.1f} mm)"
            )
        if x_from_xmin_mm > r_max + 1e-6:
            return (
                f"X={x_from_xmin_mm:+.2f} mm exceeds safe r_max ({r_max:.1f} mm "
                f"from X- switch at servo {servo_us:.0f} us)"
            )
    return None

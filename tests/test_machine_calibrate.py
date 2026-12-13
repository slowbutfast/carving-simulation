"""Measured calibration and the firmware/wiring record (spec requirements).

The calibration routine lands with the driver; these tests fix its surface:
``calibrate.run(config, grbl=..., tmc=..., operator=..., out_path=...)`` writing
``machine_calibration.json`` only on full success.
"""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

import machine_config
from machine import calibrate
from machine.transport import FakeGrbl, FakeTmc2209

ROOT = Path(__file__).resolve().parents[1]
FIRMWARE = ROOT / "machine" / "firmware"


def _config() -> dict:
    config = machine_config.load_config()
    config["machine"]["servo"]["neutral_s"] = 700.0
    return config


class _Operator:
    def __init__(
        self,
        measured_deg: float = 182.0,
        neutral_ok: bool = True,
        measured_mm: dict[str, float] | None = None,
    ) -> None:
        self.measured_deg = measured_deg
        self.neutral_ok = neutral_ok
        self.measured_mm = measured_mm or {"r": 50.0, "h": 40.0}

    def measure_distance_mm(self, axis: str, commanded_mm: float) -> float:
        return self.measured_mm.get(axis, commanded_mm)

    def measure_angle_deg(self) -> float:
        return self.measured_deg

    def confirm_neutral(self, _s: float) -> bool:
        return self.neutral_ok


class _AlarmOnRatioGrbl(FakeGrbl):
    """Raises an unexpected ALARM:3 on the 180-degree ratio move."""

    def _jog(self, body: str, line: bytes) -> None:
        compact = body.replace(" ", "").upper()
        index = compact.find("Y")
        if index >= 0:
            value_text = compact[index + 1 :]
            for stop in ("X", "Y", "Z", "F", "G"):
                at = value_text.find(stop)
                if at >= 0:
                    value_text = value_text[:at]
            try:
                value = float(value_text)
            except ValueError:
                value = 0.0
            if abs(value) >= 179.0:
                self.state = "alarm"
                self.hard_limit_locked = True
                self._ack(b"ALARM:3\r\n", line)
                return
        super()._jog(body, line)


def _run(config, grbl, operator=None, out_path=None, tmc=None):
    tmc = tmc or FakeTmc2209(echo=True)
    return calibrate.run(
        config,
        grbl=grbl,
        tmc=tmc,
        operator=operator or _Operator(),
        out_path=out_path,
    )


class MeasuredCalibrationTest(unittest.TestCase):
    def _fake(self, **kwargs):
        positions = {"X": 182.4, "Y": 338.0, "Z": 160.0}
        positions.update(kwargs.pop("alarm_positions", {}))
        return FakeGrbl(alarm_positions=positions, **kwargs)

    def test_travel_is_measured_against_a_simulated_machine(self):
        config = _config()
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "machine_calibration.json"
            result = _run(config, self._fake(), out_path=out)
            self.assertTrue(result.ok, result.message)
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertAlmostEqual(data["r"]["travel_mm"], 182.4, delta=5.0)
            self.assertTrue(data["r"]["verified"])
            self.assertEqual(data["r"]["method"], "far-end jog")
            self.assertTrue(data["h"]["verified"])
            self.assertTrue(data["theta"]["verified"])

    def test_a_discrete_steps_unit_error_is_caught_by_travel(self):
        config = _config()
        fake = self._fake(alarm_positions={"X": 93.0})
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "machine_calibration.json"
            result = _run(config, fake, out_path=out)
            self.assertFalse(result.ok)
            self.assertIn("0.5", result.message)
            self.assertIn("r", result.message)
            self.assertIn("2", result.message)
            self.assertFalse(out.exists())

    def test_a_far_end_alarm_is_recovered_with_a_reset(self):
        config = _config()
        fake = self._fake()
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "machine_calibration.json"
            result = _run(config, fake, out_path=out)
            self.assertTrue(result.ok, result.message)
            self.assertGreaterEqual(fake.resets, 1)

    def test_the_theta_ratio_move_stays_inside_travel(self):
        config = _config()
        fake = self._fake()
        operator = _Operator(measured_deg=182.0)
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "machine_calibration.json"
            result = _run(config, fake, operator=operator, out_path=out)
            self.assertTrue(result.ok, result.message)
            data = json.loads(out.read_text(encoding="utf-8"))
            current = 200 * 8 * (534 / 20) / 360
            self.assertAlmostEqual(
                data["theta"]["steps_per_unit"], current * 180.0 / 182.0, places=3
            )
            pull_off = float(config["machine"]["homing"]["pull_off"])
            self.assertLessEqual(abs(fake.travel["Y"]), 180.0 + pull_off + 1.0)

    def test_an_unexpected_alarm_aborts_calibration(self):
        config = _config()
        fake = _AlarmOnRatioGrbl(alarm_positions={"X": 182.4, "Y": 338.0, "Z": 160.0})
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "machine_calibration.json"
            result = _run(config, fake, out_path=out)
            self.assertFalse(result.ok)
            self.assertFalse(out.exists())

    def test_no_jog_step_exceeds_travel_plus_five(self):
        config = _config()
        fake = self._fake()
        with tempfile.TemporaryDirectory() as directory:
            _run(config, fake, out_path=Path(directory) / "cal.json")
        spans = {
            "X": config["limits"]["r_limits_mm"],
            "Y": config["limits"]["theta_limits_deg"],
            "Z": config["limits"]["h_limits_mm"],
        }
        for line in fake.lines:
            if not line.startswith("$J="):
                continue
            for axis in ("X", "Y", "Z"):
                match = re.search(rf"{axis}(-?\d+(?:\.\d+)?)", line.replace(" ", ""))
                if not match:
                    continue
                span = abs(float(spans[axis][1]) - float(spans[axis][0]))
                self.assertLessEqual(abs(float(match.group(1))), span + 5.0)

    def test_servo_neutral_commands_m3_before_confirming(self):
        config = _config()
        fake = self._fake()
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "cal.json"
            result = _run(config, fake, out_path=out)
            self.assertTrue(result.ok, result.message)
        self.assertTrue(
            any(line.startswith("M3 S") for line in fake.lines),
            f"expected live M3 S command during servo calibration, got {fake.lines}",
        )

    def test_bench_calibration_runs_without_homing_and_writes_verified_steps(self):
        config = _config()
        fake = FakeGrbl()
        operator = _Operator(measured_deg=91.0, measured_mm={"r": 50.5, "h": 40.0})
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "machine_calibration.json"
            result = calibrate.run_bench(
                config, grbl=fake, operator=operator, out_path=out
            )
            self.assertTrue(result.ok, result.message)
            self.assertNotIn("$H", fake.lines)
            self.assertIn("$X", fake.lines)
            self.assertTrue(any(line.startswith("M3 S") for line in fake.lines))
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertAlmostEqual(data["r"]["steps_per_unit"], 40.0 * 50.0 / 50.5, places=3)
            self.assertAlmostEqual(data["h"]["steps_per_unit"], 400.0, places=3)
            self.assertEqual(data["r"]["method"], "bench-grbl")
            self.assertNotIn("travel", data)


class FirmwareRecordTest(unittest.TestCase):
    def test_wiring_covers_every_switch_and_driver_signal(self):
        wiring = (FIRMWARE / "WIRING.md").read_text(encoding="utf-8")
        for token in (
            "Switch_SS-5GL:1",
            "Switch_SS-5GL:2",
            "Switch_SS-5GL:3",
            "Z_Home_Switch",
            "Serial1",
            "PDN_UART",
            "1 kΩ",
            "SG_RESULT",
            "D13",
            "1/8",
        ):
            self.assertIn(token, wiring)
        for axis in ("r", "theta", "h"):
            self.assertIn(axis, wiring)

    def test_firmware_readme_and_sketches_are_present(self):
        readme = (FIRMWARE / "README.md").read_text(encoding="utf-8")
        self.assertIn("arduino:renesas_uno:unor4wifi", readme)
        self.assertIn("$32=0", readme)
        self.assertIn("SG_RESULT", readme)
        for rel in (
            "sketches/bench_smoke/bench_smoke.ino",
            "sketches/bench_stall_uart/bench_stall_uart.ino",
            "sketches/bench_calibrate/bench_calibrate.ino",
            "sketches/carver_r4/carver_r4.ino",
            "sketches/carver_r4/motion.h",
            "sketches/carver_r4/homing.h",
            "sketches/carver_r4/tmc_uart.h",
        ):
            self.assertTrue((FIRMWARE / rel).is_file(), f"missing {rel}")


if __name__ == "__main__":
    unittest.main(verbosity=2)

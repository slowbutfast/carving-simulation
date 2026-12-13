"""Switchless Uno R4 WiFi bench calibration tests (``machine.bench``)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import machine_config
from machine import bench, drivetrain, grbl_settings, postprocess
from machine.transport import FakeBenchArduino


class _FakeBenchOperator:
    def __init__(
        self,
        *,
        rev_ok: dict[str, bool] | None = None,
        dir_ok: dict[str, bool] | None = None,
        measured: dict[str, float] | None = None,
        neutral_us: int = 1500,
    ) -> None:
        self.rev_ok = {"r": True, "theta": True, "h": True, **(rev_ok or {})}
        self.dir_ok = {"r": True, "theta": True, "h": True, **(dir_ok or {})}
        self.measured = {"r": 50.0, "h": 40.0, "theta": 90.0, **(measured or {})}
        self.neutral_us = neutral_us

    def confirm_revolution(self, axis: str, _letter: str) -> bool:
        return self.rev_ok[axis]

    def confirm_direction(self, axis: str, _letter: str, _expected: str) -> bool:
        return self.dir_ok[axis]

    def measure_travel(self, axis: str, _commanded: float, _unit: str) -> float:
        return self.measured[axis]

    def choose_servo_neutral_us(
        self, client: bench.BenchClient, _start_us: int, _min_us: int, _max_us: int
    ) -> int:
        return client.set_servo_us(self.neutral_us)


class BenchMathTest(unittest.TestCase):
    def test_servo_us_converts_linearly_to_grbl_s(self):
        servo = machine_config.load_config()["machine"]["servo"]
        self.assertAlmostEqual(bench.servo_us_to_s(500.0, servo), 0.0)
        self.assertAlmostEqual(bench.servo_us_to_s(1500.0, servo), 500.0)
        self.assertAlmostEqual(bench.servo_us_to_s(1900.0, servo), 700.0)
        self.assertAlmostEqual(bench.servo_us_to_s(2500.0, servo), 1000.0)
        with self.assertRaises(bench.BenchError):
            bench.servo_us_to_s(300.0, servo)

    def test_direction_mask_packs_r_theta_h_bits(self):
        self.assertEqual(bench.direction_mask_from_flags({}), 0)
        self.assertEqual(
            bench.direction_mask_from_flags({"r": True, "theta": False, "h": True}),
            5,
        )
        self.assertEqual(
            bench.direction_mask_from_flags({"r": False, "theta": True, "h": False}),
            2,
        )


class BenchCalibrationTest(unittest.TestCase):
    def test_full_bench_calibration_writes_valid_calibration_file_and_round_trips(self):
        config = machine_config.load_config()
        fake = FakeBenchArduino(sg_value=268)
        op = _FakeBenchOperator(
            dir_ok={"r": False, "theta": True, "h": False},  # invert X & Z -> $3=5
            measured={"r": 50.2, "h": 39.8, "theta": 91.5},
            neutral_us=1900,  # -> S=700
        )
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "machine_calibration.json"
            result = bench.run_calibration(config, transport=fake, operator=op, out_path=out)
            self.assertTrue(result.ok, result.message)
            self.assertTrue(out.is_file())
            data = json.loads(out.read_text(encoding="utf-8"))

            self.assertEqual(data["direction_invert_mask"], 5)
            self.assertAlmostEqual(data["servo_neutral_s"], 700.0)
            self.assertEqual(data["servo"]["neutral_us"], 1900)
            self.assertAlmostEqual(data["r"]["steps_per_unit"], 40.0 * 50.0 / 50.2, places=3)
            self.assertAlmostEqual(data["h"]["steps_per_unit"], 400.0 * 40.0 / 39.8, places=3)
            self.assertEqual(data["theta"]["uart_version"], "0x21")
            self.assertEqual(data["theta"]["idle_sg"], 268)

            # Verify output integrates cleanly with drivetrain, grbl_settings, postprocess
            steps = drivetrain.steps_per_unit(config, calibration=out)
            for axis in ("r", "theta", "h"):
                self.assertTrue(steps[axis].verified)
            settings = {
                s.n: s.value for s in grbl_settings.generate(config, calibration=out)
            }
            self.assertEqual(int(settings[3]), 5)
            self.assertAlmostEqual(settings[100], data["r"]["steps_per_unit"], places=3)

            frames = [
                {
                    "t": 0.0,
                    "r": 40.0,
                    "theta": 0.0,
                    "h": 200.0,
                    "phi": 0.0,
                    "z_s": 140.0,
                    "is_rapid": False,
                    "stage": "roughing",
                },
                {
                    "t": 0.1,
                    "r": 41.0,
                    "theta": 0.0,
                    "h": 200.0,
                    "phi": 0.0,
                    "z_s": 140.0,
                    "is_rapid": False,
                    "stage": "roughing",
                },
            ]
            prog = postprocess.postprocess(frames, config, calibration=data)
            self.assertIn("M3 S700", prog.lines)

    def test_discrete_microstep_mismatch_refuses_before_writing(self):
        config = machine_config.load_config()
        fake = FakeBenchArduino()
        op = _FakeBenchOperator(measured={"r": 25.0, "h": 40.0, "theta": 90.0})
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "machine_calibration.json"
            result = bench.run_calibration(config, transport=fake, operator=op, out_path=out)
            self.assertFalse(result.ok)
            self.assertIn("0.50", result.message)
            self.assertIn("x2", result.message)
            self.assertFalse(out.exists())

    def test_revolution_check_failure_aborts_before_writing(self):
        config = machine_config.load_config()
        fake = FakeBenchArduino()
        op = _FakeBenchOperator(rev_ok={"r": True, "theta": False, "h": True})
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / "machine_calibration.json"
            result = bench.run_calibration(config, transport=fake, operator=op, out_path=out)
            self.assertFalse(result.ok)
            self.assertIn("theta", result.message)
            self.assertFalse(out.exists())

    def test_stall_test_client_command(self):
        fake = FakeBenchArduino(stall_steps=1450, stall_sg=14)
        client = bench.BenchClient(fake)
        client.wait_for_banner()
        res = client.stall_test(1200.0, 110, 4800, 400)
        self.assertEqual(res["stalled"], 1)
        self.assertEqual(res["steps"], 1450)
        self.assertEqual(res["sg"], 14)


if __name__ == "__main__":
    unittest.main(verbosity=2)

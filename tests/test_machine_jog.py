"""Tests for the live keyboard & command manual jog controller (``machine.jog``)."""

from __future__ import annotations

import unittest

import machine_config
from machine import jog
from machine.transport import FakeBenchArduino, FakeGrbl


class JogBenchBackendTest(unittest.TestCase):
    def setUp(self) -> None:
        self.config = machine_config.load_config()
        self.fake = FakeBenchArduino(sg_value=270)
        self.ctrl = jog.JogController(
            self.fake, self.config, port_label="fake-bench", calibration={}
        )

    def test_auto_detects_bench_firmware(self):
        self.assertEqual(self.ctrl.mode, "bench")
        self.assertIn("CarverBench", self.ctrl.banner)

    def test_keyboard_jog_converts_mm_and_deg_to_microsteps(self):
        # Default preset [2]: linear=2.0 mm, theta=5.0 deg, servo=20 us
        # At 1/8 microsteps: r=40 steps/mm -> 80 steps; h=400 steps/mm -> 800 steps
        self.ctrl.handle_key("d")  # +X 2.0 mm -> +80 microsteps
        self.ctrl.handle_key("w")  # +Z 2.0 mm -> +800 microsteps
        self.ctrl.handle_key("j")  # -Y 5.0 deg -> -593 microsteps
        self.ctrl.handle_key("e")  # servo +20 us -> 1520 us

        self.assertEqual(self.fake.positions["X"], 80)
        self.assertEqual(self.fake.positions["Z"], 800)
        self.assertEqual(self.fake.positions["Y"], -round(5.0 * 200 * 8 * (534 / 20) / 360))
        self.assertEqual(self.fake.servo_us, 1520)
        self.assertAlmostEqual(self.ctrl.state.pos_x, 2.0)
        self.assertAlmostEqual(self.ctrl.state.pos_z, 2.0)
        self.assertAlmostEqual(self.ctrl.state.pos_y, -5.0)

    def test_presets_speed_toggle_and_poll(self):
        self.ctrl.handle_key("3")  # coarse: 10 mm
        self.ctrl.handle_key("a")  # -X 10 mm -> -400 microsteps
        self.assertEqual(self.fake.positions["X"], -400)

        self.ctrl.handle_key("]")  # faster speed
        self.assertEqual(self.fake.max_speed, 4000.0)

        self.ctrl.handle_key("RIGHT")
        self.assertEqual(self.fake.positions["X"], 0)  # -400 + 400 (preset 3 = 10mm)

        self.ctrl.handle_key("m")  # disable motors
        self.assertFalse(self.fake.enabled)

        info = self.ctrl.poll_status()
        self.assertIn("SG=270", info)
        self.assertIn("0x21", info)

    def test_exact_commands_and_estop(self):
        self.ctrl.execute_command("x 10")
        self.assertEqual(self.fake.positions["X"], 400)
        self.ctrl.execute_command("us 1900")
        self.assertEqual(self.fake.servo_us, 1900)
        self.ctrl.execute_command("deg 0")
        self.assertEqual(self.fake.servo_us, 500)
        self.ctrl.execute_command("rev y 1")
        self.assertEqual(self.fake.positions["Y"], 1600)
        self.ctrl.handle_key("+")  # 600 -> 700 mA
        self.assertEqual(self.fake.theta_rms_ma, 700)
        self.ctrl.execute_command("curr 900")
        self.assertEqual(self.fake.theta_rms_ma, 900)
        self.ctrl.handle_key(".")  # 180 -> 190
        self.assertEqual(self.ctrl.state.sg_threshold, 190)
        self.ctrl.execute_command("thr 155")
        self.assertEqual(self.ctrl.state.sg_threshold, 155)
        self.assertTrue(self.ctrl.state.sg_watch)  # Live SG Watch is ON by default in bench mode
        self.assertEqual(self.ctrl.state.last_sg, 270)
        self.ctrl.handle_key("g")  # toggle OFF
        self.assertFalse(self.ctrl.state.sg_watch)
        self.ctrl.handle_key("g")  # toggle back ON
        self.assertTrue(self.ctrl.state.sg_watch)
        self.ctrl.handle_key("t")  # run stall probe
        self.assertIn("stalled=1", self.ctrl.state.last_info)
        self.assertTrue(self.ctrl.handle_key(" "))
        self.assertFalse(self.ctrl.handle_key("k"))

    def test_hud_renders_cleanly(self):
        hud = jog.render_hud(self.ctrl)
        self.assertIn("CARVER MANUAL JOG", hud)
        self.assertIn("1500 us", hud)
        self.assertIn("SG=270", hud)
        self.assertIn("UART=0x21", hud)

    def test_limit_rejection_reports_status_without_advancing_position(self):
        orig_handle = self.fake._handle

        def _blocked(line: str) -> None:
            if line.startswith("JOG Z"):
                self.fake._emit("err:limit_Z\r\n")
            else:
                orig_handle(line)

        self.fake._handle = _blocked
        info = self.ctrl.jog_axis("h", 2.0)
        self.assertIn("LIMIT HIT on Z", info)
        self.assertAlmostEqual(self.ctrl.state.pos_z, 0.0)


class JogGrblBackendTest(unittest.TestCase):
    def setUp(self) -> None:
        self.config = machine_config.load_config()
        self.fake = FakeGrbl()
        self.ctrl = jog.JogController(
            self.fake, self.config, port_label="fake-grbl", calibration={}
        )

    def test_auto_detects_grbl_and_emits_jog_and_m3(self):
        self.assertEqual(self.ctrl.mode, "grbl")
        self.assertIn("$X", self.fake.lines)

        self.ctrl.handle_key("d")  # +X 2.0 mm
        self.ctrl.execute_command("us 1900")  # S=700.0
        self.ctrl.execute_command("zero")

        self.assertTrue(any(line.startswith("$J=G91 X2.000") for line in self.fake.lines))
        self.assertIn("M3 S700.0", self.fake.lines)
        self.assertIn("G10 L20 P1 X0 Y0 Z0", self.fake.lines)
        self.assertIn("<Idle", self.ctrl.poll_status())


if __name__ == "__main__":
    unittest.main(verbosity=2)

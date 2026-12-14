"""Unit tests for the live Theta pure-UART stall tuner HUD (``machine.stall_tuner``)."""

from __future__ import annotations

import unittest
from collections import deque

from machine import stall_tuner


class _FakeStallSerial:
    def __init__(self, lines: list[bytes] | None = None) -> None:
        self._in: deque[bytes] = deque(lines or [])
        self.sent: list[str] = []

    def write(self, data: bytes) -> None:
        self.sent.append(data.decode("ascii"))

    def readline(self, timeout: float | None = None) -> bytes:
        return self._in.popleft() if self._in else b""

    def close(self) -> None:
        return None


class StallTunerTest(unittest.TestCase):
    def test_parses_telemetry_and_tracks_stats(self):
        fake = _FakeStallSerial(
            [
                b"UART OK (0x21) - Pure UART stall-reverse active (no DIAG wire).\r\n",
                b"SG=270  thresh=180  rms_mA=600  spd=2600\r\n",
                b"SG=120  thresh=180  rms_mA=600  spd=2600\r\n",
                b">>> STALL DETECTED (UART)! Reversing -> REVERSE (-)\r\n",
            ]
        )
        tuner = stall_tuner.StallTuner(fake, port_label="fake-port")
        self.assertEqual(tuner.drain_serial(), 4)
        st = tuner.state
        self.assertEqual(st.sg, 120)
        self.assertEqual(st.sg_min, 120)
        self.assertEqual(st.sg_max, 270)
        self.assertAlmostEqual(st.sg_avg, 195.0)
        self.assertEqual(st.threshold, 180)
        self.assertEqual(st.rms_ma, 600)
        self.assertAlmostEqual(st.speed, 2600.0)
        self.assertEqual(st.stalls, 1)
        self.assertEqual(st.direction, "REVERSE (-)")

    def test_keypress_and_exact_commands_emit_sketch_protocol(self):
        fake = _FakeStallSerial()
        tuner = stall_tuner.StallTuner(fake, port_label="fake-port")
        tuner.handle_key("+")  # 140 -> 150
        tuner.handle_key("{")  # 150 -> 149
        tuner.handle_key("]")  # 2600 -> 2700
        tuner.handle_key("v")  # 600 -> 550
        tuner.handle_key(" ")  # pause
        tuner.execute_command("f 2500")
        tuner.execute_command("c 400")
        tuner.execute_command("w 300")
        tuner.execute_command("140")
        self.assertEqual(
            fake.sent,
            ["150\n", "149\n", "f 2700\n", "c 550\n", "s\n", "f 2500\n", "c 400\n", "w 300\n", "140\n"],
        )
        self.assertFalse(tuner.handle_key("q"))

    def test_hud_and_meter_render_cleanly(self):
        fake = _FakeStallSerial(
            [
                b"SG=250  avgSG=242  win=300  thresh=180  rms_mA=600  spd=2500  ver=0x21\r\n",
                b"SG=0  avgSG=0  win=300  thresh=180  rms_mA=600  spd=2500  ver=0x00\r\n",
            ]
        )
        tuner = stall_tuner.StallTuner(fake, port_label="fake-port")
        tuner.consume_line(fake.readline().decode())
        hud = stall_tuner.render_hud(tuner)
        self.assertIn("THETA PURE-UART STALL TUNER", hud)
        self.assertIn("242 / 510", hud)
        self.assertIn("300 ms avg", hud)
        self.assertIn("OK (0x21)", hud)
        self.assertIn("^ thr=180", hud)
        self.assertIn("|", hud)
        tuner.consume_line(fake.readline().decode())
        self.assertIn("FAIL (0x00)", tuner.state.uart_status)


if __name__ == "__main__":
    unittest.main(verbosity=2)

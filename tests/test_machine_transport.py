"""The transport doubles themselves (``machine.transport``)."""

from __future__ import annotations

import unittest

import machine_config
from machine import grbl_settings
from machine.transport import (
    DEFAULT_GRBL_SETTINGS,
    FakeBenchArduino,
    FakeGrbl,
    FakeTmc2209,
    Transport,
    _crc8,
)


def _read_until_ok(fake: FakeGrbl, limit: int = 200) -> list[bytes]:
    """Drain reply lines up to and including the next ``ok``."""

    lines: list[bytes] = []
    for _ in range(limit):
        line = fake.readline(timeout=0)
        if not line:
            break
        lines.append(line)
        if line.startswith((b"ok", b"error:", b"ALARM:")):
            break
    return lines


class FakeGrblTest(unittest.TestCase):
    def test_banner_is_first_line(self):
        fake = FakeGrbl()
        self.assertEqual(fake.readline(timeout=0), FakeGrbl.BANNER)

    def test_settings_are_answered_in_the_boot_alarm_state(self):
        fake = FakeGrbl()
        fake.readline(timeout=0)  # banner
        self.assertEqual(fake.state, "alarm")
        fake.write(b"$$\n")
        lines = _read_until_ok(fake)
        body = b"".join(lines)
        self.assertIn(b"$100=", body)
        self.assertIn(b"$102=", body)
        self.assertTrue(lines[-1].startswith(b"ok"))

    def test_homing_leaves_idle_and_zeroes_travel(self):
        fake = FakeGrbl()
        fake.readline(timeout=0)
        fake.write(b"$H\n")
        self.assertTrue(_read_until_ok(fake)[-1].startswith(b"ok"))
        self.assertEqual(fake.state, "idle")
        self.assertEqual(fake.travel, {"X": 0.0, "Y": 0.0, "Z": 0.0})

    def test_jog_accumulates_incremental_travel(self):
        fake = FakeGrbl()
        fake.readline(timeout=0)
        fake.write(b"$H\n")
        _read_until_ok(fake)
        fake.write(b"$J=G91 X10.0 F600\n")
        self.assertTrue(_read_until_ok(fake)[-1].startswith(b"ok"))
        self.assertAlmostEqual(fake.travel["X"], 10.0)

    def test_kill_alarm_is_refused_after_hard_limit_until_reset(self):
        fake = FakeGrbl()
        fake.readline(timeout=0)
        fake.inject_alarm(1)
        self.assertEqual(fake.readline(timeout=0), b"ALARM:1\r\n")

        fake.write(b"$X\n")
        self.assertEqual(fake.readline(timeout=0), b"error:9\r\n")
        self.assertTrue(fake.hard_limit_locked)
        self.assertEqual(fake.state, "alarm")

        fake.write(b"\x18")
        self.assertEqual(fake.readline(timeout=0), FakeGrbl.BANNER)
        self.assertFalse(fake.hard_limit_locked)
        self.assertEqual(fake.state, "alarm")  # back to the boot alarm

        fake.write(b"$X\n")
        self.assertEqual(fake.readline(timeout=0), b"ok\r\n")
        self.assertEqual(fake.state, "idle")

    def test_rx_accounting_trips_past_127_unacknowledged_bytes(self):
        fake = FakeGrbl()
        fake.readline(timeout=0)
        fake.write(b"G1 " + b"X" * 100 + b"\n")  # 104 bytes with the newline
        fake.write(b"G1 " + b"Y" * 40 + b"\n")  # +44 -> 148
        self.assertGreater(fake.max_unacked, 127)
        with self.assertRaises(AssertionError):
            fake.assert_rx_accounting()

    def test_rx_accounting_accepts_a_pipelined_but_bounded_stream(self):
        fake = FakeGrbl()
        fake.readline(timeout=0)
        fake.write(b"G1 X1\n")  # 7 bytes
        fake.write(b"G1 X2\n")  # 7 bytes
        self.assertLessEqual(fake.max_unacked, 127)
        fake.assert_rx_accounting()  # no exception

    def test_injected_error_arrives_at_the_configured_line_and_the_byte_log_is_complete(self):
        fake = FakeGrbl(fail_at_line=2, fail_response="error:26")
        fake.readline(timeout=0)
        fake.write(b"G21 G90\n")  # program line 1
        self.assertTrue(_read_until_ok(fake)[-1].startswith(b"ok"))
        fake.write(b"G1 X1.000\n")  # program line 2
        self.assertEqual(_read_until_ok(fake)[-1], b"error:26\r\n")
        self.assertEqual(
            bytes(fake.byte_log), b"G21 G90\nG1 X1.000\n"
        )

    def test_injected_alarm_locks_and_stops_the_stream(self):
        fake = FakeGrbl(fail_at_line=1, fail_response="ALARM:1")
        fake.readline(timeout=0)
        fake.write(b"G21 G90\n")
        self.assertEqual(_read_until_ok(fake)[-1], b"ALARM:1\r\n")
        self.assertTrue(fake.hard_limit_locked)
        fake.write(b"G1 X1\n")
        self.assertEqual(fake.readline(timeout=0), b"error:9\r\n")

    def test_far_end_alarm_is_positioned_per_axis(self):
        fake = FakeGrbl(alarm_positions={"X": 182.4})
        fake.readline(timeout=0)
        fake.write(b"$H\n")
        _read_until_ok(fake)
        fake.write(b"$J=G91 X100.0 F600\n")
        self.assertTrue(_read_until_ok(fake)[-1].startswith(b"ok"))
        fake.write(b"$J=G91 X100.0 F600\n")  # would reach 200; alarms at 182.4
        self.assertEqual(_read_until_ok(fake)[-1], b"ALARM:1\r\n")
        self.assertEqual(fake.alarm_axis, "X")
        self.assertAlmostEqual(abs(fake.alarm_position), 182.4)

    def test_g10_records_the_work_offset(self):
        fake = FakeGrbl()
        fake.readline(timeout=0)
        fake.write(b"G10 L20 P1 X134.000 Y-169.000 Z230.000\n")
        self.assertTrue(_read_until_ok(fake)[-1].startswith(b"ok"))
        self.assertAlmostEqual(fake.work_offset["X"], 134.0)
        self.assertAlmostEqual(fake.work_offset["Y"], -169.0)
        self.assertAlmostEqual(fake.work_offset["Z"], 230.0)


class FakeTmc2209Test(unittest.TestCase):
    def test_write_then_read_round_trips_a_register(self):
        fake = FakeTmc2209()
        write = bytes([0x05, 0x00, 0x40 | 0x80, 0x00, 0x00, 0x00, 0x14])
        fake.write(write + bytes([_crc8(write)]))
        self.assertEqual(fake.registers[0x40], 0x14)

        read = bytes([0x05, 0x00, 0x40])
        fake.write(read + bytes([_crc8(read)]))
        reply = fake.read(8)
        self.assertEqual(reply[0], 0x05)
        self.assertEqual(reply[1], 0xFF)
        self.assertEqual(reply[2], 0x40)
        self.assertEqual(reply[3:7], b"\x00\x00\x00\x14")
        self.assertEqual(reply[7], _crc8(reply[:7]))

    def test_ifcnt_is_eight_bit_and_wraps_255_to_0(self):
        fake = FakeTmc2209(ifcnt=255)
        self.assertEqual(fake.ifcnt, 255)
        write = bytes([0x05, 0x00, 0x00 | 0x80, 0x00, 0x00, 0x00, 0x01])
        fake.write(write + bytes([_crc8(write)]))
        self.assertEqual(fake.ifcnt, 0)

    def test_a_dropped_write_leaves_the_register_and_counter_unchanged(self):
        fake = FakeTmc2209(drop_writes={0x40})
        write = bytes([0x05, 0x00, 0x40 | 0x80, 0x00, 0x00, 0x00, 0x7F])
        fake.write(write + bytes([_crc8(write)]))
        self.assertNotIn(0x40, fake.registers)
        self.assertEqual(fake.ifcnt, 0)

    def test_echo_prepends_the_sent_bytes_to_the_reply(self):
        fake = FakeTmc2209(echo=True)
        read = bytes([0x05, 0x00, 0x02])
        request = read + bytes([_crc8(read)])
        fake.write(request)
        echoed_then_reply = fake.read(len(request) + 8)
        self.assertEqual(echoed_then_reply[: len(request)], request)

    def test_transport_protocol_is_structurally_satisfied(self):
        self.assertIsInstance(FakeGrbl(), Transport)
        self.assertIsInstance(FakeTmc2209(), Transport)


class DefaultGrblSettingsTest(unittest.TestCase):
    def test_default_settings_equal_the_generated_settings(self):
        generated = {
            setting.n: setting.value
            for setting in grbl_settings.generate(machine_config.load_config())
        }
        self.assertEqual(DEFAULT_GRBL_SETTINGS, generated)


class FakeBenchArduinoTest(unittest.TestCase):
    def test_protocol_round_trip(self):
        fake = FakeBenchArduino(sg_value=275, limit_states={"X": 0, "Y": 1, "Z": 1})
        self.assertIsInstance(fake, Transport)
        self.assertIn(b"CarverBench", fake.readline(timeout=0))
        self.assertEqual(fake.readline(timeout=0), b"ok\r\n")

        fake.write(b"PING\n")
        self.assertEqual(fake.readline(timeout=0), b"PONG\r\n")
        self.assertEqual(fake.readline(timeout=0), b"ok\r\n")

        fake.write(b"REV X 1\n")
        self.assertEqual(fake.readline(timeout=0), b"DONE X 1600\r\n")
        self.assertEqual(fake.readline(timeout=0), b"ok\r\n")

        fake.write(b"SERVOUS 1700\n")
        self.assertEqual(fake.readline(timeout=0), b"SERVOUS 1700\r\n")
        self.assertEqual(fake.readline(timeout=0), b"ok\r\n")

        fake.write(b"SG\n")
        self.assertEqual(fake.readline(timeout=0), b"SG=275 VER=0x21 RMS=600 MOV=0\r\n")
        self.assertEqual(fake.readline(timeout=0), b"ok\r\n")

        fake.write(b"LIMITS\n")
        self.assertEqual(fake.readline(timeout=0), b"LIMITS X=0 Y=1 Z=1\r\n")
        self.assertEqual(fake.readline(timeout=0), b"ok\r\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)

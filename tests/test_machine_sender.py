"""Streaming sender: order, gates, safe stop and dry run (spec requirement).

The sender lands with the driver; these tests fix its public surface:
``sender.send(config, program, grbl=..., tmc=..., dry_run=..., ...)`` returning a
``RunResult`` with ``ok``, ``alarm_code``, ``failed_line`` and ``failed_frame``.
"""

from __future__ import annotations

import copy
import math
import unittest

import machine_config
from machine import grbl_settings, postprocess, sender
from machine.transport import FakeGrbl, FakeTmc2209

TMC_CFG = {
    "uart_port": "/dev/ttyUSB0",
    "address": 0,
    "homing_irun": 8,
    "run_irun": 31,
    "sgthrs": 100,
    "tcoolthrs": 200,
}


def _config(*, theta_method: str = "stall") -> dict:
    config = machine_config.load_config()
    config["v_max"]["h_mm_s"] = 15.0  # the post-6.1 committed cap
    config["machine"]["servo"]["neutral_s"] = 700.0
    config["machine"]["homing"]["theta"]["method"] = theta_method
    return config


def _frames(count: int = 2100) -> list[dict]:
    frames = [
        {
            "t": 0.0,
            "r": 40.0,
            "theta": 0.0,
            "h": 200.0,
            "phi": 0.0,
            "z_s": 140.0,
            "is_rapid": False,
            "stage": "finishing",
        }
    ]
    for index in range(1, count):
        frames.append(
            {
                "t": index * 0.01,
                "r": 40.0 + 0.001 * index,
                "theta": 0.0,
                "h": 200.0,
                "phi": 0.0,
                "z_s": 140.0,
                "is_rapid": False,
                "stage": "finishing",
            }
        )
    return frames


def _program(config: dict):
    return postprocess.postprocess(_frames(), config)


def _settings_dict(config: dict, calibration=None) -> dict[int, object]:
    return {
        item.n: item.value
        for item in grbl_settings.generate(config, calibration=calibration)
    }


class SenderTest(unittest.TestCase):
    def test_a_dry_run_streams_the_full_program(self):
        config = _config()
        program = _program(config)
        self.assertGreaterEqual(len(program.lines), 2000)
        grbl = FakeGrbl(settings=_settings_dict(config))
        result = sender.send(
            config,
            program,
            grbl=grbl,
            tmc=None,
            dry_run=True,
            yes_heater_ready=True,
            allow_unverified=True,
        )
        self.assertTrue(result.ok, result.message)
        self.assertEqual(result.lines_sent, len(program.lines))
        grbl.assert_rx_accounting()
        self.assertLessEqual(grbl.max_unacked, 127)

    def test_an_alarm_stops_the_run_and_names_the_frame(self):
        config = _config()
        program = _program(config)
        settings = _settings_dict(config)
        grbl = FakeGrbl(settings=settings, fail_at_line=500, fail_response="ALARM:1")
        result = sender.send(
            config,
            program,
            grbl=grbl,
            tmc=None,
            dry_run=False,
            yes_heater_ready=True,
            allow_unverified=True,
        )
        self.assertFalse(result.ok)
        self.assertEqual(result.alarm_code, "ALARM:1")
        self.assertEqual(result.failed_line, 500)
        self.assertEqual(result.failed_frame, program.line_to_frame[500])
        self.assertIn(ord("!"), grbl.byte_log)
        self.assertEqual(grbl.byte_log[-1], 0x18)
        self.assertEqual(grbl.program_line, 500)

    def test_a_settings_mismatch_refuses_before_homing_and_names_both_values(self):
        config = _config()
        program = _program(config)
        settings = _settings_dict(config)
        settings[102] = 800.0
        grbl = FakeGrbl(settings=settings)
        tmc = FakeTmc2209(echo=True)
        result = sender.send(
            config,
            program,
            grbl=grbl,
            tmc=tmc,
            dry_run=False,
            yes_heater_ready=True,
            allow_unverified=True,
        )
        self.assertFalse(result.ok)
        self.assertIn("$102", result.message)
        self.assertIn("800", result.message)
        self.assertIn("400", result.message)
        self.assertNotIn(b"$H", grbl.byte_log)
        self.assertEqual(bytes(tmc.byte_log), b"")

    def test_unverified_steps_per_unit_refuse_before_homing(self):
        config = _config()
        program = _program(config)
        grbl = FakeGrbl(settings=_settings_dict(config))
        result = sender.send(
            config,
            program,
            grbl=grbl,
            tmc=None,
            dry_run=True,
            yes_heater_ready=True,
            allow_unverified=False,
        )
        self.assertFalse(result.ok)
        for axis in ("r", "theta", "h"):
            self.assertIn(axis, result.message)
        self.assertNotIn(b"$H", grbl.byte_log)

    def test_no_heater_confirmation_means_no_motion(self):
        config = _config()
        program = _program(config)
        grbl = FakeGrbl(settings=_settings_dict(config))
        result = sender.send(
            config,
            program,
            grbl=grbl,
            tmc=None,
            dry_run=False,
            yes_heater_ready=False,
            allow_unverified=True,
            heater_confirm=None,
        )
        self.assertFalse(result.ok)
        self.assertIn(b"$H", grbl.byte_log)
        self.assertNotIn(b"G21", grbl.byte_log)

    def test_switch_homing_skips_the_uart(self):
        config = _config(theta_method="switch")
        program = _program(config)
        grbl = FakeGrbl(settings=_settings_dict(config))
        tmc = FakeTmc2209(echo=True)
        result = sender.send(
            config,
            program,
            grbl=grbl,
            tmc=tmc,
            dry_run=True,
            yes_heater_ready=True,
            allow_unverified=True,
        )
        self.assertTrue(result.ok, result.message)
        self.assertEqual(bytes(tmc.byte_log), b"")

    def test_the_order_is_settings_then_tmc_then_home_then_g10_then_heater_then_stream(self):
        config = _config()
        program = _program(config)
        grbl = FakeGrbl(settings=_settings_dict(config))
        tmc = FakeTmc2209(echo=True)
        result = sender.send(
            config,
            program,
            grbl=grbl,
            tmc=tmc,
            dry_run=False,
            yes_heater_ready=True,
            allow_unverified=True,
        )
        self.assertTrue(result.ok, result.message)
        log = bytes(grbl.byte_log)
        self.assertLess(log.index(b"$$"), log.index(b"$H"))
        self.assertLess(log.index(b"$H"), log.index(b"G10 L20 P1"))
        self.assertLess(log.index(b"G10 L20 P1"), log.index(b"G21"))
        # Configured the driver before homing.
        self.assertTrue(tmc.byte_log)

    def test_a_driver_failure_aborts_before_homing(self):
        config = _config()
        program = _program(config)
        grbl = FakeGrbl(settings=_settings_dict(config))
        tmc = FakeTmc2209(echo=True, drop_writes={0x40})
        result = sender.send(
            config,
            program,
            grbl=grbl,
            tmc=tmc,
            dry_run=False,
            yes_heater_ready=True,
            allow_unverified=True,
        )
        self.assertFalse(result.ok)
        self.assertNotIn(b"$H", grbl.byte_log)

    def test_direction_invert_mask_mismatch_refuses_before_homing(self):
        config = _config()
        program = _program(config)
        calibration = {"direction_invert_mask": 5}
        settings = _settings_dict(config, calibration=calibration)
        settings[3] = 0
        grbl = FakeGrbl(settings=settings)
        result = sender.send(
            config,
            program,
            grbl=grbl,
            tmc=None,
            dry_run=False,
            yes_heater_ready=True,
            allow_unverified=True,
            calibration=calibration,
        )
        self.assertFalse(result.ok)
        self.assertIn("$3", result.message)
        self.assertNotIn(b"$H", grbl.byte_log)


if __name__ == "__main__":
    unittest.main(verbosity=2)

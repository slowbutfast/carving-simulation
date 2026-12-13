"""Config provenance and drivetrain-derived steps per unit (spec requirements)."""

from __future__ import annotations

import copy
import unittest

import machine_config
from machine_config import ConfigError


def _config() -> dict:
    return machine_config.load_config()


def _machine_block() -> dict:
    return _config()["machine"]


class MachineConfigBlockTest(unittest.TestCase):
    def test_committed_machine_block_validates(self):
        config = _config()
        self.assertIn("machine", config)
        validated = machine_config.validate_config(config)
        self.assertEqual(validated["machine"], config["machine"])

    def test_controller_fields_and_note(self):
        controller = _machine_block()["controller"]
        self.assertEqual(controller["firmware"], "carver-r4-grbl")
        self.assertEqual(controller["baud"], 115200)
        self.assertEqual(controller["max_step_rate_hz"], 30000)
        self.assertEqual(controller["rx_buffer_bytes"], 128)
        self.assertTrue(str(controller["note"]).strip())

    def test_every_drivetrain_value_carries_provenance(self):
        drivetrain = _machine_block()["drivetrain"]
        for axis in ("r", "theta", "h"):
            entry = drivetrain[axis]
            self.assertEqual(entry["steps_per_rev"]["value"], 200)
            self.assertIn("accel", entry)
            for key, value in entry.items():
                self.assertIn("verified", value, f"drivetrain.{axis}.{key}")
                self.assertIn("source", value, f"drivetrain.{axis}.{key}")

    def test_only_h_lead_is_verified(self):
        drivetrain = _machine_block()["drivetrain"]
        self.assertTrue(drivetrain["h"]["lead_mm"]["verified"])
        unverified = []
        for axis in ("r", "theta", "h"):
            for key, value in drivetrain[axis].items():
                if not isinstance(value, dict):
                    continue
                if key == "lead_mm" and axis == "h":
                    continue
                if value.get("verified") is False:
                    unverified.append((axis, key))
                self.assertTrue(str(value.get("source", "")).strip(), f"{axis}.{key}")
        self.assertEqual(
            sorted(unverified),
            sorted(
                [
                    ("r", "steps_per_rev"),
                    ("r", "microsteps"),
                    ("r", "belt_pitch_mm"),
                    ("r", "pulley_teeth"),
                    ("r", "accel"),
                    ("theta", "steps_per_rev"),
                    ("theta", "microsteps"),
                    ("theta", "belt_pitch_mm"),
                    ("theta", "pulley_teeth"),
                    ("theta", "driven_teeth"),
                    ("theta", "accel"),
                    ("h", "steps_per_rev"),
                    ("h", "microsteps"),
                    ("h", "accel"),
                ]
            ),
        )

    def test_default_microstepping(self):
        drivetrain = _machine_block()["drivetrain"]
        self.assertEqual(drivetrain["r"]["microsteps"]["value"], 8)
        self.assertEqual(drivetrain["theta"]["microsteps"]["value"], 8)
        self.assertEqual(drivetrain["h"]["microsteps"]["value"], 8)

    def test_homing_scalars_are_shared_and_axis_entries_carry_only_method_and_direction(self):
        homing = _machine_block()["homing"]
        for key in ("seek_rate", "feed_rate", "pull_off", "debounce_ms"):
            self.assertIn(key, homing)
        for axis in ("r", "theta", "h"):
            self.assertEqual(set(homing[axis]), {"method", "direction"})
        self.assertEqual(homing["r"]["method"], "switch")
        self.assertEqual(homing["h"]["method"], "switch")
        self.assertEqual(homing["theta"]["method"], "stall")
        self.assertEqual(homing["r"]["direction"], "max")
        self.assertEqual(homing["h"]["direction"], "max")
        self.assertEqual(homing["theta"]["direction"], "min")

    def test_v_max_gains_no_keys(self):
        config = _config()
        self.assertEqual(
            set(config["v_max"]),
            {"r_mm_s", "theta_rad_s", "h_mm_s"},
        )

    def test_tmc2209_and_servo_blocks(self):
        machine = _machine_block()
        self.assertIn("tmc2209", machine)
        for key in ("uart_port", "address", "homing_irun", "run_irun", "sgthrs", "tcoolthrs"):
            self.assertIn(key, machine["tmc2209"])
        servo = machine["servo"]
        self.assertEqual(servo["model"], "MG90D-270")
        self.assertEqual(servo["range_deg"], 270)
        self.assertEqual(servo["pulse_min_us"], 500)
        self.assertEqual(servo["pulse_max_us"], 2500)
        self.assertEqual(servo["s_max"], 1000)
        self.assertIsNone(servo["neutral_s"])

    def test_stall_homing_without_driver_is_rejected_by_key_path(self):
        config = copy.deepcopy(_config())
        del config["machine"]["tmc2209"]
        with self.assertRaises(ConfigError) as caught:
            machine_config.validate_config(config)
        self.assertIn("machine.tmc2209", str(caught.exception))

    def test_non_positive_drivetrain_number_is_rejected_by_key_path(self):
        for mutate, path in (
            (lambda m: m["drivetrain"]["r"].__setitem__("microsteps", 0),
             "machine.drivetrain.r.microsteps"),
            (lambda m: m["drivetrain"]["h"].__setitem__("lead_mm", 0),
             "machine.drivetrain.h.lead_mm"),
        ):
            config = copy.deepcopy(_config())
            mutate(config["machine"])
            with self.assertRaises(ConfigError) as caught:
                machine_config.validate_config(config)
            self.assertIn(path, str(caught.exception))

    def test_unknown_homing_method_is_rejected_by_key_path(self):
        config = copy.deepcopy(_config())
        config["machine"]["homing"]["r"]["method"] = "magic"
        with self.assertRaises(ConfigError) as caught:
            machine_config.validate_config(config)
        self.assertIn("machine.homing.r.method", str(caught.exception))

    def test_out_of_range_tmc_value_is_rejected_by_key_path(self):
        config = copy.deepcopy(_config())
        config["machine"]["tmc2209"]["sgthrs"] = 999
        with self.assertRaises(ConfigError) as caught:
            machine_config.validate_config(config)
        self.assertIn("machine.tmc2209.sgthrs", str(caught.exception))

        config2 = copy.deepcopy(_config())
        config2["machine"]["tmc2209"]["sg_trip_threshold"]["value"] = 999
        with self.assertRaises(ConfigError) as caught2:
            machine_config.validate_config(config2)
        self.assertIn("machine.tmc2209.sg_trip_threshold", str(caught2.exception))


class DrivetrainStepsTest(unittest.TestCase):
    def test_default_drivetrain_numbers(self):
        from machine import drivetrain

        steps = drivetrain.steps_per_unit(_config())
        self.assertAlmostEqual(steps["r"].steps_per_unit, 40.0, places=6)
        self.assertAlmostEqual(steps["h"].steps_per_unit, 400.0, places=6)
        self.assertAlmostEqual(
            steps["theta"].steps_per_unit, 200 * 8 * (534 / 20) / 360, places=6
        )
        for axis in ("r", "theta", "h"):
            self.assertFalse(steps[axis].verified)
            self.assertTrue(steps[axis].source)

    def test_calibration_overrides_the_estimate_and_reports_its_source(self):
        from machine import drivetrain

        calibration = {"theta": {"steps_per_unit": 121.10, "verified": True}}
        steps = drivetrain.steps_per_unit(_config(), calibration=calibration)
        self.assertAlmostEqual(steps["theta"].steps_per_unit, 121.10, places=6)
        self.assertTrue(steps["theta"].verified)
        self.assertIn("calibration", steps["theta"].source.lower())
        # The other axes keep their derived estimate.
        self.assertFalse(steps["r"].verified)
        self.assertAlmostEqual(steps["r"].steps_per_unit, 40.0, places=6)


if __name__ == "__main__":
    unittest.main(verbosity=2)

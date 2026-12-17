"""GRBL $-settings generation and the step-rate feasibility gate."""

from __future__ import annotations

import copy
import unittest

import machine_config
from machine import grbl_settings


def _feasible_config() -> dict:
    """The committed config with the post-6.1 speed cap (h 15 mm/s).

    Task 6.1 sets ``v_max.h_mm_s = 15`` in ``machine_config.json``; this run
    must not touch that file, so the feasible case applies the value locally.
    """

    config = machine_config.load_config()
    config["v_max"]["h_mm_s"] = 15.0
    return config


def _settings(config=None, calibration=None) -> dict[int, object]:
    settings = grbl_settings.generate(
        _feasible_config() if config is None else config, calibration=calibration
    )
    return {item.n: item for item in settings}


class SettingsTest(unittest.TestCase):
    def test_committed_settings_are_feasible_and_have_the_expected_values(self):
        rendered = grbl_settings.render(grbl_settings.generate(_feasible_config()))
        for expected in (
            "$100=40.000",
            "$102=400.000",
            "$112=900.000",
            "$5=0",
            "$20=1",
            "$21=1",
            "$22=1",
            "$32=0",
        ):
            self.assertIn(expected, rendered)

    def test_every_line_carries_a_source_and_verified_comment(self):
        rendered = grbl_settings.render(grbl_settings.generate(_feasible_config()))
        value_lines = [line for line in rendered.splitlines() if line.strip()]
        self.assertTrue(value_lines)
        for line in value_lines:
            self.assertIn(";", line)
            self.assertIn("verified", line)
            self.assertRegex(line, r"^\$\d+=")

    def test_steps_per_unit_come_from_the_drivetrain(self):
        settings = _settings()
        self.assertAlmostEqual(float(settings[100].value), 40.0, places=3)
        self.assertAlmostEqual(float(settings[101].value), 200 * 8 * (534 / 20) / 360, places=3)
        self.assertAlmostEqual(float(settings[102].value), 400.0, places=3)

    def test_calibration_overrides_steps_per_unit(self):
        calibration = {"theta": {"steps_per_unit": 241.10, "verified": True}}
        settings = grbl_settings.generate(_feasible_config(), calibration=calibration)
        rendered = grbl_settings.render(settings)
        self.assertIn("$101=241.100", rendered)

    def test_max_rates_come_from_v_max(self):
        settings = _settings()
        self.assertAlmostEqual(float(settings[110].value), 60.0 * 60.0, places=3)
        self.assertAlmostEqual(float(settings[112].value), 15.0 * 60.0, places=3)
        # theta 1 rad/s -> degrees/min
        self.assertAlmostEqual(
            float(settings[111].value), 1.0 * (180.0 / 3.141592653589793) * 60.0, places=3
        )

    def test_acceleration_comes_from_the_drivetrain(self):
        settings = _settings()
        self.assertAlmostEqual(float(settings[120].value), 200.0)
        self.assertAlmostEqual(float(settings[121].value), 90.0)
        self.assertAlmostEqual(float(settings[122].value), 50.0)

    def test_travel_comes_from_geometry_and_theta_limits(self):
        config = _feasible_config()
        settings = _settings(config)
        r_span = (
            config["geometry"]["r_travel_mm"][1] - config["geometry"]["r_travel_mm"][0]
        )
        h_span = (
            config["geometry"]["h_travel_mm"][1] - config["geometry"]["h_travel_mm"][0]
        )
        t_span = (
            config["limits"]["theta_limits_deg"][1]
            - config["limits"]["theta_limits_deg"][0]
        )
        self.assertAlmostEqual(float(settings[130].value), r_span, places=3)
        self.assertAlmostEqual(float(settings[131].value), t_span, places=3)
        self.assertAlmostEqual(float(settings[132].value), h_span, places=3)

    def test_travel_prefers_calibration(self):
        calibration = {"travel": {"r_mm": 182.4, "theta_deg": 338.0, "h_mm": 160.0}}
        settings = _settings(calibration=calibration)
        self.assertAlmostEqual(float(settings[130].value), 182.4, places=3)
        self.assertAlmostEqual(float(settings[131].value), 338.0, places=3)
        self.assertAlmostEqual(float(settings[132].value), 160.0, places=3)

    def test_homing_mask_and_shared_scalars(self):
        config = _feasible_config()
        settings = _settings(config)
        homing = config["machine"]["homing"]
        # r/h home toward max (no invert), theta toward min (invert bit 1).
        self.assertEqual(int(settings[23].value), 1 << 1)
        self.assertAlmostEqual(float(settings[24].value), float(homing["feed_rate"]))
        self.assertAlmostEqual(float(settings[25].value), float(homing["seek_rate"]))
        self.assertAlmostEqual(float(settings[26].value), float(homing["debounce_ms"]))
        self.assertAlmostEqual(float(settings[27].value), float(homing["pull_off"]))

    def test_fixed_settings(self):
        settings = _settings()
        self.assertEqual(int(settings[5].value), 0)
        self.assertEqual(int(settings[20].value), 1)
        self.assertEqual(int(settings[21].value), 1)
        self.assertEqual(int(settings[22].value), 1)
        self.assertEqual(int(settings[32].value), 0)

    def test_infeasible_speed_is_refused_naming_axis_required_and_ceiling(self):
        config = machine_config.load_config()
        config["machine"]["drivetrain"]["h"]["microsteps"]["value"] = 16  # 800 steps/mm
        config["v_max"]["h_mm_s"] = 60.0  # 48,000 steps/s
        with self.assertRaises(grbl_settings.StepRateError) as caught:
            grbl_settings.generate(config)
        message = str(caught.exception)
        self.assertIn("h", message)
        self.assertIn("48000", message)
        self.assertIn("30000", message)

    def test_written_file_matches_the_rendered_text(self):
        import tempfile
        from pathlib import Path

        settings = grbl_settings.generate(_feasible_config())
        expected = grbl_settings.render(settings)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.nc"
            grbl_settings.write(settings, path)
            self.assertEqual(path.read_text(encoding="utf-8"), expected)

    def test_bench_mode_disables_limits_and_homing(self):
        rendered = grbl_settings.render(
            grbl_settings.generate(_feasible_config(), bench=True)
        )
        self.assertIn("$20=0", rendered)
        self.assertIn("$21=0", rendered)
        self.assertIn("$22=0", rendered)
        self.assertIn("$32=0", rendered)

    def test_direction_invert_mask_emits_integer_dollar_3(self):
        rendered = grbl_settings.render(
            grbl_settings.generate(
                _feasible_config(), calibration={"direction_invert_mask": 5}
            )
        )
        self.assertIn("$3=5  ;", rendered)


if __name__ == "__main__":
    unittest.main(verbosity=2)

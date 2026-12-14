"""Unit tests for the measured physical safety envelope (``machine.safety``)."""

from __future__ import annotations

import unittest

from machine import safety


class SafetyEnvelopeTest(unittest.TestCase):
    def test_default_envelope_applies_headroom(self):
        env = safety.DEFAULT_ENVELOPE
        self.assertAlmostEqual(env.safe_z_min_mm, -100.0)
        self.assertAlmostEqual(env.safe_r_max_outward_mm, 168.0)
        self.assertAlmostEqual(env.safe_r_max_inward_mm, 146.0)
        self.assertEqual(env.servo_outward_us, 820)
        self.assertEqual(env.servo_vertical_us, 1560)
        self.assertEqual(env.servo_inward_us, 2240)

    def test_r_max_interpolates_linearly_with_servo_us(self):
        env = safety.DEFAULT_ENVELOPE
        self.assertAlmostEqual(env.safe_r_max_mm(820), 168.0)
        self.assertAlmostEqual(env.safe_r_max_mm(2240), 146.0)
        mid = env.safe_r_max_mm(1560)
        self.assertGreater(mid, 146.0)
        self.assertLess(mid, 168.0)

    def test_pose_checks_block_baseplate_and_coupled_r_servo(self):
        env = safety.DEFAULT_ENVELOPE
        # Safe vertical down at Z=-99 mm, X=+150 mm
        self.assertIsNone(safety.check_relative_pose(150.0, -99.0, 1560, env))

        # Breaching baseplate floor (-100.0 mm)
        err = safety.check_relative_pose(50.0, -101.0, 1560, env)
        self.assertIsNotNone(err)
        self.assertIn("baseplate", err)

        # Outward at X=165 mm is safe at 820 us...
        self.assertIsNone(safety.check_relative_pose(165.0, -20.0, 820, env))
        # ...but rotating servo inward to 2240 us at X=165 mm is refused!
        err_inward = safety.check_relative_pose(165.0, -20.0, 2240, env)
        self.assertIsNotNone(err_inward)
        self.assertIn("r_max", err_inward)

        # Overdriving servo outside [820..2240] us is refused
        self.assertIsNotNone(safety.check_relative_pose(50.0, -20.0, 600, env))
        self.assertIsNotNone(safety.check_relative_pose(50.0, -20.0, 2400, env))

    def test_load_envelope_overlays_custom_headroom(self):
        env = safety.load_envelope({"safety_envelope": {"z_headroom_mm": 6.0}})
        self.assertAlmostEqual(env.safe_z_min_mm, -98.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)

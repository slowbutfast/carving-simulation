"""Collision event log and soft-limit post-pass tests (from test_carver_sim)."""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import toolpath_sim  # noqa: E402

from tests._fixtures import load_config  # noqa: E402


class TestCollisionEventLog(unittest.TestCase):
    """Unit tests for the run-capped collision log and its post-pass helpers."""

    def _run(self, frame: int, depth: float) -> dict:
        return {"code": "GOUGE", "frame_range": [frame, frame], "depth_mm": depth}

    def test_deepest_runs_are_kept_and_overflow_is_recorded(self):
        log = toolpath_sim.CollisionEventLog(max_events_per_code=2)
        for depth, frame in ((5.0, 1), (9.0, 2), (7.0, 3), (11.0, 4), (3.0, 5)):
            log.add_run("GOUGE", self._run(frame, depth), weight=depth)
        payload = log.as_dict()
        self.assertEqual(payload["max_events_per_code"], 2)
        self.assertEqual(
            payload["codes"]["GOUGE"], {"runs": 2, "truncated": True, "dropped": 3}
        )
        self.assertEqual(
            sorted(event["depth_mm"] for event in payload["events"]), [9.0, 11.0]
        )
        # Kept runs stay chronological, not ranked.
        self.assertEqual(
            [event["frame_range"][0] for event in payload["events"]], [2, 4]
        )

    def test_no_overflow_means_no_truncation(self):
        log = toolpath_sim.CollisionEventLog(max_events_per_code=3)
        log.add_run("GOUGE", self._run(1, 4.0), weight=4.0)
        payload = log.as_dict()
        self.assertEqual(
            payload["codes"]["GOUGE"], {"runs": 1, "truncated": False, "dropped": 0}
        )

    def test_mixed_codes_are_capped_independently(self):
        log = toolpath_sim.CollisionEventLog(max_events_per_code=1)
        log.add_run("GOUGE", self._run(1, 4.0), weight=4.0)
        log.add_run(
            "BLADE_BROADSIDE_FEED",
            {"code": "BLADE_BROADSIDE_FEED", "frame_range": [9, 20], "length_mm": 12.0},
            weight=12.0,
        )
        payload = log.as_dict()
        self.assertEqual(payload["codes"]["GOUGE"]["dropped"], 0)
        self.assertEqual(payload["codes"]["BLADE_BROADSIDE_FEED"]["runs"], 1)
        self.assertEqual(
            [event["frame_range"][0] for event in payload["events"]], [1, 9]
        )


class TestSoftLimitPostPass(unittest.TestCase):
    """The vectorized SOFT_LIMIT_EXCEEDED post-pass over built frames."""

    @classmethod
    def setUpClass(cls):
        cls.config = load_config(target_mesh=None)

    def _frame(self, r=60.0, degrees=0.0, h=100.0, phi_deg=0.0) -> dict:
        return {
            "r": r,
            "theta": math.radians(degrees),
            "h": h,
            "phi": math.radians(phi_deg),
        }

    def test_runs_are_grouped_per_axis_with_joint_context(self):
        frames = [self._frame() for _ in range(10)]
        frames[3]["h"] = 400.0
        frames[4]["h"] = 450.0
        frames[5]["h"] = 500.0
        frames[7]["phi"] = math.radians(80.0)
        events = toolpath_sim.soft_limit_runs(frames, self.config)
        by_axis = {event["axis"]: event for event in events}
        self.assertEqual(set(by_axis), {"h", "phi"})
        vertical = by_axis["h"]
        self.assertEqual(vertical["frame_range"], [3, 5])
        self.assertEqual(vertical["code"], "SOFT_LIMIT_EXCEEDED")
        h_lo, h_hi = (float(v) for v in self.config["limits"]["h_limits_mm"])
        self.assertAlmostEqual(vertical["value"], 500.0 - h_hi, places=6)
        self.assertEqual(vertical["limit"], [h_lo, h_hi])
        self.assertAlmostEqual(vertical["joints"]["h_mm"], 500.0, places=6)
        self.assertEqual(by_axis["phi"]["frame_range"], [7, 7])

    def test_theta_is_compared_wrapped_to_pm_180(self):
        # theta_limits_deg is [-170, 170]; 185 deg wraps to -175 deg and is
        # therefore out of range, exactly like kinematics.validate_joints.
        frames = [self._frame(degrees=185.0), self._frame(degrees=10.0)]
        events = toolpath_sim.soft_limit_runs(frames, self.config)
        self.assertEqual([event["frame_range"] for event in events], [[0, 0]])
        self.assertEqual(events[0]["axis"], "theta")

    def test_clean_frames_produce_no_events(self):
        frames = [self._frame() for _ in range(50)]
        self.assertEqual(toolpath_sim.soft_limit_runs(frames, self.config), [])

if __name__ == "__main__":
    unittest.main(verbosity=2)

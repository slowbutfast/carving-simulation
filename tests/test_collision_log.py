"""Collision event log and soft-limit post-pass tests (from test_carver_sim)."""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import kinematics  # noqa: E402
import toolpath_sim  # noqa: E402

import toolpath.collision_log  # noqa: E402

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

    def test_low_and_high_sides_are_separate_runs(self):
        # `side` is the violated bound, so a low excursion immediately followed
        # by a high one is two runs, not one.
        frames = [self._frame() for _ in range(3)]
        frames[0]["h"] = 10.0
        frames[1]["h"] = 400.0
        events = [
            event
            for event in toolpath_sim.soft_limit_runs(frames, self.config)
            if event["axis"] == "h"
        ]
        self.assertEqual(
            [(event["side"], event["frame_range"]) for event in events],
            [("low", [0, 0]), ("high", [1, 1])],
        )


class TestSoftLimitJointRuns(unittest.TestCase):
    """The pre-resample joint post-pass on the generation-error path."""

    @classmethod
    def setUpClass(cls):
        cls.config = load_config(target_mesh=None)
        cls.h_low, cls.h_high = (
            float(value) for value in cls.config["limits"]["h_limits_mm"]
        )

    def _joint(self, r=60.0, degrees=0.0, h=100.0, phi_deg=0.0) -> dict:
        return {
            "r": r,
            "theta": math.radians(degrees),
            "h": h,
            "phi": math.radians(phi_deg),
        }

    def test_groups_by_axis_stage_and_side_with_the_worst_joint(self):
        joints = [self._joint() for _ in range(6)]
        stages = ["roughing"] * 4 + ["roughing_link"] * 2
        for index, h in enumerate((60.0, 55.0, 62.0, 60.0)):
            joints[index]["h"] = h
        joints[4]["h"] = 58.0
        events = toolpath.collision_log.soft_limit_joint_runs(
            joints, stages, self.config
        )

        self.assertEqual(len(events), 2)
        first, second = events
        self.assertEqual(
            (first["code"], first["axis"], first["side"], first["stage"]),
            ("SOFT_LIMIT_EXCEEDED", "h", "low", "roughing"),
        )
        # A stage change ends the run even though the violation continues.
        self.assertEqual(first["joint_range"], [0, 3])
        self.assertEqual((second["stage"], second["joint_range"]), ("roughing_link", [4, 4]))
        # The worst member is the largest overshoot, not the first violation.
        self.assertEqual(first["joint_index"], 1)
        self.assertAlmostEqual(first["value"], 55.0)
        self.assertAlmostEqual(first["bound"], self.h_low)
        self.assertEqual(first["limits"], [self.h_low, self.h_high])
        self.assertAlmostEqual(first["overshoot"], self.h_low - 55.0)
        # No frames exist on the error path.
        self.assertIsNone(first["frame_range"])
        self.assertEqual(
            first["joints"],
            {"r_mm": 60.0, "theta_deg": 0.0, "h_mm": 55.0, "phi_deg": 0.0},
        )
        fk = kinematics.forward_kinematics(60.0, 0.0, 55.0, 0.0, self.config)
        self.assertAlmostEqual(first["wax"]["r_s_mm"], round(fk.r_s, 4))
        self.assertAlmostEqual(first["wax"]["z_s_mm"], round(fk.z_s, 4))

    def test_low_and_high_sides_on_one_axis_stay_separate(self):
        joints = [self._joint(), self._joint()]
        joints[0]["h"] = 60.0
        joints[1]["h"] = 400.0
        events = toolpath.collision_log.soft_limit_joint_runs(
            joints, ["roughing", "roughing"], self.config
        )
        self.assertEqual(
            [(event["side"], event["joint_range"]) for event in events],
            [("low", [0, 0]), ("high", [1, 1])],
        )
        self.assertAlmostEqual(events[0]["bound"], self.h_low)
        self.assertAlmostEqual(events[1]["bound"], self.h_high)

    def test_theta_is_wrapped_like_validate_joints(self):
        joints = [self._joint(degrees=185.0), self._joint(degrees=10.0)]
        events = toolpath.collision_log.soft_limit_joint_runs(
            joints, ["finishing", "finishing"], self.config
        )
        self.assertEqual([event["axis"] for event in events], ["theta"])
        event = events[0]
        self.assertEqual(event["joint_range"], [0, 0])
        self.assertAlmostEqual(event["value"], -175.0)
        self.assertAlmostEqual(event["bound"], -170.0)
        self.assertAlmostEqual(event["overshoot"], 5.0)

    def test_clean_joints_produce_no_events(self):
        joints = [self._joint() for _ in range(50)]
        self.assertEqual(
            toolpath.collision_log.soft_limit_joint_runs(
                joints, ["roughing"] * 50, self.config
            ),
            [],
        )

    def test_joint_runs_are_capped_by_overshoot(self):
        log = toolpath_sim.CollisionEventLog(max_events_per_code=2)
        for overshoot, start in ((1.0, 0), (9.0, 10), (4.0, 20)):
            log.add_run(
                "SOFT_LIMIT_EXCEEDED",
                {
                    "code": "SOFT_LIMIT_EXCEEDED",
                    "axis": "h",
                    "stage": "roughing",
                    "side": "low",
                    "frame_range": None,
                    "joint_range": [start, start],
                    "overshoot": overshoot,
                },
                weight=overshoot,
            )
        payload = log.as_dict()
        self.assertEqual(
            payload["codes"]["SOFT_LIMIT_EXCEEDED"],
            {"runs": 2, "truncated": True, "dropped": 1},
        )
        self.assertEqual(
            sorted(event["overshoot"] for event in payload["events"]), [4.0, 9.0]
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)

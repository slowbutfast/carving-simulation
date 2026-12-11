"""Unit tests for the backend NumPy volumetric SDF audit (``toolpath/sdf_audit.py``)."""

from __future__ import annotations

import unittest

import kinematics
from toolpath import sdf_audit
from toolpath.errors import JobCancelled


def _frame(
    tip: tuple[float, float, float],
    *,
    rapid: bool = False,
    stage: str = "finishing",
    theta: float = 0.0,
) -> dict:
    return {
        "r": float(tip[0]),
        "theta": theta,
        "h": float(tip[2]) + 60.0,
        "phi": 0.0,
        "theta_s": theta,
        "is_rapid": rapid,
        "stage": stage,
        "tip_xyz_wax": tip,
        "tool_axis_wax": (0.0, 0.0, -1.0),
    }


class TestVolumetricSdfAudit(unittest.TestCase):
    def setUp(self):
        self.config = kinematics.load_config()
        self.config["stock"] = {
            "shape": "box",
            "X_stock_mm": 100.0,
            "Y_stock_mm": 120.0,
            "H_stock_mm": 56.0,
            "z_plinth_mm": 10.0,
            "finish_allowance_mm": 1.5,
            "retract_clearance_mm": 6.0,
        }

    def test_clean_path_above_stock_has_no_collision(self):
        frames = [
            _frame((0.0, 0.0, 65.0), rapid=True, stage="roughing_link"),
            _frame((20.0, 0.0, 65.0), rapid=True, stage="roughing_link"),
            _frame((20.0, 0.0, 52.0), rapid=False, stage="roughing"),
            _frame((25.0, 0.0, 52.0), rapid=False, stage="roughing"),
        ]
        self.assertIsNone(sdf_audit.audit_trajectory(frames, self.config, grid_n=64))

    def test_buried_shaft_triggers_shank_collision(self):
        # Stock top is 56 mm; tip at z=20 mm puts unheated shaft at z in [34, 95] mm -> inside solid wax!
        frames = [
            _frame((0.0, 0.0, 65.0), rapid=True, stage="finishing_link"),
            _frame((0.0, 0.0, 20.0), rapid=False, stage="finishing"),
        ]
        hit = sdf_audit.audit_trajectory(frames, self.config, grid_n=64)
        self.assertIsNotNone(hit)
        self.assertEqual(hit["code"], "SHANK_COLLISION")
        self.assertEqual(hit["body"], "shaft")
        self.assertEqual(hit["frame"], 1)
        self.assertEqual(hit["stage"], "finishing")
        self.assertLess(hit["sdf_mm"], 0.0)

    def test_rapid_through_uncarved_wax_triggers_rapid_collision(self):
        # Tip-first rapid plunge into stock hits the heated blade first.
        plunge = [
            _frame((0.0, 0.0, 65.0), rapid=True, stage="roughing_link"),
            _frame((0.0, 0.0, 48.0), rapid=True, stage="roughing_link"),
        ]
        hit = sdf_audit.audit_trajectory(plunge, self.config, grid_n=64)
        self.assertIsNotNone(hit)
        self.assertEqual(hit["code"], "RAPID_COLLISION")
        self.assertEqual(hit["body"], "blade")
        self.assertLess(hit["sdf_mm"], 0.0)

        # Horizontal rapid into the side wall hits the wider shaft first.
        side = [
            _frame((-60.0, 0.0, 30.0), rapid=True, stage="roughing_link"),
            _frame((60.0, 0.0, 30.0), rapid=True, stage="roughing_link"),
        ]
        side_hit = sdf_audit.audit_trajectory(side, self.config, grid_n=64)
        self.assertIsNotNone(side_hit)
        self.assertEqual(side_hit["code"], "RAPID_COLLISION")
        self.assertEqual(side_hit["body"], "shaft")
        self.assertLess(side_hit["sdf_mm"], 0.0)

    def test_carving_top_down_clears_wax_so_lower_cut_passes(self):
        # Clear a wide pocket from z=56 down to z=45 mm across x in [-10, 10], y in [-10, 10],
        # then cut at z=36 mm (shaft starts at z=50 mm, which is now open air above 45 mm).
        frames = [_frame((-10.0, -10.0, 65.0), rapid=True, stage="roughing_link")]
        for x in (-8.0, -4.0, 0.0, 4.0, 8.0):
            for y in (-8.0, -4.0, 0.0, 4.0, 8.0):
                frames.append(_frame((x, y, 45.0), rapid=False, stage="roughing"))
        frames.append(_frame((0.0, 0.0, 36.0), rapid=False, stage="finishing"))
        self.assertIsNone(sdf_audit.audit_trajectory(frames, self.config, grid_n=64))

    def test_cylinder_stock_detects_shank_collision(self):
        self.config["stock"] = {
            "shape": "cylinder",
            "R_stock_mm": 40.0,
            "H_stock_mm": 56.0,
            "z_plinth_mm": 10.0,
        }
        frames = [
            _frame((0.0, 0.0, 65.0), rapid=True, stage="finishing_link"),
            _frame((10.0, 0.0, 20.0), rapid=False, stage="finishing"),
        ]
        hit = sdf_audit.audit_trajectory(frames, self.config, grid_n=64)
        self.assertIsNotNone(hit)
        self.assertEqual(hit["code"], "SHANK_COLLISION")

    def test_cooperative_cancellation_propagates(self):
        frames = [
            _frame((0.0, 0.0, 65.0), rapid=False, stage="roughing"),
            _frame((10.0, 0.0, 65.0), rapid=False, stage="roughing"),
            _frame((20.0, 0.0, 65.0), rapid=False, stage="roughing"),
        ]

        def cancel(_frac: float, _msg: str) -> None:
            raise JobCancelled("cancelled")

        with self.assertRaises(JobCancelled):
            sdf_audit.audit_trajectory(frames, self.config, grid_n=32, on_progress=cancel)


if __name__ == "__main__":
    unittest.main()

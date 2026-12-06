"""The fixed-wrist defaults: box stock, demo_head target and preset marking."""

from __future__ import annotations

import math
import sys
import unittest
import unittest.mock
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import kinematics  # noqa: E402
import toolpath_sim  # noqa: E402
from server import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from tests._tiers import ReleasesClassFixtures  # noqa: E402


def _stub_result(config, frames_count: int = 20):
    theta = np.linspace(0.0, math.radians(20.0), frames_count)
    joints = [
        {"r": 30.0, "theta": float(value), "h": 100.0, "phi": 0.0}
        for value in theta
    ]
    frames, diagnostics = kinematics.build_trajectory(
        joints, [False] * frames_count, config
    )
    for frame in frames:
        frame["stage"] = "roughing"
    return toolpath_sim.ToolpathResult(
        frames=frames,
        diagnostics=list(diagnostics),
        preset="demo",
        roughing_frames=frames_count,
    )


class TestFixedWristDefaults(ReleasesClassFixtures, unittest.TestCase):
    _class_fixtures = ("client",)

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def _post(self, payload: dict):
        config = kinematics.load_config()
        stub = _stub_result(config)
        with unittest.mock.patch.object(
            toolpath_sim, "generate_synthetic_carve_path", return_value=stub
        ):
            return self.client.post("/api/sculpt-and-sim", json=payload)

    def test_empty_request_uses_box_stock_and_the_placement_floor(self):
        response = self._post({"preset": "demo"})
        self.assertEqual(response.status_code, 200, response.text)
        config = response.json()["config"]
        self.assertEqual(config["stock"]["shape"], "box")
        self.assertEqual(
            [
                config["stock"]["X_stock_mm"],
                config["stock"]["Y_stock_mm"],
                config["stock"]["H_stock_mm"],
            ],
            [100.0, 120.0, 56.0],
        )
        self.assertEqual(config["target_mesh"]["path"], "presets/demo_head.stl")
        self.assertAlmostEqual(
            float(config["target_placement"]["z_floor"]), 20.5, places=6
        )

    def test_presets_marks_demo_head_as_the_default(self):
        response = self.client.get("/api/presets")
        self.assertEqual(response.status_code, 200, response.text)
        entries = response.json()["presets"]
        defaults = [entry for entry in entries if entry.get("default")]
        self.assertEqual(len(defaults), 1)
        self.assertEqual(defaults[0]["id"], "demo_head")
        self.assertEqual(defaults[0]["label"], "Demo Head (face-up)")

    def test_non_zero_sliders_on_demo_head_emit_sculpt_sliders_ignored(self):
        response = self._post({"preset": "demo", "sliders": {"nose": 0.8}})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertFalse(body["sliders_enabled"])
        self.assertIn(
            "SCULPT_SLIDERS_IGNORED",
            {diagnostic["code"] for diagnostic in body["diagnostics"]},
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)

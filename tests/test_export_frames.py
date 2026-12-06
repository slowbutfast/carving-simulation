"""`scripts/export_frames.py`: float64 frames and the default `demo_head_box` target."""

from __future__ import annotations

import importlib.util
import json
import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import toolpath_sim  # noqa: E402
from tests import _fixtures  # noqa: E402


def _load_script():
    path = ROOT / "scripts" / "export_frames.py"
    spec = importlib.util.spec_from_file_location("export_frames", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ExportFramesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.module = _load_script()

    def test_short_stock_export_has_float64_frames_and_phi_zero(self):
        # The committed golden is the probe's digest, so its frame count is the
        # count `tests/_phase_probe.py build_target("short_stock")` generated.
        golden = json.loads(
            (_fixtures.GOLDEN_DIR / "golden_short_stock.json").read_text()
        )
        mesh, config = self.module._build_target("short_stock", None)
        result = toolpath_sim.generate_synthetic_carve_path(
            mesh, config, preset="demo"
        )
        frames = self.module._export(result.frames)

        self.assertEqual(len(frames), golden["frame_count"])
        self.assertEqual(len(frames), len(result.frames))
        for frame in frames:
            self.assertIsInstance(frame["t"], float)
            self.assertIsInstance(frame["phi"], float)
            self.assertEqual(frame["phi"], 0.0)
            self.assertEqual(set(frame), set(self.module.FRAME_KEYS))

    def test_export_is_float64_not_float32(self):
        # 0.1 rounds to a different double than its float32 representation;
        # the exporter must keep the generator's Python float unchanged.
        value = 0.1 + 1e-9
        exported = self.module._export(
            [
                {
                    "t": value,
                    "r": 1.0,
                    "theta": 2.0,
                    "h": 3.0,
                    "phi": 0.0,
                    "z_s": 4.0,
                    "is_rapid": False,
                    "stage": "finishing",
                }
            ]
        )
        float32 = struct.unpack("f", struct.pack("f", value))[0]
        self.assertEqual(exported[0]["t"], value)
        self.assertNotEqual(exported[0]["t"], float(float32))

    def test_demo_head_box_is_the_default_and_resolves(self):
        self.assertEqual(self.module.DEFAULT_TARGET, "demo_head_box")
        self.assertIn("demo_head_box", self.module.TARGETS)
        mesh, config = self.module._build_target("demo_head_box", None)
        self.assertIsNotNone(mesh)
        self.assertEqual(config["stock"]["shape"], "box")
        self.assertEqual(config["stock"]["H_stock_mm"], 56.0)
        self.assertEqual(config["target_mesh"]["path"], "presets/demo_head.stl")


if __name__ == "__main__":
    unittest.main()

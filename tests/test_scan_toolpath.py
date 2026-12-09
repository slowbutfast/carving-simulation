"""Heavy tier: a scan preset is carvable end to end, not just placeable.

``tests/test_scan_relief.py`` proves the scan preset places into the default
stock.  This generates a real toolpath on it (the same call the studio makes for
the ``demo`` preset), so a scan that passes every geometry gate but breaks the
generator is caught during verification.  Skipped unless ``RUN_HEAVY_TESTS=1``.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import face_sculpt  # noqa: E402
import scan_relief  # noqa: E402
import toolpath_sim  # noqa: E402
from tests._fixtures import box_stock, legacy_cylinder_config  # noqa: E402
from tests._tiers import ReleasesClassFixtures, heavy  # noqa: E402

GOLDEN_BIN = ROOT / "tests" / "fixtures" / "scan_bundle_golden.bin"
PINNED_NOW = datetime(2026, 12, 8, 15, 30, 12, tzinfo=timezone.utc)


@heavy
class ScanPresetToolpathTest(ReleasesClassFixtures, unittest.TestCase):
    _class_fixtures = ("mesh", "result")

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            out_dir = Path(directory)
            preset_id, _ = scan_relief.write_scan_preset(
                GOLDEN_BIN.read_bytes(), out_dir, now=PINNED_NOW
            )
            config = legacy_cylinder_config()
            target = dict(config.get("target_mesh") or {})
            target["path"] = str(out_dir / f"{preset_id}.stl")
            config["target_mesh"] = target
            config["stock"] = box_stock()
            cls.mesh = face_sculpt.load_base_head(config)
            cls.result = toolpath_sim.generate_synthetic_carve_path(
                cls.mesh, config, preset="demo"
            )

    def test_the_scan_mesh_was_top_anchored_on_the_stock(self):
        report = self.mesh.metadata["target_placement"]
        self.assertAlmostEqual(report["z_floor"], 55.5 - 35.0, places=3)
        self.assertTrue(self.mesh.is_watertight)

    def test_a_toolpath_generates_without_errors(self):
        errors = [d.as_dict() for d in self.result.diagnostics if d.severity == "error"]
        self.assertEqual(errors, [])
        self.assertGreater(len(self.result.frames), 1_000)
        stages = {frame["stage"] for frame in self.result.frames}
        self.assertTrue(
            stages.issubset(
                {"roughing", "roughing_link", "finishing", "finishing_link"}
            ),
            stages,
        )


if __name__ == "__main__":
    unittest.main()

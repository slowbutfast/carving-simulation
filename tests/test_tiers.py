"""Tier and fixture-release tests (from test_carver_sim)."""

from __future__ import annotations

import os
import sys
import unittest
import unittest.mock
import weakref
from pathlib import Path

import trimesh

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import face_sculpt  # noqa: E402
import toolpath_sim  # noqa: E402
from tests._tiers import ReleasesClassFixtures  # noqa: E402
from tests._tiers import heavy  # noqa: E402
from tests import test_head2, test_server_api, test_toolpath_pipeline  # noqa: E402

from tests._fixtures import (  # noqa: E402
    legacy_cylinder_config,
    load_config,
    short_stock_config,
    short_stock_target,
)


def _real_target_signatures():
    """Identity of the committed real targets: vertex count plus height.

    Facial sliders move the head's extremes (the sculpted nose shifts max-x by
    several millimetres), so a full bounding-box equality would miss the real
    target. Height moves far less than 10% even at full slider amplitude.
    """

    return [
        (len(mesh.vertices), float(mesh.extents[2]))
        for mesh in (
            trimesh.load(ROOT / "presets" / name, force="mesh")
            for name in ("base_head.stl", "head_2.stl")
        )
    ]


def _is_real_target(mesh, signatures) -> bool:
    count = len(mesh.vertices)
    height = float(mesh.extents[2])
    return any(
        count == expected_count and abs(height - expected_height) < 0.1 * expected_height
        for expected_count, expected_height in signatures
    )


class TestTiers(unittest.TestCase):
    """D1: `heavy` skips full-generation tests unless RUN_HEAVY_TESTS=1."""

    def test_is_real_target_recognises_sculpted_real_targets(self):
        signatures = _real_target_signatures()
        base_config = load_config(target_mesh=None)
        base = face_sculpt.load_base_head(base_config)
        sculpted = face_sculpt.apply_facial_modifications(
            base, {"nose": 1.0, "chin": 0.6, "brow": 0.4}, base_config
        ).mesh
        head_2 = face_sculpt.load_base_head(legacy_cylinder_config())
        short = short_stock_target(
            short_stock_config(), {"nose": 1.0, "chin": 0.6, "brow": 0.4}
        )
        self.assertTrue(_is_real_target(sculpted, signatures))
        self.assertTrue(_is_real_target(head_2, signatures))
        self.assertFalse(_is_real_target(short, signatures))

    def test_heavy_skip_reason_matches_the_documented_flag(self):
        class Probe(unittest.TestCase):
            @heavy
            def test_probe(self):
                pass

        result = unittest.TestResult()
        Probe("test_probe").run(result)
        if os.environ.get("RUN_HEAVY_TESTS") == "1":
            self.assertEqual(result.skipped, [])
            self.assertEqual(result.testsRun, 1)
        else:
            self.assertEqual(
                result.skipped,
                [(Probe("test_probe"), "heavy test: set RUN_HEAVY_TESTS=1")],
            )

    @unittest.skipIf(
        os.environ.get("RUN_HEAVY_TESTS") == "1",
        "checks the default tier: with RUN_HEAVY_TESTS=1 the @heavy methods of these "
        "classes (e.g. TestSimulationAPI.test_demo_post_end_to_end_generates_the_real_"
        "target) legitimately generate on head_2",
    )
    def test_default_tier_sample_never_generates_on_a_real_target(self):
        # Run the actual default-tier classes, not a synthetic self-call.
        signatures = _real_target_signatures()
        seen = []
        original = toolpath_sim.generate_synthetic_carve_path

        def probe(target, *args, **kwargs):
            seen.append(target)
            return original(target, *args, **kwargs)

        cases = (
            test_toolpath_pipeline.TestSyntheticToolpaths,
            test_head2.TestHead2Target,
            test_server_api.TestSimulationAPI,
            test_server_api.TestPatch10APIRegressions,
        )
        suite = unittest.TestSuite(
            unittest.defaultTestLoader.loadTestsFromTestCase(case) for case in cases
        )

        with unittest.mock.patch.object(
            toolpath_sim, "generate_synthetic_carve_path", side_effect=probe
        ):
            result = unittest.TestResult()
            suite.run(result)

        self.assertTrue(result.wasSuccessful(), (result.failures, result.errors))
        self.assertTrue(seen, "the default sample generated no toolpaths at all")
        self.assertEqual(
            [target for target in seen if _is_real_target(target, signatures)],
            [],
            "the default tier generated on a real target mesh",
        )


class TestFixtureRelease(unittest.TestCase):
    """D3: `ReleasesClassFixtures` drops every cached fixture and collects."""

    def test_class_fixture_is_dead_after_tear_down(self):
        class Cached(ReleasesClassFixtures, unittest.TestCase):
            _class_fixtures = ("result", "mesh")

            def test_noop(self):
                pass

        Cached.result = trimesh.creation.icosphere(subdivisions=1)
        Cached.mesh = trimesh.creation.box(extents=(1.0, 1.0, 1.0))
        ref = weakref.ref(Cached.result)
        Cached.tearDownClass()
        self.assertFalse(hasattr(Cached, "result"))
        self.assertFalse(hasattr(Cached, "mesh"))
        self.assertIsNone(ref())

if __name__ == "__main__":
    unittest.main(verbosity=2)

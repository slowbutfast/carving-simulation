"""The golden-digest tool (``tests/_golden.py``) that guards byte-identical output."""

from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from kinematics import Diagnostic  # noqa: E402
from tests import _golden  # noqa: E402


def _result(frames: int = 200) -> SimpleNamespace:
    return SimpleNamespace(
        frames=[
            {"t": index * 0.1, "r": 30.0 + index, "is_rapid": index % 7 == 0,
             "tip_xyz_wax": (index * 0.5, 1.0, 2.0), "stage": "finishing"}
            for index in range(frames)
        ],
        diagnostics=[Diagnostic(code="GOUGE", severity="warning", message="m", value=1.5)],
        preset="demo",
        roughing_frames=10,
        finishing_frames=frames - 10,
        unreachable_percent=16.93548387096774,
        rapid_frames=29,
        collision_events=[],
        collision_log={"events": [{"code": "GOUGE", "frame_range": [3, 9]}], "codes": {}},
    )


class TestGoldenDigest(unittest.TestCase):
    def test_the_digest_is_deterministic_and_self_consistent(self):
        first = _golden.digest_result(_result())
        second = _golden.digest_result(_result())
        self.assertEqual(first, second)
        self.assertEqual(_golden.compare(first, second), [])
        self.assertEqual(first["frame_count"], 200)
        self.assertEqual(len(first["frame_blocks"]), 4)  # 64 + 64 + 64 + 8

    def test_a_changed_frame_is_localised_to_its_block(self):
        golden = _golden.digest_result(_result())
        mutated = _result()
        mutated.frames[130]["r"] += 1e-12  # one ulp-scale change, frame 130 -> block 2
        problems = _golden.compare(_golden.digest_result(mutated), golden)
        self.assertTrue(any("section 'frames' differs" in p for p in problems), problems)
        self.assertTrue(any("frames 128..191" in p for p in problems), problems)
        self.assertFalse(any("section 'diagnostics'" in p for p in problems), problems)

    def test_each_section_is_named_when_it_differs(self):
        golden = _golden.digest_result(_result())
        for attribute, section in (
            ("diagnostics", "diagnostics"),
            ("collision_log", "collision_log"),
            ("unreachable_percent", "summary"),
        ):
            with self.subTest(section=section):
                changed = _result()
                if attribute == "diagnostics":
                    changed.diagnostics = [Diagnostic(code="GOUGE", severity="warning", message="m", value=1.6)]
                elif attribute == "collision_log":
                    changed.collision_log = {"events": [], "codes": {}}
                else:
                    changed.unreachable_percent += 1e-9
                problems = _golden.compare(_golden.digest_result(changed), golden)
                self.assertTrue(any(f"section {section!r} differs" in p for p in problems), problems)

    def test_a_changed_frame_count_is_reported(self):
        golden = _golden.digest_result(_result(200))
        problems = _golden.compare(_golden.digest_result(_result(190)), golden)
        self.assertTrue(problems)

    def test_assert_matches_raises_with_the_problems(self):
        golden = _golden.digest_result(_result())
        mutated = _result()
        mutated.frames[0]["stage"] = "roughing"
        with self.assertRaises(AssertionError) as caught:
            _golden.assert_matches(_golden.digest_result(mutated), golden)
        self.assertIn("frames 0..63", str(caught.exception))

    def test_a_different_canonical_version_is_rejected_not_compared(self):
        golden = copy.deepcopy(_golden.digest_result(_result()))
        golden["canonical_version"] = _golden.CANONICAL_VERSION + 1
        problems = _golden.compare(_golden.digest_result(_result()), golden)
        self.assertEqual(len(problems), 1)
        self.assertIn("canonical version", problems[0])

    def test_numpy_values_and_nonfinite_floats_serialise_stably(self):
        text = _golden.canonical_json(
            {"a": np.float64(1.5), "b": np.arange(3), "c": float("nan"), "d": (1, 2)}
        )
        self.assertEqual(text, json.dumps(json.loads(text), sort_keys=True, separators=(",", ":")))
        self.assertIn("__nonfinite__", text)

    def test_the_committed_goldens_are_present_and_current(self):
        for target in ("base_head", "head_2", "short_stock"):
            with self.subTest(target=target):
                record = json.loads(
                    (ROOT / "tests" / "fixtures" / f"golden_{target}.json").read_text()
                )
                self.assertEqual(record["canonical_version"], _golden.CANONICAL_VERSION)
                self.assertEqual(record["captured_from"]["inside_engine"], "trimesh")
                self.assertEqual(record["captured_from"]["label"], "before")
                self.assertEqual(len(record["frame_blocks"]), -(-record["frame_count"] // 64))


if __name__ == "__main__":
    unittest.main()

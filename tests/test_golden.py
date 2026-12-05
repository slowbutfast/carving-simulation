"""The golden-digest tool (``tests/_golden.py``) that guards byte-identical output."""

from __future__ import annotations

import copy
import io
import json
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from contextlib import redirect_stderr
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
        for target in ("base_head", "head_2", "short_stock", "demo_head_box"):
            with self.subTest(target=target):
                record = json.loads(
                    (ROOT / "tests" / "fixtures" / f"golden_{target}.json").read_text()
                )
                self.assertEqual(record["canonical_version"], _golden.CANONICAL_VERSION)
                captured = record["captured_from"]
                # Provenance, not part of the digest contract: a re-capture runs
                # on the default inside-test engine (currently `bucketed`), the
                # original baseline on `trimesh`.
                self.assertIn(captured["inside_engine"], ("trimesh", "bucketed"))
                self.assertIn(captured["label"], ("before", "after"))
                self.assertTrue(captured["change"], "captured_from.change is missing")
                self.assertTrue(
                    captured["reason"].strip(), "captured_from.reason is empty"
                )
                self.assertEqual(len(record["frame_blocks"]), -(-record["frame_count"] // 64))


class TestExtractGoldenProvenance(unittest.TestCase):
    """`scripts/extract_golden.py`: `--change`, provenance and missing sources."""

    @classmethod
    def setUpClass(cls):
        scripts = ROOT / "scripts"
        if str(scripts) not in sys.path:
            sys.path.insert(0, str(scripts))
        import extract_golden

        cls.module = extract_golden

    @staticmethod
    def _write_metrics(directory: Path, label: str) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        for index, target in enumerate(
            ("base_head", "head_2", "short_stock", "demo_head_box")
        ):
            payload = {
                "label": label,
                "digest": {
                    "sha256": f"{index + 1:064d}",
                    "frame_count": 64 * (index + 1),
                    "frame_blocks": ["0" * 64] * (index + 1),
                },
                "environment": {
                    "git_commit": "deadbeef",
                    "timestamp_utc": "2026-12-03T00:00:00+00:00",
                    "inside_engine": "trimesh",
                },
            }
            (directory / f"metrics-{label}-{target}-1.json").write_text(
                json.dumps(payload), encoding="utf-8"
            )

    def test_change_names_the_re_capture_and_keeps_existing_provenance(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            changes = root / "changes"
            self._write_metrics(changes / "tilt-check-sweep", "after")
            fixtures = root / "fixtures"
            with unittest.mock.patch.object(
                self.module, "CHANGES_ROOT", changes
            ), unittest.mock.patch.object(self.module, "FIXTURE_DIR", fixtures):
                self.assertEqual(
                    self.module.main(["after", "--change", "tilt-check-sweep"]), 0
                )
            for target in self.module.TARGETS:
                with self.subTest(target=target):
                    record = json.loads(
                        (fixtures / f"golden_{target}.json").read_text(encoding="utf-8")
                    )
                    captured = record["captured_from"]
                    self.assertEqual(captured["change"], "tilt-check-sweep")
                    self.assertTrue(captured["reason"].strip())
                    self.assertEqual(captured["target"], target)
                    self.assertEqual(captured["source"], f"metrics-after-{target}-1.json")
                    self.assertEqual(captured["label"], "after")
                    self.assertEqual(captured["git_commit"], "deadbeef")
                    self.assertEqual(
                        captured["timestamp_utc"], "2026-12-03T00:00:00+00:00"
                    )
                    self.assertEqual(captured["inside_engine"], "trimesh")

    def test_a_missing_source_exits_non_zero_and_names_the_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            changes = root / "archived"
            fixtures = root / "fixtures"
            stderr = io.StringIO()
            with unittest.mock.patch.object(
                self.module, "CHANGES_ROOT", changes
            ), unittest.mock.patch.object(
                self.module, "FIXTURE_DIR", fixtures
            ), redirect_stderr(stderr):
                code = self.module.main(["before"])
            self.assertNotEqual(code, 0)
            self.assertIn("metrics-before-base_head-1.json", stderr.getvalue())
            self.assertFalse(fixtures.exists() and any(fixtures.iterdir()))

    def test_the_cli_names_the_archived_default_source(self):
        result = subprocess.run(
            [sys.executable, "scripts/extract_golden.py", "before"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("metrics-before-base_head-1.json", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()

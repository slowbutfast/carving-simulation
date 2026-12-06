"""G93 joint-space post-processor (spec requirement)."""

from __future__ import annotations

import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import kinematics
from machine import postprocess
from tests._fixtures import legacy_cylinder_config, short_stock_config

ROOT = Path(__file__).resolve().parents[1]


def _short_config(neutral: float | None = 700.0) -> dict:
    config = short_stock_config()
    config["machine"]["servo"]["neutral_s"] = neutral
    return config


def _tall_config(neutral: float | None = 700.0) -> dict:
    config = legacy_cylinder_config()  # H_stock = 120 mm
    config["machine"]["servo"]["neutral_s"] = neutral
    return config


def _frame(t, r, theta, h, *, phi=0.0, rapid=False, z_s=None):
    return {
        "t": float(t),
        "r": float(r),
        "theta": float(theta),
        "h": float(h),
        "phi": float(phi),
        "z_s": float(h - 60.0) if z_s is None else float(z_s),
        "is_rapid": bool(rapid),
        "stage": "finishing",
    }


def _big_frames(config):
    joints = [{"r": 40.0, "theta": 0.0, "h": 220.0, "phi": 0.0}]
    rapids = [False]
    for k in range(1, 2001):
        joints.append(
            {
                "r": 40.0 + 4.0 * math.sin(2 * math.pi * k / 700.0),
                "theta": 2.5 * math.sin(2 * math.pi * k / 500.0),
                "h": 220.0 - 80.0 * (k / 2000.0),
                "phi": 0.0,
            }
        )
        rapids.append(False)
    last = joints[-1]
    # Pure-axis rapids (so max_i |dq_i|/rate_i equals the simulator's dt).
    pure = [
        {"r": last["r"] + 5.0, "theta": last["theta"], "h": last["h"], "phi": 0.0},
        {"r": last["r"], "theta": last["theta"], "h": last["h"], "phi": 0.0},
        {"r": last["r"], "theta": last["theta"], "h": last["h"] + 5.0, "phi": 0.0},
        {"r": last["r"], "theta": last["theta"], "h": last["h"], "phi": 0.0},
        {"r": last["r"], "theta": last["theta"] + 0.1, "h": last["h"], "phi": 0.0},
        {"r": last["r"], "theta": last["theta"], "h": last["h"], "phi": 0.0},
    ]
    joints.extend(pure)
    rapids.extend([True] * len(pure))
    # A held frame: identical joints, non-rapid, dt ~ 0 from the sim.
    joints.append(dict(joints[-1]))
    rapids.append(False)
    frames, _diagnostics = kinematics.build_trajectory(joints, rapids, config)
    return frames


def _line_number(result, index: int) -> int:
    return index + 1  # lines are 1-based


def _find_line(result, prefix: str) -> tuple[int, str]:
    for index, line in enumerate(result.lines):
        if line.startswith(prefix):
            return _line_number(result, index), line
    raise AssertionError(f"no line starts with {prefix!r}")


class PostprocessTest(unittest.TestCase):
    def test_segment_durations_match_the_simulator(self):
        config = _short_config()
        frames = _big_frames(config)
        self.assertGreaterEqual(len(frames), 2000)
        result = postprocess.postprocess(frames, config)

        for line_number, line in enumerate(result.lines, start=1):
            if not line.startswith("G1 "):
                continue
            feed = float(line.split("F", 1)[1].split()[0])
            frame_index = result.line_to_frame[line_number]
            dt = frames[frame_index]["t"] - frames[frame_index - 1]["t"]
            self.assertAlmostEqual(60.0 / feed, dt, delta=1e-6)

        self.assertAlmostEqual(
            result.planned_seconds, frames[-1]["t"], delta=0.001 * frames[-1]["t"]
        )

    def test_joint_units_are_converted(self):
        config = _short_config()
        frames = [_frame(0.0, 40.0, 0.0, 200.0), _frame(1.0, 40.0, math.pi / 2, 200.0)]
        result = postprocess.postprocess(frames, config)
        _number, line = _find_line(result, "G1 ")
        self.assertIn("Y90.000", line)

    def test_the_approach_never_cuts_straight_from_home(self):
        config = _short_config()
        frames, _ = kinematics.build_trajectory(
            [{"r": 40.0, "theta": 30.0 * math.pi / 180.0, "h": 150.0, "phi": 0.0}],
            [False],
            config,
        )
        result = postprocess.postprocess(frames, config)
        xy_number, xy_line = _find_line(result, "G0 X40.000 Y30.000")
        z_number, z_line = _find_line(result, "G0 Z150.000")
        self.assertEqual(result.line_to_frame[xy_number], 0)
        self.assertEqual(result.line_to_frame[z_number], 0)
        # No motion line precedes the X/Y approach G0.
        self.assertLess(xy_number, z_number)

    def test_a_held_frame_becomes_a_dwell_and_no_g1_lacks_axis_words(self):
        config = _short_config()
        frames = [
            _frame(0.0, 40.0, 0.5, 200.0),
            _frame(0.25, 40.0, 0.5, 200.0),
            _frame(0.5, 41.0, 0.5, 200.0),
        ]
        result = postprocess.postprocess(frames, config)
        dwell_number, dwell = _find_line(result, "G4 P0.250")
        self.assertEqual(result.line_to_frame[dwell_number], 1)
        for line in result.lines:
            if line.startswith("G1 "):
                self.assertTrue(
                    any(word in line for word in (" X", " Y", " Z")), line
                )

    def test_line_to_frame_map_covers_every_motion_and_dwell_line(self):
        config = _short_config()
        frames = _big_frames(config)
        result = postprocess.postprocess(frames, config)
        mapped = set(result.line_to_frame)
        for line_number, line in enumerate(result.lines, start=1):
            if line.startswith("G1 "):
                self.assertIn(line_number, mapped)
        approach = [i for i, line in enumerate(result.lines, 1) if line.startswith("G0 ")]
        self.assertEqual(approach, sorted(mapped & set(approach)))
        # The preamble's servo-settle G4 is not a frame.
        preamble_dwell = result.lines.index(
            next(line for line in result.lines if line.startswith("G4 P") and line != "G4 P0.000")
        ) + 1
        self.assertNotIn(preamble_dwell, mapped)

    def test_preamble_and_postamble(self):
        config = _short_config()
        frames = [_frame(0.0, 40.0, 0.0, 200.0)]
        result = postprocess.postprocess(frames, config)
        self.assertEqual(result.lines[0], "G21 G90 G93 G54")
        self.assertTrue(result.lines[1].startswith("M3 S"))
        self.assertIn("700", result.lines[1])
        self.assertTrue(result.lines[2].startswith("G4 P"))
        self.assertEqual(result.lines[-3], "M5")
        self.assertEqual(result.lines[-2], "G94")
        self.assertEqual(result.lines[-1], "M2")

    def test_phi_is_refused_and_names_the_frame(self):
        config = _short_config()
        frames = [
            _frame(0.0, 40.0, 0.0, 200.0),
            _frame(1.0, 40.0, 0.0, 200.0, phi=0.1),
        ]
        with self.assertRaises(postprocess.PostprocessError) as caught:
            postprocess.postprocess(frames, config)
        self.assertIn("1", str(caught.exception))
        self.assertIn("phi", str(caught.exception).lower())

    def test_travel_is_refused_and_names_the_frame(self):
        config = _short_config()
        frames = [_frame(0.0, 40.0, 0.0, 200.0), _frame(1.0, 200.0, 0.0, 200.0)]
        with self.assertRaises(postprocess.PostprocessError) as caught:
            postprocess.postprocess(frames, config)
        self.assertIn("1", str(caught.exception))
        self.assertIn("r", str(caught.exception))

    def test_null_neutral_is_refused(self):
        config = _short_config(neutral=None)
        with self.assertRaises(postprocess.PostprocessError) as caught:
            postprocess.postprocess([_frame(0.0, 40.0, 0.0, 200.0)], config)
        self.assertIn("neutral", str(caught.exception).lower())

    def test_non_positive_dt_on_a_g1_is_refused(self):
        config = _short_config()
        frames = [_frame(0.0, 40.0, 0.0, 200.0), _frame(0.0, 41.0, 0.0, 200.0)]
        with self.assertRaises(postprocess.PostprocessError):
            postprocess.postprocess(frames, config)

    def test_first_frame_below_the_stock_top_is_refused(self):
        config = _tall_config()  # H_stock = 120; h = 150 -> z_s = 90
        frames = [_frame(0.0, 40.0, 0.0, 150.0)]
        with self.assertRaises(postprocess.PostprocessError) as caught:
            postprocess.postprocess(frames, config)
        self.assertIn("stock", str(caught.exception).lower())

    def test_an_unwrapped_theta_past_the_stop_is_refused(self):
        config = _short_config()
        frames = [
            _frame(0.0, 40.0, 0.0, 200.0),
            _frame(1.0, 40.0, math.radians(190.0), 200.0),
        ]
        with self.assertRaises(postprocess.PostprocessError) as caught:
            postprocess.postprocess(frames, config)
        message = str(caught.exception)
        self.assertIn("frame 1", message)
        self.assertIn("theta=190.000 deg", message)

        inside = [
            _frame(0.0, 40.0, 0.0, 200.0),
            _frame(1.0, 40.0, math.radians(169.9), 200.0),
        ]
        result = postprocess.postprocess(inside, config)
        _number, line = _find_line(result, "G1 ")
        self.assertIn("Y169.900", line)

    def test_a_sub_threshold_drift_still_reaches_the_machine(self):
        config = _short_config()
        frames = [_frame(0.0, 40.0, 0.0, 150.0)]
        for index in range(1, 2000):
            frames.append(_frame(index * 0.01, 40.0, 0.0, 150.0 + index * 0.0003))

        result = postprocess.postprocess(frames, config)
        last_z = None
        for line in result.lines:
            for word in line.split():
                if word.startswith("Z"):
                    last_z = float(word[1:])
        self.assertIsNotNone(last_z)
        self.assertLessEqual(abs(last_z - frames[-1]["h"]), 0.0005)

        for line in result.lines:
            if line.startswith("G1 "):
                self.assertTrue(
                    any(word.startswith(("X", "Y", "Z")) for word in line.split()),
                    line,
                )


class PostprocessCliTest(unittest.TestCase):
    def _write_frames(self, directory: Path, config: dict) -> Path:
        frames = _big_frames(config)
        path = directory / "frames.json"
        path.write_text(json.dumps(frames), encoding="utf-8")
        return path

    def test_cli_writes_a_program(self):
        config = _short_config()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            frames = self._write_frames(root, config)
            config_path = root / "config.json"
            data = dict(config)
            data["geometry_path"] = str((ROOT / "machine_geometry.json").resolve())
            config_path.write_text(json.dumps(data), encoding="utf-8")
            out = root / "program.nc"
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "machine.postprocess",
                    str(frames),
                    "-o",
                    str(out),
                    "--config",
                    str(config_path),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(out.exists())
            self.assertIn("G21 G90 G93 G54", out.read_text(encoding="utf-8"))

    def test_cli_refuses_a_columnar_result_payload(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            payload = {"columns": {"t": "...", "r": "..."}, "stage_names": ["roughing"]}
            frames = root / "result.json"
            frames.write_text(json.dumps(payload), encoding="utf-8")
            out = root / "program.nc"
            result = subprocess.run(
                [sys.executable, "-m", "machine.postprocess", str(frames), "-o", str(out)],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            message = (result.stdout + result.stderr).lower()
            self.assertIn("float32", message)
            self.assertIn("export_frames", message)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)

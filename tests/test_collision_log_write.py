"""The on-disk collision log must never fail a generation (Vercel's code dir is read-only)."""

from __future__ import annotations

import errno
import os
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server_support import ROOT as PACKAGE_ROOT  # noqa: E402
from server_support import collision_report  # noqa: E402

REPORT = {"status": "ok", "frames": 3}


class CollisionLogWriteTest(unittest.TestCase):
    def test_a_read_only_filesystem_skips_the_log_instead_of_raising(self):
        # Vercel raised exactly this from mkdir under /var/task (Dec 2 runtime errors).
        read_only = OSError(errno.EROFS, "Read-only file system", "/var/task/logs")
        config = {"logging": {"collision_log_path": "/var/task/logs/report.json"}}
        with unittest.mock.patch.object(Path, "mkdir", side_effect=read_only):
            with self.assertLogs(collision_report.LOGGER, level="WARNING") as logs:
                written = collision_report._write_collision_log(config, dict(REPORT))
        self.assertIsNone(written)
        self.assertIn("collision log not written", "\n".join(logs.output))

    def test_a_failed_write_cleans_up_its_temp_file(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "report.json"
            config = {"logging": {"collision_log_path": str(target)}}
            full = OSError(errno.ENOSPC, "No space left on device")
            with unittest.mock.patch.object(collision_report.os, "replace", side_effect=full):
                with self.assertLogs(collision_report.LOGGER, level="WARNING"):
                    written = collision_report._write_collision_log(config, dict(REPORT))
            self.assertIsNone(written)
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_a_writable_path_is_still_written(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "logs" / "report.json"
            config = {"logging": {"collision_log_path": str(target)}}
            written = collision_report._write_collision_log(config, dict(REPORT))
            self.assertEqual(written, target)
            self.assertTrue(target.is_file())

    def test_relative_paths_go_to_the_temp_dir_on_vercel(self):
        config = {"logging": {"collision_log_path": "logs/last_collision_report.json"}}
        with unittest.mock.patch.dict(os.environ, {"VERCEL": "1"}):
            target = collision_report._collision_log_target(config)
        self.assertEqual(
            target, Path(tempfile.gettempdir()) / "logs" / "last_collision_report.json"
        )

    def test_relative_paths_stay_under_the_repo_elsewhere(self):
        config = {"logging": {"collision_log_path": "logs/last_collision_report.json"}}
        environment = {key: value for key, value in os.environ.items() if key != "VERCEL"}
        with unittest.mock.patch.dict(os.environ, environment, clear=True):
            target = collision_report._collision_log_target(config)
        self.assertEqual(target, PACKAGE_ROOT / "logs" / "last_collision_report.json")


if __name__ == "__main__":
    unittest.main()

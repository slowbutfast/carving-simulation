"""Tests for hosted static demo mode, catalog discovery and cached artifact."""

from __future__ import annotations

import gzip
import json
import os
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import server  # noqa: E402
import toolpath_sim  # noqa: E402
from server_support import static_demo  # noqa: E402


def _clean_env(**overrides: str) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if key not in ("VERCEL", "CARVER_STATIC_DEMO")
    }
    env.update(overrides)
    return env


class StaticDemoFlagTest(unittest.TestCase):
    def test_disabled_by_default_locally(self):
        with unittest.mock.patch.dict(os.environ, _clean_env(), clear=True):
            self.assertFalse(static_demo.is_enabled())

    def test_enabled_when_vercel_is_set(self):
        with unittest.mock.patch.dict(os.environ, _clean_env(VERCEL="1"), clear=True):
            self.assertTrue(static_demo.is_enabled())

    def test_enabled_when_carver_static_demo_is_one(self):
        with unittest.mock.patch.dict(
            os.environ, _clean_env(CARVER_STATIC_DEMO="1"), clear=True
        ):
            self.assertTrue(static_demo.is_enabled())

    def test_explicit_zero_overrides_vercel(self):
        with unittest.mock.patch.dict(
            os.environ,
            _clean_env(VERCEL="1", CARVER_STATIC_DEMO="0"),
            clear=True,
        ):
            self.assertFalse(static_demo.is_enabled())


class StaticDemoCatalogTest(unittest.TestCase):
    def test_discovers_multiple_patterns_and_respects_manifest_order(self):
        with tempfile.TemporaryDirectory() as directory:
            static_dir = Path(directory)
            demo_dir = static_dir / "demo"
            demo_dir.mkdir()
            for slug in ("demo_head", "bowl_sunburst", "bowl_terraces"):
                (demo_dir / f"{slug}_toolpath.bin").write_bytes(gzip.compress(b"{}"))
            (demo_dir / "manifest.json").write_text(
                json.dumps(
                    {
                        "entries": [
                            {"id": "demo_head", "label": "Demo Head (face-up)", "default": True},
                            {"id": "bowl_terraces", "label": "Bowl Terraces"},
                        ]
                    }
                ),
                encoding="utf-8",
            )

            entries = static_demo.list_toolpaths(static_dir)
            self.assertEqual(
                [entry["id"] for entry in entries],
                ["demo_head", "bowl_terraces", "bowl_sunburst"],
            )
            self.assertEqual(
                [entry["label"] for entry in entries],
                ["Demo Head (face-up)", "Bowl Terraces", "Bowl Sunburst"],
            )
            self.assertEqual(
                [entry["default"] for entry in entries],
                [True, False, False],
            )
            self.assertEqual(
                static_demo.artifact_url(static_dir),
                "/demo/demo_head_toolpath.bin",
            )
            self.assertEqual(
                static_demo.artifact_url(static_dir, "bowl_sunburst"),
                "/demo/bowl_sunburst_toolpath.bin",
            )
            self.assertIsNone(static_demo.artifact_url(static_dir, "missing_pattern"))


class StaticDemoApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(server.app)

    def test_health_advertises_static_demo_and_catalog(self):
        with unittest.mock.patch.dict(os.environ, _clean_env(), clear=True):
            local = self.client.get("/api/health").json()
        self.assertIs(local["static_demo"], False)
        self.assertEqual(local["demo_toolpath_url"], "/demo/demo_head_toolpath.bin")
        self.assertTrue(any(item["id"] == "demo_head" for item in local["demo_toolpaths"]))

        with unittest.mock.patch.dict(os.environ, _clean_env(VERCEL="1"), clear=True):
            hosted = self.client.get("/api/health").json()
        self.assertIs(hosted["static_demo"], True)
        self.assertEqual(hosted["demo_toolpath_url"], "/demo/demo_head_toolpath.bin")

    def test_dynamic_generation_endpoints_return_403_in_static_demo_mode(self):
        with (
            unittest.mock.patch.dict(os.environ, _clean_env(VERCEL="1"), clear=True),
            unittest.mock.patch.object(
                toolpath_sim, "generate_synthetic_carve_path"
            ) as generate_mock,
        ):
            for endpoint in ("/api/sculpt-and-sim", "/api/sculpt-and-sim/jobs"):
                response = self.client.post(
                    endpoint,
                    json={"sliders": {}, "preset": "demo", "mesh_path": "demo_head.stl"},
                )
                self.assertEqual(response.status_code, 403, endpoint)
                detail = response.json()["detail"]
                self.assertEqual(detail["status"], "error")
                self.assertEqual(detail["diagnostics"][0]["code"], "STATIC_DEMO_ONLY")
            generate_mock.assert_not_called()

        # Semaphore must remain free after rejected static-demo calls.
        self.assertTrue(server._GEN_SEMAPHORE.acquire(blocking=False))
        server._GEN_SEMAPHORE.release()

    def test_committed_demo_artifact_is_valid_gzip_under_size_budget(self):
        response = self.client.get("/demo/demo_head_toolpath.bin")
        self.assertEqual(response.status_code, 200)
        self.assertIn("application/octet-stream", response.headers.get("content-type", ""))
        raw = response.content
        self.assertGreater(len(raw), 1024)
        self.assertLessEqual(len(raw), 3_000_000)
        self.assertEqual(raw[:2], b"\x1f\x8b", "artifact must be gzip-compressed")

        payload = json.loads(gzip.decompress(raw).decode("utf-8"))
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["preset"], "demo")
        self.assertIs(payload["summary"]["cached"], True)
        self.assertGreater(payload["trajectory"]["frame_count"], 1000)
        fatal = [
            diag
            for diag in payload.get("diagnostics", [])
            if diag.get("severity") == "error"
        ]
        self.assertEqual(fatal, [], f"cached demo must have zero fatal diagnostics: {fatal}")


if __name__ == "__main__":
    unittest.main()

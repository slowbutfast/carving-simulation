"""``/vendor`` serves three.js locally, or redirects to the pinned CDN build when
``node_modules`` is absent (Vercel installs only requirements.txt)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from server_support import vendor  # noqa: E402

PACKAGE_JSON = ROOT / "package.json"


class VendorThreeTest(unittest.TestCase):
    def test_missing_node_modules_redirects_to_the_pinned_cdn_build(self):
        app = FastAPI()
        vendor.mount_three(app, ROOT / "no-such-node-modules", PACKAGE_JSON)
        response = TestClient(app).get(
            "/vendor/examples/jsm/loaders/STLLoader.js", follow_redirects=False
        )
        version = json.loads(PACKAGE_JSON.read_text())["dependencies"]["three"]
        self.assertEqual(response.status_code, 307)
        self.assertEqual(
            response.headers["location"],
            f"https://cdn.jsdelivr.net/npm/three@{version}/examples/jsm/loaders/STLLoader.js",
        )

    def test_installed_three_is_served_locally(self):
        with tempfile.TemporaryDirectory() as directory:
            three = Path(directory)
            (three / "build").mkdir()
            (three / "build" / "three.module.js").write_text("export const REVISION = '0';\n")
            app = FastAPI()
            vendor.mount_three(app, three, PACKAGE_JSON)
            response = TestClient(app).get("/vendor/build/three.module.js")
        self.assertEqual(response.status_code, 200)
        self.assertIn("javascript", response.headers["content-type"])

    def test_fallback_version_matches_package_json(self):
        self.assertEqual(
            vendor.pinned_three_version(PACKAGE_JSON), vendor.FALLBACK_THREE_VERSION
        )
        self.assertEqual(
            vendor.pinned_three_version(ROOT / "missing-package.json"),
            vendor.FALLBACK_THREE_VERSION,
        )

    def test_a_version_range_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            package = Path(directory) / "package.json"
            package.write_text(json.dumps({"dependencies": {"three": "^0.187.0"}}))
            with self.assertRaises(ValueError):
                vendor.pinned_three_version(package)


if __name__ == "__main__":
    unittest.main()

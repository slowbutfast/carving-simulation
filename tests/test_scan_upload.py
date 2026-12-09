"""``POST /api/scans``: gating, auth, body caps, error mapping, concurrency.

The route lives in ``server.py`` and delegates to ``server_support/scan_upload.py``
(``openspec/changes/add-face-scan-relief-pipeline/specs/scan-upload-endpoint/spec.md``).
Tests patch the environment per test and inject a temporary presets directory;
none of them writes into the real ``presets/``.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import sys
import tempfile
import threading
import unittest
import unittest.mock
from pathlib import Path, PurePosixPath

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT, ROOT / "tests"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import server  # noqa: E402
import scan_bundle  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from server_support import scan_upload  # noqa: E402
from tests import _scan_synth  # noqa: E402

TOKEN = "test-secret-token"
WRONG_TOKEN = "not-the-token"


@contextlib.contextmanager
def scan_env(*, allow: str | None = None, token: str | None = None):
    """Patch only the two scan variables, restoring whatever python had."""

    with unittest.mock.patch.dict(os.environ, {}, clear=False):
        for key in ("CARVER_ALLOW_SCAN_UPLOAD", "CARVER_SCAN_TOKEN"):
            os.environ.pop(key, None)
        if allow is not None:
            os.environ["CARVER_ALLOW_SCAN_UPLOAD"] = allow
        if token is not None:
            os.environ["CARVER_SCAN_TOKEN"] = token
        yield


class FakeRequest:
    """A minimal ``Request`` whose body consumption can be observed."""

    def __init__(self, headers: dict[str, str] | None = None, chunks=()):
        self.headers = {key.lower(): value for key, value in (headers or {}).items()}
        self._chunks = list(chunks)
        self.stream_calls = 0
        self.consumed = 0

    async def stream(self):
        self.stream_calls += 1
        for chunk in self._chunks:
            self.consumed += len(chunk)
            yield chunk


def status_of(response) -> tuple[int, dict]:
    body = getattr(response, "body", b"")
    try:
        payload = json.loads(body) if body else {}
    except ValueError:  # pragma: no cover - defensive
        payload = {}
    return int(response.status_code), payload


def call(request, preset_dir: Path) -> tuple[int, dict]:
    response = asyncio.run(scan_upload.handle(request, preset_dir))
    return status_of(response)


def golden_bytes() -> bytes:
    return (ROOT / "tests" / "fixtures" / "scan_bundle_golden.bin").read_bytes()


class HeaderTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.presets = Path(self.temp.name)
        self.bundle = _scan_synth.make_bundle(frames=4, seed=1)

    def test_disabled_by_default_returns_404_without_reading_the_body(self):
        request = FakeRequest(chunks=[self.bundle])
        with scan_env():
            status, _body = call(request, self.presets)
        self.assertEqual(status, 404)
        self.assertEqual(request.stream_calls, 0)
        self.assertEqual(request.consumed, 0)
        self.assertEqual(list(self.presets.iterdir()), [])

    def test_enabled_without_a_secret_returns_503(self):
        request = FakeRequest(headers={"X-Scan-Token": TOKEN}, chunks=[self.bundle])
        with scan_env(allow="1"):
            status, _body = call(request, self.presets)
        self.assertEqual(status, 503)
        self.assertEqual(request.stream_calls, 0)

    def test_a_missing_token_returns_401_before_the_body_is_read(self):
        request = FakeRequest(chunks=[self.bundle])
        with scan_env(allow="1", token=TOKEN):
            status, _body = call(request, self.presets)
        self.assertEqual(status, 401)
        self.assertEqual(request.stream_calls, 0)

    def test_a_wrong_token_returns_401_before_the_body_is_read(self):
        request = FakeRequest(headers={"X-Scan-Token": WRONG_TOKEN}, chunks=[self.bundle])
        with scan_env(allow="1", token=TOKEN):
            status, _body = call(request, self.presets)
        self.assertEqual(status, 401)
        self.assertEqual(request.stream_calls, 0)

    def test_auth_is_checked_before_the_declared_length(self):
        request = FakeRequest(
            headers={"X-Scan-Token": WRONG_TOKEN, "Content-Length": str(60 * 1024 * 1024)},
            chunks=[self.bundle],
        )
        with scan_env(allow="1", token=TOKEN):
            status, _body = call(request, self.presets)
        self.assertEqual(status, 401)

    def test_a_declared_oversize_body_returns_413_without_reading_it(self):
        request = FakeRequest(
            headers={
                "X-Scan-Token": TOKEN,
                "Content-Length": str(60 * 1024 * 1024),
            },
            chunks=[self.bundle],
        )
        with scan_env(allow="1", token=TOKEN):
            status, _body = call(request, self.presets)
        self.assertEqual(status, 413)
        self.assertEqual(request.stream_calls, 0)

    def test_a_lying_length_is_capped_while_streaming(self):
        chunk = b"\x00" * (1024 * 1024)
        request = FakeRequest(
            headers={"X-Scan-Token": TOKEN, "Content-Length": "1024"},
            chunks=[chunk] * 51,
        )
        with scan_env(allow="1", token=TOKEN):
            status, _body = call(request, self.presets)
        self.assertEqual(status, 413)
        self.assertGreater(request.consumed, 50 * 1024 * 1024)
        self.assertLessEqual(request.consumed, 51 * 1024 * 1024)

    def test_an_empty_body_returns_422(self):
        request = FakeRequest(headers={"X-Scan-Token": TOKEN}, chunks=[])
        with scan_env(allow="1", token=TOKEN):
            status, body = call(request, self.presets)
        self.assertEqual(status, 422)
        self.assertIn("code", body)

    def test_the_upload_cap_matches_the_bundle_cap(self):
        self.assertEqual(scan_upload.MAX_UPLOAD_BYTES, server.MAX_UPLOAD_BYTES)
        self.assertEqual(scan_upload.MAX_UPLOAD_BYTES, scan_bundle.MAX_BUNDLE_BYTES)
        self.assertEqual(scan_upload.MAX_UPLOAD_BYTES, 50 * 1024 * 1024)


class EndpointTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = golden_bytes()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.presets = Path(self.temp.name)
        self.client = TestClient(server.app)
        self.patches = [
            unittest.mock.patch.object(server, "PRESET_DIR", self.presets),
            unittest.mock.patch.object(server, "PRESETS_DIR", self.presets),
        ]
        for patch in self.patches:
            patch.start()
            self.addCleanup(patch.stop)

    def post(self, body: bytes | None = None, token: str | None = TOKEN):
        headers = {"Content-Type": "application/octet-stream"}
        if token is not None:
            headers["X-Scan-Token"] = token
        return self.client.post("/api/scans", content=self.bundle if body is None else body, headers=headers)

    def test_a_valid_bundle_is_written_and_listed(self):
        with scan_env(allow="1", token=TOKEN):
            response = self.post()
        self.assertEqual(response.status_code, 201, response.text)
        payload = response.json()
        for key in ("id", "slug", "label", "path", "metrics"):
            self.assertIn(key, payload)
        self.assertTrue(payload["id"].startswith("scan_"))
        self.assertEqual(payload["path"], f"/presets/{payload['id']}.stl")
        self.assertTrue((self.presets / f"{payload['id']}.stl").is_file())
        self.assertTrue((self.presets / f"{payload['id']}.json").is_file())
        for key in ("coverage", "relief_mm", "frames", "faces", "hausdorff_max_mm"):
            self.assertIn(key, payload["metrics"])
        self.assertEqual(payload["metrics"]["frames"], 8)

        listing = self.client.get("/api/presets").json()["presets"]
        slugs = {entry["slug"] for entry in listing}
        self.assertIn(payload["id"], slugs)

        resolved = server._resolve_preset_mesh(f"{payload['id']}.stl")
        self.assertEqual(resolved, f"presets/{payload['id']}.stl")

    def test_a_flipped_payload_byte_is_422_crc_mismatch_and_writes_nothing(self):
        blob = bytearray(self.bundle)
        blob[-20] ^= 0xFF
        with scan_env(allow="1", token=TOKEN):
            response = self.post(bytes(blob))
        self.assertEqual(response.status_code, 422, response.text)
        body = response.json()
        self.assertEqual(body["code"], "crc_mismatch")
        self.assertIn("message", body)
        self.assertEqual(list(self.presets.iterdir()), [])

    def test_a_low_coverage_bundle_is_422_with_value_and_threshold(self):
        bundle = _scan_synth.make_bundle(frames=6, dropout=0.85, seed=13)
        with scan_env(allow="1", token=TOKEN):
            response = self.post(bundle)
        self.assertEqual(response.status_code, 422, response.text)
        body = response.json()
        self.assertEqual(body["code"], "coverage_low")
        # ``value`` is the measured face-cell coverage, not the dropout fraction
        # (the spec's gate reports observed cells over face cells): with 85 % of
        # the samples dropped, coverage is far below the 0.6 threshold.
        self.assertGreaterEqual(body["value"], 0.0)
        self.assertLess(body["value"], body["threshold"])
        self.assertAlmostEqual(body["threshold"], 0.6)
        self.assertEqual(list(self.presets.iterdir()), [])

    def test_a_second_scan_while_one_runs_returns_429(self):
        started = threading.Event()
        release = threading.Event()

        def blocking(body, preset_dir):
            started.set()
            self.assertTrue(release.wait(30.0))
            return {
                "id": "scan_stub",
                "slug": "scan_stub",
                "label": "Scan Stub",
                "path": "/presets/scan_stub.stl",
                "metrics": {},
            }

        results: dict[str, int] = {}
        with unittest.mock.patch.object(scan_upload, "_process", blocking):
            with scan_env(allow="1", token=TOKEN):
                thread = threading.Thread(
                    target=lambda: results.__setitem__("first", self.post().status_code)
                )
                thread.start()
                try:
                    self.assertTrue(started.wait(30.0))
                    # A scan must not take the generation guard.
                    self.assertTrue(server._GEN_SEMAPHORE.acquire(blocking=False))
                    server._GEN_SEMAPHORE.release()
                    second = self.post()
                finally:
                    release.set()
                    thread.join(60.0)
        self.assertEqual(results.get("first"), 201)
        self.assertEqual(second.status_code, 429)
        self.assertIn("Retry-After", second.headers)
        self.assertGreater(int(second.headers["Retry-After"]), 0)

    def test_the_route_is_registered_and_does_not_take_the_generation_guard(self):
        paths = server.app.openapi()["paths"]
        self.assertIn("/api/scans", paths)
        self.assertIn("post", paths["/api/scans"])
        source = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertNotIn("_GEN_SEMAPHORE", source.split('@app.post("/api/scans"')[1].split("@app.")[0])


class TokenLeakTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.presets = Path(self.temp.name)
        self.bundle = _scan_synth.make_bundle(frames=4, seed=2)

    def _records(self) -> list[str]:
        records: list[str] = []

        class Collect(logging.Handler):
            def emit(self, record):
                records.append(record.getMessage())

        handler = Collect()
        root = logging.getLogger()
        previous = root.level
        root.addHandler(handler)
        root.setLevel(logging.DEBUG)
        self.addCleanup(root.removeHandler, handler)
        self.addCleanup(root.setLevel, previous)
        return records

    def test_no_failure_path_leaks_either_token(self):
        records = self._records()
        bodies: list[str] = []
        with scan_env():
            bodies.append(json.dumps(call(FakeRequest(chunks=[self.bundle]), self.presets)[1]))
        with scan_env(allow="1"):
            bodies.append(json.dumps(call(FakeRequest(headers={"X-Scan-Token": TOKEN}, chunks=[self.bundle]), self.presets)[1]))
        with scan_env(allow="1", token=TOKEN):
            bodies.append(json.dumps(call(FakeRequest(headers={"X-Scan-Token": WRONG_TOKEN}, chunks=[self.bundle]), self.presets)[1]))
            bodies.append(json.dumps(call(FakeRequest(headers={"X-Scan-Token": TOKEN, "Content-Length": str(60 * 1024 * 1024)}), self.presets)[1]))
            bodies.append(json.dumps(call(FakeRequest(headers={"X-Scan-Token": TOKEN}, chunks=[]), self.presets)[1]))
        for body in bodies:
            self.assertNotIn(TOKEN, body)
            self.assertNotIn(WRONG_TOKEN, body)
        for message in records:
            self.assertNotIn(TOKEN, message)
            self.assertNotIn(WRONG_TOKEN, message)

    def test_an_unsuccessful_upload_echoes_no_token(self):
        client = TestClient(server.app)
        with unittest.mock.patch.object(server, "PRESET_DIR", self.presets):
            with scan_env(allow="1", token=TOKEN):
                response = client.post(
                    "/api/scans",
                    content=self.bundle,
                    headers={"X-Scan-Token": WRONG_TOKEN},
                )
        self.assertEqual(response.status_code, 401)
        self.assertNotIn(TOKEN, response.text)
        self.assertNotIn(WRONG_TOKEN, response.text)


class GitignoreTest(unittest.TestCase):
    def test_scan_presets_are_ignored_but_bundled_presets_are_not(self):
        lines = [
            line.strip()
            for line in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        self.assertIn("presets/scan_*", lines)
        scan = PurePosixPath("presets/scan_20261208_153012_ab12cd.stl")
        bundled = PurePosixPath("presets/demo_head.stl")
        self.assertTrue(any(scan.match(pattern) for pattern in lines))
        self.assertFalse(any(bundled.match(pattern) for pattern in lines))


if __name__ == "__main__":
    unittest.main(verbosity=2)

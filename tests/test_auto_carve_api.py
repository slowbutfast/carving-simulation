"""Tests for Autonomous Scan-to-Carve leases, scan cursor, and 429 busy rejection."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

import server
from server_support import auto_carve, scan_upload

TOKEN = "auto-carve-secret-token"
WRONG_TOKEN = "wrong-token"


@contextlib.contextmanager
def scan_env(*, allow: str | None = None, token: str | None = None):
    with mock.patch.dict(os.environ, {}, clear=False):
        for key in ("CARVER_ALLOW_SCAN_UPLOAD", "CARVER_SCAN_TOKEN"):
            os.environ.pop(key, None)
        if allow is not None:
            os.environ["CARVER_ALLOW_SCAN_UPLOAD"] = allow
        if token is not None:
            os.environ["CARVER_SCAN_TOKEN"] = token
        yield


class FakeRequest:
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


class AutoCarveLeaseUnitTest(unittest.TestCase):
    def setUp(self):
        auto_carve.reset()

    def tearDown(self):
        auto_carve.reset()

    def test_idle_and_off_sessions_are_not_busy(self):
        self.assertEqual(auto_carve.is_busy(), (False, None))
        auto_carve.update_session("tab-1", "listening")
        self.assertEqual(auto_carve.is_busy(), (False, None))
        auto_carve.update_session("tab-1", "off")
        self.assertEqual(auto_carve.is_busy(), (False, None))

    def test_generating_and_carving_mark_busy_until_released_or_expired(self):
        clock = [100.0]
        with mock.patch.object(auto_carve, "_monotonic", side_effect=lambda: clock[0]):
            auto_carve.update_session("tab-1", "generating", "scan_1")
            self.assertEqual(auto_carve.is_busy(), (True, "generating"))

            auto_carve.update_session("tab-1", "carving", "scan_1")
            self.assertEqual(auto_carve.is_busy(), (True, "carving"))

            # Advancing past LEASE_TTL_S self-heals a crashed tab.
            clock[0] += auto_carve.LEASE_TTL_S + 0.5
            self.assertEqual(auto_carve.is_busy(), (False, None))

    def test_record_scan_reserves_pending_pickup_only_when_armed(self):
        clock = [200.0]
        payload = {
            "id": "scan_20261210_100000_aaaaaa",
            "slug": "scan_20261210_100000_aaaaaa",
            "label": "Scan 20261210 100000 Aaaaaa",
            "path": "/presets/scan_20261210_100000_aaaaaa.stl",
        }
        with mock.patch.object(auto_carve, "_monotonic", side_effect=lambda: clock[0]):
            # No armed studio -> manual upload does NOT set busy.
            rec1 = auto_carve.record_scan(payload)
            self.assertEqual(rec1["seq"], 1)
            self.assertEqual(auto_carve.is_busy(), (False, None))

            # Armed studio -> recording a scan sets pending_pickup until claimed or expired.
            auto_carve.update_session("tab-1", "listening")
            rec2 = auto_carve.record_scan(payload)
            self.assertEqual(rec2["seq"], 2)
            self.assertEqual(auto_carve.is_busy(), (True, "pending_pickup"))

            # Studio claims it as generating -> pending_pickup transitions cleanly.
            auto_carve.update_session("tab-1", "generating", payload["id"])
            self.assertEqual(auto_carve.is_busy(), (True, "generating"))

            # Studio finishes -> listening clears busy immediately.
            auto_carve.update_session("tab-1", "listening")
            self.assertEqual(auto_carve.is_busy(), (False, None))

            # If studio never claims it, pending_pickup expires after PICKUP_TTL_S.
            auto_carve.record_scan(payload)
            self.assertEqual(auto_carve.is_busy(), (True, "pending_pickup"))
            clock[0] += auto_carve.PICKUP_TTL_S + 0.5
            self.assertEqual(auto_carve.is_busy(), (False, None))


class AutoCarveEndpointTest(unittest.TestCase):
    def setUp(self):
        auto_carve.reset()
        self.client = TestClient(server.app)

    def tearDown(self):
        auto_carve.reset()

    def test_health_reports_scan_upload_enabled_without_leaking_token(self):
        with scan_env(allow=None, token=None):
            res = self.client.get("/api/health")
            self.assertEqual(res.status_code, 200)
            self.assertFalse(res.json()["scan_upload_enabled"])

        with scan_env(allow="1", token=TOKEN):
            res = self.client.get("/api/health")
            self.assertEqual(res.status_code, 200)
            body = res.json()
            self.assertTrue(body["scan_upload_enabled"])
            self.assertNotIn(TOKEN, res.text)

    def test_presets_exposes_latest_scan_cursor(self):
        res = self.client.get("/api/presets")
        self.assertEqual(res.status_code, 200)
        self.assertIsNone(res.json()["latest_scan"])

        auto_carve.record_scan(
            {
                "id": "scan_demo_1",
                "slug": "scan_demo_1",
                "label": "Scan Demo 1",
                "path": "/presets/scan_demo_1.stl",
            }
        )
        res2 = self.client.get("/api/presets")
        self.assertEqual(res2.status_code, 200)
        latest = res2.json()["latest_scan"]
        self.assertEqual(latest["seq"], 1)
        self.assertEqual(latest["id"], "scan_demo_1")

    def test_auto_carve_endpoint_updates_session_and_rejects_bad_state(self):
        res = self.client.post(
            "/api/auto-carve",
            json={"client_id": "tab-a", "state": "listening"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.json()["busy"])

        res2 = self.client.post(
            "/api/auto-carve",
            json={"client_id": "tab-a", "state": "carving", "scan_id": "scan_1"},
        )
        self.assertEqual(res2.status_code, 200)
        self.assertTrue(res2.json()["busy"])
        self.assertEqual(res2.json()["busy_reason"], "carving")

        bad = self.client.post(
            "/api/auto-carve",
            json={"client_id": "tab-a", "state": "unknown"},
        )
        self.assertEqual(bad.status_code, 422)

    def test_scan_upload_rejected_with_429_while_carve_in_progress_without_reading_body(self):
        auto_carve.update_session("tab-a", "carving", "scan_active")
        req = FakeRequest(
            headers={"x-scan-token": TOKEN, "content-length": "1024"},
            chunks=[b"x" * 1024],
        )
        with scan_env(allow="1", token=TOKEN), tempfile.TemporaryDirectory() as tmp:
            response = asyncio.run(scan_upload.handle(req, Path(tmp)))
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers.get("retry-after"), scan_upload.CARVE_BUSY_RETRY_AFTER_S)
        payload = json.loads(response.body)
        self.assertEqual(payload["code"], "carve_in_progress")
        self.assertEqual(payload["phase"], "carving")
        self.assertEqual(req.stream_calls, 0)
        self.assertEqual(req.consumed, 0)

    def test_auth_runs_before_busy_check_so_wrong_token_gets_401(self):
        auto_carve.update_session("tab-a", "generating", "scan_active")
        req = FakeRequest(
            headers={"x-scan-token": WRONG_TOKEN, "content-length": "128"},
            chunks=[b"abc"],
        )
        with scan_env(allow="1", token=TOKEN), tempfile.TemporaryDirectory() as tmp:
            response = asyncio.run(scan_upload.handle(req, Path(tmp)))
        self.assertEqual(response.status_code, 401)
        self.assertEqual(req.stream_calls, 0)

    def test_successful_upload_records_scan_and_blocks_second_upload_until_done(self):
        auto_carve.update_session("tab-a", "listening")
        fake_payload = {
            "id": "scan_20261210_101500_123456",
            "slug": "scan_20261210_101500_123456",
            "label": "Scan 20261210 101500 123456",
            "path": "/presets/scan_20261210_101500_123456.stl",
            "metrics": {"coverage": 0.99},
        }
        with (
            scan_env(allow="1", token=TOKEN),
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.object(scan_upload, "_process", return_value=fake_payload),
        ):
            req1 = FakeRequest(headers={"x-scan-token": TOKEN}, chunks=[b"bundle"])
            res1 = asyncio.run(scan_upload.handle(req1, Path(tmp)))
            self.assertEqual(res1.status_code, 201)
            self.assertEqual(auto_carve.latest_scan()["id"], fake_payload["id"])

            # Immediate second upload before studio picks up is rejected.
            req2 = FakeRequest(headers={"x-scan-token": TOKEN}, chunks=[b"bundle2"])
            res2 = asyncio.run(scan_upload.handle(req2, Path(tmp)))
            self.assertEqual(res2.status_code, 429)
            self.assertEqual(json.loads(res2.body)["code"], "carve_in_progress")
            self.assertEqual(req2.stream_calls, 0)

            # Studio runs and finishes -> back to listening -> next upload succeeds.
            auto_carve.update_session("tab-a", "generating", fake_payload["id"])
            auto_carve.update_session("tab-a", "carving", fake_payload["id"])
            auto_carve.update_session("tab-a", "listening")

            req3 = FakeRequest(headers={"x-scan-token": TOKEN}, chunks=[b"bundle3"])
            res3 = asyncio.run(scan_upload.handle(req3, Path(tmp)))
            self.assertEqual(res3.status_code, 201)


if __name__ == "__main__":
    unittest.main()

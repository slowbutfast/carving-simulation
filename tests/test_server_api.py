"""HTTP API, job and collision-log tests (from test_carver_sim)."""

from __future__ import annotations

import base64
import copy
import json
import math
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import kinematics  # noqa: E402
import face_sculpt  # noqa: E402
import toolpath_sim  # noqa: E402
import server  # noqa: E402
from server import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from tests._tiers import ReleasesClassFixtures  # noqa: E402
from tests._tiers import heavy  # noqa: E402

from tests._fixtures import _FakeNeedle, legacy_cylinder_config, load_config, short_stock_config, short_stock_target  # noqa: E402


def _stub_toolpath_result(config, *, frames_count: int = 60):
    """A small *real* `ToolpathResult` for API contract tests.

    Built with `kinematics.build_trajectory`, not a hand-made dict, so the HTTP
    envelope is exercised against the production frame shape. Provenance comes
    from the config, so no real path is needed.
    """

    theta = np.linspace(0.0, math.radians(90.0), frames_count)
    joints = [
        {"r": 30.0, "theta": float(value), "h": 100.0, "phi": 0.0}
        for value in theta
    ]
    frames, diagnostics = kinematics.build_trajectory(
        joints, [False] * frames_count, config
    )
    for frame in frames:
        frame["stage"] = "roughing"
    return toolpath_sim.ToolpathResult(
        frames=frames,
        diagnostics=list(diagnostics),
        preset="demo",
        roughing_frames=frames_count,
        finishing_frames=0,
        rapid_frames=0,
    )


class TestSimulationAPI(ReleasesClassFixtures, unittest.TestCase):
    _class_fixtures = ("client",)

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_health(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "ok")
        self.assertIn("version", body)

    def test_sculpt_and_sim_columnar_contract(self):
        stub = _stub_toolpath_result(kinematics.load_config())
        with unittest.mock.patch.object(
            toolpath_sim, "generate_synthetic_carve_path", return_value=stub
        ):
            response = self.client.post(
                "/api/sculpt-and-sim",
                json={
                    "sliders": {"nose": 0.8, "brow": 0.4},
                    "preset": "demo",
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["preset"], "demo")
        self.assertIn("config", body)
        self.assertIn("target_mesh", body)
        self.assertIn("trajectory", body)
        self.assertIn("diagnostics", body)

        mesh_payload = body["target_mesh"]
        vertices = np.frombuffer(
            base64.b64decode(mesh_payload["vertices_b64"]), dtype=np.float32
        )
        faces = np.frombuffer(
            base64.b64decode(mesh_payload["faces_b64"]), dtype=np.uint32
        )
        self.assertEqual(vertices.shape[0], mesh_payload["vertex_count"] * 3)
        self.assertEqual(faces.shape[0], mesh_payload["face_count"] * 3)
        self.assertGreater(mesh_payload["face_count"], 100)

        traj = body["trajectory"]
        self.assertLessEqual(traj["frame_count"], 250_000)
        self.assertGreaterEqual(traj["frame_count"], 50)
        columns = traj["columns"]
        for name in (
            "t", "r", "theta", "h", "phi", "r_s", "theta_s", "z_s",
            "v_tip", "tip_xyz_wax", "tool_axis_wax",
        ):
            col = columns[name]
            raw = np.frombuffer(base64.b64decode(col["b64"]), dtype=np.float32)
            expected = traj["frame_count"] * (3 if name in ("tip_xyz_wax", "tool_axis_wax") else 1)
            self.assertEqual(raw.shape[0], expected, name)
            self.assertEqual(col["dtype"], "float32")
        rapid = np.frombuffer(
            base64.b64decode(columns["is_rapid"]["b64"]), dtype=np.uint8
        )
        self.assertEqual(rapid.shape[0], traj["frame_count"])
        self.assertEqual(columns["is_rapid"]["dtype"], "uint8")
        self.assertIn(rapid.max(), (0, 1))

        expanded = body["diagnostics"]
        self.assertIsInstance(expanded, list)

    def test_trajectory_carries_a_stage_column_that_round_trips(self):
        config = kinematics.load_config()
        stub = _stub_toolpath_result(config)
        stub.frames[0]["stage"] = "roughing"
        for frame in stub.frames[1:]:
            frame["stage"] = "finishing"

        with unittest.mock.patch.object(
            toolpath_sim, "generate_synthetic_carve_path", return_value=stub
        ):
            response = self.client.post(
                "/api/sculpt-and-sim", json={"sliders": {}, "preset": "demo"}
            )
        self.assertEqual(response.status_code, 200, response.text)
        trajectory = response.json()["trajectory"]

        self.assertEqual(trajectory["stage_names"], ["roughing", "finishing"])
        column = trajectory["columns"]["stage"]
        self.assertEqual(column["dtype"], "uint8")
        self.assertEqual(column["length"], trajectory["frame_count"])
        indices = np.frombuffer(base64.b64decode(column["b64"]), dtype=np.uint8)
        self.assertEqual(indices.shape[0], trajectory["frame_count"])
        self.assertEqual(
            [trajectory["stage_names"][int(index)] for index in indices],
            [frame["stage"] for frame in stub.frames],
        )

    @heavy
    def test_demo_post_end_to_end_generates_the_real_target(self):
        response = self.client.post(
            "/api/sculpt-and-sim", json={"sliders": {}, "preset": "demo"}
        )
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertGreater(body["trajectory"]["frame_count"], 50_000)
        self.assertEqual(body["collision_log"]["status"], "ok")
        self.assertGreater(body["target_mesh"]["face_count"], 100)


class TestSimulationJobs(ReleasesClassFixtures, unittest.TestCase):
    """Split job/result endpoints, single-flight guard, retention and errors.

    The generation worker never runs on a thread here: ``_start_job_worker`` is
    patched to capture ``(job_id, request)`` and the test runs ``_run_job``
    inline with ``generate_synthetic_carve_path`` stubbed, so every ordering is
    deterministic and no multi-minute generation is paid for.
    """

    _class_fixtures = ("client",)

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def setUp(self):
        self._clear_jobs()
        self.addCleanup(self._clear_jobs)
        # A leaked permit from an earlier test would make every 429 check lie.
        if not server._GEN_SEMAPHORE.acquire(blocking=False):
            self.fail("_GEN_SEMAPHORE was already held before the test")
        server._GEN_SEMAPHORE.release()

    # -- helpers -----------------------------------------------------------

    @staticmethod
    def _clear_jobs() -> None:
        with server._JOBS_LOCK:
            server._JOBS.clear()

    def _clock(self, start: float = 1000.0) -> list[float]:
        """Replace the module clock seam; returns the mutable current time."""

        clock = [float(start)]
        patcher = unittest.mock.patch.object(
            server, "_monotonic", side_effect=lambda: clock[0]
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        return clock

    def _capture_worker(self) -> list[tuple[str, object]]:
        """Patch `_start_job_worker` so the worker is captured, never started."""

        captured: list[tuple[str, object]] = []
        patcher = unittest.mock.patch.object(
            server,
            "_start_job_worker",
            side_effect=lambda job_id, request: captured.append((job_id, request)),
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        return captured

    def _start_job(self, payload: dict | None = None):
        captured = self._capture_worker()
        response = self.client.post(
            "/api/sculpt-and-sim/jobs",
            json={"preset": "demo"} if payload is None else payload,
        )
        self.assertEqual(response.status_code, 202, response.text)
        self.assertEqual(len(captured), 1, "the worker was not started exactly once")
        job_id, request = captured[0]
        self.assertEqual(response.json(), {"job_id": job_id, "status": "running"})
        return job_id, request

    def _run_worker(self, job_id: str, request: object, generate: object) -> None:
        with unittest.mock.patch.object(
            toolpath_sim, "generate_synthetic_carve_path", new=generate
        ):
            server._run_job(job_id, request)

    def _semaphore_free(self) -> bool:
        if not server._GEN_SEMAPHORE.acquire(blocking=False):
            return False
        server._GEN_SEMAPHORE.release()
        return True

    @staticmethod
    def _progressing_stub(phases: tuple[str, ...] = ("finishing",)):
        """A generate stub that reports progress, then returns a real payload."""

        def generate(mesh, config=None, preset="demo", on_progress=None):
            for phase in phases:
                on_progress(phase, 0.5, phase.title())
            return _stub_toolpath_result(config)

        return generate

    # -- lifecycle ---------------------------------------------------------

    def test_async_job_lifecycle_and_retry_safe_result(self):
        job_id, request = self._start_job({"sliders": {"nose": 0.8}, "preset": "demo"})

        running = self.client.get(f"/api/sculpt-and-sim/jobs/{job_id}")
        self.assertEqual(running.status_code, 200, running.text)
        self.assertEqual(running.json()["status"], "running")
        self.assertEqual(running.json()["progress"], 0.0)
        self.assertEqual(running.json()["job_id"], job_id)
        self.assertIn("elapsed_ms", running.json())
        conflict = self.client.get(f"/api/sculpt-and-sim/jobs/{job_id}/result")
        self.assertEqual(conflict.status_code, 409, conflict.text)

        self._run_worker(job_id, request, self._progressing_stub(("finishing",)))

        done = self.client.get(f"/api/sculpt-and-sim/jobs/{job_id}")
        self.assertEqual(done.status_code, 200, done.text)
        self.assertEqual(done.json()["status"], "done")
        self.assertEqual(done.json()["progress"], 1.0)

        first = self.client.get(f"/api/sculpt-and-sim/jobs/{job_id}/result")
        second = self.client.get(f"/api/sculpt-and-sim/jobs/{job_id}/result")
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json(), second.json())
        self.assertEqual(first.json()["status"], "ok")
        self.assertGreater(first.json()["trajectory"]["frame_count"], 0)

        deleted = self.client.delete(f"/api/sculpt-and-sim/jobs/{job_id}")
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertEqual(deleted.json()["status"], "deleted")
        self.assertEqual(
            self.client.get(f"/api/sculpt-and-sim/jobs/{job_id}").status_code, 404
        )
        self.assertEqual(
            self.client.get(f"/api/sculpt-and-sim/jobs/{job_id}/result").status_code,
            404,
        )
        self.assertTrue(self._semaphore_free())

    def test_both_endpoints_return_429_while_a_generation_is_held(self):
        captured = self._capture_worker()
        self.assertTrue(server._GEN_SEMAPHORE.acquire(blocking=False))
        try:
            sync = self.client.post("/api/sculpt-and-sim", json={"preset": "demo"})
            async_job = self.client.post(
                "/api/sculpt-and-sim/jobs", json={"preset": "demo"}
            )
        finally:
            server._GEN_SEMAPHORE.release()
        self.assertEqual(sync.status_code, 429, sync.text)
        self.assertEqual(async_job.status_code, 429, async_job.text)
        self.assertEqual(captured, [], "a rejected submission started a worker")
        self.assertEqual(server._JOBS, {})

    # -- retention ---------------------------------------------------------

    def test_finished_job_expires_after_the_ttl(self):
        clock = self._clock()
        status_id, status_request = self._start_job()
        self._run_worker(status_id, status_request, self._progressing_stub())
        result_id, result_request = self._start_job()
        self._run_worker(result_id, result_request, self._progressing_stub())
        self.assertEqual(
            self.client.get(f"/api/sculpt-and-sim/jobs/{status_id}").status_code, 200
        )
        self.assertEqual(
            self.client.get(f"/api/sculpt-and-sim/jobs/{result_id}/result").status_code,
            200,
        )

        clock[0] += server._JOB_TTL_S + 1.0

        self.assertEqual(
            self.client.get(f"/api/sculpt-and-sim/jobs/{status_id}").status_code, 404
        )
        self.assertEqual(
            self.client.get(f"/api/sculpt-and-sim/jobs/{result_id}/result").status_code,
            404,
        )

    def test_retention_cap_evicts_the_oldest_finished_job(self):
        clock = self._clock()
        active_id, _active_request = self._start_job()
        # Keep the job `running` (its worker is never run) but hand the permit
        # back so later submissions are accepted.
        server._GEN_SEMAPHORE.release()

        finished = []
        for _ in range(server._MAX_RETAINED_JOBS + 1):
            clock[0] += 1.0
            job_id, request = self._start_job()
            self._run_worker(job_id, request, self._progressing_stub())
            finished.append(job_id)

        active = self.client.get(f"/api/sculpt-and-sim/jobs/{active_id}")
        self.assertEqual(active.json()["status"], "running", "the active job was evicted")
        self.assertEqual(
            self.client.get(f"/api/sculpt-and-sim/jobs/{finished[0]}").status_code,
            404,
            "the oldest finished job survived the retention cap",
        )
        for job_id in finished[1:]:
            self.assertEqual(
                self.client.get(f"/api/sculpt-and-sim/jobs/{job_id}").status_code, 200
            )
        self.assertEqual(len(server._JOBS), server._MAX_RETAINED_JOBS + 1)
        self.assertTrue(self._semaphore_free())

    # -- cancellation ------------------------------------------------------

    def test_delete_cancels_a_running_job_and_frees_the_guard(self):
        job_id, request = self._start_job()
        deleted = self.client.delete(f"/api/sculpt-and-sim/jobs/{job_id}")
        self.assertEqual(deleted.status_code, 202, deleted.text)
        self.assertEqual(deleted.json(), {"job_id": job_id, "status": "cancelling"})
        self.assertEqual(
            self.client.get(f"/api/sculpt-and-sim/jobs/{job_id}").json()["status"],
            "cancelling",
        )
        self.assertEqual(
            self.client.get(f"/api/sculpt-and-sim/jobs/{job_id}/result").status_code, 409
        )

        self._run_worker(job_id, request, self._progressing_stub(("finishing",)))

        status = self.client.get(f"/api/sculpt-and-sim/jobs/{job_id}")
        self.assertEqual(status.json()["status"], "cancelled")
        self.assertNotIn("error_kind", status.json())
        self.assertEqual(
            self.client.get(f"/api/sculpt-and-sim/jobs/{job_id}/result").status_code, 404
        )
        self.assertTrue(self._semaphore_free())

    def test_unpolled_job_is_abandoned_after_ninety_seconds(self):
        clock = self._clock()
        job_id, request = self._start_job()
        clock[0] += server._SILENCE_S + 1.0

        self._run_worker(job_id, request, self._progressing_stub(("finishing",)))

        status = self.client.get(f"/api/sculpt-and-sim/jobs/{job_id}")
        self.assertEqual(status.json()["status"], "cancelled")
        self.assertEqual(
            self.client.get(f"/api/sculpt-and-sim/jobs/{job_id}/result").status_code, 404
        )
        self.assertTrue(self._semaphore_free())

    # -- validation and errors --------------------------------------------

    def test_tool_cfg_preflight_is_422_before_the_guard(self):
        captured = self._capture_worker()
        response = self.client.post(
            "/api/sculpt-and-sim/jobs",
            json={"preset": "demo", "tool_cfg": {"heated_length_mm": 99.0}},
        )
        self.assertEqual(response.status_code, 422, response.text)
        detail = response.json()["detail"]
        self.assertEqual(detail["diagnostics"][0]["code"], "TOOL_CFG_INVALID")
        self.assertIsNone(detail["collision_log"])
        self.assertEqual(captured, [])
        self.assertEqual(server._JOBS, {})
        self.assertTrue(self._semaphore_free())

    def test_job_time_validation_error_keeps_the_detail(self):
        job_id, request = self._start_job()
        stub = _stub_toolpath_result(kinematics.load_config())
        stub.diagnostics = [
            kinematics.Diagnostic(
                code="SOFT_LIMIT_EXCEEDED",
                severity="error",
                message="radial joint r=200.000 mm outside [-51.0, 135.0] mm",
                axis="r",
                value=200.0,
                frame=1,
            )
        ]

        self._run_worker(job_id, request, unittest.mock.Mock(return_value=stub))

        status = self.client.get(f"/api/sculpt-and-sim/jobs/{job_id}").json()
        self.assertEqual(status["status"], "error")
        self.assertEqual(status["error_kind"], "validation")
        self.assertEqual(status["http_status"], 422)
        self.assertEqual(status["detail"]["status"], "error")
        self.assertIn(
            "SOFT_LIMIT_EXCEEDED",
            {d["code"] for d in status["detail"]["diagnostics"]},
        )
        self.assertEqual(status["detail"]["collision_log"]["status"], "error")
        self.assertEqual(
            self.client.get(f"/api/sculpt-and-sim/jobs/{job_id}/result").status_code, 404
        )
        self.assertTrue(self._semaphore_free())

    def test_unexpected_error_exposes_the_exception_and_traceback(self):
        job_id, request = self._start_job()

        def explode(*args, **kwargs):
            raise ValueError("boom")

        with self.assertLogs(server.LOGGER, level="ERROR") as records:
            self._run_worker(job_id, request, explode)
        self.assertTrue(
            any("Traceback" in line for line in records.output),
            "the traceback was not logged server-side",
        )

        body = self.client.get(f"/api/sculpt-and-sim/jobs/{job_id}").json()
        self.assertEqual(body["status"], "error")
        self.assertEqual(body["error_kind"], "internal")
        self.assertEqual(body["http_status"], 500)
        detail = body["detail"]
        self.assertIn("generation failed", detail["message"])
        self.assertEqual(
            detail["exception"], {"type": "ValueError", "message": "boom"}
        )
        self.assertIsInstance(detail["traceback"], list)
        self.assertGreaterEqual(len(detail["traceback"]), 1)
        self.assertLessEqual(len(detail["traceback"]), 15)
        self.assertIn("ValueError: boom", "\n".join(detail["traceback"]))
        self.assertEqual(
            self.client.get(f"/api/sculpt-and-sim/jobs/{job_id}/result").status_code, 404
        )
        self.assertTrue(self._semaphore_free())

    def test_internal_error_without_verbose_errors_omits_the_traceback(self):
        job_id, request = self._start_job()
        config = legacy_cylinder_config()
        config["logging"]["verbose_errors"] = False

        def explode(*args, **kwargs):
            raise ValueError("boom")

        with unittest.mock.patch.object(
            kinematics,
            "load_config",
            side_effect=lambda *args, **kwargs: copy.deepcopy(config),
        ), self.assertLogs(server.LOGGER, level="ERROR") as records:
            self._run_worker(job_id, request, explode)
        self.assertTrue(
            any("Traceback" in line for line in records.output),
            "the traceback is still logged server-side when the flag is off",
        )

        detail = self.client.get(f"/api/sculpt-and-sim/jobs/{job_id}").json()["detail"]
        self.assertEqual(
            detail["exception"], {"type": "ValueError", "message": "boom"}
        )
        self.assertNotIn("traceback", detail)
        self.assertNotIn("Traceback", json.dumps(detail))
        self.assertTrue(self._semaphore_free())

    def test_run_sculpt_and_sim_emits_sculpt_and_encode_bounds(self):
        seen: list[tuple[str, float, str]] = []
        request = server.SimulationRequest(preset="demo")
        with unittest.mock.patch.object(
            toolpath_sim,
            "generate_synthetic_carve_path",
            new=self._progressing_stub(("finishing",)),
        ):
            payload = server._run_sculpt_and_sim(
                request,
                lambda phase, fraction, message: seen.append(
                    (phase, fraction, message)
                ),
            )
        self.assertEqual(payload["status"], "ok")

        phases = [phase for phase, _fraction, _message in seen]
        self.assertEqual(phases[0], "sculpt")
        self.assertEqual(phases[-1], "encode")
        sculpt = [fraction for phase, fraction, _m in seen if phase == "sculpt"]
        self.assertEqual(sculpt[0], 0.0)
        self.assertEqual(sculpt[-1], 0.01)
        encode = [fraction for phase, fraction, _m in seen if phase == "encode"]
        self.assertEqual(encode[0], 0.98)
        self.assertGreater(encode[-1], 0.98)
        self.assertLess(encode[-1], 1.0)
        fractions = [fraction for _phase, fraction, _message in seen]
        self.assertEqual(fractions, sorted(fractions), "progress regressed")


class TestPatch10APIRegressions(ReleasesClassFixtures, unittest.TestCase):
    _class_fixtures = ("client",)

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_negative_stock_returns_422(self):
        response = self.client.post(
            "/api/sculpt-and-sim",
            json={"sliders": {}, "preset": "demo", "stock_cfg": {"R_stock_mm": -5.0}},
        )
        self.assertEqual(response.status_code, 422, response.text)

    def test_removed_cone_key_returns_422_naming_it(self):
        response = self.client.post(
            "/api/sculpt-and-sim",
            json={"sliders": {}, "preset": "demo", "tool_cfg": {"cone_half_angle_deg": 30.0}},
        )
        self.assertEqual(response.status_code, 422, response.text)
        self.assertIn("cone_half_angle_deg", response.text)

    def test_heated_length_longer_than_the_blade_returns_422(self):
        response = self.client.post(
            "/api/sculpt-and-sim",
            json={"sliders": {}, "preset": "demo", "tool_cfg": {"heated_length_mm": 99.0}},
        )
        self.assertEqual(response.status_code, 422, response.text)
        self.assertIn("heated_length_mm", response.text)

    def test_demo_response_carries_geometry_provenance(self):
        stub = _stub_toolpath_result(kinematics.load_config())
        with unittest.mock.patch.object(
            toolpath_sim, "generate_synthetic_carve_path", return_value=stub
        ):
            response = self.client.post(
                "/api/sculpt-and-sim",
                json={"sliders": {}, "preset": "demo"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        provenance = response.json()["config"]["geometry_provenance"]
        self.assertEqual(
            provenance["step_sha256"],
            "00882f0ebeaeaae66b7b8eb28e4d2dc9bbf30d65c2d66705f86deec566fd7bd0",
        )
        self.assertIsNone(provenance["home_pose"])

    def test_max_frames_exceedance_maps_to_422(self):
        # D4 makes this fail inside resampling, so 500 frames is enough to keep
        # the test bounded while still exercising the real generator.
        config = legacy_cylinder_config()
        config["api"]["max_frames"] = 500
        with unittest.mock.patch.object(
            kinematics,
            "load_config",
            side_effect=lambda *args, **kwargs: copy.deepcopy(config),
        ), unittest.mock.patch.object(
            face_sculpt, "load_base_head", return_value=_FakeNeedle.build()
        ):
            response = self.client.post(
                "/api/sculpt-and-sim",
                json={"sliders": {}, "preset": "demo"},
            )
        self.assertEqual(response.status_code, 422, response.text)
        detail = response.json()["detail"]
        codes = {d["code"] for d in detail["diagnostics"]}
        self.assertIn("FRAME_CAP_EXCEEDED", codes, codes)

    def test_soft_limit_exceeded_maps_to_422(self):
        tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(tempdir.cleanup)
        config = legacy_cylinder_config()
        config["logging"]["collision_log_path"] = str(
            Path(tempdir.name) / "last_collision_report.json"
        )
        stub = _stub_toolpath_result(config)
        stub.diagnostics = [
            kinematics.Diagnostic(
                code="SOFT_LIMIT_EXCEEDED",
                severity="error",
                message="radial joint r=200.000 mm outside [-51.0, 135.0] mm",
                axis="r",
                value=200.0,
                frame=1,
            )
        ]
        with unittest.mock.patch.object(
            kinematics,
            "load_config",
            side_effect=lambda *args, **kwargs: copy.deepcopy(config),
        ), unittest.mock.patch.object(
            toolpath_sim, "generate_synthetic_carve_path", return_value=stub
        ):
            response = self.client.post(
                "/api/sculpt-and-sim", json={"sliders": {}, "preset": "demo"}
            )
        self.assertEqual(response.status_code, 422, response.text)
        detail = response.json()["detail"]
        self.assertEqual(detail["status"], "error")
        self.assertIn(
            "SOFT_LIMIT_EXCEEDED", {d["code"] for d in detail["diagnostics"]}
        )
        self.assertEqual(detail["collision_log"]["status"], "error")


class TestStockShapeOverrides(ReleasesClassFixtures, unittest.TestCase):
    """`stock_cfg` shape consistency: checked after the config merge, so both the
    configured stock and the request's `shape` matter."""

    _class_fixtures = ("client",)

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    @staticmethod
    def _configured(shape: str) -> dict:
        config = legacy_cylinder_config()
        if shape == "box":
            stock = dict(config["stock"])
            stock.pop("R_stock_mm", None)
            stock.update(shape="box", X_stock_mm=100.0, Y_stock_mm=120.0, H_stock_mm=56.0)
            config["stock"] = stock
        return config

    def _post(self, stock_cfg: dict, shape: str):
        config = self._configured(shape)
        stub = _stub_toolpath_result(config)
        with unittest.mock.patch.object(
            kinematics, "load_config", side_effect=lambda *a, **k: copy.deepcopy(config)
        ), unittest.mock.patch.object(
            toolpath_sim, "generate_synthetic_carve_path", return_value=stub
        ):
            return self.client.post(
                "/api/sculpt-and-sim", json={"preset": "demo", "stock_cfg": stock_cfg}
            )

    def _assert_422(self, response, key: str) -> None:
        self.assertEqual(response.status_code, 422, response.text)
        detail = response.json()["detail"]
        self.assertEqual(detail["diagnostics"][0]["code"], "STOCK_CFG_INVALID")
        self.assertIn(key, detail["diagnostics"][0]["message"])
        self.assertIsNone(detail["collision_log"])

    def test_a_field_of_the_other_shape_is_422_naming_it(self):
        cases = (
            ("box", {"R_stock_mm": 40.0}, "R_stock_mm"),
            ("cylinder", {"X_stock_mm": 100.0}, "X_stock_mm"),
            ("cylinder", {"Y_stock_mm": 120.0}, "Y_stock_mm"),
            # Switching to a shape whose required dimension the merged stock lacks.
            ("box", {"shape": "cylinder"}, "R_stock_mm"),
        )
        for shape, stock_cfg, key in cases:
            with self.subTest(shape=shape, key=key):
                self._assert_422(self._post(stock_cfg, shape), key)

    def test_a_request_may_switch_the_shape_and_the_payload_carries_it(self):
        response = self._post(
            {"shape": "box", "X_stock_mm": 100.0, "Y_stock_mm": 120.0}, "cylinder"
        )
        self.assertEqual(response.status_code, 200, response.text)
        stock = response.json()["config"]["stock"]
        self.assertEqual(
            [stock["shape"], stock["X_stock_mm"], stock["Y_stock_mm"]],
            ["box", 100.0, 120.0],
        )
        configured = self._post({}, "cylinder")
        self.assertEqual(configured.json()["config"]["stock"]["shape"], "cylinder")


class TestCollisionLogAPI(ReleasesClassFixtures, unittest.TestCase):
    """`POST /api/sculpt-and-sim` returns and persists the collision log.

    The trajectory generator is patched so these assertions are deterministic
    and fast: what is under test is the HTTP envelope, the atomic file write,
    and the `mesh_path` / `sliders_enabled` plumbing, not the toolpath itself
    (TestHead2ToolpathBaseline covers the real `head_2` run).
    """

    _class_fixtures = ("client",)

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.log_path = Path(self.tempdir.name) / "nested" / "last_collision_report.json"
        config = legacy_cylinder_config()
        config["logging"]["collision_log_path"] = str(self.log_path)
        patcher = unittest.mock.patch.object(
            kinematics, "load_config", side_effect=lambda *a, **k: copy.deepcopy(config)
        )
        patcher.start()
        self.load_config_patcher = patcher
        self.addCleanup(patcher.stop)

    def _stub(self, *, error: bool = False, events: list | None = None):
        diagnostics = []
        if error:
            diagnostics = [
                kinematics.Diagnostic(
                    code="SOFT_LIMIT_EXCEEDED",
                    severity="error",
                    message="radial joint r=200.000 mm outside [-51.0, 135.0] mm",
                    axis="r",
                    value=200.0,
                    frame=3,
                )
            ]
        events = events or []
        log = {
            "max_events_per_code": 200,
            "codes": {
                event["code"]: {"runs": 1, "truncated": False, "dropped": 0}
                for event in events
            },
            "events": events,
        }
        return toolpath_sim.ToolpathResult(
            frames=[],
            diagnostics=diagnostics,
            preset="demo",
            collision_events=events,
            collision_log=log,
        )

    def _post(self, payload: dict, stub):
        with unittest.mock.patch.object(
            toolpath_sim, "generate_synthetic_carve_path", return_value=stub
        ):
            return self.client.post("/api/sculpt-and-sim", json=payload)

    def test_200_returns_and_writes_the_collision_log(self):
        events = [
            {"code": "GOUGE", "frame_range": [10, 22], "depth_mm": 4.5},
            {"code": "UNREACHABLE_UNDERCUT_AREA", "count": 12},
        ]
        response = self._post({"preset": "demo"}, self._stub(events=events))
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertFalse(body["sliders_enabled"])
        self.assertEqual(body["collision_log"]["events"], events)
        self.assertEqual(body["collision_log"]["status"], "ok")
        self.assertEqual(body["collision_log"]["preset"], "demo")
        written = json.loads(self.log_path.read_text(encoding="utf-8"))
        self.assertEqual(written, body["collision_log"])
        self.assertEqual(
            sorted(p.name for p in self.log_path.parent.iterdir()),
            ["last_collision_report.json"],
            "the log is written by atomic replace, not a leftover temp file",
        )

    def test_trajectory_422_returns_and_writes_the_collision_log(self):
        events = [{"code": "SOFT_LIMIT_EXCEEDED", "axis": "r", "frame_range": [3, 3]}]
        response = self._post({"preset": "demo"}, self._stub(error=True, events=events))
        self.assertEqual(response.status_code, 422, response.text)
        detail = response.json()["detail"]
        self.assertEqual(detail["status"], "error")
        self.assertEqual(detail["collision_log"]["events"], events)
        self.assertEqual(detail["collision_log"]["status"], "error")
        self.assertTrue(
            any(d["code"] == "SOFT_LIMIT_EXCEEDED" for d in detail["diagnostics"])
        )
        written = json.loads(self.log_path.read_text(encoding="utf-8"))
        self.assertEqual(written, detail["collision_log"])

    def test_soft_limit_422_log_contains_located_runs(self):
        # A real pipeline failure (short-stock fixture, raised h floor) so the
        # events are the ones the joint post-pass produces, not hand-written.
        # The class-wide config patch must be lifted while the fixture builds
        # its own short-stock configuration.
        self.load_config_patcher.stop()
        try:
            failing_config = short_stock_config(
                **{"limits.h_limits_mm": [120.0, 231.0], "target_mesh": None}
            )
            mesh = short_stock_target(
                failing_config, {"nose": 1.0, "chin": 0.6, "brow": 0.4}
            )
            failing = toolpath_sim.generate_synthetic_carve_path(
                mesh, failing_config, preset="demo"
            )
        finally:
            self.load_config_patcher.start()
        self.assertEqual(failing.frames, [])
        self.assertTrue(failing.collision_log["events"])

        response = self._post({"preset": "demo"}, failing)
        self.assertEqual(response.status_code, 422, response.text)
        detail = response.json()["detail"]
        events = [
            event
            for event in detail["collision_log"]["events"]
            if event["code"] == "SOFT_LIMIT_EXCEEDED"
        ]
        self.assertTrue(events)
        for event in events:
            self.assertIsNone(event["frame_range"])
            self.assertIn(event["side"], ("low", "high"))
            self.assertIn("stage", event)
            first, last = event["joint_range"]
            self.assertLessEqual(first, last)
            self.assertEqual(event["bound"], 120.0)
            self.assertGreater(event["overshoot"], 0.0)
            self.assertEqual(
                set(event["joints"]), {"r_mm", "theta_deg", "h_mm", "phi_deg"}
            )
            self.assertEqual(set(event["wax"]), {"r_s_mm", "z_s_mm"})
        written = json.loads(self.log_path.read_text(encoding="utf-8"))
        self.assertEqual(written, detail["collision_log"])
        self.assertTrue(
            any(
                event["code"] == "SOFT_LIMIT_EXCEEDED"
                for event in written["events"]
            )
        )

    def test_non_trajectory_422_returns_a_null_collision_log(self):
        response = self.client.post(
            "/api/sculpt-and-sim", json={"tool_cfg": {"heated_length_mm": 99.0}}
        )
        self.assertEqual(response.status_code, 422, response.text)
        detail = response.json()["detail"]
        self.assertIsNone(detail["collision_log"])
        self.assertEqual(detail["diagnostics"][0]["code"], "TOOL_CFG_INVALID")
        self.assertFalse(self.log_path.exists())

    def test_frame_cap_422_returns_a_null_collision_log(self):
        with unittest.mock.patch.object(
            toolpath_sim,
            "generate_synthetic_carve_path",
            side_effect=toolpath_sim.FrameCapExceededError(300_000, 250_000),
        ):
            response = self.client.post("/api/sculpt-and-sim", json={"preset": "demo"})
        self.assertEqual(response.status_code, 422, response.text)
        detail = response.json()["detail"]
        self.assertIsNone(detail["collision_log"])
        self.assertEqual(detail["diagnostics"][0]["code"], "FRAME_CAP_EXCEEDED")

    def test_mesh_path_traversal_is_rejected(self):
        for value in ("../machine_config.json", "/etc/passwd", "sub/../../machine_config.json"):
            response = self.client.post(
                "/api/sculpt-and-sim", json={"preset": "demo", "mesh_path": value}
            )
            self.assertEqual(response.status_code, 422, f"{value}: {response.text}")
            self.assertIsNone(response.json()["detail"]["collision_log"])

    def test_mesh_path_selects_the_mesh_keyed_landmarks(self):
        response = self._post(
            {"preset": "demo", "mesh_path": "base_head.stl"}, self._stub()
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["sliders_enabled"])
        self.assertEqual(
            response.json()["config"]["target_mesh"]["path"], "presets/base_head.stl"
        )

if __name__ == "__main__":
    unittest.main(verbosity=2)

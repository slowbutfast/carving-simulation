"""Tests for Model Library separation (presets vs scans vs imports) and CRUD API."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import trimesh
from fastapi.testclient import TestClient

import server
from server_support import model_library


def _box_stl_bytes(extents=(20.0, 20.0, 20.0)) -> bytes:
    mesh = trimesh.creation.box(extents=extents)
    mesh.apply_translation([5.0, -3.0, 12.0])
    out = mesh.export(file_type="stl")
    return out.encode("utf-8") if isinstance(out, str) else bytes(out)


def _box_obj_bytes() -> bytes:
    mesh = trimesh.creation.box(extents=(15.0, 15.0, 15.0))
    out = mesh.export(file_type="obj")
    return out.encode("utf-8") if isinstance(out, str) else bytes(out)


def _open_stl_bytes() -> bytes:
    # Single open triangle -> non-watertight
    mesh = trimesh.Trimesh(
        vertices=[[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [0.0, 10.0, 0.0]],
        faces=[[0, 1, 2]],
        process=False,
    )
    out = mesh.export(file_type="stl")
    return out.encode("utf-8") if isinstance(out, str) else bytes(out)


class ModelLibraryUnitTest(unittest.TestCase):
    def test_categories_and_mutability(self):
        self.assertEqual(model_library.category_of("demo_head"), "preset")
        self.assertEqual(model_library.category_of("head_2"), "preset")
        self.assertEqual(model_library.category_of("scan_20261210_120000_abcdef"), "scan")
        self.assertEqual(model_library.category_of("import_20261210_120000_bust_abcdef"), "imported")

        self.assertFalse(model_library.is_mutable("demo_head"))
        self.assertFalse(model_library.is_mutable("base_head", hidden_presets={"base_head"}))
        self.assertTrue(model_library.is_mutable("scan_20261210_120000_abcdef"))
        self.assertTrue(model_library.is_mutable("import_20261210_120000_bust_abcdef"))

    def test_list_orders_bundled_then_scans_then_imports_with_custom_display_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stl = _box_stl_bytes()
            (root / "demo_head.stl").write_bytes(stl)
            (root / "head_2.stl").write_bytes(stl)
            (root / "base_head.stl").write_bytes(stl)
            (root / "scan_20261210_100000_111111.stl").write_bytes(stl)
            (root / "scan_20261210_100000_111111.json").write_text(
                json.dumps({"display_name": "Greg Smiling", "created_at": "2026-12-10T10:00:00Z"}),
                encoding="utf-8",
            )
            (root / "scan_20261210_110000_222222.stl").write_bytes(stl)
            (root / "scan_20261210_110000_222222.json").write_text(
                json.dumps({"created_at": "2026-12-10T11:00:00Z"}),
                encoding="utf-8",
            )
            (root / "import_20261210_120000_cube_333333.stl").write_bytes(stl)
            (root / "import_20261210_120000_cube_333333.json").write_text(
                json.dumps({"display_name": "My Cube", "created_at": "2026-12-10T12:00:00Z"}),
                encoding="utf-8",
            )

            items = model_library.list_models(
                root,
                default_slug="demo_head",
                preset_labels={"demo_head": "Demo Head (face-up)"},
                hidden_presets={"base_head"},
            )
            ids = [item["id"] for item in items]
            self.assertEqual(
                ids,
                [
                    "demo_head",
                    "head_2",
                    "scan_20261210_110000_222222",
                    "scan_20261210_100000_111111",
                    "import_20261210_120000_cube_333333",
                ],
            )
            by_id = {item["id"]: item for item in items}
            self.assertEqual(by_id["demo_head"]["category"], "preset")
            self.assertFalse(by_id["demo_head"]["mutable"])
            self.assertEqual(by_id["scan_20261210_100000_111111"]["label"], "Greg Smiling")
            self.assertEqual(by_id["scan_20261210_100000_111111"]["category"], "scan")
            self.assertTrue(by_id["scan_20261210_100000_111111"]["mutable"])
            self.assertEqual(by_id["import_20261210_120000_cube_333333"]["label"], "My Cube")
            self.assertEqual(by_id["import_20261210_120000_cube_333333"]["category"], "imported")
            self.assertTrue(by_id["import_20261210_120000_cube_333333"]["mutable"])


class ModelLibraryApiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.presets_dir = Path(self.tmp.name)
        (self.presets_dir / "demo_head.stl").write_bytes(_box_stl_bytes())
        (self.presets_dir / "scan_20261210_120000_aaaaaa.stl").write_bytes(_box_stl_bytes())
        (self.presets_dir / "scan_20261210_120000_aaaaaa.json").write_text(
            json.dumps({"decimation": {"faces_after": 12}}),
            encoding="utf-8",
        )
        self.patch_dir = mock.patch.object(server, "PRESET_DIR", self.presets_dir)
        self.patch_dirs = mock.patch.object(server, "PRESETS_DIR", self.presets_dir)
        self.patch_dir.start()
        self.patch_dirs.start()
        self.client = TestClient(server.app)

    def tearDown(self):
        self.patch_dir.stop()
        self.patch_dirs.stop()
        self.tmp.cleanup()

    def test_upload_stl_and_obj_normalises_and_lists_under_imported(self):
        res = self.client.post(
            "/api/models",
            content=_box_stl_bytes(),
            headers={"Content-Type": "application/octet-stream", "X-Filename": "Test_Bust.stl"},
        )
        self.assertEqual(res.status_code, 201)
        body = res.json()
        self.assertTrue(body["id"].startswith("import_"))
        self.assertEqual(body["category"], "imported")
        self.assertEqual(body["label"], "Test Bust")
        self.assertTrue(body["mutable"])

        # Verify normalised mesh is XY-centred and seated at z = 0.
        saved = trimesh.load(self.presets_dir / f"{body['id']}.stl", force="mesh")
        self.assertAlmostEqual(float(saved.bounds[0][2]), 0.0, places=4)
        cx = 0.5 * (float(saved.bounds[0][0]) + float(saved.bounds[1][0]))
        cy = 0.5 * (float(saved.bounds[0][1]) + float(saved.bounds[1][1]))
        self.assertAlmostEqual(cx, 0.0, places=4)
        self.assertAlmostEqual(cy, 0.0, places=4)

        obj_res = self.client.post(
            "/api/models",
            content=_box_obj_bytes(),
            headers={"Content-Type": "application/octet-stream", "X-Filename": "my_cube.obj"},
        )
        self.assertEqual(obj_res.status_code, 201)
        self.assertEqual(obj_res.json()["category"], "imported")

    def test_upload_rejects_non_watertight_and_bad_extension(self):
        bad_mesh = self.client.post(
            "/api/models",
            content=_open_stl_bytes(),
            headers={"Content-Type": "application/octet-stream", "X-Filename": "open.stl"},
        )
        self.assertEqual(bad_mesh.status_code, 422)
        self.assertEqual(bad_mesh.json()["code"], "not_watertight")

        bad_ext = self.client.post(
            "/api/models",
            content=b"hello",
            headers={"Content-Type": "application/octet-stream", "X-Filename": "bad.glb"},
        )
        self.assertEqual(bad_ext.status_code, 422)
        self.assertEqual(bad_ext.json()["code"], "unsupported_format")

    def test_rename_preserves_existing_sidecar_and_blocks_bundled_preset(self):
        scan_id = "scan_20261210_120000_aaaaaa"
        res = self.client.patch(f"/api/models/{scan_id}", json={"label": "Portrait A"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["label"], "Portrait A")
        sidecar = json.loads((self.presets_dir / f"{scan_id}.json").read_text(encoding="utf-8"))
        self.assertEqual(sidecar["display_name"], "Portrait A")
        self.assertEqual(sidecar["decimation"]["faces_after"], 12)

        bundled = self.client.patch("/api/models/demo_head", json={"label": "Nope"})
        self.assertEqual(bundled.status_code, 403)
        self.assertEqual(bundled.json()["code"], "immutable_preset")

    def test_delete_removes_user_model_and_blocks_bundled_preset(self):
        scan_id = "scan_20261210_120000_aaaaaa"
        res = self.client.delete(f"/api/models/{scan_id}")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {"deleted": scan_id})
        self.assertFalse((self.presets_dir / f"{scan_id}.stl").exists())
        self.assertFalse((self.presets_dir / f"{scan_id}.json").exists())

        missing = self.client.delete(f"/api/models/{scan_id}")
        self.assertEqual(missing.status_code, 404)

        bundled = self.client.delete("/api/models/demo_head")
        self.assertEqual(bundled.status_code, 403)
        self.assertTrue((self.presets_dir / "demo_head.stl").exists())

    def test_read_only_mode_blocks_mutations_and_reports_in_health(self):
        with mock.patch.dict(os.environ, {"CARVER_READ_ONLY": "1"}):
            health = self.client.get("/api/health").json()
            self.assertFalse(health["models_writable"])
            presets_payload = self.client.get("/api/presets").json()
            self.assertFalse(presets_payload["models_writable"])
            res = self.client.post(
                "/api/models",
                content=_box_stl_bytes(),
                headers={"X-Filename": "a.stl"},
            )
            self.assertEqual(res.status_code, 403)
            self.assertEqual(res.json()["code"], "read_only")
            ren = self.client.patch(
                "/api/models/scan_20261210_120000_aaaaaa",
                json={"label": "Blocked"},
            )
            self.assertEqual(ren.status_code, 403)
            dele = self.client.delete("/api/models/scan_20261210_120000_aaaaaa")
            self.assertEqual(dele.status_code, 403)


if __name__ == "__main__":
    unittest.main()

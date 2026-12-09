"""The `.stl` import path and the committed `demo_head` preset.

`scripts/import_head_mesh.py` accepts a `.stl` source, decimates it with
``fast_simplification`` (through trimesh), fails when the symmetric Hausdorff
deviation exceeds 0.3 mm, normalises the footprint/min-z, and writes the mesh
plus a provenance sidecar atomically. ``assets/demo_head.stl`` is gitignored
source material; the committed ``presets/demo_head.{stl,json}`` must be a real
import of it.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import import_head_mesh  # noqa: E402

PRESET_STL = ROOT / "presets" / "demo_head.stl"
PRESET_JSON = ROOT / "presets" / "demo_head.json"
SOURCE_STL = ROOT / "assets" / "demo_head.stl"

HAVE_FAST_SIMPLIFICATION = (
    importlib.util.find_spec("fast_simplification") is not None
)
needs_fast_simplification = unittest.skipUnless(
    HAVE_FAST_SIMPLIFICATION,
    "fast_simplification is not installed; the STL import path cannot run",
)


class TestDecimateSolid(unittest.TestCase):
    """The watertight retry, with the decimator stubbed so it needs no package."""

    @staticmethod
    def _stub(broken_aggressions):
        calls = []

        def simplify(mesh, face_count=None, aggression=None):
            calls.append(aggression)
            reduced = trimesh.creation.icosphere(subdivisions=2)
            if aggression in broken_aggressions:
                # One missing face: an open, non-watertight result.
                reduced = trimesh.Trimesh(
                    reduced.vertices, reduced.faces[1:], process=False
                )
            return reduced

        return simplify, calls

    def test_a_non_watertight_pass_is_retried_more_gently(self):
        from unittest import mock

        from scripts._import_stl import decimate_solid

        simplify, calls = self._stub({7})
        source = trimesh.creation.icosphere(subdivisions=4)
        with mock.patch.object(
            trimesh.Trimesh, "simplify_quadric_decimation", simplify
        ):
            reduced = decimate_solid(source, 1000)
        self.assertEqual(calls, [7, 6])
        self.assertTrue(reduced.is_watertight)

    def test_no_watertight_pass_raises(self):
        from unittest import mock

        from scripts._import_stl import DECIMATION_AGGRESSIONS, decimate_solid

        simplify, calls = self._stub(set(DECIMATION_AGGRESSIONS))
        source = trimesh.creation.icosphere(subdivisions=4)
        with mock.patch.object(
            trimesh.Trimesh, "simplify_quadric_decimation", simplify
        ):
            with self.assertRaisesRegex(ValueError, "stayed watertight"):
                decimate_solid(source, 1000)
        self.assertEqual(calls, list(DECIMATION_AGGRESSIONS))


class TestCommittedDemoHeadPreset(unittest.TestCase):
    """The committed files, independent of whether the decimator is installed."""

    @classmethod
    def setUpClass(cls):
        cls.mesh = trimesh.load(PRESET_STL, force="mesh")
        cls.sidecar = json.loads(PRESET_JSON.read_text(encoding="utf-8"))

    def test_mesh_is_valid_bounded_and_normalised(self):
        mesh = self.mesh
        self.assertTrue(mesh.is_watertight)
        self.assertTrue(mesh.is_winding_consistent)
        self.assertGreater(float(mesh.volume), 0.0)
        self.assertLessEqual(len(mesh.faces), 10_000)
        self.assertAlmostEqual(float(mesh.bounds[0][2]), 0.0, delta=1e-6)
        centre_xy = (
            (mesh.bounds[0][:2] + mesh.bounds[1][:2]) / 2.0
        )
        np.testing.assert_allclose(centre_xy, [0.0, 0.0], atol=1e-6)

    @unittest.skipUnless(SOURCE_STL.exists(), "source asset is not present")
    def test_extents_match_the_source_within_the_decimation_bound(self):
        source = trimesh.load(SOURCE_STL, force="mesh")
        np.testing.assert_allclose(
            self.mesh.extents, source.extents, atol=0.3
        )

    def test_sidecar_records_provenance_and_the_default_placement(self):
        sidecar = self.sidecar
        self.assertEqual(sidecar["mesh"], "demo_head.stl")
        self.assertEqual(len(sidecar["source"]["sha256"]), 64)
        self.assertIsInstance(sidecar["source"]["licence"], str)
        if SOURCE_STL.exists():
            self.assertEqual(
                sidecar["source"]["sha256"],
                hashlib.sha256(SOURCE_STL.read_bytes()).hexdigest(),
            )
        decimation = sidecar["decimation"]
        for key in ("faces_before", "faces_after", "hausdorff_max_mm",
                    "hausdorff_mean_mm"):
            self.assertIn(key, decimation)
        self.assertGreater(decimation["faces_before"], decimation["faces_after"])
        self.assertLessEqual(decimation["hausdorff_max_mm"], 0.3)
        self.assertIn("translation_mm", sidecar["transform"])
        placement = sidecar["placement"]
        self.assertEqual(placement["mode"], "top_anchored")
        self.assertEqual(placement["relief_depth_mm"], 35)
        self.assertEqual(placement["top_margin_mm"], 0.5)
        self.assertEqual(placement["axis_xy_mm"], [0, 0])
        self.assertIsNone(placement["fit_margin_mm"])

    def test_sidecar_records_the_owner_provenance(self):
        source = self.sidecar["source"]
        self.assertIn("facemash", source["generator"].lower())
        self.assertIn("facecast print export", source["generator_evidence"])
        self.assertIn("bfm_noneck_v3", source["generator_evidence"])
        self.assertEqual(source["subject"], "owner")
        self.assertIs(source["consent"], True)
        self.assertNotEqual(source["licence"], "unverified")
        self.assertIn("Basel Face Model", source["licence"])
        self.assertIn("licence_notes", source)


@needs_fast_simplification
class TestStlImport(unittest.TestCase):
    """The importer behaviour on small, fast synthetic meshes."""

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.base = Path(self.tempdir.name)
        source = trimesh.creation.icosphere(subdivisions=4, radius=10.0)
        self.source = self.base / "synthetic.stl"
        source.export(self.source, file_type="stl")

    def test_excess_deviation_aborts_and_writes_nothing(self):
        out = self.base / "out"
        with self.assertRaises(ValueError) as caught:
            import_head_mesh.import_stl(
                self.source, out, name="synthetic", target_faces=200
            )
        message = str(caught.exception)
        self.assertIn("Hausdorff", message)
        self.assertIn("0.3", message)
        self.assertFalse(out.exists() and any(out.iterdir()))

    def test_the_stl_path_is_deterministic(self):
        first = self.base / "first"
        second = self.base / "second"
        stl_a, json_a = import_head_mesh.import_stl(
            self.source, first, name="synthetic", target_faces=500
        )
        stl_b, json_b = import_head_mesh.import_stl(
            self.source, second, name="synthetic", target_faces=500
        )
        self.assertEqual(stl_a.read_bytes(), stl_b.read_bytes())
        self.assertEqual(json_a.read_bytes(), json_b.read_bytes())

    def test_output_is_normalised_and_provenanced(self):
        out = self.base / "out"
        stl_path, sidecar_path = import_head_mesh.import_stl(
            self.source, out, name="synthetic", target_faces=500
        )
        mesh = trimesh.load(stl_path, force="mesh")
        self.assertTrue(mesh.is_watertight)
        self.assertLessEqual(len(mesh.faces), 500)
        self.assertAlmostEqual(float(mesh.bounds[0][2]), 0.0, delta=1e-6)
        centre = (mesh.bounds[0][:2] + mesh.bounds[1][:2]) / 2.0
        np.testing.assert_allclose(centre, [0.0, 0.0], atol=1e-6)
        sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
        self.assertEqual(sidecar["mesh"], "synthetic.stl")
        self.assertEqual(
            sidecar["source"]["sha256"],
            hashlib.sha256(self.source.read_bytes()).hexdigest(),
        )
        self.assertEqual(sidecar["source"]["licence"], "unverified")
        self.assertEqual(sidecar["placement"]["mode"], "top_anchored")

    def test_source_meta_merges_into_the_source_block(self):
        out = self.base / "meta"
        meta = {
            "generator": "facemash / facecast print export (tools/export_print.py)",
            "subject": "owner",
            "consent": True,
            "licence": "Own face scan; Basel Face Model terms are non-commercial.",
            "licence_notes": "captured for this project",
        }
        _stl, sidecar_path = import_head_mesh.import_stl(
            self.source, out, name="synthetic", target_faces=500, source_meta=meta
        )
        sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
        for key, value in meta.items():
            self.assertEqual(sidecar["source"][key], value)
        # The computed fields are still present alongside the merged object.
        self.assertEqual(len(sidecar["source"]["sha256"]), 64)
        self.assertEqual(sidecar["source"]["path"], sidecar["source"]["path"])

    def test_unknown_source_meta_key_is_rejected_and_writes_nothing(self):
        out = self.base / "rejected"
        with self.assertRaises(ValueError) as caught:
            import_head_mesh.import_stl(
                self.source,
                out,
                name="synthetic",
                target_faces=500,
                source_meta={"author_email": "x@example.com"},
            )
        self.assertIn("author_email", str(caught.exception))
        self.assertFalse(out.exists() and any(out.iterdir()))

    def test_source_override_replaces_exactly_path_and_sha256(self):
        plain_stl, plain_json = import_head_mesh.import_stl(
            self.source, self.base / "plain", name="synthetic", target_faces=500
        )
        plain_sidecar = json.loads(plain_json.read_text(encoding="utf-8"))

        # ``None`` is the pre-change path: every byte is what it always was.
        _stl, default_json = import_head_mesh.import_stl(
            self.source,
            self.base / "default",
            name="synthetic",
            target_faces=500,
            source_override=None,
        )
        self.assertEqual(default_json.read_bytes(), plain_json.read_bytes())

        # Supplying the two existing values reproduces the same bytes exactly,
        # which is what proves the keyword touches nothing else.
        _stl, same_json = import_head_mesh.import_stl(
            self.source,
            self.base / "same",
            name="synthetic",
            target_faces=500,
            source_override={
                "path": plain_sidecar["source"]["path"],
                "sha256": plain_sidecar["source"]["sha256"],
            },
        )
        self.assertEqual(same_json.read_bytes(), plain_json.read_bytes())

        override = {"path": "bundle:scan_20261208_153012_ab12cd", "sha256": "a" * 64}
        _stl, override_json = import_head_mesh.import_stl(
            self.source,
            self.base / "override",
            name="synthetic",
            target_faces=500,
            source_override=override,
        )
        overridden = json.loads(override_json.read_text(encoding="utf-8"))
        self.assertEqual(overridden["source"]["path"], override["path"])
        self.assertEqual(overridden["source"]["sha256"], override["sha256"])
        plain_sidecar["source"]["path"] = override["path"]
        plain_sidecar["source"]["sha256"] = override["sha256"]
        self.assertEqual(overridden, plain_sidecar)
        self.assertTrue(plain_stl.is_file())

    def test_a_malformed_source_override_is_rejected_and_writes_nothing(self):
        for override in (
            {"path": "bundle:x"},
            {"sha256": "a" * 64},
            {"path": "", "sha256": "a" * 64},
            {"path": "bundle:x", "sha256": "short"},
            {"path": "bundle:x", "sha256": "a" * 64, "extra": 1},
        ):
            with self.subTest(override=override):
                out = self.base / "bad_override"
                with self.assertRaises(ValueError):
                    import_head_mesh.import_stl(
                        self.source,
                        out,
                        name="synthetic",
                        target_faces=500,
                        source_override=override,
                    )
                self.assertFalse(out.exists() and any(out.iterdir()))


if __name__ == "__main__":
    unittest.main(verbosity=2)

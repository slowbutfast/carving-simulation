"""The capture-bundle container contract (``scan_bundle.py``).

Everything here is read from
``openspec/changes/add-face-scan-relief-pipeline/specs/face-scan-capture-bundle/spec.md``:
the byte layout, the rejection codes, the pre-allocation size checks, and the
declared coordinate conventions. The golden fixture pins the format; the
rejection tests pin the reader's refusal to guess.
"""

from __future__ import annotations

import copy
import hashlib
import json
import struct
import sys
import tracemalloc
import unittest
import unittest.mock
import zlib
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests"))

import scan_bundle  # noqa: E402
from scan_bundle import BundleError, read_bundle  # noqa: E402
from tests import _scan_synth  # noqa: E402

FIXTURE_DIR = ROOT / "tests" / "fixtures"
GOLDEN_BIN = FIXTURE_DIR / "scan_bundle_golden.bin"
GOLDEN_JSON = FIXTURE_DIR / "scan_bundle_golden.json"

HEADER_META_LENGTH_OFFSET = 8
RESERVED_OFFSET = 6
VERSION_OFFSET = 4

PAYLOAD_FRAME_HEADER = 176


def golden_bytes() -> bytes:
    return GOLDEN_BIN.read_bytes()


def describe(data: bytes) -> dict:
    """The expected-parsed-fields document the fixture records."""

    bundle = read_bundle(data)
    vertices = np.asarray(bundle.vertices, dtype=np.float64) * 1000.0
    frames = []
    for index, frame in enumerate(bundle.frames):
        payload = frame.depth.astype(
            "<f2" if frame.dtype_code == _scan_synth.DTYPE_FLOAT16 else "<f4"
        )
        depth = np.asarray(frame.depth, dtype=np.float64)
        valid = np.isfinite(depth) & (depth >= 0.15) & (depth <= 1.0)
        frames.append(
            {
                "index": index,
                "width": int(frame.width),
                "height": int(frame.height),
                "dtype": int(frame.dtype_code),
                "ref_width": int(frame.ref_width),
                "ref_height": int(frame.ref_height),
                "intrinsics": np.asarray(frame.intrinsics).round(6).tolist(),
                "anchor": np.asarray(frame.anchor).round(6).tolist(),
                "camera": np.asarray(frame.camera).round(6).tolist(),
                "depth_sha256": hashlib.sha256(payload.tobytes()).hexdigest(),
                "observed_pixels": int(valid.sum()),
                "depth_min_m": round(float(depth[valid].min()) if valid.any() else 0.0, 6),
                "depth_max_m": round(float(depth[valid].max()) if valid.any() else 0.0, 6),
            }
        )
    return {
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
        "version": int(bundle.version),
        "reserved": int(bundle.reserved),
        "metadata": dict(bundle.meta),
        "vertex_count": int(len(vertices)),
        "vertex_bounds_mm": [
            [round(float(value), 6) for value in vertices.min(axis=0)],
            [round(float(value), 6) for value in vertices.max(axis=0)],
        ],
        "frames": frames,
    }


def frame_offsets(data: bytes) -> tuple[int, int]:
    """Byte offsets of ``frame_count`` and of the first frame record's payload header."""

    meta_len = struct.unpack_from("<I", data, HEADER_META_LENGTH_OFFSET)[0]
    cursor = 12 + meta_len
    vertex_count = struct.unpack_from("<I", data, cursor)[0]
    cursor += 4 + vertex_count * 12
    frame_offset = cursor
    cursor += 4
    return frame_offset, cursor


def with_bad_code(data: bytes, code_transform) -> bytes:
    """Apply ``code_transform`` to a mutable copy of ``data``."""

    blob = bytearray(data)
    code_transform(blob)
    struct.pack_into("<I", blob, len(blob) - 4, zlib.crc32(bytes(blob[:-4])) & 0xFFFFFFFF)
    return bytes(blob)


def bundle_with(**options):
    return _scan_synth.synth_bundle(**options)


class GoldenFixtureTest(unittest.TestCase):
    def test_golden_fixture_parses_to_the_recorded_fields(self):
        expected = json.loads(GOLDEN_JSON.read_text(encoding="utf-8"))
        actual = describe(golden_bytes())
        self.assertEqual(actual["sha256"], expected["sha256"])
        self.assertEqual(actual["bytes"], expected["bytes"])
        self.assertEqual(actual["version"], expected["version"])
        self.assertEqual(actual["reserved"], expected["reserved"])
        self.assertEqual(actual["metadata"], expected["metadata"])
        self.assertEqual(actual["vertex_count"], expected["vertex_count"])
        self.assertEqual(len(actual["frames"]), len(expected["frames"]))
        np.testing.assert_allclose(
            actual["vertex_bounds_mm"], expected["vertex_bounds_mm"], atol=1e-6
        )
        for got, want in zip(actual["frames"], expected["frames"]):
            for key in (
                "index",
                "width",
                "height",
                "dtype",
                "ref_width",
                "ref_height",
                "depth_sha256",
                "observed_pixels",
            ):
                self.assertEqual(got[key], want[key], key)
            for key in ("intrinsics", "anchor", "camera"):
                np.testing.assert_allclose(got[key], want[key], atol=1e-6)
            self.assertAlmostEqual(got["depth_min_m"], want["depth_min_m"], places=6)
            self.assertAlmostEqual(got["depth_max_m"], want["depth_max_m"], places=6)

    def test_regenerating_the_golden_bundle_reproduces_the_checked_in_bytes(self):
        from scripts import make_scan_fixture

        self.assertEqual(make_scan_fixture.build_bundle(), golden_bytes())
        self.assertEqual(
            hashlib.sha256(make_scan_fixture.build_bundle()).hexdigest(),
            hashlib.sha256(golden_bytes()).hexdigest(),
        )


class RejectionTest(unittest.TestCase):
    def setUp(self):
        self.data = _scan_synth.make_bundle(
            frames=3, width=32, height=24, ref_width=96, ref_height=72
        )

    def assertCode(self, data: bytes, code: str, message_fragment: str | None = None):
        with self.assertRaises(BundleError) as caught:
            read_bundle(data)
        self.assertEqual(caught.exception.code, code, str(caught.exception))
        if message_fragment is not None:
            self.assertIn(message_fragment, str(caught.exception))
        self.assertIsInstance(caught.exception, ValueError)
        return caught.exception

    def test_bad_magic(self):
        blob = bytearray(self.data)
        blob[:4] = b"NOPE"
        self.assertCode(bytes(blob), "bad_magic")

    def test_unsupported_version_names_the_version_found(self):
        blob = bytearray(self.data)
        struct.pack_into("<H", blob, VERSION_OFFSET, 7)
        error = self.assertCode(bytes(blob), "unsupported_version")
        self.assertIn("7", str(error))

    def test_non_zero_reserved_is_rejected(self):
        blob = bytearray(self.data)
        blob[RESERVED_OFFSET] = 1
        self.assertCode(bytes(blob), "bad_header")

    def test_truncated_tail(self):
        self.assertCode(self.data[:-100], "truncated")

    def test_flipped_payload_byte(self):
        blob = bytearray(self.data)
        blob[-20] ^= 0xFF
        self.assertCode(bytes(blob), "crc_mismatch")

    def test_trailing_bytes(self):
        self.assertCode(self.data + b"\x00\x00\x00\x00", "trailing_bytes")

    def test_consent_missing(self):
        bundle = bundle_with(frames=2, width=32, height=24, metadata={"subject": "x", "captured_at": "2026-01-01T00:00:00+00:00"})
        self.assertCode(_scan_synth.serialise(bundle), "consent_required")

    def test_consent_false(self):
        bundle = bundle_with(frames=2, width=32, height=24, metadata=_scan_synth.standard_meta(consent=False))
        self.assertCode(_scan_synth.serialise(bundle), "consent_required")

    def test_unknown_metadata_key_names_it(self):
        meta = _scan_synth.standard_meta()
        meta["subjct"] = "me"
        bundle = bundle_with(frames=2, width=32, height=24, metadata=meta)
        self.assertCode(_scan_synth.serialise(bundle), "bad_meta", "subjct")

    def test_non_object_metadata(self):
        meta = _scan_synth.standard_meta()
        blob = bytearray(_scan_synth.make_bundle(frames=2, width=32, height=24, metadata=meta))
        encoded = b"[1, 2]"
        meta_len = struct.unpack_from("<I", blob, HEADER_META_LENGTH_OFFSET)[0]
        rebuilt = (
            bytes(blob[:HEADER_META_LENGTH_OFFSET])
            + struct.pack("<I", len(encoded))
            + encoded
            + bytes(blob[12 + meta_len : -4])
        )
        self.assertCode(with_bad_code(rebuilt, lambda _b: None), "bad_meta")

    def test_oversized_metadata_length_is_rejected_before_reading_it(self):
        blob = bytearray(self.data)
        struct.pack_into("<I", blob, HEADER_META_LENGTH_OFFSET, 65537)
        self.assertCode(bytes(blob), "bad_meta")

    def test_metadata_field_types_and_caps(self):
        cases = [
            {"subject": ""},
            {"subject": "x" * 65},
            {"subject": 3},
            {"captured_at": "not-a-date"},
            {"expression": "x" * 33},
            {"device": "x" * 65},
            {"depth_mirrored": "yes"},
        ]
        for patch in cases:
            with self.subTest(patch=list(patch)):
                meta = _scan_synth.standard_meta()
                meta.update(patch)
                bundle = bundle_with(frames=2, width=32, height=24, metadata=meta)
                self.assertCode(_scan_synth.serialise(bundle), "bad_meta")

    def test_singular_pose_names_the_frame_index(self):
        bundle = bundle_with(frames=3, width=32, height=24)
        bundle.frames[1].anchor = np.zeros((4, 4), dtype=np.float64)
        bundle.frames[1].anchor[3, 3] = 1.0
        error = self.assertCode(_scan_synth.serialise(bundle), "bad_pose")
        self.assertIn("1", str(error))

    def test_non_orthonormal_rotation(self):
        bundle = bundle_with(frames=2, width=32, height=24)
        bundle.frames[0].anchor = np.diag([1.5, 1.0, 1.0, 1.0])
        self.assertCode(_scan_synth.serialise(bundle), "bad_pose")

    def test_bad_bottom_row(self):
        bundle = bundle_with(frames=2, width=32, height=24)
        bundle.frames[0].camera[3, :] = [0.0, 0.0, 0.0, 0.0]
        self.assertCode(_scan_synth.serialise(bundle), "bad_pose")

    def test_non_finite_intrinsics_name_the_frame_index(self):
        bundle = bundle_with(frames=3, width=32, height=24)
        bundle.frames[2].intrinsics[0, 0] = np.nan
        error = self.assertCode(_scan_synth.serialise(bundle), "bad_intrinsics")
        self.assertIn("2", str(error))

    def test_zero_skew_and_principal_row(self):
        bundle = bundle_with(frames=2, width=32, height=24)
        bundle.frames[0].intrinsics[0, 1] = 4.0
        self.assertCode(_scan_synth.serialise(bundle), "bad_intrinsics")

    def test_frame_count_zero(self):
        bundle = bundle_with(frames=0, width=32, height=24)
        self.assertCode(_scan_synth.serialise(bundle), "bad_frame_count")

    def test_frame_count_too_many(self):
        bundle = bundle_with(frames=61, width=16, height=16, ref_width=16, ref_height=16)
        self.assertCode(_scan_synth.serialise(bundle), "bad_frame_count")

    def test_too_many_vertices(self):
        bundle = bundle_with(frames=2, width=32, height=24, vertices=False)
        bundle.vertices_mm = np.zeros((4097, 3), dtype=np.float64)
        self.assertCode(_scan_synth.serialise(bundle), "bad_vertices")

    def test_unknown_dtype(self):
        bundle = bundle_with(frames=2, width=32, height=24)
        bundle.frames[0].dtype_code = 2
        self.assertCode(_scan_synth.serialise(bundle), "bad_frame_header")

    def test_non_zero_frame_flags_and_reserved(self):
        first_frame, first_record = frame_offsets(self.data)

        def set_flags(blob):
            blob[first_record + 5] = 5

        def set_reserved(blob):
            struct.pack_into("<H", blob, first_record + 6, 9)

        self.assertCode(with_bad_code(self.data, set_flags), "bad_frame_header")
        self.assertCode(with_bad_code(self.data, set_reserved), "bad_frame_header")

    def test_frame_dimensions_outside_16_1024(self):
        for width, height in ((8, 32), (32, 8), (2048, 32)):
            with self.subTest(width=width, height=height):
                bundle = bundle_with(frames=2, width=32, height=24)
                bundle.frames[0].width = width
                bundle.frames[0].height = height
                self.assertCode(_scan_synth.serialise(bundle), "bad_frame_header")

    def test_reference_dimensions_outside_16_8192(self):
        bundle = bundle_with(frames=2, width=32, height=24)
        bundle.frames[0].ref_width = 9000
        self.assertCode(_scan_synth.serialise(bundle), "bad_frame_header")


class ConventionTest(unittest.TestCase):
    def test_invalid_depth_samples_are_accepted(self):
        bundle = bundle_with(frames=2, width=32, height=24, dtype_code=_scan_synth.DTYPE_FLOAT32)
        depth = np.asarray(bundle.frames[0].depth, dtype=np.float64).copy()
        depth[0, 0] = np.nan
        depth[0, 1] = np.inf
        depth[0, 2] = 0.0
        depth[0, 3] = -1.0
        bundle.frames[0].depth = depth.astype(np.float32)
        parsed = read_bundle(_scan_synth.serialise(bundle))
        self.assertTrue(np.isnan(parsed.frames[0].depth[0, 0]))
        self.assertTrue(np.isinf(parsed.frames[0].depth[0, 1]))
        self.assertEqual(parsed.frames[0].depth[0, 2], 0.0)
        self.assertLess(parsed.frames[0].depth[0, 3], 0.0)

    def test_float16_and_float32_payloads_decode_alike(self):
        half = read_bundle(_scan_synth.make_bundle(frames=1, width=32, height=24, dtype_code=_scan_synth.DTYPE_FLOAT16))
        full = read_bundle(_scan_synth.make_bundle(frames=1, width=32, height=24, dtype_code=_scan_synth.DTYPE_FLOAT32))
        self.assertEqual(half.frames[0].dtype_code, 1)
        self.assertEqual(full.frames[0].dtype_code, 0)
        np.testing.assert_allclose(
            half.frames[0].depth.astype(np.float64),
            full.frames[0].depth.astype(np.float64),
            atol=6e-4,
            rtol=0.0,
        )

    def test_intrinsics_are_rescaled_to_the_depth_map(self):
        frame = _scan_synth.SynthFrame(
            width=640,
            height=480,
            dtype_code=0,
            depth=np.full((480, 640), 0.4, dtype=np.float32),
            intrinsics=np.array([[1500.0, 0.0, 960.0], [0.0, 1500.0, 540.0], [0.0, 0.0, 1.0]]),
            ref_width=1920,
            ref_height=1080,
            anchor=np.eye(4),
            camera=np.eye(4),
        )
        bundle = _scan_synth.SynthBundle(_scan_synth.standard_meta(), np.zeros((0, 3)), [frame])
        parsed = read_bundle(_scan_synth.serialise(bundle))
        intrinsics = parsed.frames[0].effective_intrinsics()
        self.assertAlmostEqual(intrinsics[0], 500.0, places=6)
        self.assertAlmostEqual(intrinsics[2], 320.0, places=6)

    def test_depth_mirrored_flag_defaults_to_false_and_round_trips(self):
        plain = read_bundle(_scan_synth.make_bundle(frames=1, width=32, height=24))
        self.assertFalse(plain.depth_mirrored)
        mirrored = read_bundle(
            _scan_synth.make_bundle(
                frames=1,
                width=32,
                height=24,
                metadata=_scan_synth.standard_meta(depth_mirrored=True),
            )
        )
        self.assertTrue(mirrored.depth_mirrored)

    def test_metadata_and_frames_are_exposed(self):
        data = _scan_synth.make_bundle(
            frames=2,
            width=32,
            height=24,
            metadata=_scan_synth.standard_meta(expression="smile", device="phone"),
        )
        bundle = read_bundle(data)
        self.assertEqual(bundle.meta["expression"], "smile")
        self.assertEqual(bundle.meta["device"], "phone")
        self.assertEqual(len(bundle.frames), 2)
        self.assertEqual(bundle.frames[0].depth.shape, (24, 32))
        self.assertEqual(bundle.frames[0].anchor.shape, (4, 4))


class SizeLimitTest(unittest.TestCase):
    def test_bundle_cap_matches_the_server_upload_cap(self):
        import server

        self.assertEqual(scan_bundle.MAX_BUNDLE_BYTES, server.MAX_UPLOAD_BYTES)
        self.assertEqual(scan_bundle.MAX_BUNDLE_BYTES, 50 * 1024 * 1024)

    def test_a_blob_over_the_cap_is_rejected(self):
        data = _scan_synth.make_bundle(frames=1, width=32, height=24)
        with unittest.mock.patch.object(scan_bundle, "MAX_BUNDLE_BYTES", 64):
            with self.assertRaises(BundleError) as caught:
                read_bundle(data)
        self.assertEqual(caught.exception.code, "too_large")

    def test_hostile_frame_dimensions_allocate_no_depth_array(self):
        meta = json.dumps(_scan_synth.standard_meta(), separators=(",", ":")).encode()
        header = bytearray()
        header += _scan_synth.BUNDLE_MAGIC
        header += struct.pack("<HH", _scan_synth.BUNDLE_VERSION, 0)
        header += struct.pack("<I", len(meta)) + meta
        header += struct.pack("<I", 0)
        header += struct.pack("<I", 1)
        header += struct.pack("<HHBBH", 1024, 1024, 0, 0, 0)
        header += np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]], dtype="<f4").tobytes()
        header += struct.pack("<HH", 1024, 1024)
        header += np.eye(4, dtype="<f4").reshape(16, order="F").tobytes()
        header += np.eye(4, dtype="<f4").reshape(16, order="F").tobytes()
        hostile = bytes(header)
        self.assertLess(len(hostile), 4096)

        tracemalloc.start()
        try:
            with self.assertRaises(BundleError) as caught:
                read_bundle(hostile)
            _current, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(caught.exception.code, "truncated")
        self.assertLess(peak, 1_000_000)


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""Contract vector for the Swift capture-bundle writer (Lane A).

The vector is built by ``scripts/make_ios_writer_vector.py`` from the written
spec, not by importing ``scan_bundle`` (a reader and a writer that share an
implementation can agree on the same mistake). These tests pin three things:

* the Mac reader (``scan_bundle.read_bundle``) accepts the vector and returns
  exactly the inputs recorded in the JSON;
* regenerating the vector reproduces the checked-in bytes and JSON;
* the byte layout that the Swift writer has to reproduce is visible directly:
  column-major pose matrices, row-major intrinsics, compact sorted UTF-8
  metadata, and a real CRC trailer.
"""

from __future__ import annotations

import hashlib
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
for entry in (ROOT, ROOT / "tests", ROOT / "scripts"):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import scan_bundle  # noqa: E402
import make_ios_writer_vector  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"
BIN_PATH = FIXTURES / "ios_writer_vector.bin"
JSON_PATH = FIXTURES / "ios_writer_vector.json"


def load_inputs() -> dict:
    return json.loads(JSON_PATH.read_text(encoding="utf-8"))


def raw_layout(data: bytes) -> dict:
    """Parse just enough of the container to point at each field, in place.

    Written independently of ``scan_bundle`` so a reader/writer agreement on a
    wrong offset cannot hide here.
    """

    assert data[:4] == b"CSCN"
    version, reserved = struct.unpack_from("<HH", data, 4)
    meta_len = struct.unpack_from("<I", data, 8)[0]
    meta_start = 12
    meta_end = meta_start + meta_len
    vertex_count = struct.unpack_from("<I", data, meta_end)[0]
    cursor = meta_end + 4 + vertex_count * 12
    frame_count = struct.unpack_from("<I", data, cursor)[0]
    cursor += 4
    frames = []
    for _ in range(frame_count):
        width, height, dtype, flags, frame_reserved = struct.unpack_from(
            "<HHBBH", data, cursor
        )
        intrinsics_offset = cursor + 8
        ref_width, ref_height = struct.unpack_from("<HH", data, cursor + 44)
        anchor_offset = cursor + 48
        camera_offset = cursor + 112
        payload_offset = cursor + 176
        itemsize = 4 if dtype == 0 else 2
        payload_bytes = width * height * itemsize
        frames.append(
            {
                "width": width,
                "height": height,
                "dtype": dtype,
                "flags": flags,
                "reserved": frame_reserved,
                "intrinsics": struct.unpack_from("<9f", data, intrinsics_offset),
                "ref_width": ref_width,
                "ref_height": ref_height,
                "anchor": struct.unpack_from("<16f", data, anchor_offset),
                "camera": struct.unpack_from("<16f", data, camera_offset),
                "payload_offset": payload_offset,
                "payload_bytes": payload_bytes,
            }
        )
        cursor = payload_offset + payload_bytes
    return {
        "version": version,
        "reserved": reserved,
        "meta_len": meta_len,
        "meta_start": meta_start,
        "meta_end": meta_end,
        "vertex_count": vertex_count,
        "frame_count": frame_count,
        "frames": frames,
        "crc_offset": cursor,
    }


def expected_depth(dtype_code: int) -> np.ndarray:
    count = make_ios_writer_vector.WIDTH * make_ios_writer_vector.HEIGHT
    values = np.array(
        [0.25 + index / 256.0 for index in range(count)],
        dtype=np.float16 if dtype_code == 1 else np.float32,
    )
    return values.reshape(
        make_ios_writer_vector.HEIGHT, make_ios_writer_vector.WIDTH
    )


class VectorFixtureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = load_inputs()
        cls.data = BIN_PATH.read_bytes()

    def test_read_bundle_accepts_the_vector_and_matches_the_json(self):
        bundle = scan_bundle.read_bundle(self.data)

        self.assertEqual(bundle.meta, self.inputs["metadata"])
        self.assertEqual(bundle.depth_mirrored, self.inputs["metadata"]["depth_mirrored"])
        self.assertEqual(list(bundle.vertices.shape), [4, 3])
        np.testing.assert_allclose(
            bundle.vertices, np.asarray(self.inputs["vertices"], dtype=np.float32)
        )

        self.assertEqual(len(bundle.frames), 2)
        for frame, recorded in zip(bundle.frames, self.inputs["frames"]):
            self.assertEqual((frame.width, frame.height), (16, 16))
            self.assertEqual(frame.dtype_code, recorded["dtype"])
            self.assertEqual((frame.ref_width, frame.ref_height), (64, 64))
            np.testing.assert_allclose(
                frame.intrinsics,
                np.asarray(self.inputs["intrinsics"], dtype=np.float32).reshape(3, 3),
            )
            np.testing.assert_allclose(
                frame.anchor,
                np.asarray(recorded["anchor"], dtype=np.float32),
                rtol=0,
                atol=0,
            )
            np.testing.assert_allclose(
                frame.camera,
                np.asarray(recorded["camera"], dtype=np.float32),
                rtol=0,
                atol=0,
            )
            np.testing.assert_array_equal(frame.depth, expected_depth(frame.dtype_code))

    def test_regeneration_reproduces_the_checked_in_bytes_and_json(self):
        data, payload = make_ios_writer_vector.build_vector(depth_mirrored=False)
        self.assertEqual(data, self.data)
        self.assertEqual(
            make_ios_writer_vector.render_json(payload), JSON_PATH.read_bytes()
        )

    def test_the_json_records_the_sha256_and_size_of_the_bin(self):
        self.assertEqual(
            self.inputs["sha256"], hashlib.sha256(self.data).hexdigest()
        )
        self.assertEqual(self.inputs["bytes"], len(self.data))

    def test_poses_are_column_major_with_translation_in_floats_12_to_14(self):
        layout = raw_layout(self.data)
        self.assertEqual(layout["frame_count"], 2)
        for frame, recorded in zip(layout["frames"], self.inputs["frames"]):
            for key in ("anchor", "camera"):
                stored = frame[key]
                matrix = recorded[key]
                for column in range(4):
                    for row in range(4):
                        self.assertEqual(
                            stored[column * 4 + row],
                            np.float32(matrix[row][column]),
                            f"{key}[{row}][{column}]",
                        )
                self.assertEqual(
                    list(stored[12:15]),
                    [np.float32(matrix[row][3]) for row in range(3)],
                )
                self.assertEqual(stored[15], np.float32(1.0))

    def test_intrinsics_are_row_major_with_cx_and_cy_at_the_python_indices(self):
        layout = raw_layout(self.data)
        for frame in layout["frames"]:
            intrinsics = frame["intrinsics"]
            self.assertEqual(
                list(intrinsics), [np.float32(v) for v in self.inputs["intrinsics"]]
            )
            self.assertEqual(
                intrinsics[2], np.float32(self.inputs["intrinsics"][2])
            )
            self.assertEqual(
                intrinsics[5], np.float32(self.inputs["intrinsics"][5])
            )
            self.assertEqual(intrinsics[0], np.float32(48.0))
            self.assertEqual(intrinsics[4], np.float32(49.0))

    def test_metadata_is_compact_key_sorted_utf8_with_an_unescaped_slash(self):
        layout = raw_layout(self.data)
        meta_bytes = self.data[layout["meta_start"] : layout["meta_end"]]
        expected = json.dumps(
            self.inputs["metadata"],
            separators=(",", ":"),
            sort_keys=True,
            ensure_ascii=False,
        ).encode("utf-8")
        self.assertEqual(meta_bytes, expected)
        self.assertNotIn(b" ", meta_bytes)
        self.assertNotIn(b"\\u", meta_bytes)
        self.assertNotIn(b"\\/", meta_bytes)
        self.assertIn(b"/", meta_bytes)
        self.assertIn("Zoë".encode("utf-8"), meta_bytes)
        self.assertEqual(
            [key for key in json.loads(meta_bytes)],
            sorted(json.loads(meta_bytes)),
        )

    def test_a_flipped_payload_byte_is_a_crc_mismatch(self):
        layout = raw_layout(self.data)
        payload = layout["frames"][-1]["payload_offset"]
        damaged = bytearray(self.data)
        damaged[payload + 7] ^= 0x01
        with self.assertRaises(scan_bundle.BundleError) as caught:
            scan_bundle.read_bundle(bytes(damaged))
        self.assertEqual(caught.exception.code, "crc_mismatch")

    def test_depth_mirrored_only_changes_metadata_length_and_crc(self):
        plain, plain_json = make_ios_writer_vector.build_vector(depth_mirrored=False)
        mirrored, mirrored_json = make_ios_writer_vector.build_vector(depth_mirrored=True)
        self.assertNotEqual(plain_json["metadata"], mirrored_json["metadata"])
        self.assertTrue(mirrored_json["metadata"]["depth_mirrored"])

        plain_layout = raw_layout(plain)
        mirrored_layout = raw_layout(mirrored)
        self.assertNotEqual(plain_layout["meta_len"], mirrored_layout["meta_len"])
        self.assertEqual(
            plain[plain_layout["meta_end"] : -4],
            mirrored[mirrored_layout["meta_end"] : -4],
        )
        self.assertNotEqual(plain[-4:], mirrored[-4:])

        parsed = scan_bundle.read_bundle(mirrored)
        self.assertTrue(parsed.depth_mirrored)
        self.assertEqual(len(parsed.frames), 2)

    def test_depth_formula_is_exact_in_both_dtypes(self):
        for index in (0, 1, 17, 255):
            value = 0.25 + index / 256.0
            self.assertEqual(float(np.float32(value)), value)
            self.assertEqual(float(np.float16(value)), value)


if __name__ == "__main__":
    unittest.main(verbosity=2)

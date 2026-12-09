#!/usr/bin/env python3
"""Build the Swift writer's contract vector from the written spec.

This is a second, independent encoder: it imports ``struct``, ``zlib`` and the
standard library only, and never ``scan_bundle`` or ``tests._scan_synth``. The
reader and the writer must not share an implementation, or they can agree on
the same mistake and stop the vector from pinning the format.

Fixed inputs (deliberately tiny, so every byte is reviewable):

* two 16x16 depth maps, frame 0 float32 and frame 1 float16;
* four face-space vertices in metres;
* one intrinsic matrix at a 64x64 reference size;
* two distinct, valid rigid poses per frame;
* depth samples ``0.25 + i/256`` in row-major sample order, exactly
  representable in both dtypes;
* metadata with subject ``Zoë``, a device string containing ``/``, consent
  true, ``depth_mirrored`` false, and a pinned ``captured_at``.

Run from the repository root::

    python scripts/make_ios_writer_vector.py

It writes ``tests/fixtures/ios_writer_vector.bin`` and
``tests/fixtures/ios_writer_vector.json``. There is no clock and no random
input, so the output is deterministic.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
import zlib
from pathlib import Path
from typing import Any

WIDTH = 16
HEIGHT = 16
REF_WIDTH = 64
REF_HEIGHT = 64
DTYPE_FLOAT32 = 0
DTYPE_FLOAT16 = 1
MAGIC = b"CSCN"
VERSION = 1
CAPTURED_AT = "2026-12-08T15:30:12Z"
DEPTH_BASE = 0.25
DEPTH_STEP = 1.0 / 256.0

#: Row-major 3x3: fx, 0, cx, 0, fy, cy, 0, 0, 1, at the reference size.
INTRINSICS = [
    48.0,
    0.0,
    32.0,
    0.0,
    49.0,
    32.0,
    0.0,
    0.0,
    1.0,
]

#: Four face-space vertices in metres.
VERTICES = [
    [-0.03, -0.04, 0.01],
    [0.03, -0.04, 0.01],
    [0.03, 0.04, 0.01],
    [-0.03, 0.04, 0.01],
]

#: Exact quarter-turn about Y; its entries are exactly representable.
QUARTER_TURN_Y = [
    [0.0, 0.0, 1.0, 0.0],
    [0.0, 1.0, 0.0, 0.0],
    [-1.0, 0.0, 0.0, 0.0],
    [0.0, 0.0, 0.0, 1.0],
]


def rigid(
    rotation: list[list[float]], translation: tuple[float, float, float]
) -> list[list[float]]:
    """A 4x4 rigid matrix in row-major order."""

    return [
        [rotation[0][0], rotation[0][1], rotation[0][2], translation[0]],
        [rotation[1][0], rotation[1][1], rotation[1][2], translation[1]],
        [rotation[2][0], rotation[2][1], rotation[2][2], translation[2]],
        [0.0, 0.0, 0.0, 1.0],
    ]


IDENTITY = [
    [1.0, 0.0, 0.0, 0.0],
    [0.0, 1.0, 0.0, 0.0],
    [0.0, 0.0, 1.0, 0.0],
    [0.0, 0.0, 0.0, 1.0],
]

#: Two distinct, valid poses per frame, so column-major drift is visible in
#: more than one place.
FRAMES = [
    {
        "index": 0,
        "dtype": DTYPE_FLOAT32,
        "dtype_name": "float32",
        "anchor": rigid(IDENTITY, (0.010, 0.020, 0.300)),
        "camera": rigid(QUARTER_TURN_Y, (0.020, 0.010, 0.310)),
    },
    {
        "index": 1,
        "dtype": DTYPE_FLOAT16,
        "dtype_name": "float16",
        "anchor": rigid(QUARTER_TURN_Y, (0.020, 0.030, 0.290)),
        "camera": rigid(IDENTITY, (0.030, 0.020, 0.300)),
    },
]


def metadata(depth_mirrored: bool = False) -> dict[str, Any]:
    """The one metadata object, with optional keys only when non-empty."""

    return {
        "captured_at": CAPTURED_AT,
        "consent": True,
        "depth_mirrored": bool(depth_mirrored),
        "device": "iPhone15,2/TrueDepth",
        "subject": "Zoë",
    }


def column_major(matrix: list[list[float]]) -> list[float]:
    """Flatten a row-major 4x4 the way the wire format stores it."""

    return [matrix[row][column] for column in range(4) for row in range(4)]


def depth_bytes(dtype_code: int) -> bytes:
    """``0.25 + i/256`` for row-major sample ``i``, packed in the frame dtype."""

    count = WIDTH * HEIGHT
    values = [DEPTH_BASE + index * DEPTH_STEP for index in range(count)]
    if dtype_code == DTYPE_FLOAT32:
        return struct.pack(f"<{count}f", *values)
    if dtype_code == DTYPE_FLOAT16:
        return struct.pack(f"<{count}e", *values)
    raise ValueError(f"unknown dtype {dtype_code}")


def metadata_bytes(meta: dict[str, Any]) -> bytes:
    """Compact, key-sorted, raw-UTF-8 JSON; the writer must match byte for byte."""

    return json.dumps(
        meta, separators=(",", ":"), sort_keys=True, ensure_ascii=False
    ).encode("utf-8")


def encode(meta: dict[str, Any]) -> bytes:
    """Write the container exactly as ``face-scan-capture-bundle`` specifies."""

    meta_blob = metadata_bytes(meta)
    out = bytearray()
    out += MAGIC
    out += struct.pack("<HH", VERSION, 0)
    out += struct.pack("<I", len(meta_blob))
    out += meta_blob

    out += struct.pack("<I", len(VERTICES))
    for vertex in VERTICES:
        out += struct.pack("<3f", *vertex)

    out += struct.pack("<I", len(FRAMES))
    for frame in FRAMES:
        out += struct.pack(
            "<HHBBH", WIDTH, HEIGHT, frame["dtype"], 0, 0
        )
        out += struct.pack("<9f", *INTRINSICS)
        out += struct.pack("<HH", REF_WIDTH, REF_HEIGHT)
        out += struct.pack("<16f", *column_major(frame["anchor"]))
        out += struct.pack("<16f", *column_major(frame["camera"]))
        out += depth_bytes(frame["dtype"])

    out += struct.pack("<I", zlib.crc32(bytes(out)) & 0xFFFFFFFF)
    return bytes(out)


def describe(data: bytes, meta: dict[str, Any]) -> dict[str, Any]:
    """The JSON that lets the Swift test rebuild every input without guessing."""

    return {
        "generator": "scripts/make_ios_writer_vector.py",
        "format": "CSCN v1",
        "captured_at": CAPTURED_AT,
        "metadata": meta,
        "width": WIDTH,
        "height": HEIGHT,
        "ref_width": REF_WIDTH,
        "ref_height": REF_HEIGHT,
        "intrinsics": INTRINSICS,
        "vertices": VERTICES,
        "depth_formula": "0.25 + i/256",
        "frames": [
            {
                "index": frame["index"],
                "dtype": frame["dtype"],
                "dtype_name": frame["dtype_name"],
                "depth_bytes": WIDTH * HEIGHT * (4 if frame["dtype"] == 0 else 2),
                "anchor": frame["anchor"],
                "camera": frame["camera"],
            }
            for frame in FRAMES
        ],
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
    }


def build_vector(depth_mirrored: bool = False) -> tuple[bytes, dict[str, Any]]:
    """Return ``(bin_bytes, json_payload)`` for the requested flag."""

    meta = metadata(depth_mirrored=depth_mirrored)
    data = encode(meta)
    return data, describe(data, meta)


def render_json(payload: dict[str, Any]) -> bytes:
    """Deterministic JSON file bytes (pretty, sorted, raw UTF-8, final newline)."""

    text = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False)
    return (text + "\n").encode("utf-8")


def write_vector(out_dir: Path, depth_mirrored: bool = False) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    data, payload = build_vector(depth_mirrored=depth_mirrored)
    bin_path = out_dir / "ios_writer_vector.bin"
    json_path = out_dir / "ios_writer_vector.json"
    bin_path.write_bytes(data)
    json_path.write_bytes(render_json(payload))
    return bin_path, json_path


def main(argv: list[str] | None = None) -> int:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=root / "tests" / "fixtures",
        help="directory for ios_writer_vector.bin and .json",
    )
    parser.add_argument(
        "--depth-mirrored",
        action="store_true",
        help="write the metadata variant with depth_mirrored true",
    )
    args = parser.parse_args(argv)
    bin_path, json_path = write_vector(args.out_dir, args.depth_mirrored)
    print(f"wrote {bin_path} ({bin_path.stat().st_size} bytes)")
    print(f"wrote {json_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

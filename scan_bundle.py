"""Reader for the face-scan capture bundle (format version 1).

The wire format is fixed by
``openspec/changes/add-face-scan-relief-pipeline/specs/face-scan-capture-bundle/spec.md``:

=====================  =====================================================
magic                  4 bytes ``CSCN``
version                ``u16`` = ``1``
reserved               ``u16`` = ``0``
metadata               ``u32`` length, then that many UTF-8 JSON bytes
face vertices          ``u32`` count, then ``count * 3`` ``f32`` (metres)
frames                 ``u32`` count, then that many frame records
checksum               ``u32`` CRC-32 (zlib polynomial) over every prior byte
=====================  =====================================================

A frame record is ``u16 width``, ``u16 height``, ``u8 dtype`` (``0`` float32,
``1`` float16), ``u8 flags``, ``u16 reserved``, nine ``f32`` intrinsics at a
reference resolution, ``u16 ref_width``, ``u16 ref_height``, sixteen ``f32``
``anchor_world_from_face`` and sixteen ``f32`` ``camera_world_from_camera``
(both column-major), then ``width * height`` samples, row-major, top row first,
in metres.

This module depends on numpy and the standard library only: the reader is the
one part of the scan slice a lightweight tool may want without scipy or
trimesh. Depths are *not* filtered here; NaN, infinity, zero and negative
samples are legal payload and are dropped in :mod:`scan_relief`.
"""

from __future__ import annotations

import json
import struct
import zlib
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import numpy as np

MAGIC = b"CSCN"
VERSION = 1
RESERVED = 0

#: The upload endpoint's cap; a bundle can never be larger than this.
MAX_BUNDLE_BYTES = 50 * 1024 * 1024
MAX_METADATA_BYTES = 65_536
MAX_VERTICES = 4_096
MIN_FRAMES = 1
MAX_FRAMES = 60
MIN_FRAME_SIDE = 16
MAX_FRAME_SIDE = 1_024
MIN_REFERENCE_SIDE = 16
MAX_REFERENCE_SIDE = 8_192

DTYPE_FLOAT32 = 0
DTYPE_FLOAT16 = 1
_DTYPES = {DTYPE_FLOAT32: np.dtype("<f4"), DTYPE_FLOAT16: np.dtype("<f2")}

#: width, height, dtype, flags, reserved (8) + 9 intrinsics (36) + reference
#: dimensions (4) + two 16-float matrices (128).
FRAME_HEADER_BYTES = 8 + 36 + 4 + 64 + 64

#: An orthonormal block within this absolute tolerance is accepted.
_ORTHONORMAL_TOLERANCE = 1e-3
_IDENTITY_TOLERANCE = 1e-9

_METADATA_REQUIRED = ("subject", "consent", "captured_at")
_METADATA_OPTIONAL = ("expression", "device", "depth_mirrored")


class BundleError(ValueError):
    """A bundle that does not conform, carrying a stable machine-readable code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass
class FrameRecord:
    """One validated depth frame; poses and metrics are in their wire units."""

    width: int
    height: int
    dtype_code: int
    depth: np.ndarray  # (height, width) float16/float32, metres, read-only
    intrinsics: np.ndarray  # (3, 3) at the reference resolution
    ref_width: int
    ref_height: int
    anchor: np.ndarray  # (4, 4) anchor_world_from_face, metres
    camera: np.ndarray  # (4, 4) camera_world_from_camera, metres

    def effective_intrinsics(self) -> tuple[float, float, float, float]:
        """``(fx, fy, cx, cy)`` rescaled from the reference resolution.

        The format declares that ``K`` is expressed at ``ref_width`` x
        ``ref_height`` and is rescaled by ``width / ref_width`` and
        ``height / ref_height``; the reader never guesses another calibration.
        """

        sx = self.width / float(self.ref_width)
        sy = self.height / float(self.ref_height)
        return (
            float(self.intrinsics[0, 0]) * sx,
            float(self.intrinsics[1, 1]) * sy,
            float(self.intrinsics[0, 2]) * sx,
            float(self.intrinsics[1, 2]) * sy,
        )


@dataclass
class CaptureBundle:
    """A parsed bundle: metadata, face-space vertices (metres) and frames."""

    meta: dict[str, Any]
    vertices: np.ndarray  # (N, 3) float32, metres
    frames: list[FrameRecord]
    version: int = VERSION
    reserved: int = RESERVED

    @property
    def depth_mirrored(self) -> bool:
        return bool(self.meta.get("depth_mirrored", False))


# ---------------------------------------------------------------------------
# Byte access
# ---------------------------------------------------------------------------


def _unpack(data: memoryview, fmt: str, offset: int, what: str):
    size = struct.calcsize(fmt)
    if offset + size > len(data):
        raise BundleError(
            "truncated",
            f"bundle ends at byte {len(data)} while the {what} needs {size} "
            f"bytes at offset {offset}",
        )
    return struct.unpack_from(fmt, data, offset)


def _fail(code: str, message: str) -> None:
    raise BundleError(code, message)


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------


def _validate_metadata(meta: Any) -> dict[str, Any]:
    if not isinstance(meta, dict):
        _fail("bad_meta", "metadata must be a single JSON object")
    unknown = sorted(set(meta) - set(_METADATA_REQUIRED) - set(_METADATA_OPTIONAL))
    if unknown:
        _fail("bad_meta", f"metadata key {unknown[0]!r} is not allowed")
    if meta.get("consent") is not True:
        _fail("consent_required", "the subject's consent must be recorded as true")
    subject = meta.get("subject")
    if not isinstance(subject, str) or not 1 <= len(subject) <= 64:
        _fail("bad_meta", "metadata 'subject' must be a string of 1-64 characters")
    captured_at = meta.get("captured_at")
    if not isinstance(captured_at, str):
        _fail("bad_meta", "metadata 'captured_at' must be an ISO-8601 string")
    try:
        datetime.fromisoformat(captured_at)
    except ValueError:
        _fail("bad_meta", f"metadata 'captured_at' {captured_at!r} is not ISO-8601")
    expression = meta.get("expression")
    if expression is not None and (
        not isinstance(expression, str) or len(expression) > 32
    ):
        _fail("bad_meta", "metadata 'expression' must be a string of at most 32")
    device = meta.get("device")
    if device is not None and (not isinstance(device, str) or len(device) > 64):
        _fail("bad_meta", "metadata 'device' must be a string of at most 64")
    mirrored = meta.get("depth_mirrored")
    if mirrored is not None and not isinstance(mirrored, bool):
        _fail("bad_meta", "metadata 'depth_mirrored' must be a boolean")
    return dict(meta)


def _validate_intrinsics(matrix: np.ndarray, index: int) -> None:
    if not np.all(np.isfinite(matrix)):
        _fail("bad_intrinsics", f"frame {index}: intrinsics are not finite")
    if not (matrix[0, 0] > 0.0 and matrix[1, 1] > 0.0):
        _fail("bad_intrinsics", f"frame {index}: focal lengths must be positive")
    if not np.allclose(matrix[2], [0.0, 0.0, 1.0], atol=_IDENTITY_TOLERANCE):
        _fail("bad_intrinsics", f"frame {index}: the last K row must be (0, 0, 1)")
    if not np.allclose(
        [matrix[0, 1], matrix[1, 0]], [0.0, 0.0], atol=_IDENTITY_TOLERANCE
    ):
        _fail("bad_intrinsics", f"frame {index}: skew must be zero")


def _validate_pose(matrix: np.ndarray, index: int, label: str) -> None:
    if not np.all(np.isfinite(matrix)):
        _fail("bad_pose", f"frame {index}: {label} is not finite")
    if not np.allclose(matrix[3], [0.0, 0.0, 0.0, 1.0], atol=_IDENTITY_TOLERANCE):
        _fail("bad_pose", f"frame {index}: {label} bottom row must be (0, 0, 0, 1)")
    rotation = matrix[:3, :3]
    if not np.allclose(
        rotation @ rotation.T, np.eye(3), atol=_ORTHONORMAL_TOLERANCE
    ):
        _fail("bad_pose", f"frame {index}: {label} rotation is not orthonormal")
    if abs(float(np.linalg.det(rotation)) - 1.0) > _ORTHONORMAL_TOLERANCE:
        _fail("bad_pose", f"frame {index}: {label} rotation is not a rotation")


# ---------------------------------------------------------------------------
# Reader
# ---------------------------------------------------------------------------


def read_bundle(data: bytes | bytearray | memoryview) -> CaptureBundle:
    """Parse ``data`` into a :class:`CaptureBundle` or raise :class:`BundleError`.

    Validation runs in the order the spec pins: magic, version, blob size,
    metadata, vertices, frames, checksum, exact length. Every frame payload size
    is computed from the already-validated header and compared with the bytes
    that remain *before* the array is created, so no field in the blob can make
    the reader allocate more than the blob itself.
    """

    view = memoryview(data)
    length = len(view)
    if length < 4:
        _fail("truncated", f"a bundle is at least 12 bytes, got {length}")
    if bytes(view[:4]) != MAGIC:
        _fail("bad_magic", f"expected magic {MAGIC!r}, got {bytes(view[:4])!r}")
    if length < 12:
        _fail("truncated", f"bundle ends at byte {length} before the header")
    version, reserved = _unpack(view, "<HH", 4, "version and reserved fields")
    if version != VERSION:
        _fail(
            "unsupported_version",
            f"bundle version {version} is not supported (this reader knows {VERSION})",
        )
    if reserved != RESERVED:
        _fail("bad_header", f"reserved header field is {reserved}, expected {RESERVED}")
    if length > MAX_BUNDLE_BYTES:
        _fail(
            "too_large",
            f"bundle is {length} bytes, over the {MAX_BUNDLE_BYTES} byte cap",
        )

    (meta_len,) = _unpack(view, "<I", 8, "metadata length")
    if meta_len > MAX_METADATA_BYTES:
        _fail(
            "bad_meta",
            f"metadata length {meta_len} is over the {MAX_METADATA_BYTES} byte cap",
        )
    meta_start = 12
    meta_end = meta_start + meta_len
    if meta_end > length:
        _fail("truncated", "bundle ends inside the metadata block")
    try:
        meta = json.loads(bytes(view[meta_start:meta_end]).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        _fail("bad_meta", f"metadata is not UTF-8 JSON: {error}")
    meta = _validate_metadata(meta)

    cursor = meta_end
    (vertex_count,) = _unpack(view, "<I", cursor, "vertex count")
    cursor += 4
    if vertex_count > MAX_VERTICES:
        _fail(
            "bad_vertices",
            f"vertex count {vertex_count} is over the {MAX_VERTICES} vertex cap",
        )
    vertex_bytes = vertex_count * 12
    if cursor + vertex_bytes > length:
        _fail("truncated", "bundle ends inside the vertex block")
    vertices = np.frombuffer(
        view, dtype="<f4", count=vertex_count * 3, offset=cursor
    ).reshape(-1, 3)
    cursor += vertex_bytes

    (frame_count,) = _unpack(view, "<I", cursor, "frame count")
    cursor += 4
    if not MIN_FRAMES <= frame_count <= MAX_FRAMES:
        _fail(
            "bad_frame_count",
            f"frame count {frame_count} is outside {MIN_FRAMES}-{MAX_FRAMES}",
        )

    frames: list[FrameRecord] = []
    for index in range(frame_count):
        width, height, dtype_code, flags, frame_reserved = _unpack(
            view, "<HHBBH", cursor, f"frame {index} header"
        )
        if not (
            MIN_FRAME_SIDE <= width <= MAX_FRAME_SIDE
            and MIN_FRAME_SIDE <= height <= MAX_FRAME_SIDE
        ):
            _fail(
                "bad_frame_header",
                f"frame {index}: {width}x{height} is outside "
                f"{MIN_FRAME_SIDE}-{MAX_FRAME_SIDE} per side",
            )
        if dtype_code not in _DTYPES:
            _fail(
                "bad_frame_header",
                f"frame {index}: dtype {dtype_code} is neither 0 (float32) nor 1 (float16)",
            )
        if flags != 0 or frame_reserved != 0:
            _fail(
                "bad_frame_header",
                f"frame {index}: flags {flags} and reserved {frame_reserved} must be 0",
            )
        intrinsics = np.frombuffer(
            view, dtype="<f4", count=9, offset=cursor + 8
        ).reshape(3, 3)
        ref_width, ref_height = _unpack(
            view, "<HH", cursor + 44, f"frame {index} reference dimensions"
        )
        if not (
            MIN_REFERENCE_SIDE <= ref_width <= MAX_REFERENCE_SIDE
            and MIN_REFERENCE_SIDE <= ref_height <= MAX_REFERENCE_SIDE
        ):
            _fail(
                "bad_frame_header",
                f"frame {index}: reference dimensions {ref_width}x{ref_height} are "
                f"outside {MIN_REFERENCE_SIDE}-{MAX_REFERENCE_SIDE}",
            )
        anchor = np.frombuffer(
            view, dtype="<f4", count=16, offset=cursor + 48
        ).reshape(4, 4, order="F")
        camera = np.frombuffer(
            view, dtype="<f4", count=16, offset=cursor + 112
        ).reshape(4, 4, order="F")
        _validate_intrinsics(intrinsics, index)
        _validate_pose(anchor, index, "anchor_world_from_face")
        _validate_pose(camera, index, "camera_world_from_camera")

        payload_bytes = width * height * _DTYPES[dtype_code].itemsize
        payload_start = cursor + FRAME_HEADER_BYTES
        # Keep the trailing checksum out of the payload: the last four bytes
        # belong to the container, never to a frame.
        if payload_start + payload_bytes + 4 > length:
            _fail(
                "truncated",
                f"frame {index}: {width}x{height} samples need {payload_bytes} bytes "
                f"but only {max(0, length - payload_start)} remain",
            )
        depth = np.frombuffer(
            view, dtype=_DTYPES[dtype_code], count=width * height, offset=payload_start
        ).reshape(height, width)
        frames.append(
            FrameRecord(
                width=width,
                height=height,
                dtype_code=dtype_code,
                depth=depth,
                intrinsics=intrinsics,
                ref_width=ref_width,
                ref_height=ref_height,
                anchor=anchor,
                camera=camera,
            )
        )
        cursor = payload_start + payload_bytes

    if cursor + 4 > length:
        _fail("truncated", "bundle ends before the trailing CRC-32")
    if cursor + 4 < length:
        _fail(
            "trailing_bytes",
            f"{length - cursor - 4} byte(s) follow the trailing CRC-32",
        )
    (expected,) = struct.unpack_from("<I", view, cursor)
    actual = zlib.crc32(view[:cursor]) & 0xFFFFFFFF
    if actual != expected:
        _fail(
            "crc_mismatch",
            f"CRC-32 is {actual:08x}, the bundle declares {expected:08x}",
        )
    return CaptureBundle(
        meta=meta, vertices=vertices, frames=frames, version=version, reserved=reserved
    )

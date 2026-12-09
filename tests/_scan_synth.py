"""Synthetic TrueDepth frames and the capture-bundle writer the tests use.

The writer is written from
``openspec/changes/add-face-scan-relief-pipeline/specs/face-scan-capture-bundle/spec.md``
byte by byte; it never imports ``scan_bundle``. A reader and a writer that share
one implementation can agree on the same mistake, which would stop the golden
fixture from pinning the format.

Geometry is an analytic face-space height field (an elliptical dome plus a nose,
two brows, a mouth groove and one deliberately asymmetric bump) sampled on a
dense XY lattice and splatted through a pinhole camera. Depth values are metres
along the camera's optical axis, exactly as the bundle declares.
"""

from __future__ import annotations

import json
import struct
import zlib
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

import numpy as np

BUNDLE_MAGIC = b"CSCN"
BUNDLE_VERSION = 1
DTYPE_FLOAT32 = 0
DTYPE_FLOAT16 = 1

#: Default capture geometry. The depth map's pixel footprint at the face is
#: ``distance / fx`` = 400 mm / 444 px = 0.90 mm against the relief grid's
#: 0.75 mm pitch, so a cell holds about 0.7 depth samples per frame: the
#: per-frame max is then over (almost) one noisy sample and the across-frame
#: median has enough samples, which is the regime the 1 mm noise bound assumes.
#: A coarser map (96x72 over a face, 2.6 mm per pixel) cannot feed a 0.75 mm
#: grid at all: 12 cells per sample fail the observation floor.
DEFAULT_WIDTH = 224
DEFAULT_HEIGHT = 288
DEFAULT_REF_WIDTH = 448
DEFAULT_REF_HEIGHT = 576
DEFAULT_FOCAL_REF = 888.0

#: The analytic surface is larger than the vertex ring, so every cell inside the
#: face mask is well sampled by the renderer (the dome has an infinite slope at
#: its own rim, which is deliberately outside the mask).
SURFACE_HALF_WIDTH_MM = 80.0
SURFACE_HALF_HEIGHT_MM = 100.0

#: Default face-vertex ring, spanning x in [-60, 60] mm and y in [-80, 80] mm.
VERTEX_HALF_WIDTH_MM = 60.0
VERTEX_HALF_HEIGHT_MM = 80.0

#: Pinned capture time of the golden fixture.
GOLDEN_CAPTURED_AT = "2026-12-08T15:30:12+00:00"


@dataclass(frozen=True)
class FaceSurface:
    """Analytic face-space height field ``z = h(x, y)`` in millimetres.

    ``dome_radius_mm`` switches the dome from an elliptical cap (steep rim, a
    face) to a large-radius spherical cap (nearly planar, used for noise tests).
    """

    dome_mm: float = 55.0
    dome_radius_mm: float | None = None
    nose_mm: float = 18.0
    nose_tip_mm: float = 8.0
    brow_mm: float = 4.0
    brow_y_mm: float = 36.0
    brow_x_mm: float = 26.0
    mouth_mm: float = -4.5
    mouth_y_mm: float = -38.0
    bump_mm: float = 3.5
    bump_x_mm: float = 35.0
    bump_y_mm: float = -10.0
    scale: float = 1.0

    def dome(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        if self.dome_radius_mm is None:
            q = 1.0 - (x / SURFACE_HALF_WIDTH_MM) ** 2 - (
                y / SURFACE_HALF_HEIGHT_MM
            ) ** 2
            return self.dome_mm * np.sqrt(np.clip(q, 0.0, None))
        curvature = (x * x + y * y) / (2.0 * self.dome_radius_mm)
        return self.dome_mm - curvature

    def height(self, x: float | np.ndarray, y: float | np.ndarray) -> np.ndarray:
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        value = self.dome(x, y)
        value = value + self.nose_mm * np.exp(
            -(x / 9.0) ** 2 - ((y + 2.0) / 26.0) ** 2
        )
        value = value + self.nose_tip_mm * np.exp(
            -(x / 11.0) ** 2 - ((y - 12.0) / 11.0) ** 2
        )
        brow = np.exp(
            -((x - self.brow_x_mm) / 24.0) ** 2
            - ((y - self.brow_y_mm) / 7.0) ** 2
        )
        brow = brow + np.exp(
            -((x + self.brow_x_mm) / 24.0) ** 2
            - ((y - self.brow_y_mm) / 7.0) ** 2
        )
        value = value + self.brow_mm * brow
        value = value + self.mouth_mm * np.exp(
            -(x / 24.0) ** 2 - ((y - self.mouth_y_mm) / 7.0) ** 2
        )
        value = value + self.bump_mm * np.exp(
            -((x - self.bump_x_mm) / 7.0) ** 2
            - ((y - self.bump_y_mm) / 7.0) ** 2
        )
        return self.scale * value


DEFAULT_SURFACE = FaceSurface()

#: A gentle spherical cap: nearly planar over the face, so the median-fusion
#: error is not dominated by the height field's own curvature within a cell.
CAP_SURFACE = FaceSurface(
    dome_mm=55.0,
    dome_radius_mm=2000.0,
    nose_mm=0.0,
    nose_tip_mm=0.0,
    brow_mm=0.0,
    mouth_mm=0.0,
    bump_mm=0.0,
)


@dataclass
class SynthFrame:
    """One rendered frame; every array is already the unit the bundle declares."""

    width: int
    height: int
    dtype_code: int
    depth: np.ndarray  # (height, width) metres, top row first
    intrinsics: np.ndarray  # (3, 3) at the reference resolution
    ref_width: int
    ref_height: int
    anchor: np.ndarray  # (4, 4) anchor_world_from_face, metres
    camera: np.ndarray  # (4, 4) camera_world_from_camera, metres


@dataclass
class SynthBundle:
    metadata: dict[str, Any]
    vertices_mm: np.ndarray  # (N, 3) face-space vertices, millimetres
    frames: list[SynthFrame] = field(default_factory=list)


def rigid(rotation: np.ndarray, translation: Sequence[float]) -> np.ndarray:
    """A 4x4 rigid transform; translations carry the caller's unit (metres for poses)."""

    matrix = np.eye(4, dtype=np.float64)
    matrix[:3, :3] = np.asarray(rotation, dtype=np.float64)
    matrix[:3, 3] = np.asarray(translation, dtype=np.float64)
    return matrix


def rotation_x(angle: float) -> np.ndarray:
    c, s = np.cos(angle), np.sin(angle)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]])


def rotation_y(angle: float) -> np.ndarray:
    c, s = np.cos(angle), np.sin(angle)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])


def rotation_z(angle: float) -> np.ndarray:
    c, s = np.cos(angle), np.sin(angle)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def surface_points(
    *, step_mm: float = 0.5, surface: FaceSurface = DEFAULT_SURFACE
) -> np.ndarray:
    """Dense samples of the analytic surface, in face-space millimetres."""

    xs = np.arange(-SURFACE_HALF_WIDTH_MM, SURFACE_HALF_WIDTH_MM + 1e-9, step_mm)
    ys = np.arange(-SURFACE_HALF_HEIGHT_MM, SURFACE_HALF_HEIGHT_MM + 1e-9, step_mm)
    grid_x, grid_y = np.meshgrid(xs, ys)
    inside = (
        (grid_x / SURFACE_HALF_WIDTH_MM) ** 2
        + (grid_y / SURFACE_HALF_HEIGHT_MM) ** 2
        <= 1.0
    )
    x = grid_x[inside]
    y = grid_y[inside]
    return np.column_stack([x, y, surface.height(x, y)])


def face_vertices_mm(
    *,
    half_width_mm: float = VERTEX_HALF_WIDTH_MM,
    half_height_mm: float = VERTEX_HALF_HEIGHT_MM,
    count: int = 48,
    z_mm: float = 0.0,
) -> np.ndarray:
    """An ellipse ring of face vertices, the outline ARKit would supply."""

    angle = np.linspace(0.0, 2.0 * np.pi, count, endpoint=False)
    x = half_width_mm * np.cos(angle)
    y = half_height_mm * np.sin(angle)
    return np.column_stack([x, y, np.full_like(x, z_mm)])


def standard_meta(
    *,
    consent: bool = True,
    subject: str = "synthetic-head",
    captured_at: str = GOLDEN_CAPTURED_AT,
    expression: str | None = None,
    device: str | None = None,
    depth_mirrored: bool | None = None,
) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "subject": subject,
        "consent": consent,
        "captured_at": captured_at,
    }
    if expression is not None:
        meta["expression"] = expression
    if device is not None:
        meta["device"] = device
    if depth_mirrored is not None:
        meta["depth_mirrored"] = bool(depth_mirrored)
    return meta


def _render_one(
    *,
    width: int,
    height: int,
    intrinsics_ref: np.ndarray,
    ref_width: int,
    ref_height: int,
    anchor: np.ndarray,
    camera: np.ndarray,
    points_mm: np.ndarray,
    dtype_code: int,
) -> np.ndarray:
    """Splat ``points_mm`` (face space) into a depth map seen by ``camera``.

    Poses are in metres (as the bundle stores them); the surface is sampled in
    millimetres, so it is converted here and the depth comes out in metres.
    """

    fx = float(intrinsics_ref[0, 0]) * width / float(ref_width)
    fy = float(intrinsics_ref[1, 1]) * height / float(ref_height)
    cx = float(intrinsics_ref[0, 2]) * width / float(ref_width)
    cy = float(intrinsics_ref[1, 2]) * height / float(ref_height)

    points = np.asarray(points_mm, dtype=np.float64) / 1000.0
    world = points @ anchor[:3, :3].T + anchor[:3, 3]
    camera_inverse = np.eye(4, dtype=np.float64)
    camera_inverse[:3, :3] = camera[:3, :3].T
    camera_inverse[:3, 3] = -camera[:3, :3].T @ camera[:3, 3]
    view = world @ camera_inverse[:3, :3].T + camera_inverse[:3, 3]

    # CV camera space (+X right, +Y down, +Z forward) out of the ARKit camera
    # space (+X right, +Y up, +Z toward the viewer): negate Y and Z.
    cv_x = view[:, 0]
    cv_y = -view[:, 1]
    cv_z = -view[:, 2]

    close = (cv_z > 1e-6) & np.isfinite(cv_z)
    with np.errstate(divide="ignore", invalid="ignore"):
        u = np.floor(fx * cv_x / cv_z + cx)
        v = np.floor(fy * cv_y / cv_z + cy)
    inside = close & (u >= 0) & (u < width) & (v >= 0) & (v < height)
    depth = np.full(width * height, np.inf, dtype=np.float64)
    flat = v[inside].astype(np.int64) * width + u[inside].astype(np.int64)
    np.minimum.at(depth, flat, cv_z[inside])
    depth[~np.isfinite(depth)] = 0.0
    depth = depth.reshape(height, width)
    return depth.astype(np.float16 if dtype_code == DTYPE_FLOAT16 else np.float32)


def synth_bundle(
    *,
    frames: int = 8,
    width: int = DEFAULT_WIDTH,
    height: int = DEFAULT_HEIGHT,
    ref_width: int = DEFAULT_REF_WIDTH,
    ref_height: int = DEFAULT_REF_HEIGHT,
    focal_ref: float = DEFAULT_FOCAL_REF,
    surface: FaceSurface = DEFAULT_SURFACE,
    step_mm: float = 0.5,
    distance_mm: float = 400.0,
    yaw_deg: float = 7.0,
    pitch_deg: float = 1.5,
    jitter_mm: float = 6.0,
    anchor_yaw_deg: float = 2.5,
    anchor_jitter_mm: float = 8.0,
    seed: int = 0,
    noise_mm: float = 0.0,
    dropout: float = 0.0,
    dtype_code: int = DTYPE_FLOAT16,
    mirror: bool = False,
    vertices: bool = True,
    vertex_count: int = 48,
    metadata: dict[str, Any] | None = None,
) -> SynthBundle:
    """Render ``frames`` synthetic TrueDepth frames from the analytic surface."""

    intrinsics = np.array(
        [
            [focal_ref, 0.0, (width - 1) / 2.0 * ref_width / width],
            [0.0, focal_ref, (height - 1) / 2.0 * ref_height / height],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    points = surface_points(step_mm=step_mm, surface=surface)
    rng = np.random.default_rng(seed)
    rendered: list[SynthFrame] = []
    for _ in range(frames):
        yaw = np.deg2rad(rng.uniform(-yaw_deg, yaw_deg))
        pitch = np.deg2rad(rng.uniform(-pitch_deg, pitch_deg))
        offset = rng.normal(0.0, jitter_mm / 1000.0, size=3)
        anchor_yaw = np.deg2rad(rng.uniform(-anchor_yaw_deg, anchor_yaw_deg))
        anchor_roll = np.deg2rad(rng.uniform(-anchor_yaw_deg, anchor_yaw_deg))
        anchor_offset = rng.normal(0.0, anchor_jitter_mm / 1000.0, size=3)

        relative_rotation = rotation_y(yaw) @ rotation_x(pitch)
        relative_position = rotation_y(yaw) @ np.array(
            [0.0, 0.0, distance_mm / 1000.0]
        )
        camera_relative = rigid(relative_rotation, relative_position + offset)
        anchor = rigid(
            rotation_y(anchor_yaw) @ rotation_z(anchor_roll), anchor_offset
        )
        camera = anchor @ camera_relative

        depth = _render_one(
            width=width,
            height=height,
            intrinsics_ref=intrinsics,
            ref_width=ref_width,
            ref_height=ref_height,
            anchor=anchor,
            camera=camera,
            points_mm=points,
            dtype_code=dtype_code,
        )
        if noise_mm > 0.0:
            valid = depth > 0.0
            depth = depth.astype(np.float64)
            depth[valid] += rng.normal(0.0, noise_mm / 1000.0, size=int(valid.sum()))
            depth = depth.astype(
                np.float16 if dtype_code == DTYPE_FLOAT16 else np.float32
            )
        if dropout > 0.0:
            drop = rng.random(depth.shape) < dropout
            depth = depth.copy()
            depth[drop] = 0.0
        if mirror:
            depth = np.ascontiguousarray(np.fliplr(depth))
        rendered.append(
            SynthFrame(
                width=width,
                height=height,
                dtype_code=dtype_code,
                depth=depth,
                intrinsics=intrinsics.copy(),
                ref_width=ref_width,
                ref_height=ref_height,
                anchor=anchor,
                camera=camera,
            )
        )

    return SynthBundle(
        metadata=dict(metadata) if metadata is not None else standard_meta(),
        vertices_mm=(
            face_vertices_mm(count=vertex_count)
            if vertices
            else np.zeros((0, 3), dtype=np.float64)
        ),
        frames=rendered,
    )


def serialise(bundle: SynthBundle) -> bytes:
    """Write ``bundle`` in the container layout the spec defines."""

    meta_bytes = json.dumps(
        bundle.metadata, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    out = bytearray()
    out += BUNDLE_MAGIC
    out += struct.pack("<HH", BUNDLE_VERSION, 0)
    out += struct.pack("<I", len(meta_bytes))
    out += meta_bytes

    vertices = np.asarray(bundle.vertices_mm, dtype=np.float64).reshape(-1, 3) / 1000.0
    out += struct.pack("<I", len(vertices))
    out += vertices.astype("<f4").tobytes()

    out += struct.pack("<I", len(bundle.frames))
    for frame in bundle.frames:
        out += struct.pack("<HHBBH", frame.width, frame.height, frame.dtype_code, 0, 0)
        out += np.asarray(frame.intrinsics, dtype="<f4").tobytes()
        out += struct.pack("<HH", frame.ref_width, frame.ref_height)
        out += np.asarray(frame.anchor, dtype="<f4").reshape(16, order="F").tobytes()
        out += np.asarray(frame.camera, dtype="<f4").reshape(16, order="F").tobytes()
        dtype = "<f2" if frame.dtype_code == DTYPE_FLOAT16 else "<f4"
        out += np.asarray(frame.depth, dtype=dtype).tobytes()
    out += struct.pack("<I", zlib.crc32(bytes(out)) & 0xFFFFFFFF)
    return bytes(out)


def make_bundle(**options: Any) -> bytes:
    """``synth_bundle`` plus ``serialise`` in one call."""

    return serialise(synth_bundle(**options))


def valid_depth_fraction(frame: SynthFrame) -> float:
    """Fraction of finite, in-range samples; a cheap sanity check on a render."""

    depth = np.asarray(frame.depth, dtype=np.float64)
    valid = np.isfinite(depth) & (depth >= 0.15) & (depth <= 1.0)
    return float(valid.mean())


def depth_bounds(frame: SynthFrame) -> tuple[float, float]:
    depth = np.asarray(frame.depth, dtype=np.float64)
    valid = np.isfinite(depth) & (depth >= 0.15) & (depth <= 1.0)
    if not valid.any():
        return (0.0, 0.0)
    return (float(depth[valid].min()), float(depth[valid].max()))


def observed_pixels(frame: SynthFrame) -> int:
    return int(valid_depth_fraction(frame) * frame.depth.size)


def golden_options() -> dict[str, Any]:
    """The exact options ``scripts/make_scan_fixture.py`` pins."""

    return {
        "frames": 8,
        "width": DEFAULT_WIDTH,
        "height": DEFAULT_HEIGHT,
        "ref_width": DEFAULT_REF_WIDTH,
        "ref_height": DEFAULT_REF_HEIGHT,
        "focal_ref": DEFAULT_FOCAL_REF,
        "dtype_code": DTYPE_FLOAT16,
        "seed": 20261208,
        "noise_mm": 0.35,
        "dropout": 0.01,
        "metadata": standard_meta(expression="neutral", device="synthetic"),
    }

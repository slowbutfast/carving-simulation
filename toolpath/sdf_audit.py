"""Fast NumPy volumetric wax-SDF collision audit matching ``static/wax_sdf_core.js``.

Runs inside ``toolpath/pipeline.py`` after trajectory construction so
``SHANK_COLLISION`` and ``RAPID_COLLISION`` against remaining uncut wax are
reported during generation (HTTP 422 / Diagnostics) rather than discovered
mid-playback in the browser worker.

Kept isolated (stdlib + ``numpy`` only) so ``tests/test_module_structure.py``
imports it cleanly under ``python -I``.
"""

from __future__ import annotations

import math
from typing import Any, Callable, Mapping, Sequence

import numpy as np

import stock_geometry

__all__ = [
    "DEFAULT_GRID_N",
    "STOCK_SDF_OFFSET",
    "audit_trajectory",
]

DEFAULT_GRID_N = 128
STOCK_SDF_OFFSET = 1e-3

_BODY_RING_DIRECTIONS = np.array(
    [
        [1.0, 0.0],
        [0.8660254, 0.5],
        [0.5, 0.8660254],
        [0.0, 1.0],
        [-0.5, 0.8660254],
        [-0.8660254, 0.5],
        [-1.0, 0.0],
        [-0.8660254, -0.5],
        [-0.5, -0.8660254],
        [0.0, -1.0],
        [0.5, -0.8660254],
        [0.8660254, -0.5],
    ],
    dtype=np.float64,
)

_DEFAULT_HEAD_CENTER = (9.0, -3.375, 111.0)
_DEFAULT_HEAD_HALF = (20.0, 11.125, 61.0)


def _positive(source: Mapping[str, Any], key: str, fallback: float) -> float:
    raw = source.get(key)
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return fallback
    return value if math.isfinite(value) and value > 0.0 else fallback


def _span(source: Mapping[str, Any], key: str, fallback: tuple[float, float]) -> tuple[float, float]:
    raw = source.get(key)
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        try:
            lo, hi = float(raw[0]), float(raw[1])
        except (TypeError, ValueError):
            return fallback
        if math.isfinite(lo) and math.isfinite(hi) and hi > lo:
            return (lo, hi)
    return fallback


def _tool_params(config: Mapping[str, Any]) -> dict[str, Any]:
    tool = config.get("tool") or {}
    blade_length = _positive(tool, "blade_length_mm", 14.0)
    heated = min(_positive(tool, "heated_length_mm", blade_length), blade_length)
    raw_kerf = tool.get("melt_kerf_mm", 0.4)
    try:
        kerf = float(raw_kerf)
    except (TypeError, ValueError):
        kerf = 0.4
    if not math.isfinite(kerf) or kerf < 0.0:
        kerf = 0.4
    envelope = tool.get("head_envelope") or {}
    center = envelope.get("center_mm")
    half = envelope.get("half_extents_mm")
    head_center = (
        tuple(float(v) for v in center)
        if isinstance(center, (list, tuple)) and len(center) == 3
        else _DEFAULT_HEAD_CENTER
    )
    head_half = (
        tuple(float(v) for v in half)
        if isinstance(half, (list, tuple)) and len(half) == 3
        else _DEFAULT_HEAD_HALF
    )
    return {
        "ht": _positive(tool, "blade_thickness_mm", 1.2) * 0.5,
        "hw": _positive(tool, "blade_width_mm", 6.0) * 0.5,
        "hl": heated * 0.5,
        "heated_length": heated,
        "kerf": kerf,
        "shaft_radius": _positive(tool, "shaft_radius_mm", 2.5),
        "shaft_span": _span(tool, "shaft_span_mm", (14.0, 75.0)),
        "body_radius": _positive(tool, "body_radius_mm", 3.5),
        "body_span": _span(tool, "body_span_mm", (75.0, 140.0)),
        "head_center": head_center,
        "head_half": head_half,
    }


def _body_sample_table(tool: Mapping[str, Any]) -> tuple[np.ndarray, list[str]]:
    """Local ``(n, w, s)`` points for unheated bodies matching ``WaxSDFCore._sampleBodies``."""

    coords: list[tuple[float, float, float]] = []
    bodies: list[str] = []

    def add_cylinder(body: str, radius: float, span: tuple[float, float]) -> None:
        if not (span[1] > span[0] and radius > 0.0):
            return
        for station in range(4):
            s = span[0] + (span[1] - span[0]) * station / 3.0
            coords.append((0.0, 0.0, s))
            bodies.append(body)
            for dn, dw in _BODY_RING_DIRECTIONS:
                coords.append((float(dn) * radius, float(dw) * radius, s))
                bodies.append(body)

    add_cylinder("shaft", float(tool["shaft_radius"]), tool["shaft_span"])
    add_cylinder("body", float(tool["body_radius"]), tool["body_span"])

    hc = tool["head_center"]
    hh = tool["head_half"]
    s0 = float(hc[2]) - float(hh[2])
    s1 = float(hc[2]) + float(hh[2])
    for frac in (0.0, 0.5, 1.0):
        s = s0 + (s1 - s0) * frac
        for fn in (-1.0, 0.0, 1.0):
            for fw in (-1.0, 0.0, 1.0):
                coords.append((float(hc[0]) + fn * float(hh[0]), float(hc[1]) + fw * float(hh[1]), s))
                bodies.append("head")

    return np.asarray(coords, dtype=np.float64), bodies


def _heated_sample_table(tool: Mapping[str, Any]) -> np.ndarray:
    hn = float(tool["ht"]) + float(tool["kerf"])
    hw = float(tool["hw"]) + float(tool["kerf"])
    hl = float(tool["hl"]) + float(tool["kerf"])
    points = [(0.0, 0.0, 0.0)]
    for sn in (-1.0, 1.0):
        for sw in (-1.0, 1.0):
            for ss in (-1.0, 1.0):
                points.append((sn * hn, sw * hw, hl + ss * hl))
    return np.asarray(points, dtype=np.float64)


def _tool_frame(axis: Sequence[float], theta: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    u = np.asarray(axis, dtype=np.float64)
    u_len = float(np.linalg.norm(u))
    u = u / u_len if u_len > 0.0 else np.array([0.0, 0.0, -1.0], dtype=np.float64)
    a_w = np.array([-math.sin(theta), math.cos(theta), 0.0], dtype=np.float64)
    a_n = np.cross(a_w, u)
    n_len = float(np.linalg.norm(a_n))
    a_n = a_n / n_len if n_len > 0.0 else np.array([-math.cos(theta), -math.sin(theta), 0.0], dtype=np.float64)
    return a_n, a_w, u


class _VolumetricStock:
    """Float32 SDF grid matching ``WaxSDFCore`` layout and trilinear queries."""

    def __init__(self, stock: Mapping[str, Any], grid_n: int = DEFAULT_GRID_N) -> None:
        self.stock = stock
        self.h_stock = float(stock.get(stock_geometry.HEIGHT_KEY, 120.0))
        self.n = int(grid_n)
        span_x = 2.0 * stock_geometry.stock_radius_at(0.0, stock)
        span_y = 2.0 * stock_geometry.stock_radius_at(math.pi * 0.5, stock)
        span_target = max(span_x, span_y, self.h_stock)
        self.voxel_size = span_target / max(4, self.n - 4)
        span = self.n * self.voxel_size
        self.ox = -span * 0.5
        self.oy = -span * 0.5
        self.oz = (self.h_stock - span) * 0.5
        self.xs = self.ox + np.arange(self.n, dtype=np.float32) * np.float32(self.voxel_size)
        self.ys = self.oy + np.arange(self.n, dtype=np.float32) * np.float32(self.voxel_size)
        self.zs = self.oz + np.arange(self.n, dtype=np.float32) * np.float32(self.voxel_size)
        self.modified = False
        self.data = self._init_grid()

    def _analytic_sdf(self, points: np.ndarray) -> np.ndarray:
        return stock_geometry.stock_signed_distance(points, self.stock)

    def _init_grid(self) -> np.ndarray:
        gx, gy, gz = np.meshgrid(self.xs, self.ys, self.zs, indexing="ij")
        pts = np.stack([gx, gy, gz], axis=-1).reshape(-1, 3)
        grid = self._analytic_sdf(pts).reshape(self.n, self.n, self.n) + STOCK_SDF_OFFSET
        return np.asarray(grid, dtype=np.float32)

    def query_many(self, points: np.ndarray) -> np.ndarray:
        """Trilinear query for ``(M, 3)`` points matching ``WaxSDFCore.query``."""

        if not self.modified:
            return self._analytic_sdf(points)
        x = points[:, 0]
        y = points[:, 1]
        z = points[:, 2]
        inv_v = 1.0 / self.voxel_size
        gx = (x - self.ox) * inv_v
        gy = (y - self.oy) * inv_v
        gz = (z - self.oz) * inv_v
        n_max = self.n - 1
        in_bounds = (
            (gx >= 0.0) & (gy >= 0.0) & (gz >= 0.0)
            & (gx <= n_max) & (gy <= n_max) & (gz <= n_max)
        )
        out = np.empty(points.shape[0], dtype=np.float64)
        if not np.all(in_bounds):
            mask = ~in_bounds
            out[mask] = self._analytic_sdf(points[mask])
        if np.any(in_bounds):
            gxi = gx[in_bounds]
            gyi = gy[in_bounds]
            gzi = gz[in_bounds]
            i0 = np.minimum(self.n - 2, np.floor(gxi).astype(np.int64))
            j0 = np.minimum(self.n - 2, np.floor(gyi).astype(np.int64))
            k0 = np.minimum(self.n - 2, np.floor(gzi).astype(np.int64))
            fx = gxi - i0
            fy = gyi - j0
            fz = gzi - k0
            d = self.data
            c00 = d[i0, j0, k0] + (d[i0 + 1, j0, k0] - d[i0, j0, k0]) * fx
            c10 = d[i0, j0 + 1, k0] + (d[i0 + 1, j0 + 1, k0] - d[i0, j0 + 1, k0]) * fx
            c01 = d[i0, j0, k0 + 1] + (d[i0 + 1, j0, k0 + 1] - d[i0, j0, k0 + 1]) * fx
            c11 = d[i0, j0 + 1, k0 + 1] + (d[i0 + 1, j0 + 1, k0 + 1] - d[i0, j0 + 1, k0 + 1]) * fx
            c0 = c00 + (c10 - c00) * fy
            c1 = c01 + (c11 - c01) * fy
            out[in_bounds] = c0 + (c1 - c0) * fz
        return out

    def subtract_heated(
        self,
        tip: Sequence[float],
        a_n: np.ndarray,
        a_w: np.ndarray,
        u: np.ndarray,
        tool: Mapping[str, Any],
        *,
        vertical: bool = False,
        cos_t: float = 1.0,
        sin_t: float = 0.0,
    ) -> None:
        ht = float(tool["ht"])
        hw = float(tool["hw"])
        hl = float(tool["hl"])
        heated = float(tool["heated_length"])
        kerf = float(tool["kerf"])
        tx, ty, tz = float(tip[0]), float(tip[1]), float(tip[2])
        if vertical and tz - kerf > self.h_stock + self.voxel_size:
            return
        radial = math.hypot(ht, hw) + kerf
        bx = tx if vertical else tx - float(u[0]) * heated
        by = ty if vertical else ty - float(u[1]) * heated
        bz = tz + heated if vertical else tz - float(u[2]) * heated
        margin = radial + self.voxel_size
        inv_v = 1.0 / self.voxel_size
        i0 = max(0, int(math.floor((min(tx, bx) - margin - self.ox) * inv_v)))
        i1 = min(self.n, int(math.ceil((max(tx, bx) + margin - self.ox) * inv_v)) + 1)
        j0 = max(0, int(math.floor((min(ty, by) - margin - self.oy) * inv_v)))
        j1 = min(self.n, int(math.ceil((max(ty, by) + margin - self.oy) * inv_v)) + 1)
        k0 = max(0, int(math.floor((min(tz, bz) - margin - self.oz) * inv_v)))
        k1 = min(self.n, int(math.ceil((max(tz, bz) + margin - self.oz) * inv_v)) + 1)
        if i0 >= i1 or j0 >= j1 or k0 >= k1:
            return
        zero = np.float32(0.0)
        if vertical:
            # 2D (x, y) + 1D (z) separation: mathematically identical, ~8x faster.
            dx2 = self.xs[i0:i1, None] - np.float32(tx)
            dy2 = self.ys[None, j0:j1] - np.float32(ty)
            ct = np.float32(cos_t)
            st = np.float32(sin_t)
            qn = np.abs(-dx2 * ct - dy2 * st) - np.float32(ht)
            qw = np.abs(-dx2 * st + dy2 * ct) - np.float32(hw)
            qs = np.abs((self.zs[k0:k1] - np.float32(tz)) - np.float32(hl)) - np.float32(hl)
            out_xy2 = np.maximum(qn, zero) ** 2 + np.maximum(qw, zero) ** 2
            in_xy = np.maximum(qn, qw)
            outside = np.sqrt(out_xy2[:, :, None] + (np.maximum(qs, zero) ** 2)[None, None, :])
            inside = np.minimum(np.maximum(in_xy[:, :, None], qs[None, None, :]), zero)
            d_heated = outside + inside - np.float32(kerf)
        else:
            dx = self.xs[i0:i1, None, None] - np.float32(tx)
            dy = self.ys[None, j0:j1, None] - np.float32(ty)
            dz = self.zs[None, None, k0:k1] - np.float32(tz)
            ln = dx * np.float32(a_n[0]) + dy * np.float32(a_n[1]) + dz * np.float32(a_n[2])
            lw = dx * np.float32(a_w[0]) + dy * np.float32(a_w[1]) + dz * np.float32(a_w[2])
            ls = -(dx * np.float32(u[0]) + dy * np.float32(u[1]) + dz * np.float32(u[2]))
            qn = np.abs(ln) - np.float32(ht)
            qw = np.abs(lw) - np.float32(hw)
            qs = np.abs(ls - np.float32(hl)) - np.float32(hl)
            outside = np.sqrt(
                np.maximum(qn, zero) ** 2
                + np.maximum(qw, zero) ** 2
                + np.maximum(qs, zero) ** 2
            )
            inside = np.minimum(np.maximum(np.maximum(qn, qw), qs), zero)
            d_heated = outside + inside - np.float32(kerf)
        sub = self.data[i0:i1, j0:j1, k0:k1]
        np.maximum(sub, -d_heated, out=sub)
        self.modified = True


def _world_points(
    tip: Sequence[float],
    a_n: np.ndarray,
    a_w: np.ndarray,
    u: np.ndarray,
    local: np.ndarray,
) -> np.ndarray:
    return (
        np.asarray(tip, dtype=np.float64)[None, :]
        + local[:, 0:1] * a_n[None, :]
        + local[:, 1:2] * a_w[None, :]
        - local[:, 2:3] * u[None, :]
    )


def _check_bodies(
    stock: _VolumetricStock,
    tip: Sequence[float],
    a_n: np.ndarray,
    a_w: np.ndarray,
    u: np.ndarray,
    body_local: np.ndarray,
    body_names: Sequence[str],
    threshold: float,
) -> tuple[str, float] | None:
    pts = _world_points(tip, a_n, a_w, u, body_local)
    sdfs = stock.query_many(pts)
    hits = np.flatnonzero(sdfs < threshold)
    if hits.size == 0:
        return None
    first = int(hits[0])
    return body_names[first], float(sdfs[first])


def _check_rapid(
    stock: _VolumetricStock,
    prev: Mapping[str, Any],
    curr: Mapping[str, Any],
    heated_local: np.ndarray,
    body_local: np.ndarray,
    body_names: Sequence[str],
    threshold: float,
) -> tuple[str, float] | None:
    a = np.asarray(prev["tip_xyz_wax"], dtype=np.float64)
    b = np.asarray(curr["tip_xyz_wax"], dtype=np.float64)
    ax_a = np.asarray(prev["tool_axis_wax"], dtype=np.float64)
    ax_b = np.asarray(curr["tool_axis_wax"], dtype=np.float64)
    th_a = float(prev.get("theta_s", 0.0))
    th_b = float(curr.get("theta_s", 0.0))
    dist = float(np.linalg.norm(b - a))
    steps = max(1, min(128, int(math.ceil(dist / (0.5 * stock.voxel_size)))))
    for step in range(steps + 1):
        frac = step / steps
        tip = a + (b - a) * frac
        axis = ax_a + (ax_b - ax_a) * frac
        theta = th_a + (th_b - th_a) * frac
        a_n, a_w, u = _tool_frame(axis, theta)
        heated_pts = _world_points(tip, a_n, a_w, u, heated_local)
        heated_sdfs = stock.query_many(heated_pts)
        heated_hits = np.flatnonzero(heated_sdfs < threshold)
        if heated_hits.size > 0:
            return "blade", float(heated_sdfs[int(heated_hits[0])])
        body_hit = _check_bodies(stock, tip, a_n, a_w, u, body_local, body_names, threshold)
        if body_hit is not None:
            return body_hit
    return None


def _select_keyframes(frames: Sequence[Mapping[str, Any]], voxel_size: float) -> list[int]:
    """Keep every rapid/stage boundary plus cutting steps spaced >= 0.35 voxels."""

    n = len(frames)
    if n <= 2:
        return list(range(n))
    step_sq = (0.35 * voxel_size) ** 2
    keep = [0]
    last_tip = frames[0]["tip_xyz_wax"]
    last_theta = float(frames[0].get("theta_s", 0.0))
    last_rapid = bool(frames[0].get("is_rapid", False))
    last_stage = frames[0].get("stage")
    for idx in range(1, n):
        frame = frames[idx]
        rapid = bool(frame.get("is_rapid", False))
        stage = frame.get("stage")
        tip = frame["tip_xyz_wax"]
        theta = float(frame.get("theta_s", 0.0))
        dx = float(tip[0]) - float(last_tip[0])
        dy = float(tip[1]) - float(last_tip[1])
        dz = float(tip[2]) - float(last_tip[2])
        moved = (dx * dx + dy * dy + dz * dz) >= step_sq or abs(theta - last_theta) >= 0.02
        if idx == n - 1 or rapid or last_rapid or stage != last_stage or moved:
            keep.append(idx)
            last_tip = tip
            last_theta = theta
            last_rapid = rapid
            last_stage = stage
    return keep


def audit_trajectory(
    frames: Sequence[Mapping[str, Any]],
    config: Mapping[str, Any],
    *,
    grid_n: int = DEFAULT_GRID_N,
    on_progress: Callable[[float, str], None] | None = None,
) -> dict[str, Any] | None:
    """Replay ``frames`` in a 3D volumetric SDF and return the first collision, if any.

    Stops at the first ``SHANK_COLLISION`` or ``RAPID_COLLISION`` so the
    generator fails fast with the exact frame, body, stage, joints and SDF.
    """

    if len(frames) < 2:
        if on_progress is not None:
            on_progress(1.0, "Volumetric audit")
        return None

    tool = _tool_params(config)
    stock = _VolumetricStock(config.get("stock") or {}, grid_n=grid_n)
    threshold = -0.5 * stock.voxel_size
    body_local, body_names = _body_sample_table(tool)
    body_s = body_local[:, 2]
    min_body_s = float(body_s.min()) if body_s.size else float("inf")
    heated_local = _heated_sample_table(tool)
    indices = _select_keyframes(frames, stock.voxel_size)
    total = max(1, len(indices) - 1)
    stride = max(1, total // 20)
    z_cull = stock.h_stock + stock.voxel_size
    u_vert = np.array([0.0, 0.0, -1.0], dtype=np.float64)

    if on_progress is not None and len(indices) > 2:
        on_progress(0.0, "Volumetric audit")

    for pos in range(1, len(indices)):
        idx = indices[pos]
        prev = frames[indices[pos - 1]]
        curr = frames[idx]
        rapid = bool(curr.get("is_rapid", False))
        if rapid:
            hit = _check_rapid(stock, prev, curr, heated_local, body_local, body_names, threshold)
            if hit is not None:
                body, sdf_val = hit
                return _collision_event("RAPID_COLLISION", idx, curr, body, sdf_val)
        else:
            tip = curr["tip_xyz_wax"]
            axis = curr["tool_axis_wax"]
            theta = float(curr.get("theta_s", 0.0))
            vertical = abs(float(axis[0])) < 1e-9 and abs(float(axis[1])) < 1e-9 and float(axis[2]) < -0.999999
            if vertical:
                cos_t = math.cos(theta)
                sin_t = math.sin(theta)
                tz = float(tip[2])
                if tz + min_body_s <= z_cull:
                    active = np.flatnonzero(body_s <= z_cull - tz)
                    if active.size:
                        a_n = np.array([-cos_t, -sin_t, 0.0], dtype=np.float64)
                        a_w = np.array([-sin_t, cos_t, 0.0], dtype=np.float64)
                        sub_local = body_local[active]
                        pts = _world_points(tip, a_n, a_w, u_vert, sub_local)
                        sdfs = stock.query_many(pts)
                        hits = np.flatnonzero(sdfs < threshold)
                        if hits.size:
                            first_local = int(hits[0])
                            return _collision_event(
                                "SHANK_COLLISION",
                                idx,
                                curr,
                                body_names[int(active[first_local])],
                                float(sdfs[first_local]),
                            )
                stock.subtract_heated(
                    tip,
                    u_vert,
                    u_vert,
                    u_vert,
                    tool,
                    vertical=True,
                    cos_t=cos_t,
                    sin_t=sin_t,
                )
            else:
                a_n, a_w, u = _tool_frame(axis, theta)
                hit = _check_bodies(stock, tip, a_n, a_w, u, body_local, body_names, threshold)
                if hit is not None:
                    body, sdf_val = hit
                    return _collision_event("SHANK_COLLISION", idx, curr, body, sdf_val)
                stock.subtract_heated(tip, a_n, a_w, u, tool)
        if on_progress is not None and len(indices) > 2 and pos % stride == 0:
            on_progress(pos / total, "Volumetric audit")

    if on_progress is not None:
        on_progress(1.0, "Volumetric audit")
    return None


def _collision_event(
    code: str,
    frame_index: int,
    frame: Mapping[str, Any],
    body: str,
    sdf_mm: float,
) -> dict[str, Any]:
    return {
        "code": code,
        "frame": frame_index,
        "body": body,
        "sdf_mm": round(float(sdf_mm), 4),
        "stage": str(frame.get("stage") or "unknown"),
        "pose": {
            "r": round(float(frame.get("r", 0.0)), 3),
            "theta": round(float(frame.get("theta", 0.0)), 3),
            "h": round(float(frame.get("h", 0.0)), 3),
            "phi": round(float(frame.get("phi", 0.0)), 3),
        },
    }

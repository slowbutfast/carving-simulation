"""In-process stock height field ``W(x, y)``: the remaining wax.

The target heightmap ``H`` says where the *surface* is; it says nothing about the
wax still standing beside a cut. A fixed wrist's shaft is 5 mm wide but the
heated blade slot is only 2 mm, so a path that only clears the target lets the
shaft plough through uncut wax. ``W`` closes that gap: it starts at ``H_stock``
inside the stock footprint and ``-inf`` outside, every emitted cut lowers it to
the tip z under the kerf-inflated blade footprint, and every cutting or link
pose must keep its *unheated* silhouette above it.

``W`` only decreases, so checking a vertical descent at its lowest (destination)
pose is sufficient for the whole descent, and a pose that clears stays clear
while it lifts. That is what makes the clearance a construction invariant rather
than something the collision audit has to find later.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence

import numpy as np

import stock_geometry

#: Positions processed at once by :meth:`StockModel.clears`. Tests patch this on
#: ``toolpath.stock_model`` (the module-structure patching rule).
STOCK_MODEL_CHUNK_POSITIONS = 4096


def _cell(config: Mapping[str, Any]) -> float:
    return float(config.get("toolpath", {}).get("heightmap_cell_mm", 0.25))


def _heated_length(config: Mapping[str, Any]) -> float:
    tool = config["tool"]
    return float(tool.get("heated_length_mm", tool["blade_length_mm"]))


def _blade_half_extents(config: Mapping[str, Any]) -> tuple[float, float]:
    """``(radial, tangential)`` half-extents of the kerf-inflated blade box."""

    tool = config["tool"]
    kerf = float(tool["melt_kerf_mm"])
    half_n = 0.5 * float(tool["blade_thickness_mm"]) + kerf
    half_w = 0.5 * float(tool["blade_width_mm"]) + kerf
    return half_n, half_w


def _unheated_samples(config: Mapping[str, Any], silhouette: np.ndarray) -> np.ndarray:
    """The silhouette samples that must never enter wax (shaft, head, body)."""

    heated = _heated_length(config)
    mask = silhouette[:, 2] >= heated - 1e-9
    return np.asarray(silhouette[mask], dtype=np.float64)


def _with_guard_band(
    config: Mapping[str, Any], samples: np.ndarray, margin: float
) -> np.ndarray:
    """Inflate the shaft's clearance disk by ``margin`` mm laterally.

    The design clearance between a shaft edge and a wax step is only the ring
    overlap (0.25 mm), below the resolution of every checker that audits a path
    (the 0.25 mm height field, and ~0.97 mm voxels at the viewer's grid 128), so
    the same pose can pass one and fail another. Testing the shaft at
    ``shaft_radius + margin`` makes the generator's decision robust to that
    quantisation. It only tightens the gate; the blade footprint that ``stamp``
    removes is unchanged.
    """

    tool = config["tool"]
    shaft_radius = float(tool.get("shaft_radius_mm", 0.0))
    if margin <= 0.0 or shaft_radius <= 0.0:
        return samples
    station = float(tool["blade_length_mm"])
    on_shaft = (np.abs(samples[:, 2] - station) < 1e-9) & (
        np.hypot(samples[:, 0], samples[:, 1]) <= shaft_radius + 1e-9
    )
    cell = _cell(config)
    radius = shaft_radius + margin
    ring = [(0.0, 0.0, station)]
    for fraction in (0.5, 1.0):
        r = radius * fraction
        count = max(8, int(math.ceil(2.0 * math.pi * r / cell)))
        for index in range(count):
            angle = 2.0 * math.pi * index / count
            ring.append((r * math.cos(angle), r * math.sin(angle), station))
    return np.vstack([samples[~on_shaft], np.asarray(ring, dtype=np.float64)])


@dataclass
class StockModel:
    """A Cartesian height field of the remaining wax plus the clearance test."""

    grid: np.ndarray  # (nx, ny)
    x0: float
    y0: float
    cell: float
    H_stock: float
    stock: Mapping[str, Any]
    silhouette: np.ndarray  # unheated (a_n, a_w, z_offset)
    tolerance: float
    half_n: float
    half_w: float

    # -- sampling ---------------------------------------------------------
    def sample(self, xs: Any, ys: Any) -> np.ndarray:
        """Nearest-cell wax top at each XY (``-inf`` outside the stock)."""

        xa = np.atleast_1d(np.asarray(xs, dtype=np.float64))
        ya = np.atleast_1d(np.asarray(ys, dtype=np.float64))
        nx, ny = self.grid.shape
        i = np.clip(np.round((xa - self.x0) / self.cell).astype(np.int64), 0, nx - 1)
        j = np.clip(np.round((ya - self.y0) / self.cell).astype(np.int64), 0, ny - 1)
        return self.grid[i, j]

    @staticmethod
    def _xy(rs, theta, a_n, a_w):
        radial = rs - a_n
        return radial * np.cos(theta) - a_w * np.sin(theta), radial * np.sin(theta) + a_w * np.cos(theta)

    # -- clearance --------------------------------------------------------
    def _violation(self, rs: Any, theta: Any, z_tip: Any) -> np.ndarray:
        """Per pose: ``max over samples (W - (z_tip + z_offset) + tolerance)``.

        ``<= 0`` means every unheated sample satisfies
        ``W(xy) <= z_tip + z_offset - tolerance``. Vectorised over samples and
        chunked over positions (``STOCK_MODEL_CHUNK_POSITIONS``).
        """

        r_a = np.atleast_1d(np.asarray(rs, dtype=np.float64))
        t_a = np.atleast_1d(np.asarray(theta, dtype=np.float64))
        z_a = np.atleast_1d(np.asarray(z_tip, dtype=np.float64))
        r_a, t_a, z_a = np.broadcast_arrays(r_a, t_a, z_a)
        shape = r_a.shape
        r_flat = r_a.reshape(-1)
        t_flat = t_a.reshape(-1)
        z_flat = z_a.reshape(-1)
        result = np.empty(r_flat.shape[0], dtype=np.float64)
        a_n = self.silhouette[:, 0][None, :]
        a_w = self.silhouette[:, 1][None, :]
        z_off = self.silhouette[:, 2][None, :]
        chunk = max(1, int(STOCK_MODEL_CHUNK_POSITIONS))
        for start in range(0, r_flat.size, chunk):
            stop = min(start + chunk, r_flat.size)
            cos_t = np.cos(t_flat[start:stop])[:, None]
            sin_t = np.sin(t_flat[start:stop])[:, None]
            radial = r_flat[start:stop, None] - a_n
            xs = radial * cos_t - a_w * sin_t
            ys = radial * sin_t + a_w * cos_t
            wax = self.sample(xs, ys)
            over = wax - (z_flat[start:stop, None] + z_off) + self.tolerance
            result[start:stop] = over.max(axis=1)
        return result.reshape(shape)

    def clears(self, rs: Any, theta: Any, z_tip: Any) -> np.ndarray:
        """Per pose: does every unheated sample stay above the current wax?

        A sample at ``(a_n, a_w, z_offset)`` must satisfy
        ``W(xy) <= z_tip + z_offset - tolerance``.
        """

        return self._violation(rs, theta, z_tip) <= 1e-9

    def clears_segments(
        self,
        rs: Any,
        theta: Any,
        z_tip: Any,
        max_step: float,
        pose_clear: Any | None = None,
    ) -> np.ndarray:
        """Per sample: does it and the segment from the previous sample clear?

        The incoming segment is interpolated linearly in ``(r, theta, z_tip)``
        and probed at most ``max_step`` mm apart in arc length, so a varying
        ``z_tip`` cannot dip into wax between two clear endpoints. The first
        sample has no incoming segment and reduces to :meth:`clears`.

        ``pose_clear`` optionally supplies the caller's already-computed
        per-sample :meth:`clears` result, so the endpoint probes are not run
        twice when the caller has just evaluated them.
        """

        r_a = np.atleast_1d(np.asarray(rs, dtype=np.float64))
        t_a = np.atleast_1d(np.asarray(theta, dtype=np.float64))
        z_a = np.atleast_1d(np.asarray(z_tip, dtype=np.float64))
        r_a, t_a, z_a = np.broadcast_arrays(r_a, t_a, z_a)
        shape = r_a.shape
        r_flat = r_a.reshape(-1)
        t_flat = t_a.reshape(-1)
        z_flat = z_a.reshape(-1)
        if pose_clear is None:
            clear = self.clears(r_flat, t_flat, z_flat).reshape(-1)
        else:
            clear = np.asarray(pose_clear, dtype=bool).reshape(-1).copy()
            if clear.size != r_flat.size:
                raise ValueError("pose_clear must match the pose shape")
        step = float(max_step)
        if r_flat.size < 2 or step <= 0.0:
            return clear.reshape(shape)

        counts = np.empty(r_flat.size - 1, dtype=np.int64)
        for index in range(1, r_flat.size):
            dr = r_flat[index] - r_flat[index - 1]
            arc = math.hypot(
                dr, abs(t_flat[index] - t_flat[index - 1]) * abs(r_flat[index])
            )
            counts[index - 1] = max(1, int(math.ceil(arc / step)))
        interior = counts - 1
        total = int(interior.sum())
        if total:
            segment = np.repeat(np.arange(1, r_flat.size), interior)
            starts = np.repeat(np.cumsum(interior) - interior, interior)
            fraction = (np.arange(total) - starts + 1.0) / counts[segment - 1]
            previous = segment - 1
            blocked = np.zeros(r_flat.size, dtype=np.float64)
            # Smaller blocks than the endpoint probe keep this extra check's
            # allocator high-water below the finishing memory budget.
            block = max(1, min(int(STOCK_MODEL_CHUNK_POSITIONS), 1024))
            for begin in range(0, total, block):
                stop = min(begin + block, total)
                slice_ = slice(begin, stop)
                r_mid = r_flat[previous[slice_]] + fraction[slice_] * (
                    r_flat[segment[slice_]] - r_flat[previous[slice_]]
                )
                t_mid = t_flat[previous[slice_]] + fraction[slice_] * (
                    t_flat[segment[slice_]] - t_flat[previous[slice_]]
                )
                z_mid = z_flat[previous[slice_]] + fraction[slice_] * (
                    z_flat[segment[slice_]] - z_flat[previous[slice_]]
                )
                blocked += np.bincount(
                    segment[slice_],
                    weights=(~self.clears(r_mid, t_mid, z_mid)).astype(np.int64),
                    minlength=r_flat.size,
                )
            clear &= blocked == 0
        return clear.reshape(shape)

    def min_clearance(self, rs: Any, theta: Any, z_tip: Any) -> np.ndarray:
        """Per pose: ``min over samples (z_tip + z_offset - tolerance - W)``.

        Positive means clear with that margin; negative means the shaft is below
        the wax by ``-value``. Used by diagnostics/tests, not the gate.
        """

        return -self._violation(rs, theta, z_tip)


    # -- stamping ---------------------------------------------------------
    def stamp(self, rs: float, theta: float, z_tip: float) -> None:
        """Lower ``W`` to ``z_tip`` under the kerf-inflated blade footprint."""

        cos_t = math.cos(float(theta))
        sin_t = math.sin(float(theta))
        corners_x = []
        corners_y = []
        for a_n in (-self.half_n, self.half_n):
            for a_w in (-self.half_w, self.half_w):
                radial = float(rs) - a_n
                corners_x.append(radial * cos_t - a_w * sin_t)
                corners_y.append(radial * sin_t + a_w * cos_t)
        nx, ny = self.grid.shape
        i_lo = max(0, int(math.floor((min(corners_x) - self.x0) / self.cell)) - 1)
        i_hi = min(nx - 1, int(math.ceil((max(corners_x) - self.x0) / self.cell)) + 1)
        j_lo = max(0, int(math.floor((min(corners_y) - self.y0) / self.cell)) - 1)
        j_hi = min(ny - 1, int(math.ceil((max(corners_y) - self.y0) / self.cell)) + 1)
        if i_hi < i_lo or j_hi < j_lo:
            return
        ii, jj = np.meshgrid(
            np.arange(i_lo, i_hi + 1), np.arange(j_lo, j_hi + 1), indexing="ij"
        )
        x = self.x0 + ii * self.cell
        y = self.y0 + jj * self.cell
        radial = x * cos_t + y * sin_t
        a_n = float(rs) - radial
        a_w = -x * sin_t + y * cos_t
        mask = (np.abs(a_n) <= self.half_n + 1e-9) & (
            np.abs(a_w) <= self.half_w + 1e-9
        )
        if not mask.any():
            return
        targets = self.grid[ii[mask], jj[mask]]
        self.grid[ii[mask], jj[mask]] = np.minimum(targets, float(z_tip))

    def stamp_poses(self, poses: Iterable[Sequence[float]]) -> None:
        """Stamp ``(rs, theta, z_tip)`` poses in order."""

        for rs, theta, z_tip in poses:
            self.stamp(float(rs), float(theta), float(z_tip))


def build(config: Mapping[str, Any], heightmap: Any) -> StockModel:
    """Initialise ``W`` on ``heightmap``'s Cartesian grid."""

    stock = config["stock"]
    height = float(stock["H_stock_mm"])
    half_n, half_w = _blade_half_extents(config)
    tolerance = float(config.get("toolpath", {}).get("shaft_clearance_tol_mm", 0.25))
    unheated = _with_guard_band(
        config,
        _unheated_samples(config, heightmap.silhouette),
        float(config.get("toolpath", {}).get("shaft_lateral_margin_mm", 0.0)),
    )

    nx, ny = heightmap.grid.shape
    grid = np.full((nx, ny), -np.inf, dtype=np.float64)
    xs = heightmap.x0 + np.arange(nx) * heightmap.cell
    ys = heightmap.y0 + np.arange(ny) * heightmap.cell
    xx, yy = np.meshgrid(xs, ys, indexing="ij")
    points = np.column_stack(
        [xx.reshape(-1), yy.reshape(-1), np.zeros(nx * ny, dtype=np.float64)]
    )
    inside = stock_geometry.stock_contains_points(points, stock)
    grid.reshape(-1)[inside] = height

    return StockModel(
        grid=grid,
        x0=float(heightmap.x0),
        y0=float(heightmap.y0),
        cell=float(heightmap.cell),
        H_stock=height,
        stock=stock,
        silhouette=unheated,
        tolerance=tolerance,
        half_n=half_n,
        half_w=half_w,
    )


__all__ = ["STOCK_MODEL_CHUNK_POSITIONS", "StockModel", "build"]

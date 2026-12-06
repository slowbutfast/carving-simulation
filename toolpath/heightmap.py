"""Cartesian target heightmap, tool silhouette and drop-cut heights.

A face-up relief under a vertical (phi = 0) tool is a heightfield. The generator
builds, once per run:

* ``H(x, y)``: the highest target surface under each cell of a Cartesian grid
  (``toolpath.heightmap_cell_mm``), from downward rays, or ``z_floor`` where no
  surface is hit;
* the **tool silhouette** at phi = 0, as ``(a_n, a_w, z_offset)`` samples in the
  tool frame;
* :meth:`Heightmap.drop_cut`: ``D(r, theta) = max over samples (H(xy) - z_offset)``,
  the lowest tip height at which no part of the tool lies below the target.

Sampling the silhouette at query time lets the blade's orientation follow theta
(``a_w = e_theta``) without a fixed dilation kernel.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

import numpy as np
import trimesh

import stock_geometry

#: Positions processed at once by :meth:`Heightmap.drop_cut`. Tests patch this on
#: ``toolpath.heightmap`` (the module-structure patching rule).
HEIGHTMAP_CHUNK_POSITIONS = 4096

#: Downward rays per trimesh call; the ray engine materialises them.
_HEIGHTMAP_RAY_CHUNK = 50_000


def _cell(config: Mapping[str, Any]) -> float:
    return float(config.get("toolpath", {}).get("heightmap_cell_mm", 0.25))


def _disk(
    radius: float,
    z_offset: float,
    cell: float,
    samples: list[tuple[float, float, float]],
) -> None:
    """Append the outer ring (spacing <= cell) and a couple of inner rings.

    A full solid-disk lattice at 0.25 mm would multiply the silhouette into the
    thousands and dominate every drop-cut query. The shaft and body are narrow
    disks, so the ring set below catches their perimeter and centre with ~100
    samples total; a sub-cell target spike strictly inside a ring is bounded by
    the independent GOUGE report.
    """

    if radius <= 0.0:
        samples.append((0.0, 0.0, z_offset))
        return
    for r in (0.0, 0.5 * radius, radius):
        if r <= 0.0:
            samples.append((0.0, 0.0, z_offset))
            continue
        count = max(8, int(math.ceil(2.0 * math.pi * r / cell)))
        for index in range(count):
            angle = 2.0 * math.pi * index / count
            samples.append((r * math.cos(angle), r * math.sin(angle), z_offset))


def silhouette(config: Mapping[str, Any]) -> np.ndarray:
    """The tool's horizontal cross-sections at phi = 0, as ``(a_n, a_w, z_off)``.

    ``z_offset`` is measured upward from the tip along ``+Z``. The blade box
    contributes its ``(thickness + 2 kerf) x (width + 2 kerf)`` footprint at
    ``z_offset = 0``; the shaft, head envelope and body contribute disks/rings
    at the axial station where they start.
    """

    cell = _cell(config)
    tool = config["tool"]
    kerf = float(tool["melt_kerf_mm"])
    heated = float(tool.get("heated_length_mm", tool["blade_length_mm"]))
    half_n = 0.5 * float(tool["blade_thickness_mm"]) + kerf
    half_w = 0.5 * float(tool["blade_width_mm"]) + kerf

    samples: list[tuple[float, float, float]] = []
    # Blade box: a lattice at z_offset 0 (the prism is constant above it).
    n_count = max(1, int(math.ceil((2.0 * half_n) / cell)))
    w_count = max(1, int(math.ceil((2.0 * half_w) / cell)))
    for i in range(n_count + 1):
        a_n = -half_n + 2.0 * half_n * i / n_count
        for j in range(w_count + 1):
            a_w = -half_w + 2.0 * half_w * j / w_count
            samples.append((a_n, a_w, 0.0))

    # Shaft disk from the end of the blade upward.
    shaft_radius = float(tool.get("shaft_radius_mm", 0.0))
    if shaft_radius > 0.0:
        _disk(shaft_radius, float(tool["blade_length_mm"]), cell, samples)

    # Head envelope: its cross-section starts at the head clearance.
    envelope = tool.get("head_envelope")
    clearance = float(tool.get("head_clearance_mm", 0.0))
    if isinstance(envelope, Mapping) and clearance > 0.0:
        half = envelope.get("half_extents_mm")
        if half is not None:
            hn, hw = float(half[0]), float(half[1])
        else:  # pragma: no cover - defensive
            hn = hw = shaft_radius
        # The head is a box well above the relief floor (46.59 mm clearance vs a
        # 35 mm default relief), so it never constrains a valid face-up path.
        # Nine points (corners, edge midpoints and centre) pin its footprint
        # without exploding the silhouette.
        for a_n in (-hn, 0.0, hn):
            for a_w in (-hw, 0.0, hw):
                samples.append((a_n, a_w, clearance))
    elif clearance > 0.0:  # pragma: no cover - config without the envelope
        _disk(shaft_radius, clearance, cell, samples)

    # Body disk from 75 mm upward.
    body_radius = float(tool.get("body_radius_mm", 0.0))
    if body_radius > 0.0:
        _disk(body_radius, 75.0, cell, samples)

    del heated  # the blade prism is constant over [0, heated]; z_offset 0 wins
    return np.asarray(samples, dtype=np.float64)


@dataclass
class Heightmap:
    """A Cartesian target heightmap plus the tool silhouette."""

    grid: np.ndarray  # (nx, ny)
    x0: float
    y0: float
    cell: float
    z_floor: float
    silhouette: np.ndarray  # (n, 3)

    def sample(self, xs: np.ndarray | float, ys: np.ndarray | float) -> np.ndarray:
        """Conservative height at each XY: the max of the four surrounding cells.

        A single nearest cell (or bilinear interpolation) can under-read a steep
        cliff by more than one cell and let the blade gouge; taking the maximum of
        the cells around the sample cannot under-read by more than the local
        variation, at the cost of leaving up to one cell of stock on smooth
        slopes.
        """

        xa = np.atleast_1d(np.asarray(xs, dtype=np.float64))
        ya = np.atleast_1d(np.asarray(ys, dtype=np.float64))
        fx = (xa - self.x0) / self.cell
        fy = (ya - self.y0) / self.cell
        nx, ny = self.grid.shape
        i0 = np.clip(np.floor(fx).astype(np.int64), 0, nx - 1)
        j0 = np.clip(np.floor(fy).astype(np.int64), 0, ny - 1)
        values = [self.grid[i0, j0]]
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                if di == 0 and dj == 0:
                    continue
                i = np.clip(i0 + di, 0, nx - 1)
                j = np.clip(j0 + dj, 0, ny - 1)
                values.append(self.grid[i, j])
        return np.maximum.reduce(values)

    def drop_cut(self, rs: Any, thetas: Any) -> np.ndarray:
        """Drop-cut heights ``D(r, theta)``, vectorised and chunked."""

        r_a = np.atleast_1d(np.asarray(rs, dtype=np.float64))
        theta_a = np.atleast_1d(np.asarray(thetas, dtype=np.float64))
        r_a, theta_a = np.broadcast_arrays(r_a, theta_a)
        shape = r_a.shape
        r_flat = r_a.reshape(-1)
        theta_flat = theta_a.reshape(-1)
        result = np.empty(r_flat.shape[0], dtype=np.float64)
        a_n = self.silhouette[:, 0][None, :]
        a_w = self.silhouette[:, 1][None, :]
        z_off = self.silhouette[:, 2][None, :]
        # Vectorised over the silhouette samples as well; bound the (positions x
        # samples) working set so a large chunk setting cannot balloon memory.
        chunk = max(1, min(int(HEIGHTMAP_CHUNK_POSITIONS), 2_000_000 // max(1, a_n.size)))
        for start in range(0, r_flat.size, chunk):
            stop = min(start + chunk, r_flat.size)
            cos_t = np.cos(theta_flat[start:stop])[:, None]
            sin_t = np.sin(theta_flat[start:stop])[:, None]
            radial = r_flat[start:stop, None] - a_n
            xs = radial * cos_t - a_w * sin_t
            ys = radial * sin_t + a_w * cos_t
            result[start:stop] = (self.sample(xs, ys) - z_off).max(axis=1)
        return result.reshape(shape)


def build(
    mesh: trimesh.Trimesh,
    config: Mapping[str, Any],
    z_floor: float,
    *,
    cell: float | None = None,
) -> Heightmap:
    """Rasterise the target and the tool silhouette into a :class:`Heightmap`."""

    cell_mm = float(cell if cell is not None else _cell(config))
    stock = config["stock"]
    circum = stock_geometry.stock_circumradius(stock)
    sil = silhouette(config)
    padding = float(np.max(np.hypot(sil[:, 0], sil[:, 1]))) if len(sil) else 0.0
    half = circum + padding
    span = 2.0 * half
    count = max(2, int(math.ceil(span / cell_mm)) + 1)
    xs = -half + np.arange(count) * cell_mm
    ys = -half + np.arange(count) * cell_mm
    grid = np.full((count, count), float(z_floor), dtype=np.float64)

    if len(mesh.faces) and len(mesh.vertices):
        top = max(
            float(stock["H_stock_mm"]),
            float(np.max(mesh.vertices[:, 2])) + 1.0,
        )
        xx, yy = np.meshgrid(xs, ys, indexing="ij")
        origins = np.column_stack(
            [xx.reshape(-1), yy.reshape(-1), np.full(count * count, top)]
        )
        directions = np.tile(np.array([0.0, 0.0, -1.0]), (count * count, 1))
        flat = grid.reshape(-1)
        for start in range(0, origins.shape[0], _HEIGHTMAP_RAY_CHUNK):
            stop = min(start + _HEIGHTMAP_RAY_CHUNK, origins.shape[0])
            locations, index_ray, _ = mesh.ray.intersects_location(
                origins[start:stop],
                directions[start:stop],
                multiple_hits=False,
            )
            if len(locations):
                own = start + np.asarray(index_ray, dtype=np.int64)
                flat[own] = np.asarray(locations[:, 2], dtype=np.float64)
        grid = flat.reshape(count, count)

    return Heightmap(
        grid=grid,
        x0=float(xs[0]),
        y0=float(ys[0]),
        cell=cell_mm,
        z_floor=float(z_floor),
        silhouette=sil,
    )


def unreachable_percent(
    mesh: trimesh.Trimesh,
    heightmap: Heightmap,
    z_floor: float,
) -> tuple[float, list[dict[str, float]]]:
    """Share of target surface hidden from a vertical tool, plus samples.

    A surface point is hidden when it lies more than ``2 * cell`` below ``H`` at
    its own XY (an overhang underside). Area-weighted, over the surface above
    ``z_floor``.
    """

    if not len(mesh.faces):
        return 0.0, []
    centres = np.asarray(mesh.triangles_center, dtype=np.float64)
    areas = np.asarray(mesh.area_faces, dtype=np.float64)
    above = centres[:, 2] > float(z_floor)
    total = float(areas[above].sum())
    if total <= 0.0:
        return 0.0, []
    heights = heightmap.sample(centres[:, 0], centres[:, 1])
    # Only downward-facing surface is hidden from above; a vertical wall whose
    # XY projection sits under the top would otherwise be counted as an overhang.
    downward = np.asarray(mesh.face_normals, dtype=np.float64)[:, 2] < -0.1
    hidden = above & downward & (centres[:, 2] < heights - 2.0 * heightmap.cell)
    percent = 100.0 * float(areas[hidden].sum()) / total
    samples = [
        {
            "z_mm": round(float(centres[index, 2]), 4),
            "theta_deg": round(
                math.degrees(
                    math.atan2(float(centres[index, 1]), float(centres[index, 0]))
                ),
                4,
            ),
        }
        for index in np.flatnonzero(hidden)[:500]
    ]
    return percent, samples


def pole_residual(mesh: trimesh.Trimesh, heightmap: Heightmap, radius: float) -> float:
    """Height range of the target inside the pole disk of ``radius``."""

    mask = heightmap.grid > heightmap.z_floor + 1e-9
    if not mask.any():
        return 0.0
    xs = heightmap.x0 + np.arange(heightmap.grid.shape[0]) * heightmap.cell
    ys = heightmap.y0 + np.arange(heightmap.grid.shape[1]) * heightmap.cell
    xx, yy = np.meshgrid(xs, ys, indexing="ij")
    disk = (xx * xx + yy * yy <= float(radius) ** 2) & mask
    if not disk.any():
        return 0.0
    values = heightmap.grid[disk]
    return float(values.max() - values.min())


def relief_floor(config: Mapping[str, Any]) -> float:
    """The floor the generator must not cut below.

    The placement report's ``z_floor`` wins; an unplaced target uses
    ``z_plinth_mm``, raised to the lowest reference height the machine can
    actually reach (``h_min - p - h2``) so no unplaced baseline emits a soft
    limit.
    """

    placement = config.get("target_placement")
    if isinstance(placement, Mapping) and placement.get("z_floor") is not None:
        return float(placement["z_floor"])
    stock = config["stock"]
    plinth = float(stock["z_plinth_mm"])
    h_min = float(config["limits"]["h_limits_mm"][0])
    p = float(config["pivot_to_tip_mm"])
    h2 = float(config["arm_to_pivot_z_mm"])
    return max(plinth, h_min - p - h2 + 0.01)


__all__ = [
    "HEIGHTMAP_CHUNK_POSITIONS",
    "Heightmap",
    "build",
    "pole_residual",
    "relief_floor",
    "silhouette",
    "unreachable_percent",
]

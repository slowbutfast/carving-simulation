"""Extrude the relief heightfield into a watertight, face-up solid.

Split out of :mod:`scan_relief` to keep both modules under the 700-line source
budget (``openspec/changes/add-face-scan-relief-pipeline/architecture.md``, D4).
This module depends on numpy and trimesh only; it never imports :mod:`scan_relief`
at run time, so there is no cycle: :func:`build_solid` duck-types the relief by
the attributes it reads.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import trimesh

if TYPE_CHECKING:  # pragma: no cover - typing only
    from scan_relief import Relief

__all__ = ["build_solid", "solid_from_grid"]


def _border_ring(index: np.ndarray) -> list[int]:
    """The grid border as one closed loop, counter-clockwise from +Z."""

    return np.concatenate(
        [
            index[0, :],
            index[1:, -1],
            index[-1, -2::-1],
            index[-2:0:-1, 0],
        ]
    ).tolist()


def solid_from_grid(
    x_mm: np.ndarray, y_mm: np.ndarray, heights_mm: np.ndarray, floor_mm: float
) -> trimesh.Trimesh:
    """Extrude a heightfield into a watertight, face-up solid in millimetres.

    The grid becomes the top surface, a fan from the grid centre becomes the
    flat bottom at ``floor_mm``, and border edges above the floor get a vertical
    quad. The spec fixes the orientation (the face looks toward +Z and the
    subject's forehead toward +Y), so no axis permutation or flip is applied
    anywhere else: face-space ``(x, y, height)`` is already that frame. Winding
    is corrected once below, if the assembled solid encloses a negative volume.
    """

    x = np.asarray(x_mm, dtype=np.float64)
    y = np.asarray(y_mm, dtype=np.float64)
    heights = np.asarray(heights_mm, dtype=np.float64)
    if heights.shape != (len(y), len(x)) or len(x) < 2 or len(y) < 2:
        raise ValueError("heights_mm must be a 2-D grid matching x_mm and y_mm")
    floor = float(floor_mm)
    ny, nx = heights.shape
    grid_x, grid_y = np.meshgrid(x, y)
    vertices = [np.column_stack([grid_x.ravel(), grid_y.ravel(), heights.ravel()])]
    index = np.arange(nx * ny).reshape(ny, nx)

    quads = np.column_stack(
        [index[:-1, :-1].ravel(), index[:-1, 1:].ravel(),
         index[1:, 1:].ravel(), index[1:, :-1].ravel()]
    )
    faces = [quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]]

    flat_heights = heights.ravel()
    ring = _border_ring(index)
    bottom: dict[int, int] = {}
    extra: list[list[float]] = []
    for position, cell in enumerate(ring):
        if flat_heights[cell] <= floor + 1e-9:
            bottom[position] = int(cell)
        else:
            bottom[position] = len(vertices[0]) + len(extra)
            extra.append([grid_x.ravel()[cell], grid_y.ravel()[cell], floor])

    walls: list[list[int]] = []
    for position, cell in enumerate(ring):
        following = (position + 1) % len(ring)
        next_cell = ring[following]
        low = bottom[position]
        next_low = bottom[following]
        if low != cell:
            walls.append([int(cell), int(low), int(next_low)])
        if next_low != next_cell:
            walls.append([int(cell), int(next_low), int(next_cell)])

    centre = len(vertices[0]) + len(extra)
    extra.append([float(x.mean()), float(y.mean()), floor])
    fan = []
    for position in range(len(ring)):
        following = (position + 1) % len(ring)
        fan.append([centre, bottom[following], bottom[position]])

    if extra:
        vertices.append(np.asarray(extra, dtype=np.float64))
    all_vertices = np.vstack(vertices)
    face_blocks = list(faces) + [np.asarray(fan, dtype=np.int64)]
    if walls:
        face_blocks.insert(len(faces), np.asarray(walls, dtype=np.int64))
    all_faces = np.vstack(face_blocks)
    mesh = trimesh.Trimesh(vertices=all_vertices, faces=all_faces, process=False)
    if float(mesh.volume) < 0.0:
        # The spec requires positive volume; flip the whole solid in one place.
        mesh.invert()
    if not mesh.is_watertight:
        raise ValueError("the relief solid is not watertight")
    if not mesh.is_winding_consistent:
        raise ValueError("the relief solid winding is inconsistent")
    if float(mesh.volume) <= 0.0:
        raise ValueError("the relief solid encloses no positive volume")
    return mesh


def build_solid(relief: Relief) -> trimesh.Trimesh:
    """Extrude the relief, with one cell of solid wall below the floor.

    The grid's border cells sit exactly on the floor, so a rear cap *at* the
    floor would meet the top surface in a zero-thickness knife edge and any
    decimator is then free to eat the outline for no quadric cost (measured:
    12.5 mm of footprint loss at 10,000 faces). One pitch of wall under the rim
    makes it a real crease, which the preset importer's decimation preserves
    (0.12 mm).
    """

    bottom = relief.floor_mm - float(relief.pitch_mm)
    return solid_from_grid(relief.x_mm, relief.y_mm, relief.heights_mm, bottom)

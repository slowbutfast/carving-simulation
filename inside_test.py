"""The single inside-test entry point: "is this point inside the target mesh?".

Every runtime inside test (``tool_model.body_penetrates`` and the gouge scan) goes
through :func:`contains`. It returns exactly what ``mesh.contains`` returns, with
memory bounded per call.

Why it exists. Without ``embreex``, ``Trimesh.contains`` runs trimesh's fallback ray
path: two rays per point, a Python rtree query per ray over a ray bounding box that
admits ~500 of the head's 5,120 triangles, then arrays of 417 bytes per (ray,
triangle) candidate pair. Finishing's largest call carried ~7.7 M pairs, which is the
3.3 GiB peak of the sculpted ``base_head`` ``demo``. The cost is points x candidates,
in both time and memory.

Engines (``ENGINE`` / the ``engine=`` argument):

``"trimesh"``
    ``mesh.contains`` in chunks of ``CHUNK_TRIMESH`` points. Each point's answer
    depends only on its own two rays, so chunking changes memory, not results. This
    is also the rollback path and the answer for delegated rays.

``"bucketed"``
    The same parity test with a better broad phase. trimesh casts one ray along a
    fixed direction ``d`` and its opposite and counts crossings. Project every
    triangle onto the plane perpendicular to ``d``: a ray along ``d`` crosses a
    triangle iff the point's projection lies inside the triangle's projection, so
    binning the projected triangle boxes into a 2D grid is an *exact* broad phase.
    Each point then tests only the handful of triangles in its cell (3-10, against
    ~1,000), with no Python loop per ray.

Exactness. trimesh's narrow phase accepts a hit when the plane is not near-parallel
(``|n.d| > 1e-5``), every barycentric coordinate is in ``(-1e-13, 1 + 1e-13)`` and the
hit is "forward" (distance ``> -1e-6``, so a hit within ~1e-6 of the origin is
counted by *both* rays). It then de-duplicates hits by location and, when the two
directions disagree with hits on both sides, retries in a random unseeded direction.
The bucketed engine computes the same crossing counts but treats everything within a
margin of those rules as *degenerate* and hands that point to trimesh itself:

* a barycentric coordinate within ``BARY_MARGIN`` (1e-7) of zero,
* a hit within ``T_MARGIN`` (1e-5) of the origin along the ray,
* a near-parallel triangle (``|n.d| <= PARALLEL_MARGIN``, ten times trimesh's own
  ``|n.d| <= 1e-5`` cut-off, tested on ``|n.d|`` itself) or a sliver (shadow shape
  ``AREA_RATIO_MIN``, 3D shape ``AREA_RATIO_3D_MIN``) near the point,
* two hits closer than ``HIT_SEPARATION`` along one ray (trimesh would merge them),
* directions that disagree with hits on both sides (trimesh's random retry).

Outside those margins the crossing counts are determined with a safety factor of
~10^4 or more over floating-point error, so the booleans cannot differ from trimesh's.
This depends on trimesh's internals as of the 5.2 series (the ray direction, the
``1e-5`` parallel cut-off, the ``-1e-6`` forward rule, the ``1e-13`` barycentric bounds,
the broken-ray retry, and ``proximity.signed_distance`` asking ``mesh.ray`` for its
sign), which is why ``requirements.txt`` pins ``trimesh>=5.2,<5.3``: bumping that pin
means re-running ``tests/test_inside_test.py`` before trusting the engine.

Sign convention (unchanged): ``True`` means inside the mesh, the same sense as
``trimesh.proximity.signed_distance`` being positive. The wax SDF in
``tool_model.heated_sdf`` is the opposite and states so itself.
"""

from __future__ import annotations

import threading
import weakref
from dataclasses import dataclass
from typing import Any

import numpy as np
import trimesh.bounds

#: Which engine :func:`contains` uses when ``engine`` is not given. Read at call time.
ENGINE = "bucketed"

#: Points per ``mesh.contains`` call on the trimesh engine. Measured workload is
#: ~1,000 candidate pairs per point at 417 B per pair, so 128 points is ~50 MiB typical;
#: the 8,756-point call finishing used to make is ~3 GiB.
CHUNK_TRIMESH = 128
#: Points per call on the bucketed engine (a few candidate pairs per point).
CHUNK_BUCKETED = 8192

#: trimesh's fixed parity-ray direction (``trimesh.ray.ray_util.contains_points``).
#: Deliberately *not* unit length: trimesh's hit parameter is in units of this vector.
TRIMESH_DIRECTION = np.array([0.4395064455, 0.617598629942, 0.652231566745])

#: A barycentric coordinate this close to zero is an edge/vertex hit: delegate.
BARY_MARGIN = 1e-7
#: A hit this close to the origin along the ray is "on the surface": delegate.
#: (trimesh counts hits with distance > -1e-6 in *both* directions.)
T_MARGIN = 1e-5
#: Two hits on one ray closer than this are merged by trimesh's de-duplication.
HIT_SEPARATION = 1e-6
#: trimesh skips a triangle when |n.d| <= 1e-5 (``intersections.planes_lines``); this
#: flags ten times that, and tests |n.d| itself, which is the quantity trimesh tests.
#: A shape ratio cannot stand in for it: for a triangle stretched along the ray the
#: shadow ratio scales as L * |n.d| / w, so a 50 x 0.5 mm needle at |n.d| = 5e-6 has a
#: ratio of 5e-4 and would not be caught.
PARALLEL_MARGIN = 1e-4
#: Shadow area / longest shadow edge^2 below this: the shadow barycentrics are
#: ill-conditioned (an edge-on or sliver shadow).
AREA_RATIO_MIN = 1e-4
#: 3D area / longest 3D edge^2 below this: trimesh solves its barycentrics by Cramer's
#: rule on the 3D triangle, with error ~ eps / sin^2(theta). Since 2A/L^2 <= sin(theta)/4,
#: an unflagged triangle has sin^2(theta) >= 1.6e-5, so that error stays ~1e-11, about
#: 10^4 below BARY_MARGIN. (The shadow ratio cannot see this: a long needle seen end-on
#: has a well-shaped shadow.)
AREA_RATIO_3D_MIN = 1e-3
#: Padding of projected triangle boxes, so near-edge hits still land in the cell.
BOX_PAD = 1e-4
#: Upper bound on grid cells (the grid is coarsened to respect it).
MAX_CELLS = 1 << 22

_COUNTER_KEYS = (
    "calls",
    "points",
    "in_aabb_points",
    "max_points_in_call",
    "candidate_pairs_est",
    "max_pairs_in_call_est",
    "sampled_calls",
    "degenerate_points",
    "index_builds",
    "exact_distance_calls",
)
_counters: dict[str, float] = {key: 0 for key in _COUNTER_KEYS}


def counters() -> dict[str, float]:
    """A copy of the process-local counters (see ``reset_counters``)."""

    return dict(_counters)


def reset_counters() -> None:
    for key in _COUNTER_KEYS:
        _counters[key] = 0


def reset_maxima() -> None:
    """Zero only the per-phase maxima (the probe diffs the additive counters)."""

    _counters["max_points_in_call"] = 0
    _counters["max_pairs_in_call_est"] = 0


# ---------------------------------------------------------------------------
# The bucket index
# ---------------------------------------------------------------------------


def _shadow_basis() -> tuple[np.ndarray, np.ndarray]:
    """Orthonormal ``(e1, e2)`` spanning the plane perpendicular to the ray."""

    d = TRIMESH_DIRECTION / np.linalg.norm(TRIMESH_DIRECTION)
    helper = np.array([1.0, 0.0, 0.0]) if abs(d[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    e1 = np.cross(d, helper)
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(d, e1)
    e2 /= np.linalg.norm(e2)
    return e1, e2


@dataclass
class BucketIndex:
    """Triangles projected along the ray direction and binned into a 2D grid."""

    origin: np.ndarray  # (2,) grid origin in shadow coordinates
    cell_size: float
    nx: int
    ny: int
    cell_start: np.ndarray  # (nx*ny + 1,) CSR offsets
    cell_tris: np.ndarray  # (refs,) triangle ids, grouped by cell
    # Per-triangle shadow geometry (A, B-A, C-A, 1/cross) and plane data.
    a2: np.ndarray  # (F, 2)
    ab2: np.ndarray  # (F, 2)
    ac2: np.ndarray  # (F, 2)
    inv_den: np.ndarray  # (F,)
    normal: np.ndarray  # (F, 3) unit face normals
    plane_offset: np.ndarray  # (F,) n . a
    normal_dot_dir: np.ndarray  # (F,) n . TRIMESH_DIRECTION
    box_lo: np.ndarray  # (F, 2) padded shadow box
    box_hi: np.ndarray  # (F, 2)
    bad: np.ndarray  # (F,) sliver / edge-on triangles
    any_bad: bool
    e1: np.ndarray
    e2: np.ndarray
    cells: int
    nonempty_cells: int
    max_triangles_per_cell: int
    mean_triangles_per_nonempty_cell: float

    @property
    def nbytes(self) -> int:
        return int(
            sum(
                value.nbytes
                for value in self.__dict__.values()
                if isinstance(value, np.ndarray)
            )
        )


def build_index(mesh: Any) -> BucketIndex:
    """Build the bucket index for ``mesh`` (``_get_index`` caches it per mesh state)."""

    _counters["index_builds"] += 1
    e1, e2 = _shadow_basis()
    triangles = np.asarray(mesh.triangles, dtype=np.float64)  # (F, 3, 3)
    count = len(triangles)
    u = triangles @ e1  # (F, 3)
    v = triangles @ e2
    a2 = np.stack((u[:, 0], v[:, 0]), axis=1)
    ab2 = np.stack((u[:, 1] - u[:, 0], v[:, 1] - v[:, 0]), axis=1)
    ac2 = np.stack((u[:, 2] - u[:, 0], v[:, 2] - v[:, 0]), axis=1)
    cross = ab2[:, 0] * ac2[:, 1] - ab2[:, 1] * ac2[:, 0]

    # Sliver / edge-on: tiny shadow area against the longest shadow edge.
    edges = np.stack(
        (
            np.einsum("ij,ij->i", ab2, ab2),
            np.einsum("ij,ij->i", ac2, ac2),
            np.einsum("ij,ij->i", ac2 - ab2, ac2 - ab2),
        ),
        axis=1,
    )
    longest_sq = edges.max(axis=1)

    normals = np.asarray(mesh.face_normals, dtype=np.float64)
    plane_offset = np.einsum("ij,ij->i", normals, triangles[:, 0, :])
    normal_dot_dir = normals @ TRIMESH_DIRECTION

    # 3D shape: the quantity trimesh's Cramer barycentrics are conditioned on.
    edge_ab = triangles[:, 1] - triangles[:, 0]
    edge_ac = triangles[:, 2] - triangles[:, 0]
    edge_bc = triangles[:, 2] - triangles[:, 1]
    longest_sq_3d = np.maximum(
        np.maximum(
            np.einsum("ij,ij->i", edge_ab, edge_ab), np.einsum("ij,ij->i", edge_ac, edge_ac)
        ),
        np.einsum("ij,ij->i", edge_bc, edge_bc),
    )
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.abs(cross) / longest_sq
        ratio_3d = np.linalg.norm(np.cross(edge_ab, edge_ac), axis=1) / longest_sq_3d
        # Each ``~(x >= y)`` also catches 0/0 -> nan.
        bad = (
            ~(ratio >= AREA_RATIO_MIN)
            | ~(ratio_3d >= AREA_RATIO_3D_MIN)
            | ~(np.abs(normal_dot_dir) > PARALLEL_MARGIN)
        )
        inv_den = np.where(bad, 0.0, 1.0 / np.where(cross == 0.0, 1.0, cross))

    box_lo = np.stack((u.min(axis=1), v.min(axis=1)), axis=1) - BOX_PAD
    box_hi = np.stack((u.max(axis=1), v.max(axis=1)), axis=1) + BOX_PAD
    origin = box_lo.min(axis=0)
    extent = box_hi.max(axis=0) - origin
    size = np.sqrt(np.maximum(box_hi - box_lo, 1e-9).prod(axis=1))
    cell_size = float(max(np.median(size), 1e-6))
    # Respect MAX_CELLS by coarsening, never by dropping triangles.
    while (extent[0] / cell_size + 1) * (extent[1] / cell_size + 1) > MAX_CELLS:
        cell_size *= 2.0
    nx = int(np.floor(extent[0] / cell_size)) + 1
    ny = int(np.floor(extent[1] / cell_size)) + 1

    i0 = np.floor((box_lo[:, 0] - origin[0]) / cell_size).astype(np.int64)
    i1 = np.floor((box_hi[:, 0] - origin[0]) / cell_size).astype(np.int64)
    j0 = np.floor((box_lo[:, 1] - origin[1]) / cell_size).astype(np.int64)
    j1 = np.floor((box_hi[:, 1] - origin[1]) / cell_size).astype(np.int64)
    i1 = np.minimum(i1, nx - 1)
    j1 = np.minimum(j1, ny - 1)
    width = i1 - i0 + 1
    height = j1 - j0 + 1
    per_tri = width * height
    total = int(per_tri.sum())

    tri_of_ref = np.repeat(np.arange(count, dtype=np.int64), per_tri)
    first_ref = np.cumsum(per_tri) - per_tri
    local = np.arange(total, dtype=np.int64) - np.repeat(first_ref, per_tri)
    w_rep = np.repeat(width, per_tri)
    cell_i = np.repeat(i0, per_tri) + local % w_rep
    cell_j = np.repeat(j0, per_tri) + local // w_rep
    cell_id = cell_i * ny + cell_j
    order = np.argsort(cell_id, kind="stable")
    cell_tris = tri_of_ref[order].astype(np.int32)
    in_cell = np.bincount(cell_id, minlength=nx * ny)
    cell_start = np.zeros(nx * ny + 1, dtype=np.int64)
    np.cumsum(in_cell, out=cell_start[1:])

    nonempty = int(np.count_nonzero(in_cell))
    return BucketIndex(
        origin=origin,
        cell_size=cell_size,
        nx=nx,
        ny=ny,
        cell_start=cell_start,
        cell_tris=cell_tris,
        a2=a2,
        ab2=ab2,
        ac2=ac2,
        inv_den=inv_den,
        normal=normals,
        plane_offset=plane_offset,
        normal_dot_dir=normal_dot_dir,
        box_lo=box_lo,
        box_hi=box_hi,
        bad=bad,
        any_bad=bool(bad.any()),
        e1=e1,
        e2=e2,
        cells=nx * ny,
        nonempty_cells=nonempty,
        max_triangles_per_cell=int(in_cell.max()) if len(in_cell) else 0,
        mean_triangles_per_nonempty_cell=float(total / max(nonempty, 1)),
    )


@dataclass
class _CacheEntry:
    ref: "weakref.ReferenceType[Any]"
    key: int
    index: BucketIndex


_cache: dict[int, _CacheEntry] = {}
_cache_lock = threading.Lock()


def _get_index(mesh: Any) -> BucketIndex:
    """The mesh's index, rebuilt when trimesh's content hash says the mesh changed.

    ``hash(mesh)`` is the same change detector ``mesh.triangles_tree`` and the ray
    intersector use, so a mesh that trimesh would re-index is re-indexed here too.
    """

    key = int(hash(mesh))
    ident = id(mesh)
    with _cache_lock:
        entry = _cache.get(ident)
        if entry is not None and entry.ref() is mesh and entry.key == key:
            return entry.index
        index = build_index(mesh)

        def _drop(_ref: Any, ident: int = ident) -> None:
            with _cache_lock:
                stale = _cache.get(ident)
                if stale is not None and stale.ref is _ref:
                    del _cache[ident]

        _cache[ident] = _CacheEntry(weakref.ref(mesh, _drop), key, index)
        return index


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def _as_points(points: Any) -> np.ndarray:
    array = np.asarray(points, dtype=np.float64)
    if array.shape == (3,):
        array = array.reshape(1, 3)
    if array.ndim != 2 or array.shape[1] != 3:
        raise ValueError(f"points must be (n, 3), got shape {array.shape}")
    return array


def contains(mesh: Any, points: Any, engine: str | None = None) -> np.ndarray:
    """Per point: is it inside ``mesh``? Same booleans as ``mesh.contains``."""

    name = ENGINE if engine is None else engine
    if name not in ("trimesh", "bucketed"):
        raise ValueError(f"unknown inside-test engine {name!r}")
    array = _as_points(points)
    result = np.zeros(len(array), dtype=bool)
    _counters["calls"] += 1
    _counters["points"] += len(array)
    _counters["max_points_in_call"] = max(_counters["max_points_in_call"], len(array))
    if len(array) == 0:
        return result

    # trimesh culls points outside the mesh AABB with the same strict test before
    # casting any ray; doing it here keeps the work to points that need rays.
    in_box = np.flatnonzero(trimesh.bounds.contains(mesh.bounds, array))
    _counters["in_aabb_points"] += len(in_box)
    if len(in_box) == 0:
        return result

    if name == "trimesh":
        _contains_trimesh(mesh, array, in_box, result)
    else:
        pairs = _contains_bucketed(mesh, array, in_box, result)
        _counters["candidate_pairs_est"] += pairs
        _counters["max_pairs_in_call_est"] = max(_counters["max_pairs_in_call_est"], pairs)
    return result


class _FastRay:
    """Stands in for ``mesh.ray``: ``contains_points`` goes through :func:`contains`."""

    def __init__(self, mesh: Any) -> None:
        self._mesh = mesh

    def contains_points(self, points: Any) -> np.ndarray:
        return contains(self._mesh, points)


class _FastSignMesh:
    """A mesh whose ray-cast inside test is :func:`contains`; everything else is the mesh's."""

    def __init__(self, mesh: Any) -> None:
        self._mesh = mesh
        self.ray = _FastRay(mesh)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._mesh, name)


def signed_distance(mesh: Any, points: Any) -> np.ndarray:
    """``mesh.nearest.signed_distance(points)`` with the fast inside test.

    trimesh takes the sign from the closest triangle's normal where the point projects
    into it, and only falls back to ``mesh.ray.contains_points`` (the slow path) for the
    rest. This runs trimesh's own ``proximity.signed_distance`` unchanged on a proxy
    whose ``ray.contains_points`` is :func:`contains`, which returns the same booleans,
    so the distances are identical and no trimesh code is copied.
    """

    import trimesh.proximity

    _counters["exact_distance_calls"] += 1
    array = _as_points(points)
    if len(array) == 0:  # trimesh's own closest_point cannot take an empty batch
        return np.zeros(0, dtype=np.float64)
    return np.asarray(
        trimesh.proximity.signed_distance(_FastSignMesh(mesh), array), dtype=np.float64
    )


def _contains_trimesh(
    mesh: Any, points: np.ndarray, selected: np.ndarray, result: np.ndarray
) -> None:
    chunk = max(1, int(CHUNK_TRIMESH))
    for start in range(0, len(selected), chunk):
        part = selected[start : start + chunk]
        result[part] = np.asarray(mesh.contains(points[part]), dtype=bool)


def _contains_bucketed(
    mesh: Any, points: np.ndarray, in_box: np.ndarray, result: np.ndarray
) -> int:
    index = _get_index(mesh)
    chunk = max(1, int(CHUNK_BUCKETED))
    pairs = 0
    delegated: list[np.ndarray] = []
    for start in range(0, len(in_box), chunk):
        part = in_box[start : start + chunk]
        answer, degenerate, count = _bucket_chunk(index, points[part])
        result[part] = answer
        pairs += count
        if degenerate.any():
            delegated.append(part[degenerate])
    if delegated:
        hard = np.concatenate(delegated)
        _counters["degenerate_points"] += len(hard)
        _contains_trimesh(mesh, points, hard, result)
    return pairs


def _bucket_chunk(
    index: BucketIndex, points: np.ndarray
) -> tuple[np.ndarray, np.ndarray, int]:
    """``(inside, degenerate, candidate_pairs)`` for one chunk of in-AABB points.

    ``inside`` is only meaningful where ``degenerate`` is False.
    """

    m = len(points)
    inside = np.zeros(m, dtype=bool)
    degenerate = np.zeros(m, dtype=bool)

    pu = points @ index.e1
    pv = points @ index.e2
    ci = np.floor((pu - index.origin[0]) / index.cell_size).astype(np.int64)
    cj = np.floor((pv - index.origin[1]) / index.cell_size).astype(np.int64)
    on_grid = (ci >= 0) & (ci < index.nx) & (cj >= 0) & (cj < index.ny)
    # A shadow outside the grid touches no triangle: no hits either way -> outside.
    cell = np.where(on_grid, ci * index.ny + cj, 0)
    start = index.cell_start[cell]
    counts = np.where(on_grid, index.cell_start[cell + 1] - start, 0)
    total = int(counts.sum())
    if total == 0:
        return inside, degenerate, 0

    point_of = np.repeat(np.arange(m, dtype=np.int64), counts)
    first = np.cumsum(counts) - counts
    slot = np.arange(total, dtype=np.int64) - np.repeat(first - start, counts)
    tri = index.cell_tris[slot].astype(np.int64)

    u = pu[point_of]
    v = pv[point_of]

    if index.any_bad:
        # A sliver or edge-on triangle whose box holds the point: trimesh's own
        # tolerances decide those, so the point is delegated.
        bad = index.bad[tri]
        if bad.any():
            near = (
                (u[bad] >= index.box_lo[tri[bad], 0])
                & (u[bad] <= index.box_hi[tri[bad], 0])
                & (v[bad] >= index.box_lo[tri[bad], 1])
                & (v[bad] <= index.box_hi[tri[bad], 1])
            )
            degenerate[point_of[bad][near]] = True
        keep = ~bad
        point_of, tri, u, v = point_of[keep], tri[keep], u[keep], v[keep]

    # Shadow-plane barycentric coordinates of the point in each candidate triangle.
    du = u - index.a2[tri, 0]
    dv = v - index.a2[tri, 1]
    ab = index.ab2[tri]
    ac = index.ac2[tri]
    inv = index.inv_den[tri]
    lam_b = (du * ac[:, 1] - dv * ac[:, 0]) * inv
    lam_c = (ab[:, 0] * dv - ab[:, 1] * du) * inv
    lam_a = 1.0 - lam_b - lam_c
    low = np.minimum(np.minimum(lam_a, lam_b), lam_c)

    edge = np.abs(low) <= BARY_MARGIN
    if edge.any():
        degenerate[point_of[edge]] = True
    interior = low > BARY_MARGIN
    if not interior.any():
        return inside, degenerate, total

    hit_point = point_of[interior]
    hit_tri = tri[interior]
    # Ray parameter t along TRIMESH_DIRECTION: p + t d lies on the triangle's plane.
    normal_dot_p = np.einsum("ij,ij->i", index.normal[hit_tri], points[hit_point])
    t = (index.plane_offset[hit_tri] - normal_dot_p) / index.normal_dot_dir[hit_tri]

    # Two hits trimesh would merge (or a hit at the origin): delegate the point.
    close = np.abs(t) < T_MARGIN
    if close.any():
        degenerate[hit_point[close]] = True
    order = np.lexsort((t, hit_point))
    sorted_point = hit_point[order]
    sorted_t = t[order]
    same = sorted_point[1:] == sorted_point[:-1]
    twin = same & ((sorted_t[1:] - sorted_t[:-1]) < HIT_SEPARATION)
    if twin.any():
        degenerate[sorted_point[1:][twin]] = True

    forward = np.bincount(hit_point[t > 0.0], minlength=m)
    backward = np.bincount(hit_point[t < 0.0], minlength=m)
    parity_forward = (forward & 1) == 1
    parity_backward = (backward & 1) == 1
    agree = parity_forward == parity_backward
    inside = np.where(agree, parity_forward, False)
    # Directions disagree with hits both ways: trimesh retries in a random direction.
    broken = ~agree & (forward > 0) & (backward > 0)
    degenerate |= broken
    return inside, degenerate, total

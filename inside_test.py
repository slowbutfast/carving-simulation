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
    is also the rollback path.

Sign convention (unchanged): ``True`` means inside the mesh, the same sense as
``trimesh.proximity.signed_distance`` being positive. The wax SDF in
``tool_model.heated_sdf`` is the opposite and states so itself.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import trimesh.bounds

#: Which engine :func:`contains` uses when ``engine`` is not given. Read at call time.
ENGINE = "trimesh"

#: Points per ``mesh.contains`` call on the trimesh engine. Measured workload is
#: ~1,000 candidate pairs per point at 417 B per pair, so 128 points is ~50 MiB typical;
#: the 8,756-point call finishing used to make is ~3 GiB.
CHUNK_TRIMESH = 128
#: Points per call on the bucketed engine (a few candidate pairs per point).
CHUNK_BUCKETED = 8192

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
    array = _as_points(points)
    result = np.zeros(len(array), dtype=bool)
    _counters["calls"] += 1
    _counters["points"] += len(array)
    _counters["max_points_in_call"] = max(_counters["max_points_in_call"], len(array))
    if len(array) == 0:
        return result

    # trimesh culls points outside the mesh AABB with the same strict test before
    # casting any ray; doing it here keeps the chunks to points that need rays.
    in_box = np.flatnonzero(trimesh.bounds.contains(mesh.bounds, array))
    _counters["in_aabb_points"] += len(in_box)
    if len(in_box) == 0:
        return result

    if name == "trimesh":
        _contains_trimesh(mesh, array, in_box, result)
    elif name == "bucketed":
        raise NotImplementedError("the bucketed engine is added in a later step")
    else:
        raise ValueError(f"unknown inside-test engine {name!r}")
    return result


def _contains_trimesh(
    mesh: Any, points: np.ndarray, in_box: np.ndarray, result: np.ndarray
) -> None:
    chunk = max(1, int(CHUNK_TRIMESH))
    for start in range(0, len(in_box), chunk):
        selected = in_box[start : start + chunk]
        result[selected] = np.asarray(mesh.contains(points[selected]), dtype=bool)

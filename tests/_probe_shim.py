"""Workload counters for the phase probe (toolpath-performance, task 1.2).

The probe must report the same counters before and after the optimisation, so
this module exposes one ``snapshot()`` whose keys do not depend on the engine:

* **Before** (no ``inside_test`` module yet, or ``ENGINE == "trimesh"``): this
  shim wraps ``trimesh.Trimesh.contains`` and samples trimesh's rtree broad phase
  to estimate (ray, triangle) candidate pairs.
* **After** (``inside_test`` present): its own counters are read instead; the
  wrapper is not installed, so nothing is counted twice.

Resampling counters (W7) wrap ``toolpath_sim._subdivide_segment`` and
``toolpath_sim._frame_pose``; the batched implementation fills the same keys in
``toolpath_sim.RESAMPLE_STATS`` itself, so ``install`` leaves it alone when that
dictionary exists.

Everything here is probe-only: nothing under ``tests/`` is imported by
production code.
"""

from __future__ import annotations

import contextlib
from typing import Any, Iterator

import numpy as np

#: Every Nth ``contains`` call is replayed through trimesh's broad phase.
CANDIDATE_SAMPLE_EVERY = 20
#: Points replayed per sampled call (the estimate is scaled to the full call).
CANDIDATE_SAMPLE_POINTS = 400

_DEFAULT_DIRECTION = np.array([0.4395064455, 0.617598629942, 0.652231566745])

_contains: dict[str, float] = {}
_resample: dict[str, float] = {}
_gouge: dict[str, float] = {}


def _reset_all() -> None:
    _contains.clear()
    _contains.update(
        calls=0,
        points=0,
        in_aabb_points=0,
        max_points_in_call=0,
        candidate_pairs_est=0.0,
        max_pairs_in_call_est=0.0,
        sampled_calls=0,
        degenerate_points=0,
        index_builds=0,
    )
    _resample.clear()
    _resample.update(
        input_segments=0,
        output_frames=0,
        endpoint_fk_evaluations=0,
        max_depth=0,
        segments_at_depth_cap=0,
    )
    _gouge.clear()
    _gouge.update(exact_distance_calls=0)


_reset_all()


def _sample_pairs(mesh: Any, in_box: np.ndarray, rng: np.random.Generator) -> float:
    """Estimated candidate pairs for ``in_box`` points (two rays each)."""

    from trimesh.ray import ray_triangle

    count = len(in_box)
    if count == 0:
        return 0.0
    take = min(count, CANDIDATE_SAMPLE_POINTS)
    chosen = in_box[rng.choice(count, size=take, replace=False)] if take < count else in_box
    origins = np.vstack((chosen, chosen))
    directions = np.vstack(
        (
            np.tile(_DEFAULT_DIRECTION, (take, 1)),
            np.tile(-_DEFAULT_DIRECTION, (take, 1)),
        )
    )
    candidates, _ray_id = ray_triangle.ray_triangle_candidates(
        ray_origins=origins, ray_directions=directions, tree=mesh.triangles_tree
    )
    return float(len(candidates)) * (count / take)


@contextlib.contextmanager
def install() -> Iterator[None]:
    """Patch the unmodified code paths for the duration of the probe."""

    import trimesh
    import trimesh.bounds
    import trimesh.proximity

    import toolpath_sim

    _reset_all()
    rng = np.random.default_rng(20261130)
    patches: list[tuple[Any, str, Any]] = []

    def patch(owner: Any, name: str, replacement: Any) -> None:
        patches.append((owner, name, getattr(owner, name)))
        setattr(owner, name, replacement)

    try:
        import inside_test  # noqa: F401

        use_engine_counters = True
    except ImportError:
        use_engine_counters = False

    if not use_engine_counters:
        original_contains = trimesh.Trimesh.contains

        def counting_contains(self: Any, points: Any) -> Any:
            array = np.asarray(points, dtype=np.float64).reshape(-1, 3)
            inside_box = array[trimesh.bounds.contains(self.bounds, array)]
            _contains["calls"] += 1
            _contains["points"] += len(array)
            _contains["in_aabb_points"] += len(inside_box)
            _contains["max_points_in_call"] = max(
                _contains["max_points_in_call"], len(array)
            )
            if _contains["calls"] % CANDIDATE_SAMPLE_EVERY == 1 and len(inside_box):
                pairs = _sample_pairs(self, inside_box, rng)
                _contains["sampled_calls"] += 1
                _contains["max_pairs_in_call_est"] = max(
                    _contains["max_pairs_in_call_est"], pairs
                )
                # Scaled to every call from the sampled share.
                _contains["_sampled_pairs"] = _contains.get("_sampled_pairs", 0.0) + pairs
                _contains["_sampled_points"] = _contains.get(
                    "_sampled_points", 0
                ) + len(inside_box)
            return original_contains(self, points)

        patch(trimesh.Trimesh, "contains", counting_contains)

    original_signed = trimesh.proximity.ProximityQuery.signed_distance

    def counting_signed(self: Any, points: Any) -> Any:
        _gouge["exact_distance_calls"] += 1
        return original_signed(self, points)

    patch(trimesh.proximity.ProximityQuery, "signed_distance", counting_signed)

    # Only the pre-PR #7 "before" captures lack ``RESAMPLE_STATS``: there the whole
    # implementation still lived in ``toolpath_sim``, so these private helpers are
    # correctly patched on the facade.  The "after" runs skip this branch.
    if not hasattr(toolpath_sim, "RESAMPLE_STATS"):
        original_subdivide = toolpath_sim._subdivide_segment
        original_frame_pose = toolpath_sim._frame_pose

        def counting_subdivide(first, second, depth, limit, config, out):  # type: ignore[no-untyped-def]
            if depth == 0:
                _resample["input_segments"] += 1
            _resample["max_depth"] = max(_resample["max_depth"], depth)
            if depth == 11:
                # Nodes evaluated at the depth cap (they cannot be split further).
                _resample["segments_at_depth_cap"] += 1
            return original_subdivide(first, second, depth, limit, config, out)

        def counting_frame_pose(frame, config):  # type: ignore[no-untyped-def]
            _resample["endpoint_fk_evaluations"] += 1
            return original_frame_pose(frame, config)

        patch(toolpath_sim, "_subdivide_segment", counting_subdivide)
        patch(toolpath_sim, "_frame_pose", counting_frame_pose)
    try:
        yield
    finally:
        for owner, name, original in reversed(patches):
            setattr(owner, name, original)


def snapshot() -> dict[str, dict[str, float]]:
    """Cumulative counters (callers diff two snapshots for a phase)."""

    contains = dict(_contains)
    try:
        import inside_test

        engine = dict(inside_test.counters())
        for key in contains:
            if key in engine:
                contains[key] = engine[key]
    except ImportError:
        sampled_pairs = contains.pop("_sampled_pairs", 0.0)
        sampled_points = contains.pop("_sampled_points", 0)
        if sampled_points:
            contains["candidate_pairs_est"] = sampled_pairs * (
                contains["in_aabb_points"] / sampled_points
            )
    contains.pop("_sampled_pairs", None)
    contains.pop("_sampled_points", None)

    resample = dict(_resample)
    try:
        import toolpath_sim

        stats = getattr(toolpath_sim, "RESAMPLE_STATS", None)
        if stats is not None:
            resample.update(stats)
    except ImportError:  # pragma: no cover - the probe imports it anyway
        pass
    gouge = dict(_gouge)
    try:
        import inside_test

        # The batched scan calls trimesh's function through inside_test (the shim only
        # wraps the ProximityQuery method), so the engine's own counter is the one.
        gouge["exact_distance_calls"] = max(
            gouge["exact_distance_calls"],
            inside_test.counters().get("exact_distance_calls", 0),
        )
    except ImportError:
        pass
    return {
        "inside_test": contains,
        "resample": resample,
        "gouge": gouge,
    }


MAXIMA = ("max_points_in_call", "max_pairs_in_call_est", "max_depth")


def begin_phase() -> None:
    """Zero the per-phase maxima (additive counters are diffed instead)."""

    for key in ("max_points_in_call", "max_pairs_in_call_est"):
        _contains[key] = 0
    _resample["max_depth"] = 0
    try:
        import inside_test

        reset = getattr(inside_test, "reset_maxima", None)
        if reset is not None:
            reset()
    except ImportError:
        pass
    try:
        import toolpath_sim

        stats = getattr(toolpath_sim, "RESAMPLE_STATS", None)
        if stats is not None:
            stats["max_depth"] = 0
    except ImportError:  # pragma: no cover
        pass


def delta(
    after: dict[str, dict[str, float]], before: dict[str, dict[str, float]]
) -> dict[str, dict[str, float]]:
    """``after - before`` for additive counters, ``after`` for maxima."""

    maxima = set(MAXIMA)
    result: dict[str, dict[str, float]] = {}
    for group, values in after.items():
        result[group] = {}
        for key, value in values.items():
            if key in maxima:
                result[group][key] = value
            else:
                result[group][key] = value - before.get(group, {}).get(key, 0)
    return result

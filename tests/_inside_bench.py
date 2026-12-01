"""Inside-test micro-benchmark (toolpath-performance, metrics B1-B5).

Not part of discovery; skipped unless ``RUN_INSIDE_BENCH=1``. Run through the
runner::

    RUN_INSIDE_BENCH=1 BENCH_LABEL=before SAFE_TEST_AS_KB=6291456 \
        scripts/safe-test.sh tests/_inside_bench.py

Before the optimisation only the ``trimesh`` engine is measured. Once
``inside_test`` exists, the ``bucketed`` engine is measured on the same points and
the agreement count (B5) is recorded.

B1 throughput (points/s); B2 transient allocation of one *unchunked* call against
the point count (this is what produced the 3.3 GiB spike; sizes are capped because
the 8,756-point call finishing makes needs ~3.2 GiB); B3 candidates per ray from
trimesh's broad phase; B4 the bucket index (after only); B5 agreement.

Allocation is measured with ``tracemalloc`` (NumPy reports to it), so the runner's
peak accounting is not disturbed.
"""

from __future__ import annotations

import json
import os
import sys
import time
import tracemalloc
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests import _inside_corpus as corpus  # noqa: E402

THROUGHPUT_POINTS = 20_000
TRIMESH_ALLOC_SIZES = (250, 500, 1000, 2000)
BUCKETED_ALLOC_SIZES = (10_000, 200_000)
CANDIDATE_SAMPLE = 1500


def _timed(function):
    started = time.perf_counter()
    value = function()
    return value, time.perf_counter() - started


def _peak_alloc(function):
    tracemalloc.start()
    try:
        tracemalloc.reset_peak()
        base, _ = tracemalloc.get_traced_memory()
        value = function()
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return value, peak - base


def _candidate_stats(mesh, points):
    """Candidates per ray for trimesh's broad phase (forward and backward ray)."""

    from trimesh.ray import ray_triangle

    origins = np.vstack((points, points))
    directions = np.vstack(
        (
            np.tile(corpus.TRIMESH_DIRECTION, (len(points), 1)),
            np.tile(-corpus.TRIMESH_DIRECTION, (len(points), 1)),
        )
    )
    candidates, ray_id = ray_triangle.ray_triangle_candidates(
        origins, directions, mesh.triangles_tree
    )
    per_ray = np.bincount(ray_id, minlength=len(origins))
    return {
        "rays": int(len(origins)),
        "pairs": int(len(candidates)),
        "mean": round(float(per_ray.mean()), 1),
        "p95": float(np.percentile(per_ray, 95)),
        "max": int(per_ray.max()),
    }


@unittest.skipUnless(os.environ.get("RUN_INSIDE_BENCH") == "1", "set RUN_INSIDE_BENCH=1")
class InsideBench(unittest.TestCase):
    def test_bench(self):
        label = os.environ.get("BENCH_LABEL", "unlabelled")
        out = Path(
            os.environ.get(
                "PHASE_PROBE_OUT",
                ROOT / "openspec" / "changes" / "toolpath-memory" / f"bench-{label}.json",
            )
        )
        mesh, config = corpus.corpus_meshes()["base_head"]
        uniform = corpus.uniform_points(mesh, THROUGHPUT_POINTS, seed=21)
        in_box = uniform[
            np.all(uniform >= mesh.bounds[0], axis=1) & np.all(uniform <= mesh.bounds[1], axis=1)
        ]

        result: dict = {
            "label": label,
            "mesh_faces": int(len(mesh.faces)),
            "throughput_points": THROUGHPUT_POINTS,
            "points_in_aabb": int(len(in_box)),
        }

        # B3: candidates per ray, trimesh broad phase (the bucketed cell figure is below).
        sample = in_box[: min(CANDIDATE_SAMPLE, len(in_box))]
        result["B3_trimesh_candidates_per_ray"] = _candidate_stats(mesh, sample)

        # B1 + B2 for the trimesh engine, chunked exactly as inside_test would.
        reference, seconds = _timed(lambda: corpus.reference_contains(mesh, uniform))
        result["B1_trimesh"] = {
            "seconds": round(seconds, 2),
            "points_per_s": round(THROUGHPUT_POINTS / seconds, 1),
        }
        allocations = {}
        for n in TRIMESH_ALLOC_SIZES:
            points = in_box[:n]
            pairs = _candidate_stats(mesh, points)["pairs"]
            _value, peak = _peak_alloc(lambda p=points: mesh.contains(p))
            allocations[str(n)] = {
                "points": int(len(points)),
                "candidate_pairs": pairs,
                "peak_alloc_mib": round(peak / (1 << 20), 1),
                "bytes_per_pair": round(peak / max(pairs, 1), 1),
            }
        result["B2_trimesh_unchunked_alloc"] = allocations

        try:
            import inside_test
        except ImportError:
            inside_test = None

        if inside_test is not None:
            inside_test.contains(mesh, uniform[:1], engine="bucketed")  # build the index
            inside_test.reset_counters()
            actual, seconds = _timed(
                lambda: inside_test.contains(mesh, uniform, engine="bucketed")
            )
            counters = inside_test.counters()
            result["B1_bucketed"] = {
                "seconds": round(seconds, 3),
                "points_per_s": round(THROUGHPUT_POINTS / seconds, 1),
                "speedup_vs_trimesh": round(
                    result["B1_trimesh"]["seconds"] / max(seconds, 1e-9), 1
                ),
                "candidate_pairs": counters["candidate_pairs_est"],
                "degenerate_points": counters["degenerate_points"],
            }
            result["B5_mismatches"] = int(np.count_nonzero(actual != reference))
            allocations = {}
            for n in BUCKETED_ALLOC_SIZES:
                points = corpus.uniform_points(mesh, n, seed=22)
                _value, peak = _peak_alloc(
                    lambda p=points: inside_test.contains(mesh, p, engine="bucketed")
                )
                allocations[str(n)] = {"points": n, "peak_alloc_mib": round(peak / (1 << 20), 2)}
            result["B2_bucketed_alloc"] = allocations
            build, build_seconds = _timed(lambda: inside_test.build_index(mesh))
            result["B4_index"] = {
                "build_ms": round(build_seconds * 1000.0, 1),
                "bytes": int(build.nbytes),
                "cells": int(build.cells),
                "mean_triangles_per_nonempty_cell": round(
                    float(build.mean_triangles_per_nonempty_cell), 2
                ),
                "max_triangles_per_cell": int(build.max_triangles_per_cell),
            }

        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(f"\ninside-test bench [{label}] -> {out}")
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    unittest.main()

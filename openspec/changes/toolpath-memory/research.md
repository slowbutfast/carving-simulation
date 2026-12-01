## Source material

### 2026-11-21 — D7 phase probe (`test-memory-scoping`, archived)

From `openspec/changes/archive/2026-11-23-test-memory-scoping/phase-probe.json`
(sculpted `presets/base_head.stl`, sliders `{"nose": 1.0, "chin": 0.6, "brow": 0.4}`,
preset `demo`, reference container cgroup v1, 12 GiB, 3 vCPU):

| Phase | Wall (s) | RSS before (MiB) | RSS after (MiB) | Peak RSS (MiB) |
|---|---:|---:|---:|---:|
| `build_roughing` | 0.89 | 85.3 | 91.6 | 175.6 |
| `build_finishing` | 184.49 | 91.6 | 272.8 | 3,313.1 |
| `resample_path` | 31.49 | 266.0 | 266.0 | 3,313.1 |
| `build_trajectory` | 1.21 | 266.0 | 266.0 | 3,313.1 |
| `soft_limit_runs` | 0.07 | 266.0 | 266.0 | 3,313.1 |
| `detect_gouges_detailed` | 28.15 | 266.0 | 294.4 | 3,313.1 |

`frames: 85004`, `unreachable_percent: 16.93548387096774`, `gouge_events: 0`.

The D7 decision in that change's `patch.md`, verbatim: "the multi-GB peak is a
**transient allocation inside `build_finishing`** … No single O(N·M) array with an
obviously safe O(M) replacement was found by inspection; the phi-candidate batches
feed `tool_model.body_penetrates`, and any change there risks changing the pinned
finishing output."

### 2026-11-30 — Developer research prompt (pasted into the planning session)

Summary recommendation, verbatim:

> - Install: `pip install coal libigl` (both ship prebuilt binary wheels for
>   Linux/macOS/Windows with minimal footprint).
> - Keep: Your radial slicing, support-function CL solver, and custom kinematic planner.
> - Expected Result: Runtime drops from ~246 s → ~1.5–3.0 s, and peak memory drops from
>   3,313 MiB → ~350 MiB.

Its three steps, verbatim headings: "Step A: Replace build_finishing Collision Checks
with coal + Precomputed Grid", "Step B: Vectorize resample_path in NumPy (31.5 s →
< 0.2 s)" (using `k = np.ceil(max_corner_disp / 1.0)` uniform subdivision), "Step C:
Replace detect_gouges_detailed with Batched libigl (28.2 s → < 0.5 s)". Its diagnosis,
verbatim: "trimesh.contains() without embreex falls back to pure-Python/NumPy
Möller–Trumbore ray-triangle tests across ~3,000–5,250 sampled points per pose."

### 2026-11-30 — Developer instruction

"ff the openspec change, and then write in runtime metrics that you'll take before
and after to evaluate the newly optimized toolpath generation."

### Raised but not acted on

| Item | Why not in this change |
| :--- | :--- |
| `coal` exact primitive-vs-mesh collision | Changes the collision semantics (exact cylinder/box instead of the ≤ 0.5 mm / ≤ 30° samples the `blade-tool-model` spec mandates), so the toolpath changes. It also misses tool bodies fully inside the wax (see Superseded claims). Revisit only for clearance margins. |
| `libigl` batched signed distance | Not needed: the gouge scan's cost is the per-pose inside-test prefilter, and only penetrating poses need exact distance. |
| `scipy.ndimage.distance_transform_edt` SDF grid | Approximate. Only useful as a conservative prefilter; deferred until Tier 1 metrics show it is needed. |
| `embreex` | float32 rays can flip results near the surface, which breaks byte-identical output. |
| `openvdb`, `pysdf` | Heavier or less robust than what this change needs; no advantage over the bucketed parity test. |
| G-code output | Output format only; unrelated to generation performance. |
| Recalibrating `_PHASE_WEIGHTS` (`toolpath-loading-bar` spec pins `finishing: 0.02 -> 0.77` etc.) | The weights will no longer match the optimised phase shares. This change records the new shares in its metrics; a follow-up change amends the spec. |
| Python per-point overhead in `build_finishing` (`place()`, `validate_joints`, dict building) | Becomes the next ceiling once the inside test is cheap; profile after this change, then decide. |
| Uniform `ceil(d / limit)` subdivision in `resample_path` | Changes the split tree and frame indices (see Superseded claims). |

## Glossary

| Term | Means | Does NOT mean |
| :--- | :--- | :--- |
| inside test | The boolean "is this point inside the target mesh" query, currently `mesh.contains(points)` | A signed distance; a collision test against an exact primitive |
| trimesh fallback ray path | `trimesh.ray.ray_triangle.RayMeshIntersector`, used when `embreex` is absent; rtree broad phase + vectorised narrow phase | Embree; a pure-Python Möller–Trumbore loop |
| candidate pair | One (ray, triangle) pair that survives the broad phase and is tested by the narrow phase | A confirmed hit |
| bucketed parity test | The new inside test: triangles projected onto the plane perpendicular to the ray direction and binned into a 2D grid; each ray tests only its cell's triangles | An approximate or grid-sampled SDF |
| degenerate ray | A ray whose candidate hit lies within ε of a triangle edge/vertex, is near-parallel to a triangle plane, or starts within ε of the surface | A ray that misses the mesh |
| byte-identical | The canonical serialisation of the `ToolpathResult` (frames, diagnostics, `unreachable_percent`, `collision_log`) has the same SHA-256 before and after | "Numerically close"; same frame count only |
| golden digest | That SHA-256 plus summary counts, captured before any production change | A full committed dump of every frame |
| split tree | The binary tree of midpoints `_subdivide_segment` produces for one input segment | Uniform `k`-way subdivision |
| per-phase peak RSS | The resident-set high-water mark reached *within* one phase (VmHWM reset at phase start) | `ru_maxrss`, which is a lifetime maximum and carries the finishing spike into every later phase |
| chunk | A bounded slice of points/poses/segments processed per vectorised call | A thread or a worker process |
| Tier 0 / Tier 1 | Tier 0: chunking, `rtree` runtime dependency, vectorised bisection. Tier 1: bucketed parity test + batched gouge prefilter | Tier 2 (coal exact collision), which is out of scope |

## External research

| Source | What it establishes | Licence | Accessed |
| :--- | :--- | :--- | :--- |
| trimesh 5.2.1 source, `trimesh/ray/ray_util.py` `contains_points` | Two rays per point (`default_direction = [0.4395064455, 0.617598629942, 0.652231566745]` and its negative), `multiple_hits=True`, parity by `np.bincount`, "broken" rays retried with an **unseeded** random direction | MIT | 2026-11-30 |
| trimesh 5.2.1 source, `trimesh/ray/ray_triangle.py` `ray_triangle_candidates`, `ray_triangle_id` | Broad phase builds one axis-aligned box per ray across the mesh bounds and runs `list(tree.intersection(bounds))` in a Python `for` loop per ray; narrow phase materialises `triangles[ray_candidates]` as `(c, 3, 3)` float64 plus normals/barycentrics | MIT | 2026-11-30 |
| https://pypi.org/project/coal/ , https://pypi.org/project/libcoal/ , https://pypi.org/project/cmeel/ | coal recommends conda-forge; PyPI packaging goes through cmeel (pulls cmeel Boost/Eigen). Install size not found | BSD-2 (coal) | 2026-11-30 |
| https://pypi.org/project/libigl/ , https://github.com/libigl/libigl-python-bindings | 2.6.x uses nanobind; project docs say the Python docs are "perennially out of date"; issue reports of fast winding number segfaults on some meshes | MPL-2.0 | 2026-11-30 |
| https://pypi.org/project/embreex/ | 4.4.0.post1 ships cp311 manylinux x86_64 wheels | BSD-2 | 2026-11-30 |
| Failed lookup: coal wheel installed size | Not found in search results; would need `pip download coal --no-deps` | — | 2026-11-30 |

## Candidate tech

| Option | Decision | Reason | Date |
| :--- | :--- | :--- | :--- |
| NumPy bucketed parity test (in-repo module) | **Adopted** | Exact broad phase (see Patterns adopted); no new dependency; can reproduce trimesh's booleans | 2026-11-30 |
| Chunking `mesh.contains` calls | **Adopted** (Tier 0, kept as safety net) | Peak memory scales with points per call; each point's answer is independent of batch composition | 2026-11-30 |
| `rtree` in `requirements.txt` | **Adopted** | Runtime path needs it; currently dev-only | 2026-11-30 |
| coal | Rejected for this change | Semantics change; misses fully buried bodies; heavier install | 2026-11-30 |
| libigl | Rejected | Not needed for a prefilter; maturity concerns | 2026-11-30 |
| embreex | Rejected | float32 near-surface flips break byte-identical | 2026-11-30 |
| scipy EDT grid | Deferred | Approximate; only as conservative prefilter if needed | 2026-11-30 |
| openvdb, pysdf | Rejected | No advantage for static-mesh inside queries | 2026-11-30 |

## Patterns adopted

- **Projection bucketing for ray parity** (standard ray-casting acceleration; no code
  copied): a ray with direction `d` crosses a triangle iff the ray origin's projection
  onto the plane ⟂ `d` lies inside the triangle's projection and the hit parameter is on
  the correct side. Binning projected triangle bounding boxes into a 2D grid is therefore
  an exact broad phase. Lands in a new `inside_test.py`.
- **Forward and backward rays share one lookup**: both lie on one line, so one cell
  lookup serves both; hits split by the sign of the ray parameter.
- **trimesh narrow-phase semantics** (MIT, attribution required if lines are vendored):
  plane intersection, barycentric containment, per-ray unique-location de-duplication
  and the agree / one-freespace / broken classification from `contains_points`.
  Degenerate rays are delegated to `mesh.contains` itself so trimesh remains the
  authority wherever its own result is fragile.
- **Level-order bisection**: the existing recursive midpoint bisection evaluated one
  tree level at a time over arrays, then emitted in depth-first order. Lands in
  `toolpath_sim.resample_path` with a batched FK in `kinematics.py`.
- **Per-phase VmHWM reset**: writing `5` to `/proc/self/clear_refs` resets the
  process's peak RSS (Linux ≥ 4.0), read back from `VmHWM` in `/proc/self/status`.

## Verified facts

| Claim | Value | How verified | Date | Volatility |
| :--- | :--- | :--- | :--- | :--- |
| Baseline `demo` on sculpted base_head | 246 s total; finishing 184.49 s / 3,313.1 MiB peak; resample 31.49 s; gouges 28.15 s; 85,004 frames | Read archived `phase-probe.json` | 2026-11-30 | decays (container-dependent) |
| Finishing's spike is transient | RSS 91.6 → 272.8 MiB across the phase, peak 3,313.1 | Same file | 2026-11-30 | stable |
| Runtime inside-test call sites | `tool_model.body_penetrates` (`tool_model.py:264`) and `_gouge_at_pose` (`toolpath_sim.py:1230`); exact distance at `toolpath_sim.py:1232`, `:1237` | `grep` over non-test `.py` | 2026-11-30 | decays |
| `build_finishing` calls the inside test once per phi-candidate batch per slice, plus `exit_moves` → `_body_clear` per run (twice per candidate exit) | — | Read `toolpath_sim.py:1724-1839`, `:2091-2122` | 2026-11-30 | decays |
| `resample_path` never calls the inside test; each `max_engaged_displacement` runs 2 scalar FKs + 2 `tool_pose` + 2 `heated_corners`; midpoints are recomputed by both child calls | — | Read `toolpath_sim.py:489-608` | 2026-11-30 | decays |
| `_subdivide_segment` midpoint rule | `first + 0.5 * (second - first)` per joint, depth cap 11 | Read `toolpath_sim.py:529-552` | 2026-11-30 | stable |
| Gouge sampling | stride 4 finishing / 50 links; 29 samples per pose (8 corners, 6 face centres, 12 edge midpoints, 3 centreline; confirmed by 21,257 points over 733 calls); shrunken-sample inside test before any signed distance | Read `toolpath_sim.py:132-139`, `:1110-1238` | 2026-11-30 | stable |
| `rtree` is dev-only | listed only in `requirements-dev.txt` | Read requirements files | 2026-11-30 | decays |
| trimesh fallback needs rtree | `ray_triangle_id` uses `tree`; `RayMeshIntersector` passes `mesh.triangles_tree` | Read trimesh 5.2.1 source | 2026-11-30 | decays with trimesh |
| trimesh broad phase is per-ray Python | `for i, bounds in enumerate(bounding): cand = list(tree.intersection(bounds))` | Read trimesh 5.2.1 `ray_triangle.py:303-338` | 2026-11-30 | decays with trimesh |
| trimesh "broken" retry is unseeded | `util.random_generator().random(3)` | Read trimesh 5.2.1 `ray_util.py:105-114` | 2026-11-30 | decays with trimesh |
| No `embreex`, `coal`, `igl`, `pysdf` installed on this machine | none found | Filesystem search of all `site-packages` | 2026-11-30 | decays |
| Phase weights are spec-pinned | `finishing 0.02 -> 0.77`, `resample 0.77 -> 0.90` | Read `openspec/specs/toolpath-loading-bar/spec.md` | 2026-11-30 | stable until amended |
| `_phase_probe.py` default output path is stale | defaults to `openspec/changes/test-memory-scoping/`, which is now archived | Read `tests/_phase_probe.py` | 2026-11-30 | stable |
| `_phase_probe.py` peak column is lifetime `ru_maxrss` | every phase after finishing reports 3,313.1 | Read probe + JSON | 2026-11-30 | stable |
| Default runner budget | `SAFE_TEST_BUDGET_MB=1536`, `SAFE_TEST_AS_KB=4194304` | Read `scripts/safe-test.sh` | 2026-11-30 | decays |
| Short-stock fixture `demo` | 36,415 frames, 26.4 s, 159 MiB peak | Archived `patch.md` §2.3 | 2026-11-30 | decays |
| Probe reproduces the archived short-stock frame count and records distinct per-phase peaks | 36,415 frames; finishing peak 104 MiB vs gouges 158 MiB (a lifetime `ru_maxrss` would show one number) | Ran `tests/_phase_probe.py` on `short_stock` through `scripts/safe-test.sh` (smoke, 24 s) | 2026-12-01 | decays |
| On the short-stock head the finishing phase never reaches the inside test | 379 `body_penetrates` calls over 4,150 poses, 0 `mesh.contains` calls; every body sample lies outside the mesh AABB (e.g. tip z 34.9, shaft z ≥ 41.4 against a head top of 39.0) because the shaft starts 14 mm out along the tilted axis | Counted `Trimesh.contains` and `body_penetrates` around `build_finishing` and printed body-sample bounds for the first poses (scratch script) | 2026-12-01 | stable for this fixture |
| Short-stock `demo` phase shares differ from the base_head baseline | resample 49.6 %, gouges 35.2 %, finishing 8.5 % (24.1 s total) | Same smoke run | 2026-12-01 | decays |
| Short-stock gouge scan: 733 `contains` calls, 21,257 points (6,020 inside the AABB), 299 exact `signed_distance` calls; sampled estimate ≈ 7.2 M candidate pairs, ≈ 24 k pairs in the largest call | — | Same smoke run, `PROBE_COUNTERS` shim (candidate pairs are a sampled estimate) | 2026-12-01 | decays |
| Short-stock resample: 3,100 input segments, 139,456 endpoint FK evaluations, max depth 8 | — | Same smoke run, shim wrappers on `_subdivide_segment` / `_frame_pose` | 2026-12-01 | decays |
| Baseline reproduced on the unmodified code (base_head `demo`, clean runs) | run 1: 230.8 s total, finishing 170.4 s / 3,270.2 MiB peak, resample 28.4 s, trajectory 1.3 s, gouges 27.9 s; run 2: 240.1 s, finishing 176.5 s / 3,276.3 MiB, resample 29.8 s, gouges 29.1 s; 85,004 frames both | `tests/_phase_probe.py` ×2 through `scripts/safe-test.sh` (`metrics-before-base_head-{1,2}.json`) | 2026-12-01 | decays |
| Output is deterministic on the unmodified code | identical digest `5c461c67…` across the two clean runs and the instrumented run; short-stock digest identical across two runs | Compared canonical SHA-256 in the metrics files | 2026-12-01 | stable |
| Run-to-run wall noise | ≈ 3–5 % per phase (finishing 170.4 vs 176.5 s, resample 28.4 vs 29.8 s, gouges 27.9 vs 29.1 s) | Two clean base_head runs | 2026-12-01 | decays |
| head_2 `demo` baseline | 160.4 s total, 94,435 frames; finishing 119.5 s with only a 390.8 MiB peak, resample 31.0 s, gouges 6.0 s | `tests/_phase_probe.py` through the runner (`metrics-before-head_2-1.json`) | 2026-12-01 | decays |
| **Where the time goes (head_2, cProfile, 223.6 s profiled)** | `Trimesh.contains` 70.3 % of total (157.3 s, 3,401 calls); trimesh ray broad phase 52.4 % (117.2 s); rtree `intersection` 2,773,434 calls / 57.5 s; `_get_ids` 92.5 M calls (≈ 33 candidate ids per ray on a 258-face mesh); narrow phase ≈ 38 s; `_subdivide_segment` 22.6 % (181,126 calls); `heated_corners` 362 k calls; `exit_moves` 1.0 %; `place_on_contact`, `validate_joints`, `section_polylines` each < 0.5 % | `tests/_profile_probe.py` through the runner (`profile-before-head_2.txt`); shares are indicative (cProfile inflates Python-heavy code) | 2026-12-01 | decays |
| Finishing inside-test workload (base_head) | 184 calls, 172,593 points (all inside the mesh AABB), largest call 8,756 points; estimated 151.8 M candidate pairs (≈ 880 per point) and 6.36 M in the largest call | `PROBE_COUNTERS=1` run (`metrics-before-base_head-1-counters.json`); pairs are a sampled estimate (10 of 184 calls replayed through trimesh's broad phase) | 2026-12-01 | decays |
| **trimesh allocates 417.2 bytes per candidate pair, linearly** | 250 pts: 96.6 MiB; 500: 203.0; 1,000: 414.5; 2,000: 810.4 (unchunked `mesh.contains` on the 5,120-face head); 417.2-417.7 B/pair at every size. Broad phase returns a mean of 516 candidates per ray (p95 1,875, max 4,395) | `tests/_inside_bench.py` through the runner, `tracemalloc` peak per call (`bench-before.json`) | 2026-12-01 | decays with trimesh |
| **The 3.3 GiB spike is trimesh's candidate arrays** | 6.36 M pairs (largest *sampled* finishing call) x 417.2 B = 2.65 GiB; only 10 of 184 calls were sampled, and the 8,756-point call at ~880 pairs/point is ~7.7 M pairs = ~3.1 GiB, within the measured 3,270-3,306 MiB peak once the ~0.3 GiB of retained state is added | Arithmetic from the measured bytes/pair and the counter run; the remaining gap is the unsampled calls | 2026-12-01 | decays |
| Gouge-scan workload (base_head) | 1,834 `contains` calls of 29 points (26,564 of 53,186 points inside the AABB), 540 exact `signed_distance` calls, ≈ 25.5 M candidate pairs; head_2 and short-stock similar in shape | Counter run | 2026-12-01 | decays |
| Resample workload (base_head) | 7,177 input segments, 325,658 endpoint FK evaluations, max depth 8 | Counter run | 2026-12-01 | decays |
| Finishing progress gaps are long | largest gap between progress callbacks in finishing: 78.9 s (base_head), 12.3 s (head_2) — one slice's work; resample/gouges ≤ 3 s | `PhaseRecorder` cadence in the clean runs | 2026-12-01 | decays |
| `clear_refs` resets also corrupt `ru_maxrss` | the probe's per-phase resets made `ru_maxrss` (and the runner's `peak_rss_mb`) report 304 MiB for a run whose finishing phase peaked at 3,270 MiB | Compared the runner summary line with the per-phase VmHWM | 2026-12-01 | stable (kernel behaviour) |
| **Tier 0 (chunked inside test) alone fixes the memory spike, output unchanged** | base_head `demo` finishing peak: 3,270 MiB -> 525.4 MiB at 256 points/chunk -> **329.6 MiB at 128 points/chunk**; digest `5c461c67…` identical at both; finishing wall 170.4 s -> 143.4 s (256) / 138.3 s (128), total 230.8 s -> 201.8 s / 197.0 s. head_2: finishing peak 390.8 -> 111.8 MiB, digest `15ea9d91…` identical, wall unchanged (119.5 -> 115.2 s) | `tests/_phase_probe.py` through the runner with `ENGINE = "trimesh"` and chunking (`metrics-step2-chunking-*.json`, `metrics-step2-chunk128-base_head-1.json`); each run asserts the golden digest | 2026-12-01 | decays |
| **The bucketed engine matches trimesh and is 563× faster per point** | 20,000 uniform points on the 5,120-face head: 12.2 s (1,639 pts/s) through chunked trimesh vs 0.022 s (922,226 pts/s) bucketed; 0 mismatches; 3 points (0.015 %) delegated; 13.2 candidate pairs per point (trimesh: ≈ 1,000); per-call allocation 12.1 MiB at 10 k points vs 16.7 MiB at 200 k (flat); `tests/test_inside_test.py` 22/22 | `tests/_inside_bench.py` (`bench-after.json`) and the corpus agreement tests through the runner | 2026-12-01 | decays |
| **The agreement test can fail** | corrupting every 40th triangle id in the cell lists gives 69 mismatches on 4,000 points; setting `BARY_MARGIN = T_MARGIN = 0` gives 28 mismatches on 3,000 vertex-aligned rays, while the real margins give 0 (delegating 1,797 of those 3,000 adversarial points); widening the margin to 1e-2 stays exact | Scratch mutation script against the corpus (not committed) | 2026-12-01 | stable |
| **Tier 1 on the full generation, output unchanged** | base_head `demo`: total 230.8 s -> **38.8 s**; finishing 170.4 s / 3,270 MiB -> **3.2 s / 115.9 MiB**; gouges 27.9 -> 3.6 s; resample 28.1 s unchanged and now 72 % of the run; finishing's longest progress gap 78.9 s -> 0.3 s. head_2: total 160.4 -> **43.5 s**; finishing 119.5 -> 5.4 s; gouges 6.0 -> 3.1 s. Both digests identical to the goldens | `tests/_phase_probe.py` through the runner, `metrics-step3-bucketed-*.json`; each run asserts the golden digest | 2026-12-01 | decays |
| **No vectorised formulation of the tool-frame norm is bit-identical to `np.linalg.norm(row)`** | `sqrt(x0²+x1²+x2²)`, `np.linalg.norm(axis=1)`, `einsum` and `add.reduce` each differ from the scalar norm in ≈ 10 % of 300,000 rows (by 1 ulp: the scalar path is a BLAS dot); a per-row `np.dot(r, r)` is bit-identical. The `(n, 8, 3)` displacement norm is bit-identical to the per-pose `axis=1` norm | Scratch comparison on 300,000 random and unit-ish vectors (not committed) | 2026-12-01 | decays with the BLAS build |
| **Level-order bisection reproduces the recursion exactly and is 75× faster** | base_head `demo` resample 28.1 s -> **0.38 s**, longest progress gap 2.2 s -> 0.04 s; total run 230.8 s -> **11.1 s**; digest `5c461c67…` identical. Tests: equality with the frozen recursive reference on the 36,415-frame short-stock path, a depth-capped path (≥ 2,048 pieces), rapid and zero-length segments, the frame-cap count, pass sizes 1/7/100/10,000 and a forced frontier split; batched FK and corners bit-identical over 4,000 random cases each | `tests/test_carver_sim.py` (`TestResampleEquivalence`, `TestBatchedKinematics`) and `tests/_phase_probe.py` (`metrics-step4-resample-base_head-1.json`) through the runner | 2026-12-01 | decays |
| **After Tier 1 the gouge phase is dominated by exact signed distance, not the prefilter** | profile of the base_head run after resampling was rewritten (17.2 s profiled): `_gouge_at_pose` 4.5 s over 2,432 sampled poses; 540 hit poses call `signed_distance`, whose sign fallback `mesh.ray.contains_points` ran trimesh's slow ray path 403 times (2.2 s profiled) | `tests/_profile_probe.py` on base_head through the runner | 2026-12-01 | decays |
| **The slow sign step can be replaced without copying trimesh code** | trimesh's `signed_distance` takes the sign from the closest triangle's normal where the point projects into it and calls `mesh.ray.contains_points` only for the rest. Running trimesh's own function on a proxy whose `ray.contains_points` is `inside_test.contains` returns bit-identical distances on sphere, box, head_2 and base_head over uniform, near-surface and vertex-aligned point sets, and never touches trimesh's slow ray path | `TestFastSignedDistance` through the runner | 2026-12-01 | decays with trimesh |
| **Batched gouge scan reproduces the per-pose scan, output unchanged** | base_head `demo` gouges 27.9 s (before) -> 3.6 s (inside test only) -> **1.8 s**; total run 230.8 s -> **9.2 s**; digest `5c461c67…` identical. Batched samples equal `_heated_gouge_samples` and the batched shrink equals the per-pose shrink bit for bit over 250 random poses; reports equal the per-pose reference on the generated path, on a path with buried blocks, and at chunk sizes 1, 7 and 64 | `TestBatchedGougeEquivalence` and `tests/_phase_probe.py` (`metrics-step5-gouges-base_head-1.json`) through the runner | 2026-12-01 | decays |
| Runner floor counted active page cache as used | cgroup at 11.8 / 12 GiB (4.7 GiB anon + 4.5 GiB active file cache); runner computed 2.3 GiB available against a 4.6 GiB floor; fixed on `fix/safe-test-reclaimable-cache` (60b5124), 8.4 GiB afterwards | Read `memory.stat`, then re-ran the runner after merging the fix | 2026-12-01 | decays |

## Unverified assumptions

| Assumption | Cost to check |
| :--- | :--- |
| ~~The 3.3 GiB spike is the trimesh narrow-phase candidate arrays~~ | **Resolved 2026-12-01**: measured at 417.2 B per candidate pair (Verified facts). What stays unmeasured is the exact largest call (only 10 of 184 finishing calls were replayed) |
| Sculpted base_head has ~5,120 triangles | `(256084 - 84) / 50` assumes binary STL of the *unsculpted* preset; sculpting preserves topology. Confirm with `len(mesh.faces)` in the probe |
| The project environment's trimesh is 5.x with the same `contains_points` | `python -c "import trimesh; print(trimesh.__version__)"` in the project env |
| `/proc/self/clear_refs` accepts `5` in this container | One write in the probe; fallback is a 10 ms RSS-sampling thread |
| NumPy `sin`/`cos` equal `math.sin`/`math.cos` bit-for-bit on this CPU | Compare over the resample input angles; fallback is `np.vectorize(math.sin)` |
| `hash(mesh)` is cheap and changes when vertices/faces change | Read trimesh `Trimesh.__hash__` in the project's version |
| Degenerate-ray delegation keeps the booleans identical to trimesh | The agreement corpus test (tests.md) |
| Average cell occupancy stays ≤ ~20 triangles on the head meshes | Index statistics in the micro-benchmark |

## Superseded claims

| Belief | Why wrong | Replaced by |
| :--- | :--- | :--- |
| "trimesh.contains() without embreex falls back to pure-Python/NumPy Möller–Trumbore" (research prompt) | The narrow phase is vectorised; the cost is the per-ray Python rtree broad phase whose ray AABBs admit most triangles | trimesh fallback ray path, as defined in the Glossary |
| "No single O(N·M) array … was found by inspection" (D7) | The O(rays × candidate triangles) arrays live inside trimesh, not in project code | Unverified assumption 1, profiled in task 1.4 |
| coal "exact" collision can replace the samples (research prompt) | coal tests primitives against a triangle soup, so a body fully inside the solid reports no collision; `_head_points` samples the cross-section centre for exactly that case | Out of scope (Tier 2) |
| Uniform `k = ceil(d / limit)` subdivision is an equivalent vectorisation (research prompt) | Different split points and frame counts; gouge strides index frames | Level-order bisection |
| 246 s → 1.5–3 s (research prompt) | Python per-point work in `build_finishing` remains after the inside test is fixed | No wall-time promise; measured before/after |
| A shape ratio of the projected triangle (`AREA_RATIO_MIN = 1e-4`) dominates trimesh's `\|n.d\| <= 1e-5` skip rule (`inside_test.py`, PR #7 first version) | Only for roughly equilateral triangles. For a triangle stretched along the ray the shadow ratio scales as `L * \|n.d\| / w`: a 50 x 0.5 mm needle at `\|n.d\| = 5e-6` has ratio 5e-4 and is not flagged. A watertight tetrahedron with two such faces gave 5,052 mismatches on 15,495 aimed points (trimesh outside, engine inside). Found in review; the bundled heads have no such faces, so the golden digests could not show it. A second, unobserved gap of the same kind: trimesh's Cramer barycentrics are conditioned on the *3D* triangle, which a shadow ratio cannot see for a needle seen end-on | `PARALLEL_MARGIN = 1e-4` tested on `\|n.d\|` itself, plus `AREA_RATIO_3D_MIN = 1e-3` on the 3D shape (`2A/L² <= sin(theta)/4`, so an unflagged face keeps trimesh's barycentric error near 1e-11, 10^4 under `BARY_MARGIN`); `TestSliversAndParallelFaces` pins both, and disabling them reproduces the 5,052 mismatches |
| coal/libigl ship "with minimal footprint" (research prompt) | coal on PyPI is cmeel-packaged with Boost/Eigen; upstream recommends conda-forge | Candidate tech table |

## Links out

- `openspec/changes/archive/2026-11-23-test-memory-scoping/patch.md` and `phase-probe.json` (baseline evidence)
- `openspec/specs/blade-tool-model/spec.md` (body sampling contract)
- `openspec/specs/test-resource-budget/spec.md` (runner, frame cap)
- `openspec/specs/toolpath-loading-bar/spec.md` (pinned phase weights)
- `AGENTS.md` (test policy)

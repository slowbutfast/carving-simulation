## 1. Test Scaffolding (TDD) and Baseline Capture

No production code changes in this group. Every run goes through `scripts/safe-test.sh`.

- [x] 1.1 Extend `tests/_phase_probe.py` with the metrics in tests.md "Runtime metrics":
  - Done: `tests/_phase_probe.py` (one full generation; phase boundaries from the progress callbacks).
  - `PROBE_TARGET` = `base_head` | `head_2` | `short_stock`;
  - per-phase VmHWM reset via `/proc/self/clear_refs`, with a 10 ms sampler fallback and
    `peak_method` recorded;
  - progress-callback cadence;
  - the environment block;
  - `PHASE_PROBE_OUT` defaulting to `openspec/changes/toolpath-memory/`.
- [x] 1.2 Add the probe-only `mesh.contains` shim for the before-capture: counters W1–W4,
  - Done: `tests/_probe_shim.py`, opt-in via `PROBE_COUNTERS=1` so timing runs stay clean.
  W8, with W4 sampled every 10th call through `ray_triangle_candidates`. Add
  instrumented copies of the reference recursive resampler for W7.
- [x] 1.3 Add `tests/_golden.py`:
  - Done: `tests/_golden.py` (sections plus 64-frame block hashes).
  - canonical `ToolpathResult` serialisation (sorted keys, `repr` floats,
    canonicalisation version);
  - SHA-256 plus the summary-count record;
  - a first-divergence reporter (frame index and field, or diagnostic / collision
    event).
- [x] 1.4 Add `tests/_inside_bench.py` (gated `RUN_INSIDE_BENCH=1`) recording B1–B4
  - Done: `tests/_inside_bench.py` and `tests/_profile_probe.py`; spike attribution measured at 417.2 B per candidate pair (research.md).
  for the trimesh engine. Add one line-level memory profile of `build_finishing` to
  confirm or refute the trimesh-candidate-array attribution of the spike. Record the
  outcome in research.md: move the assumption to Verified facts or Superseded claims.
- [x] 1.5 Verify the unverified assumptions that gate the design, and record each in
  - Done: all five assumptions verified (research.md).
  research.md:
  - project trimesh version and `contains_points` behaviour;
  - `clear_refs` availability;
  - mesh face counts;
  - NumPy vs `math` trig bit-equality over the resample inputs;
  - cost and suitability of `hash(mesh)`.
- [x] 1.6 Capture **before** metrics on unmodified code:
  - Done: `metrics-before-*.json`, `bench-before.json`, `profile-before-head_2.txt`, `tests/fixtures/golden_*.json`; committed in 9d61a46 before any production change.
  - base_head ×2 (check that the digests match), head_2 ×1, short_stock ×1;
  - the micro-benchmark;
  - commit `metrics-before-*.json`, `bench-before.json` and the golden digest records
    (`tests/fixtures/golden_*.json`) before any production commit.
- [x] 1.7 Write `tests/test_inside_test.py`: agreement corpus, memory-per-call bound,
  - Done: `tests/test_inside_test.py` (fails on import until `inside_test.py` exists).
  index lifecycle, edge cases, engine switch. These fail until `inside_test.py` exists.
- [x] 1.8 Add to `tests/test_carver_sim.py`:
  - Done: `tests/_reference.py` and the new classes in `tests/test_carver_sim.py`; the golden and equivalence tests pass on unmodified code, the rest fail on missing APIs.
  - the reference recursive resampler (moved from production into the test module as
    the oracle), resample equivalence, frame-cap count and batched-FK parity tests;
  - the per-pose reference gouge scan, batched-gouge equivalence and gouge-cancellation
    tests;
  - the short-stock golden digest test (passes now; guards every later step).
- [x] 1.9 Add heavy-tier tests: base_head and head_2 golden digests (pass now), and the
  - Done: heavy golden digests (base_head, head_2) and `TestFinishingMemoryBudget` added. The heavy tier was not run here; the 3,270 MiB baseline in the probe already shows the budget test failing.
  finishing per-phase peak ≤ 512 MiB test (fails now at about 3,313 MiB). Run the
  touched files and confirm the expected failures and passes.

## 2. Tier 0: Chunked Inside Test and Runtime Dependency

- [x] 2.1 Create `inside_test.py`:
  - Done: `inside_test.py` with the trimesh engine, per-engine chunk constants (`CHUNK_TRIMESH = 128`, `CHUNK_BUCKETED = 8192`) and process-local counters. `engine="bucketed"` raises `NotImplementedError` until group 3.
  - `contains(mesh, points)` with `ENGINE = "trimesh"`;
  - per-engine chunking (`CHUNK_TRIMESH = 256`, `CHUNK_BUCKETED = 8192`);
  - process-local counters (calls, points, in-AABB points, candidate pairs, delegated
    points, index builds) with read and reset helpers.
- [x] 2.2 Route `tool_model.body_penetrates` and `toolpath_sim._gouge_at_pose` through
  - Done: `tool_model.body_penetrates` and `toolpath_sim._gouge_at_pose` call `inside_test.contains`; sampling and sign convention untouched.
  `inside_test.contains`. Leave the sampling and sign convention untouched.
- [x] 2.3 Add `rtree>=1.1` to `requirements.txt`. Keep it in `requirements-dev.txt` for
  - Done: `rtree>=1.1` moved from `requirements-dev.txt` to `requirements.txt`; `TestRuntimeDependencies` guards it.
  the thickness test comment, or point that comment at the runtime requirement.
- [x] 2.4 Run `tests/test_tool_model.py`, `tests/test_carver_sim.py` and
  - Done: `tests/test_tool_model.py` passes; base_head and head_2 probe runs reproduce the golden digests (finishing peak 3,270 -> 329.6 MiB on base_head). The short-stock golden cannot guard this step because that fixture never reaches the inside test.
  `tests/test_inside_test.py` (trimesh-engine cases). The short-stock digest must still
  match.

## 3. Tier 1: Bucketed Parity Engine

- [x] 3.1 Implement the per-mesh bucket index:
  - Done: `build_index` / `_get_index` in `inside_test.py` (grid sized from the median projected box; CSR; id+weakref+`hash(mesh)` cache). On the 5,120-face head: 4 ms to build, 753 KB, 1,368 cells, mean 18.1 and max 45 triangle references per non-empty cell, 13.6 candidate pairs per queried point.
  - basis ⟂ trimesh's default direction;
  - per-triangle projected bounding boxes;
  - uniform grid sized for about 4 references per non-empty cell;
  - CSR arrays;
  - `WeakKeyDictionary` cache keyed on the content hash, with the fallback key from
    architecture D4.
- [x] 3.2 Implement the narrow phase:
  - Done: shadow-plane barycentrics, ray parameter `t`, forward/backward parity and trimesh's agree / one-free-space / broken classification.
  - AABB cull;
  - cell lookup and CSR expansion;
  - signed `t`, barycentric containment and per-ray location de-duplication;
  - forward and backward parity;
  - agree / one-freespace / broken classification.
- [x] 3.3 Implement degenerate-ray detection (`ε_b`, `ε_n`, `ε_t`, broken) and delegation
  - Done: margins `BARY_MARGIN`, `T_MARGIN`, `HIT_SEPARATION`, `AREA_RATIO_MIN` and delegation to chunked `mesh.contains`. The adapted logic is trimesh's classification only; no trimesh code was copied, so no attribution is needed.
  to chunked `mesh.contains`. Add trimesh MIT attribution if any lines are adapted.
- [x] 3.4 Switch `ENGINE = "bucketed"`. Run `tests/test_inside_test.py` (zero
  - Done: `ENGINE = "bucketed"`. `tests/test_inside_test.py` 22/22, `tests/test_tool_model.py` passes, base_head and head_2 digests identical.
  mismatches), `tests/test_tool_model.py` and `tests/test_carver_sim.py` (the short-stock
  digest must match).

## 4. Level-Order Resampling

- [x] 4.1 Add `kinematics.forward_kinematics_batch` mirroring the scalar operation order.
  - Done: `kinematics.forward_kinematics_batch`, bit-identical to the scalar FK over 4,000 random cases. NumPy `sin`/`cos` match `math.sin`/`math.cos` here, so no `np.vectorize` fallback was needed (a guard test pins the premise).
  Use the `np.vectorize(math.sin/cos)` fallback if task 1.5 found that NumPy trig
  differs.
- [x] 4.2 Add a batched heated-corner computation that reproduces `tool_pose` and
  - Done: `tool_model.tool_pose_batch` and `heated_corners_batch`. The two normalisations use a per-row `np.dot` because every vectorised norm differs from `np.linalg.norm(row)` in ≈ 10 % of rows (research.md).
  `heated_corners` bit for bit, verified against the scalar path in a test.
- [x] 4.3 Rewrite `resample_path`:
  - Done: `toolpath_sim.resample_path` rewritten (passes of `RESAMPLE_CHUNK_SEGMENTS = 512`, path keys for depth-first order, shared endpoint corners, frontier guard `RESAMPLE_MAX_FRONTIER`, `RESAMPLE_STATS` counters); `_subdivide_segment` and `_interpolate_joint` removed from production and kept as the oracle in `tests/_reference.py`.
  - segment chunks of `S = 4096`;
  - level-order bisection with path keys and the depth cap of 11;
  - `_interpolate_joint`-identical midpoints;
  - depth-first emission;
  - exact-count `FrameCapExceededError`;
  - per-chunk progress.
- [x] 4.4 Run `tests/test_carver_sim.py`: resample equivalence, frame cap, progress, and
  - Done: `TestResampleEquivalence` (8 tests, including pass-size and frontier-guard cases) and `TestBatchedKinematics` pass; base_head digest identical, resample 28.1 -> 0.38 s.
  the short-stock digest.

## 5. Batched Gouge Prefilter

- [x] 5.1 Vectorise the 29-sample generation across a pose chunk (`G = 1024`). Use the
  - Done: `_gouge_local_table` and `_gouge_pose_samples` (frames from the scalar `_pose_for_axis`, samples in the scalar operand order, bit-identical over 250 random poses) and `_shrink_samples`.
  scalar `_pose_for_axis` for frames if bit-parity of the vectorised frame cannot be
  shown.
- [x] 5.2 Run one `inside_test.contains` call per chunk on the shrunken samples, after
  - Done: one `inside_test.contains` call per chunk of `GOUGE_CHUNK_POSES = 1024` poses. Exact distance runs only for poses whose shrunken samples touch the mesh, through `inside_test.signed_distance` (trimesh's own function on a proxy whose ray cast is the fast engine, bit-identical) instead of the plan's plain `signed_distance` call, because the profile showed the slow sign fallback dominated the phase.
  the existing AABB reject. Run exact `signed_distance` and `on_surface` per hit pose,
  in order, with the same argument shapes as today.
- [x] 5.3 Feed the per-pose results into the unchanged run-grouping. Share the core with
  - Done: `_scan_gouges` is the shared core of `detect_gouges` and `detect_gouges_detailed`; the run-grouping is the original code, unchanged. Progress and cancellation fire at chunk boundaries.
  `detect_gouges`, and keep progress and cancellation at chunk boundaries.
- [x] 5.4 Run `tests/test_carver_sim.py`: gouge equivalence, cancellation, the public
  - Done: `TestBatchedGougeEquivalence` (8 tests) and `TestFastSignedDistance` (4 tests) pass; base_head digest identical, gouges 3.6 -> 1.8 s.
  `detect_gouges` contract, and the short-stock digest.

## 6. After Capture

- [x] 6.1 Capture **after** metrics with the tests.md commands: base_head ×3, head_2 ×1,
  - Done: base_head x3 clean, one counter run, head_2, short-stock and the `ENGINE=trimesh` rollback run (`metrics-after-*.json`); every run asserted its golden digest. `bench-after.json` covers both engines.
  short_stock ×1, and the micro-benchmark with both engines. Commit
  `metrics-after-*.json` and `bench-after.json`.
- [x] 6.2 Build the before/after comparison table (format in tests.md). Explain every
  - Done: `scripts/compare_metrics.py` builds the tables from the committed JSON (embedded in verification.md). Every expectation was met (finishing 55x, resample 77x, gouges 16x; budgets passed). Measured phase shares are recorded for the `_PHASE_WEIGHTS` follow-up.
  missed expectation (P1, B1, W5) with counter evidence. Record the measured phase
  shares for the `_PHASE_WEIGHTS` follow-up in research.md "Raised but not acted on".

## 7. Verification & Empirical Audit

- [x] 7.1 Run the default tier once with `scripts/safe-test.sh`. It must show
  - Done: default tier 238 OK (24 skipped), `peak_rss_mb=469`, `wall_s=217`; Node 43 pass / 1 skipped.
  `peak_rss_mb <= 1536` and `wall_s <= 600`. Then run `scripts/safe-test.sh --node`.
- [x] 7.2 Run the heavy tier once:
  - Done with a deviation: the prescribed 8 GiB command is refused by the runner on this container (9,216 MiB floor, 8,185 available); run with a 6 GiB cap and the default 1,536 MiB budget: 230 OK (6 skipped), `peak_rss_mb=486`, `wall_s=263`. One latent test defect (a default-tier meta-test that cannot pass under the heavy flag) was fixed to get there; see verification.md.
  `RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=8388608 SAFE_TEST_MIN_AVAIL_MB=9216 SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh`.
  The base_head and head_2 digests must match, and the finishing peak must be
  ≤ 512 MiB.
- [x] 7.3 Run the runtime-only install check (`requirements.txt` only, head_2 `demo`)
  - Done: fresh venv from `requirements.txt` generates head_2 `demo` (negative control reproduces the `rtree` ImportError); end-to-end over the real server (12 s, monotonic progress, cancel in 0.53 s). The browser UI check was not possible here.
  and the manual UI checks in tests.md.
- [x] 7.4 Populate `verification.md`:
  - Done: `verification.md` (audit matrix, resolved assumptions, naming audit, hypotheses that proved wrong, deferrals, verbatim logs, tables, 60-second re-verification).
  - Requirement Adherence Audit Matrix (every `toolpath-performance` requirement and
    scenario → evidence);
  - the before/after metrics table;
  - resolved assumptions (research.md updated);
  - verbatim runner summary lines and execution logs.

## 8. PR review fixes (PR #7)

- [x] 8.1 Reproduce the review's near-parallel needle repro (5,052 mismatches on 15,495 aimed points) before changing anything
- [x] 8.2 Flag `|n·d| <= PARALLEL_MARGIN` and 3D slivers (`AREA_RATIO_3D_MIN`) in `inside_test.build_index`; correct the docstring and the comment that claimed the shadow ratio dominates trimesh's rule
- [x] 8.3 Add `TestSliversAndParallelFaces` (needle tetrahedron, the `|n·d|` margin, a 3D sliver, healthy faces unflagged); confirm margins off reproduces the failure and on gives 0 mismatches
- [x] 8.4 Pin `trimesh>=5.2,<5.3` with a comment; note in `inside_test.py` that a bump means re-running the agreement corpus
- [x] 8.5 Note that the goldens are platform-specific (aarch64); tick `safe-test-reclaimable-cache` task 3.1 with the hand computation
- [x] 8.6 Re-run the default tier (242 OK) and the heavy tier (242 OK); update verification.md

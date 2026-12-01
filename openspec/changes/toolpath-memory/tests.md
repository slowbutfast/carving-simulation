## Automated Tests

All runs go through `scripts/safe-test.sh` (AGENTS.md). During implementation, run only
the touched files. The default tier must pass with `peak_rss_mb <= 1536` and
`wall_s <= 600`.

- `scripts/safe-test.sh tests/test_inside_test.py`:
  - **Agreement corpus.** `inside_test.contains` equals `mesh.contains` on the
    sculpted base_head, `head_2`, a sphere and an axis-aligned box. The point sets are:
    uniform points in bounds expanded by 5 mm; points within ±1e-6 mm of the surface;
    points on rays through mesh vertices along trimesh's default direction; body samples
    of poses deliberately placed in, on and above each mesh; the body samples the
    `head_2` `demo` generates; and the shrunken gouge samples of the short-stock `demo`.
    Zero mismatches are allowed. The delegated-point count is reported. The short-stock
    `demo` contributes **no** body samples: its shaft starts 14 mm out along the axis,
    which clears a 29 mm head, so `body_penetrates` never reaches the inside test there.
  - **Memory per call.** The peak RSS increase at 10k and at 200k points differs by at
    most the result arrays plus 32 MiB.
  - **Index lifecycle.** The index is built once for repeated queries
    (`index_builds == 1`) and rebuilt after the vertices are translated, and the second
    query reflects the moved geometry.
  - **Edge cases.** Empty input gives an empty result. Points all outside the bounds
    give all `False` with zero candidate pairs. Inputs of shape `(n, 3)` and `(3,)` are
    handled.
  - **Engine switch.** `ENGINE = "trimesh"` yields identical booleans, which is the
    rollback path.
- `scripts/safe-test.sh tests/test_tool_model.py`:
  - The existing `TestBodyCollision` tests still pass through the new entry point,
    including the shaft-versus-wall threshold at 2.0 mm and 3.0 mm.
  - `body_penetrates` gives identical per-pose results with `ENGINE = "trimesh"` and
    `"bucketed"` on randomised poses placed in and around the short-stock head (not poses
    from its generated path, which never reach the inside test).
- `scripts/safe-test.sh tests/test_carver_sim.py`:
  - **Resample equivalence.** `resample_path` equals the retained reference recursive
    bisection, element for element, on the short-stock roughing plus finishing joints,
    including rapid limits and segments that reach depth 11.
  - **Frame cap.** `FrameCapExceededError` carries the reference count and an unchanged
    `diagnostic()` (extends `TestResampleFrameCap`).
  - **Batched FK parity.** `forward_kinematics_batch` is bit-identical to scalar
    `forward_kinematics` over the resample inputs.
  - **Gouge equivalence.** The batched `detect_gouges_detailed` equals the per-pose
    reference `GougeReport` on the existing gouge-detection fixture, which buries the
    heated region. `detect_gouges` keeps its public contract.
  - **Gouge cancellation.** A callback raising `JobCancelled` stops the scan after at
    most one chunk.
  - **Short-stock golden digest (default tier).** The canonical SHA-256 of the
    short-stock `demo` `ToolpathResult` equals the committed digest. It reuses the
    existing short-stock class fixture, so it adds no extra generation.
  - **Existing progress tests.** Progress stays monotonic, starts at 0.0 and ends at
    1.0, and the pinned weight table is untouched.
- `RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=8388608 SAFE_TEST_MIN_AVAIL_MB=9216 SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh`:
  - **Golden digests.** The sculpted base_head `demo` and `head_2` `demo` match their
    committed digests.
  - **Finishing memory.** The finishing per-phase peak RSS (VmHWM reset) is at most
    512 MiB.
  - **Existing heavy suites.** All heavy suites pass, including real-target progress.
- `scripts/safe-test.sh` (default tier, once before the PR): everything above that is
  not heavy. It must pass with `peak_rss_mb <= 1536` and `wall_s <= 600`.
- `scripts/safe-test.sh --node`: unchanged JS suites still pass. No JS changes are
  expected.
- **Runtime-only install.** In a fresh venv with only `requirements.txt` installed,
  generating `head_2` `demo` completes without an `ImportError`. Run it once during
  verification, through the runner.

## Runtime metrics (before / after)

These metrics evaluate the optimised generation. **Before** is captured on the
unmodified code (task group 1) before any production edit. **After** is captured when
implementation is complete. Both use the same container class, the same day where
possible, and the same commands. Every value lands in
`openspec/changes/toolpath-memory/metrics-before*.json` /
`metrics-after*.json`, and the comparison table goes into `verification.md`.

### Capture commands

```bash
# Phase probe: sculpted base_head demo (primary target)
RUN_PHASE_PROBE=1 PROBE_TARGET=base_head SAFE_TEST_AS_KB=6291456 \
  PHASE_PROBE_OUT=openspec/changes/toolpath-memory/metrics-<before|after>-base_head-<n>.json \
  scripts/safe-test.sh tests/_phase_probe.py

# Phase probe: head_2 demo and short-stock demo (secondary targets)
RUN_PHASE_PROBE=1 PROBE_TARGET=head_2 ... scripts/safe-test.sh tests/_phase_probe.py
RUN_PHASE_PROBE=1 PROBE_TARGET=short_stock ... scripts/safe-test.sh tests/_phase_probe.py

# Inside-test micro-benchmark
RUN_INSIDE_BENCH=1 PHASE_PROBE_OUT=openspec/changes/toolpath-memory/bench-<before|after>.json \
  scripts/safe-test.sh tests/_inside_bench.py
```

Repetitions:

- **Clean runs vs counter runs.** `PROBE_COUNTERS=1` installs the workload shim, whose
  sampled broad-phase replay does real work on the full head, so its wall times are not
  comparable. Wall time, per-phase peak RSS and the digest come from **clean** runs;
  workload counters (W) come from **one `PROBE_COUNTERS=1` run per target**, flagged
  `instrumented` in the environment block and written to `*-counters.json`. The
  inside-test engine's own counters are integer increments and are read in both.
- **Before (clean):** base_head ×2. The second run checks that today's output is
  deterministic (the digests must match) and gives a noise estimate.
- **After (clean):** base_head ×3. Report the median and the min–max.
- **Counter run:** base_head ×1 before and ×1 after.
- **head_2 and short_stock:** ×1 clean each, before and after.
- The runner's own `peak_rss_mb` and `wall_s` summary line is recorded verbatim for
  every run.

### Environment block (every capture)

| Field | Source |
| :--- | :--- |
| `git_commit`, `git_dirty` | `git rev-parse HEAD`, `git status --porcelain` |
| `timestamp_utc` | `datetime.now(timezone.utc)` |
| `cpu_count` | `os.cpu_count()` |
| `mem_limit_mb` | cgroup v1/v2 memory limit |
| `mem_available_start_mb` | runner's page-cache-excluded formula |
| `python`, `numpy`, `trimesh`, `rtree` versions | `importlib.metadata` |
| `mesh_faces`, `mesh_vertices` | the target mesh |
| `peak_method` | `"clear_refs"` or `"sampler_10ms"` |
| `inside_engine` | `"trimesh"` (before) or `"bucketed"` (after) |

### E. End-to-end metrics

| ID | Metric | How measured | Gate / expectation |
| :--- | :--- | :--- | :--- |
| E1 | Total wall time (s) | sum of phase walls; also the runner's `wall_s` | Reported. Expected to fall well below the 246 s baseline. No hard number, because wall time is container-dependent |
| E2 | Process peak RSS (MiB) | runner's `peak_rss_mb` | **Gate:** ≤ 1,536 on base_head `demo` |
| E3 | Output identity | canonical SHA-256 of `ToolpathResult` | **Gate:** after equals before, for all three targets |
| E4 | Summary outputs | frames, `unreachable_percent`, gouge events, collision events per code | **Gate:** equal (implied by E3; recorded so a mismatch is readable) |

### P. Per-phase metrics

These cover each of `build_roughing`, `build_finishing`, `resample_path`,
`build_trajectory`, `soft_limit_runs` and `detect_gouges_detailed`.

| ID | Metric | How measured | Gate / expectation |
| :--- | :--- | :--- | :--- |
| P1 | Wall time (s) | `time.perf_counter()` around the phase | Expected: finishing ≥ 3× faster, resample ≥ 5×, gouges ≥ 10×. Not a gate; a miss is investigated and explained in `verification.md` |
| P2 | Per-phase peak RSS (MiB) | VmHWM reset at phase start, read at phase end | **Gate:** finishing ≤ 512. Other phases reported |
| P3 | RSS before / after (MiB) | `/proc/self/statm` | Reported. Retained state is expected to be unchanged (≈ 273 MiB after finishing), because the output is unchanged |
| P4 | Share of total wall (%) | P1 / E1 | Reported. Feeds the `_PHASE_WEIGHTS` recalibration follow-up |
| P5 | Progress cadence | callback count, max and p95 interval between callbacks (s) | Reported. Max interval must not exceed the before value for finishing; for resample and gouges it must stay ≤ 2 s, which bounds cancellation latency |

### W. Workload counters

These are machine-independent and explain *why* P1 and P2 moved.

| ID | Metric | Phase | Before source | After source |
| :--- | :--- | :--- | :--- | :--- |
| W1 | Inside-test calls | finishing, gouges | probe shim counting `mesh.contains` calls | `inside_test` counter |
| W2 | Points queried / in-AABB points | finishing, gouges | shim | counter |
| W3 | Max points in one call | finishing, gouges | shim | counter (equals chunk size `P` at most) |
| W4 | Candidate (ray, triangle) pairs: total and max per call | finishing, gouges | shim replays each call's in-AABB points through trimesh's `ray_triangle_candidates`, sampling every 10th call to bound probe cost, then scales | counter |
| W5 | Degenerate-delegated points and rate (%) | finishing, gouges | n/a | counter. Expected ≪ 1% |
| W6 | Index builds | whole run | n/a | counter. Must equal the number of distinct meshes (1) |
| W7 | Resample: input segments, output frames, endpoint FK evaluations, max depth reached, segments at the depth cap | resample | instrumented reference recursion | batched implementation counters. Frames and depth stats must match; FK evaluations are expected to drop by about 2× (shared midpoints) |
| W8 | Gouge: sampled poses, exact `signed_distance` calls (equal to the poses with any shrunken sample inside) | gouges | shim | counters. Both must match; only the inside-test call structure changes |

### B. Inside-test micro-benchmark (`tests/_inside_bench.py`)

This runs on the sculpted base_head with a fixed seed: 100k uniform points in
bounds expanded by 5 mm, plus the body samples the `head_2` `demo` generates.

| ID | Metric | Gate / expectation |
| :--- | :--- | :--- |
| B1 | Throughput (points/s), `ENGINE="trimesh"` vs `"bucketed"` | Expected ≥ 50× |
| B2 | Per-call peak RSS increase at 10k and 200k points (bucketed engine) and at 250, 500, 1,000 and 2,000 points through trimesh directly, unchunked | **Gate:** the bucketed engine stays flat (spec scenario). The trimesh series gives the real bytes per candidate pair and documents the spike mechanism; it is capped at 2,000 points to stay inside the runner budget (the 8,756-point call that finishing makes needs ≈ 3 GiB) |
| B3 | Candidates per ray: mean / p95 / max (trimesh broad phase vs bucket cell) | Recorded. This is the direct evidence for the 3.3 GiB attribution |
| B4 | Index build time (ms) and size (bytes); cells; mean and max triangles per non-empty cell | Recorded. The index must be well under 1 MiB |
| B5 | Agreement mismatches | **Gate:** 0 |

### Comparison table format (`verification.md`)

For every E, P, W and B row: `before | after (median, min–max) | after/before ratio |
gate result`. The base_head digest-equality line comes first. The table also records the
before determinism check (two before digests equal: yes/no) and the measured phase shares
for the weights follow-up.

## Manual Verification

- **UI generation on head_2:**
  - **WHEN** `uvicorn server:app` is running and a `demo` toolpath for the `head_2`
    target is generated from the XP studio UI
  - **THEN** the loading bar advances monotonically through every phase, completes
    noticeably faster than on `main`, and the viewer plays, scrubs and auto-pauses
    exactly as before. The collision log panel shows the same counts as on `main`.
- **UI cancellation during the gouge phase:**
  - **WHEN** a sculpted base_head `demo` generation is cancelled while the bar shows the
    gouge check
  - **THEN** the job reports cancelled within about 2 s and a new generation can start
    immediately
- **Runtime-only environment:**
  - **WHEN** a fresh venv is created with `pip install -r requirements.txt` only, and
    `head_2` `demo` is generated through `server.py`
  - **THEN** generation completes. Before the `rtree` fix, the same steps fail with an
    `ImportError` from trimesh's ray path (record that failure in `verification.md` if it
    reproduces)

## Executive Summary & Environment

Generating the sculpted `base_head` `demo` toolpath now takes **9.3 s instead of 235 s (25×)** and peaks at **215 MiB instead of 3,273 MiB**, with output **byte-identical** to the unmodified code on four independent full-scale inputs. Every requirement in `specs/toolpath-performance/spec.md` is verified (matrix below); two deviations from the written plan, and several mid-build corrections, are recorded honestly in the sections that follow.

- **Status**: all specs verified passing; default tier 242 tests OK, heavy tier 242 tests OK, Node 43 pass / 1 skipped. A review of PR #7 found one correctness hole in `inside_test.py` (near-parallel needle faces), fixed and pinned by `TestSliversAndParallelFaces` (see "Review round" below).
- **Date**: 2026-12-01
- **Environment**: Linux 5.15.0-1081-oracle, 3 vCPU, 12 GiB cgroup shared with other sessions; Python 3.11.2, NumPy 2.4.6, SciPy 1.17.1, trimesh 5.2.1 (no `embreex`), rtree 1.4.1; Node v22.23.2; every run through `scripts/safe-test.sh`.
- **Platform**: the committed golden digests were captured on **aarch64** and are platform-specific (they compare IEEE doubles bit for bit, and NumPy's SIMD `sin`/`cos` or BLAS `dot` rounding can differ on another CPU or build). A red golden test on a new machine is not by itself a regression: run `test_numpy_trig_matches_libm_on_this_machine` first, and if that is red too, recapture the goldens from the *unmodified* code on that platform.
- **Deviations from the written plan** (both explained where they occur):
  1. The heavy tier ran with `SAFE_TEST_AS_KB=6291456` (6 GiB), not the prescribed 8,388,608: the prescribed command's 9,216 MiB availability floor cannot be met on this shared container (8,1xx MiB available; runner exit 75). A smaller cap is a *stricter* memory test and its cap-coupled floor (6,656 MiB) was satisfied; the floor itself was not lowered. The 1,536 MiB budget (the spec's gate) was kept instead of the heavy tier's usual 8,192.
  2. One latent test defect was fixed to get a green heavy tier: `TestTiers.test_default_tier_sample_never_generates_on_a_real_target` runs the default-tier classes, but under `RUN_HEAVY_TESTS=1` their `@heavy` methods (for example `TestSimulationAPI.test_demo_post_end_to_end_generates_the_real_target`) legitimately generate on head_2, so it could never pass in the heavy tier. It is now skipped under that flag; its default-tier behaviour is unchanged. The archived `test-memory-scoping` run shows the heavy tier was "headroom-blocked" there, so the defect had never been exercised.

## Requirement Adherence Audit Matrix

| Capability | Requirement & Scenario | Verification Method / Test File | Status |
| :--- | :--- | :--- | :--- |
| `toolpath-performance` | `### Requirement: Optimised generation is byte-identical to the golden digest`<br>`#### Scenario: Short-stock output is unchanged in the default tier` | `tests/test_carver_sim.py` `TestSyntheticToolpaths.test_output_matches_the_golden_digest` against `tests/fixtures/golden_short_stock.json` (default tier, 238 OK) | **PASS** |
| `toolpath-performance` | `#### Scenario: Full-size outputs are unchanged in the heavy tier` | `TestSyntheticToolpathsFullTarget.test_output_matches_the_golden_digest` (base_head, 85,004 frames, `unreachable_percent` 16.935484) and `TestHead2ToolpathBaseline.test_output_matches_the_golden_digest` (head_2, 94,435 frames) — heavy tier, 230 OK. Also every probe capture asserts its golden (`golden: IDENTICAL`), and the digests match unmodified code on two further inputs (see Evidence) | **PASS** (heavy tier at a 6 GiB cap, deviation 1) |
| `toolpath-performance` | `#### Scenario: A mismatch is localised` | `tests/test_golden.py` (8 tests: section naming, 64-frame block range, frame-count change, canonical-version rejection) | **PASS** |
| `toolpath-performance` | `### Requirement: Finishing peak memory is bounded`<br>`#### Scenario: Finishing stays inside its budget` | `TestFinishingMemoryBudget.test_finishing_peak_rss_stays_inside_the_budget` (heavy; sampled, no `clear_refs`; ≤ 512 MiB) passes; probe: finishing peak 115.5-116.0 MiB (baseline 3,270-3,276) | **PASS** |
| `toolpath-performance` | `#### Scenario: The full generation fits the default budget` | Heavy-tier runner line `peak_rss_mb=486` against 1,536 (cap 6 GiB, deviation 1); default tier `peak_rss_mb=469`. The over-budget behaviour (exit 4 / clean `MemoryError`) is the runner's own, covered by `tests/test_safe_test_runner.py` (`test_runaway_allocation_fails_with_memory_error`, passing) and was not induced on the toolpath | **PASS** (with deviation 1) |
| `toolpath-performance` | `### Requirement: Inside test agrees with trimesh and has bounded memory per call`<br>`#### Scenario: Agreement on the corpus` | `tests/test_inside_test.py` `TestSliversAndParallelFaces` (needle tetrahedron with two faces trimesh skips, the `|n·d|` margin, a 3D sliver seen end-on) and `TestAgreementWithTrimesh` (sphere, box, head_2, base_head; uniform, ±1e-6 mm off-surface, vertex- and edge-aligned rays, pose body samples; 0 mismatches; delegated count asserted > 0 on vertex-aligned rays). Bench B5: 0 mismatches over 20,000 points. A mutation (corrupted cell lists) yields 69 mismatches, so the test can fail | **PASS** |
| `toolpath-performance` | `#### Scenario: Memory does not scale with the query` | `TestMemoryPerCall.test_peak_does_not_scale_with_the_query` (`tracemalloc`); bench B2: 12.06 MiB at 10k vs 16.68 MiB at 200k points | **PASS** |
| `toolpath-performance` | `#### Scenario: Index invalidation` | `TestIndexLifecycle` (built once; stale index never served after `mesh.vertices` moves; distinct meshes do not share an index; index < 1 MiB: 753,016 bytes) | **PASS** |
| `toolpath-performance` | `### Requirement: Runtime dependencies cover the inside-test fallback`<br>`#### Scenario: Runtime-only install generates a toolpath` | `TestRuntimeDependencies` (unit) and a fresh venv installed from `requirements.txt` alone generated head_2 `demo` (94,435 frames, 11.2 s); negative control: uninstalling `rtree` reproduces `ModuleNotFoundError: No module named 'rtree'` from `trimesh/util.py:bounds_tree` | **PASS** |
| `toolpath-performance` | `### Requirement: Resampling preserves the split tree`<br>`#### Scenario: Equivalence with the reference bisection` | `TestResampleEquivalence` (8 tests): equal to the frozen recursive reference on the 36,415-frame short-stock path, a depth-capped path (≥ 2,048 pieces), rapid and zero-length segments, pass sizes 1/7/100/10,000, a forced frontier split; `TestBatchedKinematics` bit-identity of batched FK and corners | **PASS** |
| `toolpath-performance` | `#### Scenario: Frame cap count is unchanged` | `TestResampleEquivalence.test_frame_cap_error_carries_the_reference_count` (same `frames`, `max_frames`, `diagnostic()`) | **PASS** |
| `toolpath-performance` | `### Requirement: Batched gouge prefilter preserves the gouge report`<br>`#### Scenario: Equivalence on a gouging fixture` | `TestBatchedGougeEquivalence` (8 tests): equal to the per-pose reference on the generated path, on a path with buried blocks (several multi-sample runs), and at chunk sizes 1/7/64; `detect_gouges` contract; batched samples and shrink bit-identical to the scalar functions | **PASS** |
| `toolpath-performance` | `#### Scenario: Cancellation latency` | `test_cancellation_stops_within_one_chunk` (≤ 3 chunks of inside-test points after raising on the 4th callback); end to end over the real server: `DELETE` during the gouge phase → `cancelled` in 0.53 s | **PASS** |
| `toolpath-performance` | `### Requirement: Runtime metrics are recorded before and after`<br>`#### Scenario: Baseline exists before production edits` | `git log --oneline`: baseline commit `9d61a46` (`metrics-before-*.json`, goldens) precedes the first production commit `0aa9a0a` | **PASS** |
| `toolpath-performance` | `#### Scenario: Comparison is reported` | The tables below (generated by `scripts/compare_metrics.py` from committed JSON) | **PASS** |

## Resolved Assumptions & Empirical Proof

| Assumption from research.md | How Verified in Code/Tests | Result / Value | Volatility |
| :--- | :--- | :--- | :--- |
| The 3.3 GiB spike is trimesh's candidate arrays | `tests/_inside_bench.py` B2 (`tracemalloc` per unchunked call) and the counter run | 417.2 B per candidate pair, linear; finishing's largest call ≈ 7.7 M pairs ≈ 3.1 GiB, plus ≈ 0.3 GiB retained; fixed by chunking alone (3,270 → 330 MiB) | decays with trimesh |
| Sculpted base_head has ~5,120 faces | `len(mesh.faces)` in the probe environment block | 5,120 faces, 2,562 vertices (head_2: 258) | stable |
| The project trimesh is 5.x with the same `contains_points` | Read trimesh 5.2.1 source; corpus agreement tests | Hit rules, margins and the broken-ray retry replicated; 0 mismatches | decays with trimesh |
| `/proc/self/clear_refs` accepts `5` here | `PeakMeter` in the probe | Works (`peak_method: clear_refs`); **also resets `ru_maxrss`**, so the runner's `peak_rss_mb` is unreliable on probe runs | stable (kernel) |
| NumPy `sin`/`cos` equal `math.sin`/`math.cos` | `TestBatchedKinematics.test_numpy_trig_matches_libm_on_this_machine` (50,000 angles), plus 4,000-case FK bit tests | Bit-identical on this build | decays (CPU/NumPy build) |
| `hash(mesh)` is cheap and changes when geometry changes | `TestIndexLifecycle`; 5 µs once cached | Holds | decays with trimesh |
| Degenerate-ray delegation keeps the booleans identical | Corpus tests, bench B5, mutation checks | 0 mismatches; zero margins give 28 mismatches on vertex-aligned rays, real margins 0 | stable |
| Cell occupancy stays ≤ ~20 triangles | Bench B4 | Mean 18.1, max 45 references per non-empty cell; 13.2 candidate pairs per queried point; test bound loosened to 32 | decays with mesh |

## Nomenclature & Code Symbol Audit

| Glossary Term | Final Code Identifier | Location / File | Verified Compliant? |
| :--- | :--- | :--- | :--- |
| inside test | `inside_test.contains` | `inside_test.py` | Yes |
| trimesh fallback ray path | named in docstrings; the rollback engine is `ENGINE = "trimesh"` | `inside_test.py` | Yes |
| candidate pair | counter `candidate_pairs_est` / `max_pairs_in_call_est` | `inside_test.py`, `tests/_probe_shim.py` | Yes |
| bucketed parity test | `ENGINE = "bucketed"`, `BucketIndex`, `build_index`, `_bucket_chunk` | `inside_test.py` | Yes |
| degenerate ray | `degenerate_points` (counted per point: a point's two rays are delegated together), margins `BARY_MARGIN`, `T_MARGIN`, `HIT_SEPARATION`, `AREA_RATIO_MIN` | `inside_test.py` | Yes (per-point granularity noted) |
| byte-identical / golden digest | `_golden.digest_result`, `_golden.compare`, `tests/fixtures/golden_*.json` | `tests/_golden.py` | Yes |
| split tree | `_subdivide` (reference, test-only) vs `_bisect_segments` (production, path keys) | `tests/_reference.py`, `toolpath_sim.py` | Yes |
| per-phase peak RSS | `PeakMeter`, phase field `peak_mb` (VmHWM reset per phase) | `tests/_phase_probe.py` | Yes |
| chunk | `CHUNK_TRIMESH`, `CHUNK_BUCKETED`, `RESAMPLE_CHUNK_SEGMENTS`, `GOUGE_CHUNK_POSES` | `inside_test.py`, `toolpath_sim.py` | Yes |
| Tier 0 / Tier 1 | not a code concept (planning vocabulary only) | — | n/a by design |

## Landed Tech Footprint & Patterns

| Adopted Pattern / Package | Implementation File(s) | Verification Command / Suite |
| :--- | :--- | :--- |
| Projection bucketing for ray parity; forward and backward rays share one lookup | `inside_test.py` (`build_index`, `_bucket_chunk`) | `scripts/safe-test.sh tests/test_inside_test.py` |
| trimesh classification (agree / one-free-space / broken) with delegation instead of copying code | `inside_test.py` (`_bucket_chunk`, `_contains_bucketed`) | same; mutation checks in research.md |
| trimesh's own `signed_distance` on a proxy with a fast sign step | `inside_test.py` (`_FastRay`, `_FastSignMesh`, `signed_distance`) | `TestFastSignedDistance` |
| Chunked inside tests, one entry point | `inside_test.py`; call sites `tool_model.body_penetrates`, `toolpath_sim._gouge_candidates` | `tests/test_tool_model.py`, `TestBodyPenetratesGoesThroughTheEntryPoint` |
| Level-order bisection with path keys | `toolpath_sim.py` (`_bisect_segments`, `_bisect_range`, `resample_path`); batched `kinematics.forward_kinematics_batch`, `tool_model.tool_pose_batch` / `heated_corners_batch` | `TestResampleEquivalence`, `TestBatchedKinematics` |
| Batched gouge prefilter | `toolpath_sim.py` (`_gouge_local_table`, `_gouge_pose_samples`, `_shrink_samples`, `_gouge_candidates`, `_scan_gouges`) | `TestBatchedGougeEquivalence` |
| Per-phase VmHWM reset | `tests/_phase_probe.py` | `RUN_PHASE_PROBE=1 ... tests/_phase_probe.py` |
| `rtree` as a runtime dependency | `requirements.txt` | `TestRuntimeDependencies`; fresh-venv check |
| Frozen reference implementations | `tests/_reference.py` | `TestResampleEquivalence`, `TestBatchedGougeEquivalence` |

## Invalidated Hypotheses & Mid-Build Adjustments

| Original Belief | What Proved Wrong | Final Resolution | Rationale |
| :--- | :--- | :--- | :--- |
| Chunking at 2,048 points bounds memory | Measured ≈ 880-1,030 candidate pairs per point: 256 points still peaked at 525 MiB | `CHUNK_TRIMESH = 128` (330 MiB) | Memory per chunk is points × pairs × 417 B |
| The short-stock digest guards the body-collision path | On the 29 mm short head the shaft starts 14 mm out and clears it: `body_penetrates` never reaches the inside test there | Heavy goldens (base_head, head_2) guard it; the corpus uses deliberately placed poses | The default tier cannot exercise the body check on that fixture |
| Gouge poses carry 37 samples | 29 (8 corners, 6 face centres, 12 edge midpoints, 3 centreline) | Corrected everywhere | Confirmed by 21,257 points / 733 calls |
| Batching the gouge prefilter is the gouge fix | After the inside test was fast, `signed_distance`'s own slow sign fallback dominated the phase | Run trimesh's `signed_distance` on a proxy with the fast sign test (bit-identical) | cProfile showed 403 slow-path calls |
| A vectorised norm reproduces `np.linalg.norm(row)` | Differs in ≈ 10 % of rows by 1 ulp (BLAS dot) | Per-row `np.dot` for the two frame normalisations (≈ 1 µs/row) | Only that form is bit-identical |
| The runner's `peak_rss_mb` gates probe runs | `clear_refs` resets `ru_maxrss`, so a run peaking at 3,270 MiB reported 304 | Probe reports the max per-phase VmHWM; the memory test uses a non-resetting sampler | The gate must not be blinded by its own measurement |
| A shape ratio of the projected triangle dominates trimesh's `\|n·d\| <= 1e-5` skip rule (first version of `inside_test.py`) | Only for roughly equilateral triangles: for a triangle stretched along the ray the shadow ratio scales as `L·\|n·d\|/w`, so a 50 × 0.5 mm needle at `\|n·d\| = 5e-6` was not flagged. A watertight tetrahedron with two such faces gave **5,052 mismatches on 15,495 aimed points** (found in review; the bundled heads have no such faces, so no golden could show it) | `PARALLEL_MARGIN = 1e-4` on `\|n·d\|` itself and `AREA_RATIO_3D_MIN = 1e-3` on the 3D shape (trimesh's Cramer barycentrics are conditioned on the 3D triangle, which a shadow ratio cannot see for a needle seen end-on; that second gap was found by auditing the first, not observed) | Test the quantity trimesh tests; disabling the margins reproduces the 5,052 mismatches, enabling them gives 0 (all aimed points delegated). On `base_head` exactly one face (id 1749, `\|n·d\| = 1.75e-5`) is flagged, the same one the old shadow rule already flagged, so behaviour and digests on the bundled heads are unchanged |
| `WeakKeyDictionary` index cache | `Trimesh.__hash__` is content-based, so a mutated key is orphaned | id-keyed dict with a weakref and `hash(mesh)` | Stale entries cannot accumulate |
| Timing and counters can come from one run | The shim's sampled broad-phase replay does real work | Clean runs for time and memory; one `PROBE_COUNTERS=1` run for counters | Keeps wall times comparable |
| Index cell occupancy ≈ 4 triangles | Mean 18.1 (max 45) | Kept; test bound 32 | 13.2 pairs per point is still ≈ 78× fewer than trimesh |
| The prescribed heavy command is runnable | Its 9,216 MiB floor exceeds this container | 6 GiB cap, default 1,536 MiB budget (deviation 1) | Stricter, and the floor was not lowered |

## Implementation-Discovered Deferrals

- **Recalibrate `_PHASE_WEIGHTS`** (pinned by `openspec/specs/toolpath-loading-bar`): the bar still allots finishing 75 % but it now takes 34 % of the run. Measured shares (base_head): roughing 8.7, finishing 33.9, resample 4.1, trajectory 13.3, gouges 19.8, feed_class 20.3 %.
  - **Reason**: it is a spec change to another capability, and progress stays monotonic and in range, so nothing breaks; the numbers are recorded for that change.
- **Remaining pure-Python per-frame work** (≈ 6.4 of the 9.3 s): `build_finishing`'s per-point `place()`/`exit_moves` (3.1 s), `build_trajectory` (1.2 s, ~340 k scalar FK calls), the feed-direction pass (1.9 s, one `tool_pose` per cutting frame). Vectorising them is the next ceiling.
  - **Reason**: no longer dominated by the inside test; out of scope here.
- **Rollback-path cancellation latency**: with `ENGINE = "trimesh"` one gouge chunk takes ≈ 16 s, so cancelling in that phase can wait that long (the default engine: 0.8 s).
  - **Reason**: the rollback path is for emergencies; a smaller `GOUGE_CHUNK_POSES` fixes it if it is ever used.
- **A mid-size default-tier fixture that reaches the body check**: only the heavy goldens guard it today.
- **A browser check of the XP studio UI** was not possible here; the behaviour it covers (progress through every phase, cancellation during gouges, result retrieval) was exercised end to end over HTTP against the real server instead.
- **`RESAMPLE_STATS` double counts a pass that the frontier guard retries** (cosmetic; the guard never triggers on real paths).
- **`coal` / `libigl`**: out of scope (research.md, Superseded claims).
- **The heavy-tier command in `AGENTS.md`** (8 GiB cap, 9,216 MiB floor) cannot run on this container while the heavy tier now peaks at 486 MiB; lowering the documented cap to the 6 GiB used here would make the command match reality.
  - **Reason**: a policy edit to `AGENTS.md`, not part of this change.
- **PR hygiene**: pushing local `main` (`684f77f`, `0a2272b`) first would remove ~60 unrelated archive files from the diff; `step2`-`step5` intermediate captures under `metrics-*.json` are cited in research.md but are not read by `scripts/compare_metrics.py` and could be dropped.

## Empirical Execution Logs & Evidence

```bash
# Default tier (once, on the final code)
scripts/safe-test.sh
```
```
Ran 242 tests in 218.229s
OK (skipped=24)
safe-test: status=0 peak_rss_mb=474 wall_s=219 tier=default
```
```bash
scripts/safe-test.sh --node
```
```
# tests 44   # pass 43   # fail 0   # skipped 1
safe-test: status=0 peak_rss_mb=130 wall_s=3 tier=default
```
```bash
# Heavy tier (deviation 1: 6 GiB cap; the prescribed 8 GiB command exits 75 on this container)
RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=6291456 scripts/safe-test.sh
```
```
Ran 242 tests in 264.556s
OK (skipped=6)
safe-test: status=0 peak_rss_mb=486 wall_s=265 tier=heavy
```
(Both runs are on the final code, after the review fixes.)
```bash
# The prescribed command, refused by the runner (not a test failure):
RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=8388608 SAFE_TEST_MIN_AVAIL_MB=9216 SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh
```
```
safe-test: only 8185 MiB available (< 9216 MiB); refusing to run
```

Digest equality against the **unmodified** code on four inputs (same canonical serialisation; the unmodified code ran from the main checkout, confirmed to have no `inside_test` module):

| Input | Frames | Unmodified | Optimised |
| :--- | ---: | :--- | :--- |
| sculpted base_head `demo` (probe) | 85,004 | 230.8 s, `5c461c67a1658521` | 9.2 s, `5c461c67a1658521` |
| head_2 `demo`, raw mesh (probe) | 94,435 | 160.4 s, `15ea9d91234a93b6` | 11.1 s, `15ea9d91234a93b6` |
| head_2 through the sculpt step (the API's input) | 96,141 | 162.5 s, `a85cc50a7a059386` | 11.0 s, `a85cc50a7a059386` |
| 40 mm short-stock fixture | 36,415 | 23.7 s, `0f4e51b0b2a84704` | 5.5 s, `0f4e51b0b2a84704` |

(The sculpt step rebuilds head_2 with a different face order, hence a different input from the raw mesh. Sliders have no effect on head_2 in this pipeline: vertices are identical for `{}` and `{nose, chin, brow}`, so that is one input, not two.)

End to end over the real server (`uvicorn server:app`, head_2 `demo`): the job passed `sculpt → roughing → finishing → resample → trajectory → gouges → feed_class → encode → done` with monotonic progress in 12.05 s (96,141 frames); a second job cancelled with `DELETE` during `gouges` reached `cancelled` in 0.53 s.

### Metrics & Data Invariants (generated by `scripts/compare_metrics.py`)

### Output identity (base_head `demo`)

| Check | Result |
| --- | --- |
| Two **before** runs produce the same digest | yes |
| All **after** runs equal the before digest | yes |
| Digest | `5c461c67a1658521…` (golden `5c461c67a1658521…`) |
| Instrumented (counter) runs equal it | yes |
| `ENGINE = "trimesh"` rollback run equals it | yes |
| Frames / unreachable % | 85004 / 16.935484 |

Sources: before `metrics-before-base_head-{1,2}.json` (2 runs), after `metrics-after-base_head-{1,2,3}.json` (3 runs), counters `metrics-{before,after}-base_head-1-counters.json`, rollback `metrics-after-rollback-base_head-1.json`.

### E. End to end (base_head `demo`, clean runs)

| ID | Metric | Before | After | Ratio | Gate / expectation | Result |
| --- | --- | --- | --- | --- | --- | --- |
| E1 | Total wall (s) | 235.42 (230.78-240.06) | 9.28 (9.22-9.34) | 25.4x | reported | — |
| E2 | Process peak RSS (MiB, max per-phase VmHWM) | 3273.2 (3270.2-3276.3) | 214.6 (214.6-215.6) | 15.3x | <= 1,536 | PASS |
| E3 | Output digest | `5c461c67a165…` | `5c461c67a165…` | — | identical | PASS |
| E4 | Frames, unreachable %, diagnostics, collision events per code | recorded | equal | — | equal | PASS |

### P. Per phase (base_head `demo`, clean runs)

| ID | Phase | Before | After | Ratio | Gate / expectation | Result |
| --- | --- | --- | --- | --- | --- | --- |
| P1 | roughing wall (s) | 0.85 (0.81-0.89) | 0.81 (0.81-0.81) | 1.1x | reported | — |
| P1 | finishing wall (s) | 173.45 (170.38-176.52) | 3.14 (3.11-3.17) | 55.2x | >= 3x faster (expectation) | met |
| P1 | resample wall (s) | 29.09 (28.42-29.76) | 0.38 (0.37-0.38) | 77.2x | >= 5x faster (expectation) | met |
| P1 | trajectory wall (s) | 1.39 (1.34-1.45) | 1.24 (1.23-1.24) | 1.1x | reported | — |
| P1 | gouges wall (s) | 28.50 (27.92-29.08) | 1.82 (1.82-1.84) | 15.6x | >= 10x faster (expectation) | met |
| P1 | feed_class wall (s) | 2.13 (1.90-2.36) | 1.89 (1.88-1.90) | 1.1x | reported | — |
| P2 | roughing peak RSS (MiB) | 175.6 (175.4-175.8) | 176.5 (176.5-176.7) | 1.01x slower | reported | — |
| P2 | finishing peak RSS (MiB) | 3273.2 (3270.2-3276.3) | 115.5 (115.5-116.0) | 28.3x | <= 512 | PASS |
| P2 | resample peak RSS (MiB) | 283.5 (279.4-287.7) | 137.1 (137.1-137.6) | 2.1x | reported | — |
| P2 | trajectory peak RSS (MiB) | 283.6 (279.6-287.7) | 208.6 (208.6-209.4) | 1.4x | reported | — |
| P2 | gouges peak RSS (MiB) | 306.1 (304.9-307.3) | 214.6 (214.6-215.6) | 1.4x | reported | — |
| P2 | feed_class peak RSS (MiB) | 306.1 (304.9-307.3) | 214.6 (214.6-215.6) | 1.4x | reported | — |
| P4 | roughing share of wall (%) | 0.3 (0.3-0.4) | 8.7 (8.7-8.8) | — | feeds `_PHASE_WEIGHTS` follow-up | — |
| P4 | finishing share of wall (%) | 73.7 (73.5-73.8) | 33.9 (33.8-34.0) | — | feeds `_PHASE_WEIGHTS` follow-up | — |
| P4 | resample share of wall (%) | 12.4 (12.3-12.4) | 4.1 (4.0-4.1) | — | feeds `_PHASE_WEIGHTS` follow-up | — |
| P4 | trajectory share of wall (%) | 0.6 (0.6-0.6) | 13.3 (13.2-13.4) | — | feeds `_PHASE_WEIGHTS` follow-up | — |
| P4 | gouges share of wall (%) | 12.1 (12.1-12.1) | 19.7 (19.7-19.8) | — | feeds `_PHASE_WEIGHTS` follow-up | — |
| P4 | feed_class share of wall (%) | 0.9 (0.8-1.0) | 20.3 (20.3-20.3) | — | feeds `_PHASE_WEIGHTS` follow-up | — |
| P5 | roughing longest gap between progress callbacks (s) | 0.831 (0.789-0.872) | 0.791 (0.788-0.792) | 1.0x | reported | — |
| P5 | finishing longest gap between progress callbacks (s) | 79.022 (78.879-79.164) | 0.294 (0.293-0.297) | 268.8x | <= before | PASS |
| P5 | resample longest gap between progress callbacks (s) | 2.141 (2.130-2.152) | 0.043 (0.043-0.044) | 49.8x | <= 2 s | PASS |
| P5 | trajectory longest gap between progress callbacks (s) | 1.393 (1.337-1.450) | 1.236 (1.227-1.243) | 1.1x | reported | — |
| P5 | gouges longest gap between progress callbacks (s) | 2.828 (2.817-2.839) | 0.811 (0.810-0.817) | 3.5x | <= 2 s | PASS |
| P5 | feed_class longest gap between progress callbacks (s) | 0.177 (0.137-0.217) | 0.136 (0.135-0.137) | 1.3x | reported | — |
| P3 | finishing RSS before -> after (MiB) | 93->288; 92->279 | 94->116; 94->116; 94->116 | — | reported | — |

### W. Workload counters (base_head `demo`, one instrumented run each)

Before: probe shim around `Trimesh.contains` (candidate pairs sampled from 10 of 184 finishing calls and scaled). After: `inside_test`'s own counters (exact).

| ID | Counter | Phase | Before | After |
| --- | --- | --- | --- | --- |
| W1 | inside-test calls | finishing | 184 | 184 |
| W2 | points queried | finishing | 172,593 | 172,593 |
| W2 | points inside the AABB | finishing | 172,593 | 172,593 |
| W3 | max points in one call | finishing | 8,756 | 8,756 |
| W4 | candidate (ray, triangle) pairs | finishing | 151,802,941 | 2,551,927 |
| W4 | max pairs in one call | finishing | 6,362,442 | 141,727 |
| W5 | points delegated to trimesh | finishing | 0 | 168 |
| W1 | inside-test calls | gouges | 1,834 | 543 |
| W2 | points queried | gouges | 53,186 | 57,608 |
| W2 | points inside the AABB | gouges | 26,564 | 27,763 |
| W3 | max points in one call | gouges | 29 | 25,549 |
| W4 | candidate (ray, triangle) pairs | gouges | 25,530,765 | 422,117 |
| W4 | max pairs in one call | gouges | 49,500 | 204,780 |
| W5 | points delegated to trimesh | gouges | 0 | 51 |
| W5 | delegation rate (%) of in-AABB points | both | n/a | 0.1093 |
| W6 | index builds (whole run) | — | n/a | 1 |
| W7 | input segments | resample | 7,177 | 7,177 |
| W7 | endpoint FK evaluations | resample | 325,658 | 85,004 |
| W7 | max bisection depth | resample | 8 | 8 |
| W7 | nodes at the depth cap | resample | 0 | 0 |
| W8 | exact signed_distance calls | gouges | 540 | 540 |

### B. Inside-test micro-benchmark (sculpted base_head, 20,000 uniform points)

| ID | Metric | Before | After | Gate / expectation | Result |
| --- | --- | --- | --- | --- | --- |
| B1 | Throughput (points/s) | 1,559 (trimesh) | 922,226 (bucketed) | >= 50x | 562.6x PASS |
| B2 | Per-call allocation, bucketed at 10k / 200k points (MiB) | n/a | 12.06 / 16.68 | flat (spec) | PASS |
| B2 | Per-call allocation, trimesh unchunked at 250 / 500 / 1,000 / 2,000 points (MiB) | 96.6 / 203.0 / 414.5 / 810.4 | — | documents the spike | 417.2 B per candidate pair |
| B3 | Candidates per ray: trimesh broad phase mean / p95 / max | 516.3 / 1875 / 4395 | — | recorded | — |
| B3 | Candidate pairs per in-AABB point: trimesh / bucketed | 1033 | 13.2 | recorded | — |
| B4 | Bucket index: build ms / bytes / cells / mean & max triangles per non-empty cell | n/a | 4.0 / 753,016 / 1368 / 18.12 & 45 | < 1 MiB | PASS |
| B5 | Mismatches vs trimesh | — | 0 | 0 | PASS |

### Other targets (clean runs, one each)

| Target | Total before (s) | Total after (s) | Ratio | Finishing peak before -> after (MiB) | Digest |
| --- | --- | --- | --- | --- | --- |
| head_2 | 160.42 | 11.058 | 14.5x | 390.8 -> 106.1 | identical |
| short_stock | 23.723 | 5.527 | 4.3x | 105.6 -> 104.2 | identical |

### Rollback path (`ENGINE = "trimesh"`, base_head `demo`, all other optimisations active)

| Phase | Wall (s) | Peak RSS (MiB) | Longest progress gap (s) |
| --- | --- | --- | --- |
| roughing | 0.809 | 176.7 | 0.792 |
| finishing | 137.456 | 329.9 | 60.124 |
| resample | 0.464 | 159.5 | 0.085 |
| trajectory | 1.379 | 231.2 | 1.379 |
| gouges | 27.054 | 376.7 | 15.911 |
| feed_class | 1.914 | 262.4 | 0.137 |
| **total** | 169.077 | 376.7 | — |


## Review round (PR #7)

| Finding | Resolution | Evidence |
| :--- | :--- | :--- |
| **Important**: near-parallel triangles are not delegated, so answers can differ from `mesh.contains` (5,052 mismatches on a needle tetrahedron) | Reproduced exactly (5,052 / 15,495). `build_index` now flags `\|n·d\| <= PARALLEL_MARGIN` (10× trimesh's cut-off) and, from a related audit, 3D slivers (`AREA_RATIO_3D_MIN`); docstring and comments corrected to name both rules | `TestSliversAndParallelFaces` (4 tests); margins off → 5,052 mismatches, on → 0 (all 15,495 aimed points delegated); default tier 242 OK, heavy tier 242 OK, digests unchanged |
| **Important**: `trimesh>=4.0` too loose for a module built against 5.2.1 internals | `requirements.txt` pins `trimesh>=5.2,<5.3` with a comment; `inside_test.py` says a bump means re-running `tests/test_inside_test.py` | `TestRuntimeDependencies` parses the specifier |
| Nit: goldens tied to this CPU / NumPy build | Platform note in this file, `tests/_golden.py` and the trig test docstring (captured on aarch64) | — |
| Nit: `safe-test-reclaimable-cache` task 3.1 unchecked | Ticked with the hand computation: available = 12,288 − (9,113 − 4,928) = 8,103 MiB vs the runner's 8,098 (8,110 after) | `openspec/changes/safe-test-reclaimable-cache/tasks.md`; `tests/test_safe_test_runner.py` 18 OK |
| Nit: push local `main` / trim intermediate metrics | Not done here: pushing `main` is a call for the maintainer; the intermediates are cited evidence | Deferrals above |
| Follow-up: AGENTS.md heavy command | Recorded under deferrals | — |

## Quick Re-Verification (60-Second Audit)

```bash
# ~15 s: regenerate the sculpted base_head toolpath and assert it equals the pre-change golden
RUN_PHASE_PROBE=1 PROBE_TARGET=base_head PROBE_LABEL=reverify SAFE_TEST_AS_KB=6291456 \
  scripts/safe-test.sh tests/_phase_probe.py
```
Expected (times vary by machine, the digest does not):
```
digest 5c461c67a1658521  frames 85004  engine bucketed
finishing     ~3 s   ... peak_mb ~116
total ~9 s, process peak ~215 MiB
golden: IDENTICAL to the pre-change output
```
```bash
# ~1 min: the equivalence and agreement suites
scripts/safe-test.sh tests/test_golden.py tests/test_inside_test.py tests/test_tool_model.py
# ~1 min: resampling and gouge equivalence against the frozen references
scripts/safe-test.sh tests.test_carver_sim.TestResampleEquivalence tests.test_carver_sim.TestBatchedGougeEquivalence tests.test_carver_sim.TestBatchedKinematics
# Rebuild the before/after tables from the committed evidence
.venv/bin/python scripts/compare_metrics.py
```
Expected: `OK` for each runner invocation (`status=0`), and the tables above.

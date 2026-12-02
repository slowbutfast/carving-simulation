## Why

Toolpath generation on the sculpted base_head `demo` takes 246 s and peaks at
3,313 MiB, almost all of it in three phases: `build_finishing` (184.49 s, the whole
spike), `resample_path` (31.49 s) and `detect_gouges_detailed` (28.15 s) (research.md,
Verified facts). The research traces finishing and the gouge scan to one operation, the
**inside test** (`mesh.contains`), which runs on the **trimesh fallback ray path**.
That path's per-ray Python broad phase scales with points × triangles in both time and
memory. Resampling is slow for a different reason: per-pose Python overhead in its
recursive bisection.

This change widens the original `toolpath-memory` scope, which only bounded the spike,
to cover performance. The spike and most of the wall time share a root cause, so
bounding one without the other would mean touching the same code twice.

## What Changes

- **Tier 0 (output-preserving containment):**
  - Route every inside test through one helper that processes bounded **chunks** of
    points, which caps the transient allocation regardless of batch size.
  - Declare `rtree` in `requirements.txt`. The runtime trimesh fallback path needs it,
    and today it is dev-only.
  - Rewrite `resample_path` as **level-order bisection** over arrays, using a batched
    forward kinematics. It produces the same **split tree**, the same frames and the
    same `FrameCapExceededError` count.
- **Tier 1 (speed):**
  - Replace the inside test's engine with a NumPy **bucketed parity test** that
    reproduces trimesh's booleans. **Degenerate rays** are delegated to `mesh.contains`.
  - Batch the gouge scan's shrunken-sample prefilter across poses. Exact signed
    distance runs only for poses that test inside.
- **Measurement:**
  - Extend the phase probe to record **per-phase peak RSS**, workload counters, progress
    cadence and a **golden digest**.
  - Capture metrics **before** any production change and again **after**, and commit
    the comparison.
- No toolpath output changes: every result stays **byte-identical** to the golden
  digest. No **BREAKING** changes.

## Capabilities

### New Capabilities
- `toolpath-performance`: output-preserving bounds on toolpath generation memory and
  workload. Covers byte-identical output against golden digests, a finishing peak-RSS
  budget, inside-test agreement with trimesh, the declared runtime dependency,
  split-tree-preserving resampling, the batched gouge prefilter, and before/after runtime
  metrics. This replaces the draft `toolpath-memory` spec, which was never archived.

### Modified Capabilities
- None. `blade-tool-model` (≤ 0.5 mm / ≤ 30° body sampling, inside-positive sign),
  `test-resource-budget` (frame cap) and `toolpath-loading-bar` (pinned weights and
  loop-boundary progress) keep their requirements unchanged. The pinned phase weights
  will no longer match the measured shares; recalibrating them is a recorded follow-up
  (research.md, Raised but not acted on).

## Impact

- **Production:**
  - new `inside_test.py`
  - `tool_model.body_penetrates`
  - `toolpath_sim._gouge_at_pose`, `detect_gouges_detailed`, `resample_path`,
    `_subdivide_segment`
  - new batched FK in `kinematics.py`
- **Dependencies:** `rtree>=1.1` moves into `requirements.txt`. No new third-party
  packages.
- **Tests:**
  - inside-test agreement corpus
  - chunk memory bound
  - resample and gouge equivalence against reference implementations
  - default-tier golden digest on the short-stock fixture
  - heavy-tier golden digest plus finishing memory budget on the sculpted base_head
- **Tooling:** `tests/_phase_probe.py` gains per-phase peak, counters and digest output,
  and its default output path moves to this change.
- **Evidence:** `metrics-before.json`, `metrics-after.json` and a comparison table in
  `verification.md`.

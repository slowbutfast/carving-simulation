> [!NOTE]
> This document specifies **technical system architecture only** (data flow, storage, APIs, concurrency, state synchronization, and security).
> All visual, aesthetic, and UI design decisions (colors, typography, component styling, responsive layout) must be defined in `design.md`.

## Context

`generate_synthetic_carve_path` on the sculpted base_head `demo` takes 246 s and peaks
at 3,313 MiB (research.md, Verified facts). Two runtime call sites issue every **inside
test**:

- `tool_model.body_penetrates`. `build_finishing` calls it through
  `tool_body_penetrates` once per phi-candidate batch per slice, and `exit_moves` calls
  it through `_body_clear` for every candidate exit.
- `toolpath_sim._gouge_at_pose`, called once per sampled pose: 29 shrunken samples, then
  exact signed distance only if any sample is inside.

Both reach `mesh.contains`, which runs on the **trimesh fallback ray path**. Two rays per
point, a Python rtree query per ray over a ray-AABB that admits most triangles, then
`(candidates, 3, 3)` float64 arrays. Time and transient memory scale with points ×
triangles.

`resample_path` is independent of that. Its cost is scalar Python: each
`_subdivide_segment` call recomputes 2 FKs, 2 tool frames and 16 corners, and every
midpoint is computed twice.

Constraints:

- **Byte-identical output.** Many invariant tests pin the toolpath, and the specs pin
  the body-sampling contract (`blade-tool-model`), the frame cap (`test-resource-budget`)
  and loop-boundary progress and cancellation (`toolpath-loading-bar`).
- **No new third-party packages.** `rtree` moves from dev-only into `requirements.txt`.
- **All test runs go through `scripts/safe-test.sh`** (AGENTS.md).

## System Architecture Diagram

```mermaid
flowchart TD
    subgraph finishing[build_finishing]
        PHI[phi-candidate batch] --> TBP[tool_body_penetrates]
        EXIT[exit_moves / _body_clear] --> TBP
    end
    TBP --> BP[tool_model.body_penetrates<br/>samples unchanged: ≤0.5 mm, ≤30°]
    subgraph gouge[detect_gouges_detailed]
        POSES[gouge_sample_poses] --> CHUNKP[pose chunks ≤ G poses]
        CHUNKP --> SHR[shrunken samples, all poses in chunk]
        SHR --> IT
        IT -->|poses with any inside| SD[mesh.nearest.signed_distance<br/>+ on_surface, per hit pose]
        SD --> RUNS[run grouping, unchanged]
    end
    BP --> IT[inside_test.contains]
    subgraph inside[inside_test.py]
        IT --> CH[point chunks ≤ P points]
        CH --> IDX[(per-mesh bucket index<br/>cached, invalidated on mesh change)]
        IDX --> NP[narrow phase on cell candidates<br/>± default direction, parity, agree/freespace]
        NP -->|degenerate rays| TM[mesh.contains fallback<br/>chunked]
        NP --> OUT[booleans]
        TM --> OUT
    end
    subgraph resample[resample_path]
        SEG[input segment chunk ≤ S] --> LVL[level-order bisection<br/>batched FK + corners]
        LVL --> EMIT[depth-first emit + frame-cap check]
    end
    PROBE[tests/_phase_probe.py] -.measures.-> finishing
    PROBE -.measures.-> resample
    PROBE -.measures.-> gouge
    IT -.counters.-> PROBE
```

## Goals / Non-Goals

**Goals:**
- Bound finishing's transient memory (≤ 512 MiB per-phase peak) and cut the wall time
  of finishing, resampling and the gouge scan, with byte-identical output.
- Make the inside test cost proportional to points × (triangles per cell), not
  points × triangles.
- Make the runtime dependency set honest (`rtree`).
- Produce reproducible before/after evidence: wall time, per-phase peak RSS, and
  machine-independent workload counters.

**Non-Goals:**
- Changing collision semantics (coal / exact primitives), sampling density, gouge strides
  or any emitted joint.
- Recalibrating `_PHASE_WEIGHTS` (follow-up change; this change supplies the measured
  shares).
- Removing the Python per-point work in `build_finishing` (`place()`, `validate_joints`).
  That is profiled after this change.
- Multiprocessing or threads.
- Touching roughing's `mesh.ray.intersects_location` (0.89 s).

## Technical Decisions

### D1. One inside-test entry point: `inside_test.contains(mesh, points) -> np.ndarray[bool]`

Every runtime inside test routes through this function, so Tier 0 (chunking) and
Tier 1 (bucketed engine) are swaps behind one seam. It is a module-level function, not a
mesh subclass, so callers keep passing plain `trimesh.Trimesh`.

*Alternatives:* monkey-patching `Trimesh.contains` (hidden global behaviour; affects tests
that use `mesh.contains` as an oracle); a wrapper class (changes every signature).

### D2. Chunking as the outermost layer (Tier 0)

Points are processed in chunks of at most `P` (module constants, per engine). The
trimesh engine uses `CHUNK_TRIMESH = 128`: measured workload is ≈ 880 candidate pairs
per point at 417 B per pair, whereas the 8,756-point call seen in finishing is ≈ 3 GiB.
Measured on base_head `demo`: 256 points gave a 525.4 MiB finishing peak (just over the
512 MiB budget), 128 points gave 329.6 MiB, both with an identical digest. The bucketed engine (≈ 3–10 pairs per
point) uses `CHUNK_BUCKETED = 8192`. Each point's trimesh
answer depends only on its own two rays. The one exception is the "broken" retry, which
draws an unseeded random direction for the whole set of broken rays; chunking changes
how those draws are grouped. Broken rays require a disagreement between the two
directions that is not explained by free space. That should not occur on watertight
heads, and the golden digest detects it if it does. Chunking stays in front of the
trimesh delegation path after Tier 1.

*Alternatives:* lower trimesh memory by subclassing the intersector (couples us to
trimesh internals more deeply than D3 does).

### D3. Bucketed parity engine (Tier 1)

**Exactness argument:** a ray along `d` hits a triangle only if the origin's projection
onto the plane ⟂ `d` lies in the triangle's projection. So any triangle whose projected
bounding box misses the origin's cell is a guaranteed miss.

**Index**, built once per mesh state:
- Orthonormal basis `(e1, e2)` ⟂ `d = trimesh default direction`.
- Project vertices into that basis and compute per-triangle 2D bounding boxes.
- Uniform grid sized for a mean of ~4 triangle references per non-empty cell.
- CSR storage: `cell_start[int64]`, `cell_tris[int32]`.
- Memory is O(F + cells). For ~5k faces that is well under 1 MiB.

**Query** (per point chunk):
1. Mask points outside `mesh.bounds` (trimesh does the same; answer `False`).
2. Project each point and compute its cell. Expand the candidates via `np.repeat` over
   the CSR ranges.
3. Run the narrow phase on the (point, triangle) pairs:
   - signed ray parameter `t` along `d`;
   - barycentric containment;
   - de-duplicate hits per ray by location, matching trimesh's `intersects_location`.
4. Split the hits into forward (`t > 0`) and backward (`t < 0`) and count them with
   `np.bincount`.
5. Classify each point exactly as `contains_points` does: agree, one-freespace, broken.

**Degenerate rays are delegated** to chunked `mesh.contains`, so trimesh stays the
authority wherever float-level differences could flip a result. A point is degenerate if:
- a candidate's minimum barycentric coordinate is within `BARY_MARGIN = 1e-7` of zero
  (trimesh accepts `(-1e-13, 1+1e-13)`);
- a hit lies within `T_MARGIN = 1e-5` of the origin along the ray (trimesh's "forward"
  test is `distance > -1e-6`, so such a hit is counted by *both* rays);
- two hits on one ray are closer than `HIT_SEPARATION = 1e-6` (trimesh merges hits by
  location);
- a near-parallel triangle (`|n · d| <= PARALLEL_MARGIN = 1e-4`, ten times trimesh's own
  `|n · d| > 1e-5` validity cut-off, tested on `|n · d|` itself: a shape ratio cannot stand
  in for it, because for a triangle stretched along the ray the shadow ratio scales as
  `L·|n · d|/w`) or a sliver (shadow shape `AREA_RATIO_MIN = 1e-4`, 3D shape
  `AREA_RATIO_3D_MIN = 1e-3`, the quantity trimesh's Cramer barycentrics are conditioned
  on) has a padded box holding the point;
- the two directions disagree with hits on both sides, which is trimesh's unseeded
  random retry.

**Narrow-phase math** mirrors trimesh's formulation (plane intersection then
barycentrics). It is implemented in-module rather than imported from trimesh's private
helpers, so trimesh upgrades cannot silently change the engine. Agreement is enforced by
the corpus test against the installed `mesh.contains`. If any lines are adapted from
trimesh (MIT), the module carries the attribution.

*Alternatives:*
- embreex: float32 rays break byte-identity.
- Generalised winding numbers in NumPy: O(points × F) again.
- An SDF grid: approximate.
- coal: semantics change (research.md).

### D4. Index cache and invalidation

The index lives in a module-level dict keyed by `id(mesh)`, each entry holding a
`weakref` (whose callback removes the entry when the mesh dies), trimesh's content
`hash(mesh)` and the index. `hash(mesh)` costs ~5 µs once cached (measured) and is the
same change detector `mesh.triangles_tree` and trimesh's ray intersector use, so a mesh
that trimesh would re-index is re-indexed here too. The index is rebuilt on a hash
mismatch and builds are serialised by a lock. Sculpted meshes are new objects per
request, so the cache never grows beyond live meshes. (The planned `WeakKeyDictionary`
was dropped: `Trimesh.__hash__` is content-based, so a mutated key would be orphaned
under its old hash.)

*Alternatives:* storing the index in `mesh._cache` (private API); an explicit index
handle threaded through every call (signature churn across `build_finishing`).

### D5. Level-order bisection in `resample_path`

For each chunk of `S = 4096` input segments:

1. Start with arrays for the endpoint joints `(r, theta, h, phi)` of the active
   segments, plus each segment's `(input index, path key)`.
2. Repeat at each level, up to depth 11:
   - Compute heated corners for both endpoints with the batched FK and tool frame.
   - Compute the max corner displacement and compare it to the per-segment limit (cut or
     rapid).
   - Retire segments that pass, or that hit depth 11.
   - Split the rest at `first + 0.5 * (second - first)`, the same IEEE expression as
     `_interpolate_joint`. Each child extends the path key with 0 or 1.
3. Emit each segment's leaves in path-key order. That is exactly the depth-first order
   of today's recursion, so the output joint list is identical.
4. Cumulative counts locate the exact input segment where `len(out) > max_frames` would
   first be true, and raise `FrameCapExceededError` with the count the recursive
   implementation produces.
5. Progress is reported once per chunk.

Corners are computed once per unique endpoint (children share their parent's
midpoint).

**Batched FK.** `kinematics.forward_kinematics_batch(r, theta, h, phi, config)` returns
arrays and mirrors the scalar formula's operation order. Bit-equality with `math.sin`
and `math.cos` is verified first. If NumPy's SIMD `sin` and `cos` differ on this CPU,
the batch path evaluates them with `np.vectorize(math.sin)` and `np.vectorize(math.cos)`.

FK only feeds the split *decision*; emitted joints come from interpolation, which is
exact. The reference recursive implementation is retained in the test suite as the
equivalence oracle.

*Alternatives:* uniform `ceil(d / limit)` (changes the tree); memoising the scalar
recursion (still Python per pose).

### D6. Batched gouge prefilter

`detect_gouges_detailed` processes `gouge_sample_poses` in chunks of `G = 1024` poses:

1. Build each pose's tool frame and its 29 samples, vectorised across the chunk.
2. Apply the existing AABB reject, then build the shrunken samples.
3. Run one `inside_test.contains` call for the chunk and reduce per pose with
   `reshape(-1, 29).any(axis=1)`.
4. Compute exact distance only for hit poses, one pose at a time, in order, through
   `inside_test.signed_distance`: trimesh's own `proximity.signed_distance` run on a proxy
   mesh whose `ray.contains_points` is `inside_test.contains`. trimesh takes most signs from
   the closest triangle's normal and only ray-casts the rest; the profile showed that
   fallback (trimesh's slow path) dominated the phase once the prefilter was cheap. The
   distances are bit-identical to `mesh.nearest.signed_distance` (`TestFastSignedDistance`).
   `on_surface` stays an unchanged trimesh call.
5. Run-grouping consumes the per-pose results in the original order, so events,
   `previous` tracking and the worst-depth diagnostic are unchanged.
6. Progress and cancellation fire at every chunk boundary. A chunk evaluates in well
   under a second, so cancellation latency does not regress.

`detect_gouges` (the public single-diagnostic API) shares the same batched core.
`_gouge_at_pose` stays as the reference oracle.

**Frame-construction parity:** `_pose_for_axis` → `tool_model.tool_pose` uses
`math.atan2` and `np.cross` with a normalisation. The vectorised frame builder must
reproduce those operations bit for bit. If it cannot, D6 builds frames with the existing
scalar function, which is cheap compared with the inside test, and vectorises only the
sample generation and the inside test.

### D7. Measurement architecture

`tests/_phase_probe.py` stays outside discovery, gated by `RUN_PHASE_PROBE=1`, and runs
through `scripts/safe-test.sh`. It gains:

- **Per-phase peak RSS:** write `5` to `/proc/self/clear_refs` at phase start, read
  `VmHWM` at phase end. If that write fails, fall back to a 10 ms RSS-sampling thread
  and record `peak_method` either way.
- **Workload counters:** `inside_test` keeps process-local integer counters (calls,
  points, in-AABB points, candidate pairs, degenerate-delegated points, index builds).
  A probe-only shim counts calls and points on the trimesh path for the before-capture.
- **Progress cadence:** timestamps of every progress callback, giving the max and p95
  interval per phase.
- **Golden digest:** canonical JSON of the `ToolpathResult`, hashed with SHA-256, plus
  summary counts. The full canonical dump goes to the scratch directory only.
- **Environment block** and an output path under this change (`PHASE_PROBE_OUT`
  defaults to `openspec/changes/toolpath-memory/`).

The counters are module globals, read and reset by the probe and the tests. They add an
integer increment per call, which is negligible.

## Risks / Trade-offs

- **[Bucketed engine disagrees with trimesh on a non-degenerate ray]** → Corpus agreement
  test (including vertex-aligned rays and near-surface points), plus golden digests in
  both tiers. On any disagreement, widen `ε_b`/`ε_n` (more delegation, still exact)
  before touching the math.
- **[Delegation rate too high to matter]** → The probe reports delegated points per
  phase. The expectation is ≪ 1% on smooth heads; if it is large, investigate the cell
  basis or ε before shipping.
- **[trimesh's unseeded broken-ray retry makes today's output non-deterministic]** →
  Detected as a digest flake in the before-capture: run it twice and record the result.
  If it flakes, seed is not ours to fix in trimesh; document it and compare with
  per-run digests.
- **[NumPy trig differs from libm]** → Verified first. Fallback is vectorised `math`
  functions (D5).
- **[Frame-construction parity in D6]** → Scalar fallback (D6).
- **[Phase weights stop matching reality]** → Progress stays monotonic and in range (the
  spec is still met). The new shares are recorded for the follow-up.
- **[Cache keyed on content hash costs more than expected]** → Fallback key (D4). The
  probe's `index_builds` counter must equal the number of distinct meshes.
- **[Wall time is container-dependent]** → Machine-independent counters are recorded
  alongside wall time. Before and after are taken on the same container class on the
  same day, and the environment block is recorded.

## Migration & Rollback Plan

- Land in this order, each step verified against the golden digests before the next:
  1. probe and golden tooling, plus the before-capture (no production change);
  2. Tier 0 chunking, plus `rtree` in `requirements.txt`;
  3. Tier 1 bucketed engine behind `inside_test.contains`;
  4. level-order resampling;
  5. batched gouge prefilter;
  6. the after-capture.
- Rollback is per step. The `inside_test` engine selection is a module constant
  (`ENGINE = "bucketed" | "trimesh"`) for the duration of this change, so step 3 can be
  disabled without reverting steps 4–5. The reference implementations for resampling and
  gouges stay in the tests, not in production.
- No data migration. No API, JSON-schema or UI changes.

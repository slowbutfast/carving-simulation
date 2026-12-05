# toolpath-performance Specification

## Purpose
Keep toolpath generation fast and memory-bounded without changing its output: optimised paths stay byte-identical to the committed golden digests, the bucketed inside test agrees with trimesh and delegates near-degenerate cases to it, and per-phase runtime and peak-memory metrics are captured before and after any optimisation.

## Requirements

### Requirement: Optimised generation is byte-identical to the golden digest

`toolpath_sim.generate_synthetic_carve_path` SHALL produce a `ToolpathResult` whose
canonical serialisation (frames, diagnostics, `unreachable_percent`, `collision_log`;
floats serialised with `repr` round-trip precision, keys sorted) has the same SHA-256 as
the golden digest captured before any production change in this change. Golden digests
SHALL exist for:

- the sculpted base_head `demo` with sliders `{"nose": 1.0, "chin": 0.6, "brow": 0.4}`;
- the `head_2` target `demo`;
- the short-stock fixture `demo` (`tests/_fixtures.py`).

Each golden record SHALL also store the frame count, `unreachable_percent`, the number
of collision events per code and the canonicalisation version, so a mismatch can be
localised without the full dump.

#### Scenario: Short-stock output is unchanged in the default tier

- **WHEN** the default tier generates the short-stock fixture `demo`
- **THEN** the canonical SHA-256 equals the committed short-stock golden digest

#### Scenario: Full-size outputs are unchanged in the heavy tier

- **WHEN** the heavy tier generates the sculpted base_head `demo` and the `head_2` `demo`
- **THEN** each canonical SHA-256 equals its committed golden digest
- **AND** the base_head frame count is 85,004 and `unreachable_percent` is
  `16.93548387096774`, unless the before-capture recorded different values on the same
  code, in which case the before-capture values are authoritative

#### Scenario: A mismatch is localised

- **WHEN** a digest differs
- **THEN** the golden tool names the differing sections (`summary`, `diagnostics`,
  `collision_log`, `frames`) and, for `frames`, the first differing block of 64
  consecutive frames by index range

### Requirement: Finishing peak memory is bounded

`toolpath_sim.build_finishing` SHALL NOT exceed **512 MiB** per-phase peak RSS on the
sculpted base_head `demo`, measured as the `VmHWM` high-water mark reset at phase start.
The full `demo` generation SHALL stay within the default runner budget of
**1,536 MiB** peak RSS. Both budgets SHALL be met while the output-equivalence
requirement holds.

#### Scenario: Finishing stays inside its budget

- **WHEN** the heavy-tier memory test runs finishing on the sculpted base_head `demo`
- **THEN** the finishing per-phase peak RSS is at most 512 MiB

#### Scenario: The full generation fits the default budget

- **WHEN** the sculpted base_head `demo` generation runs under
  `RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=8388608`
- **THEN** the runner's `peak_rss_mb` is at most 1,536
- **AND** an over-budget run fails with exit status 4 or a clean `MemoryError`, never a
  container OOM kill

### Requirement: Inside test agrees with trimesh and has bounded memory per call

A single inside-test entry point (`inside_test.contains(mesh, points)`) SHALL be the only
inside test used by `tool_model.body_penetrates` and the gouge scan. For every point, it
SHALL return the same boolean as `mesh.contains` on the same mesh. Rays it classifies as
**degenerate** SHALL be answered by `mesh.contains` itself. Its transient memory SHALL be
bounded by a fixed chunk size and SHALL NOT grow with the number of query points. The
per-mesh acceleration index SHALL be built at most once per mesh state and rebuilt when
the mesh's vertices or faces change. The inside-positive sign convention of
`blade-tool-model` is unchanged.

#### Scenario: Agreement on the corpus

- **WHEN** the agreement corpus is queried on the sculpted base_head, `head_2`, a sphere
  and an axis-aligned box: uniform points in the expanded bounds, points within ±1e-6 mm
  of the surface, points on rays through mesh vertices along the trimesh default
  direction, body samples of poses placed in, on and above the mesh (including
  poses that bury the shaft, the cartridge and the head box), every body sample the
  `head_2` `demo` generates, and every shrunken gouge sample from the short-stock
  `demo`
- **THEN** every boolean equals `mesh.contains` on the same points
- **AND** the count of points delegated as degenerate is reported

#### Scenario: Memory does not scale with the query

- **WHEN** 10,000 and 200,000 points are queried on the sculpted base_head
- **THEN** the per-call peak RSS increase differs by no more than the size of the result
  arrays plus 32 MiB

#### Scenario: Index invalidation

- **WHEN** a mesh is queried, its vertices are translated, and it is queried again
- **THEN** the second query reflects the translated geometry

### Requirement: Runtime dependencies cover the inside-test fallback

`requirements.txt` SHALL declare every package that the runtime generation path imports,
directly or through trimesh's fallback ray path, including `rtree`.

#### Scenario: Runtime-only install generates a toolpath

- **WHEN** a fresh environment installs only `requirements.txt` and generates the
  `head_2` `demo`
- **THEN** generation completes without an `ImportError`

### Requirement: Resampling preserves the split tree

`toolpath_sim.resample_path` SHALL emit the same joints, rapid flags and stages, in the
same order, as recursive midpoint bisection with midpoint `first + 0.5 * (second -
first)`, the heated-corner displacement test against the cut or rapid limit, and depth
cap 11. It SHALL raise `FrameCapExceededError` with the same count the recursive
implementation would raise, and SHALL bound its working memory to a fixed number of input
segments per chunk. It SHALL report local progress at chunk boundaries, monotonically, with
`0.0` at the start and `1.0` at completion.

#### Scenario: Equivalence with the reference bisection

- **WHEN** the roughing plus finishing joints of the short-stock `demo` are resampled by
  `resample_path` and by the retained reference recursive implementation
- **THEN** the outputs are equal element for element

#### Scenario: Frame cap count is unchanged

- **WHEN** a path is resampled with `max_frames` set below its resampled length
- **THEN** `FrameCapExceededError` is raised with the same count as the reference
  implementation, and its `diagnostic()` is unchanged

### Requirement: Batched gouge prefilter preserves the gouge report

`detect_gouges_detailed` SHALL evaluate the shrunken-sample inside test for many sampled
poses per call, in chunks of at most a fixed number of poses. It SHALL compute exact
signed distance and surface projection only for poses whose shrunken samples test inside.
It SHALL produce a `GougeReport` equal to the per-pose implementation's: the same events,
run grouping, depths, sample and surface points, and worst-depth diagnostic. Progress and
cooperative cancellation SHALL be honoured at every chunk boundary.

#### Scenario: Equivalence on a gouging fixture

- **WHEN** a path that deliberately buries the heated region (the existing
  gouge-detection fixture) is scanned by the batched and the per-pose implementations
- **THEN** the two `GougeReport` values are equal

#### Scenario: Cancellation latency

- **WHEN** a progress callback raises `JobCancelled` during the gouge scan
- **THEN** the scan stops at the next chunk boundary, after evaluating at most one chunk

### Requirement: Runtime metrics are recorded before and after

The phase probe SHALL write a metrics JSON with the fields defined in this change's
`tests.md` ("Runtime metrics"). These include total and per-phase wall time, per-phase
peak RSS (`VmHWM` reset per phase), RSS before and after each phase, workload counters
(inside-test calls, points, candidate pairs, delegated points, FK evaluations,
exact-distance poses), progress-callback cadence, the golden digest, and the environment
(CPU count, memory limit, available memory, Python/NumPy/trimesh versions, git commit).
A before-capture SHALL be committed before any production change, and an after-capture
on the same container class SHALL be committed with a comparison table in
`verification.md`.

#### Scenario: Baseline exists before production edits

- **WHEN** the first production-code commit of this change is made
- **THEN** `metrics-before.json` for the sculpted base_head `demo` is already committed
  and carries a git commit that predates it

#### Scenario: Comparison is reported

- **WHEN** the change is verified
- **THEN** `verification.md` contains a before/after table for every metric in
  `tests.md`, with absolute values, ratios, and the digest-equality result

### Requirement: Golden digests are re-captured only by an output-changing change

A change whose specs intentionally alter toolpath output SHALL re-capture all three golden digests (`base_head`, `head_2`, `short_stock`) with `scripts/extract_golden.py`, which SHALL accept `--change <name>` (default `toolpath-memory`, for archived provenance) and read `openspec/changes/<name>/metrics-<label>-<target>-1.json`. Each re-captured `tests/fixtures/golden_<target>.json` SHALL record `captured_from.change` and `captured_from.reason`. The re-capture SHALL happen only after the change's behaviour tests pass. A change that does not declare an output change SHALL NOT modify any golden fixture.

#### Scenario: Re-captured golden names its change

- **WHEN** `tilt-check-sweep` re-captures the goldens
- **THEN** each `tests/fixtures/golden_<target>.json` has `captured_from.change == "tilt-check-sweep"` and a non-empty `captured_from.reason`, and the default and heavy tiers pass against the new digests

#### Scenario: Default provenance still resolves

- **WHEN** `scripts/extract_golden.py before` runs with no `--change`
- **THEN** it reads from the `toolpath-memory` location as before, or exits non-zero naming the missing file if that directory has been archived

### Requirement: Fixed-wrist goldens and the demo_head box target
This change SHALL re-capture the `base_head`, `head_2` and `short_stock` golden digests under the fixed-wrist generator, using the procedure in "Golden digests are re-captured only by an output-changing change" with `captured_from.change == "fixed-wrist-3dof"`. The `head_2` target SHALL be built from `legacy_cylinder_config()`.

It SHALL add a fourth golden target, `demo_head_box`: the committed default configuration, i.e. the placed `presets/demo_head.stl` on the default box stock, `demo` preset. It SHALL be generated by `tests/_phase_probe.py` (`PROBE_TARGET=demo_head_box`), extracted by `scripts/extract_golden.py` (whose `TARGETS` gains it), and checked in the heavy tier.

The `demo_head_box` `demo` generation SHALL produce ≤ `api.max_frames` frames and SHALL stay within 1,536 MiB peak RSS under the heavy-tier runner.

#### Scenario: Four goldens match after re-capture
- **WHEN** the default and heavy tiers run after this change
- **THEN** `short_stock` (default tier), `base_head`, `head_2` and `demo_head_box` (heavy tier) all match, and each records `captured_from.change == "fixed-wrist-3dof"`

#### Scenario: Default target fits the budgets
- **WHEN** the heavy tier generates `demo_head_box`
- **THEN** its frame count is ≤ 250,000 and the runner's `peak_rss_mb` is ≤ 1,536

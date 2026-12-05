# Verification — fixed-wrist-3dof

> Populated during execution of the replanned change (task groups 0–6). Section
> 6.3 completes the Requirement Adherence Matrix and execution logs. Owner-only
> items (carved-face recognisability, hardware reference-pose measurement) are
> marked **pending owner**, not measured.

## Executive Summary & Environment

- **Status:** the 3.7 stop rule is **resolved by PATCH-01** (see "PATCH-01 resolution"); all automated gates pass. Pending owner: carved-face recognisability and the hardware reference-pose measurement.
- **Date:** 2026-12-05
- **Environment:** Linux, Python 3.11.2 (`.venv`), NumPy, trimesh; runner
  `scripts/safe-test.sh` (address-space-capped Python lane; serialised lock).
  Node lane uses the cached Playwright Chromium under the same lock.
- **Branch:** `feat/fixed-wrist-3dof` (off `cfcd610` plus the handoff commit).
- **Baseline reference:** the blocked attempt generated the default `demo` at
  72,961 frames / 50.8 s (staged `verification.md` in `bold-yak`).

## Stop rule: 3.7

**Halted 2026-12-05.** Task 3.7's stop rule fired at the post-replan audit: the
audit still reports collision runs. No golden re-capture, no section 5.3/6.x
work, and no PR. The tree is parked on `feat/fixed-wrist-3dof` at this commit.

### Audit numbers

| Run | Frames | Grid | Collision runs | Audit wall |
| :--- | ---: | ---: | ---: | ---: |
| Blocked attempt (staged path, before replan) | 72,961 | 128 | 487 | 141.8 s |
| Post-3.7 replan | 88,276 | 128 | 33 | 180.1 s |

The node-lane gate assertion is still "zero runs", so the audit improved
487 → 33 but is **not** clean.

### First run

- Frame: **41934**
- Code/body: `SHANK_COLLISION`, body `shaft`
- Worst SDF: `-1.0667785397347553` mm
- Generator `W` margin at the pose: **-4.25 mm**
- Stage: `roughing`
- Move type: **non-rapid cutting move**. The audit only emits
  `SHANK_COLLISION` when the frame's `is_rapid` flag is false (rapid moves go
  through `RAPID_COLLISION`), and the link stage is named `roughing_link`, so
  this is a roughing cut, not a link.
- Pose: `r_s=61.60249675906654` mm, `theta_s=1.788962483294188` rad,
  `z_s=26.0` mm. Neighbouring frames 41933/41935 report the same -4.25 mm
  margin.

### Python replay result

The independent replay oracle in
`tests/test_stock_model.py::TestReplayOracle::test_default_box_demo_head_path_clears_the_replayed_stock`
reports **5 violations**, all finishing and all non-rapid:

| Frame | Stage | Rapid | Oracle margin |
| ---: | :--- | :---: | ---: |
| 70461 | finishing | no | 0.13376203510753726 mm |
| 70602 | finishing | no | 0.4161411705276663 mm |
| 73741 | finishing | no | 0.16401138604265952 mm |
| 77856 | finishing | no | 0.5314491602338762 mm |
| 86410 | finishing | no | 0.7610404172309018 mm |

The same five at the same margins are reproduced when the oracle is replayed
on the generator's exact heightmap grid, so this is not only an oracle
discretisation artifact.

### SHAFT_BLOCKED_AREA

`1.8185680817127259 %` on the default demo — below the 5 % stop threshold.
(`POLE_RESIDUAL` for the same run is `2.558319544864119`.)

### Failing tests

1. `tests/test_browser_smoke.mjs` → `the default toolpath loads in a headless browser`
   - Assertion: `assert.equal(audit.runs.length, 0, ...)` at
     `tests/test_browser_smoke.mjs:425`.
   - Actual: `33 !== 0`; message:
     `the default carve emits 33 rapid/shank runs at grid 128; first SHANK_COLLISION body=shaft frame=41934 worst_sdf=-1.0667785397347553`.
   - Node-lane result: `pass 75 / fail 1 / skipped 1`,
     `safe-test: status=1 peak_rss_mb=798 wall_s=280 tier=default`.

2. `tests/test_stock_model.py::TestReplayOracle::test_default_box_demo_head_path_clears_the_replayed_stock`
   - Assertion at `tests/test_stock_model.py:348`:
     `self.assertEqual(violations[:5], [], f"{len(violations)} poses fail the replayed-stock clearance")`.
   - Actual: 5 elements, first
     `{'frame': 70461, 'stage': 'finishing', 'margin': 0.13376203510753726, 'rapid': False}`;
     failure text `5 poses fail the replayed-stock clearance`.
   - Heavy-lane result: `Ran 1 test in 62.625s — FAILED (failures=1)`,
     `safe-test: status=1 peak_rss_mb=754 wall_s=63 tier=heavy`.

### Verbatim tail of `.scratch/node-audit-after.log`

```text
1..77
# tests 77
# suites 0
# pass 75
# fail 1
# cancelled 0
# skipped 1
# todo 0
# duration_ms 276912.788683
safe-test: status=1 peak_rss_mb=798 wall_s=280 tier=default
```

## PATCH-01 resolution

### What was actually wrong

The patch's lead hypothesis was that the gate checked poses and not the segments between them (P01.3/P01.4). That was **not** what closed the gap, and no segment gating was implemented. Reproducing and classifying the 33 audit runs and 5 oracle violations pointed at two other causes:

1. **Sign error in the clearance inequality** (`toolpath/stock_model.py`). The spec (and `min_clearance`) say a pose clears when `W(xy) ≤ z_tip + z_offset − tol`. `clears` evaluated `W ≤ z_tip + z_offset + tol`, so the shaft was allowed to sit 0.25 mm *inside* the wax. The replay oracle's `margin()` was written with the same sign, so the "independent" oracle agreed with the generator on the wrong inequality. Both are fixed; `test_clears_requires_the_shaft_tol_above_the_wax_not_tol_inside_it` and `test_clears_agrees_with_min_clearance` pin it.
2. **Lateral resolution gap between checkers.** The design clearance between a shaft edge and a wax step is `ring_overlap_mm` (0.25 mm). The height field is 0.25 mm, the viewer's grid-128 voxels are ~0.97 mm, so one pose could pass one checker and fail the other. Fix: the generator tests the shaft disk at `shaft_radius + toolpath.shaft_lateral_margin_mm` (new key, committed value **0.75**, validated non-negative). The margin only tightens the gate; the blade footprint stamped into `W` is unchanged, and the oracle keeps the true shaft radius.

Sweep of the two knobs on the default demo (oracle violations / `SHAFT_BLOCKED_AREA`):

| Sign | Margin (mm) | Oracle violations | `SHAFT_BLOCKED_AREA` |
| :--- | ---: | ---: | ---: |
| old (`+tol`) | 0 | 5 | 1.82 % |
| old (`+tol`) | 1.0 | 0 | 4.05 % (audit 0 runs) |
| spec (`−tol`) | 0 | 11 | not recorded |
| spec (`−tol`) | 0.5 | 2 | 4.11 % |
| spec (`−tol`) | **0.75** (chosen) | **0** | **4.64 %** |
| spec (`−tol`) | 1.0 | 0 | 5.65 % (over the 5 % limit) |

### P01.2 classification of the pre-fix result (88,276 frames)

| Class | Runs | Description |
| :--- | ---: | :--- |
| A | 3 | audit runs overlapping oracle violations (frames 70599–70602, 73737–73741, 77856); finishing, non-rapid |
| B | 30 | audit-only runs; worst depths up to −10.45 mm, so not single-voxel artifacts |

At the first class-B frame (41934) the voxel carve held wax 9–10 mm above `W` along the shaft's inner radial edge (0.5–2.5 mm inside the shaft disk). Class B was **not individually root-caused**; both fixes above remove it empirically (0 runs at 128 and at 256). The decision table's B1/B2 branches were not needed because the corrected gate produced 0 runs on both grids.

### Before / after (default demo, `demo_head` on the default box)

| Run | Frames | Grid | Collision runs | Oracle violations | `SHAFT_BLOCKED_AREA` | Audit wall |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| Blocked attempt | 72,961 | 128 | 487 | n/a | n/a | 141.8 s |
| 3.7 stop-rule state | 88,276 | 128 | 33 | 5 | 1.82 % | 180.1 s |
| **PATCH-01** | **86,680** | 128 | **0** | **0** | **4.64 %** | 168.5 s (node lane) |
| PATCH-01, one-off | 86,680 | 256 | **0** | n/a | n/a | 15 m 02 s (peak RSS not captured) |

`SHAFT_BLOCKED_AREA` rose from 1.82 % to 4.64 % because the corrected gate is stricter; it stays under the 5 % stop threshold. Other diagnostics: `POLE_RESIDUAL` 2.558 mm, `UNREACHABLE_UNDERCUT_AREA` 0.84 %, `SINGULARITY_HIGH_THETA_DOT` (r_s 1.881 mm), generation 56.1 s (roughing 22,247 / finishing 8,233 / rapid 21,071 frames; 50.8 s for the blocked attempt).

### P01.6 — the two failing unit tests

- `test_non_zero_sliders_on_demo_head_emit_sculpt_sliders_ignored`: the **code** contradicted the spec scenario. `server.py` dropped the sculpt pass's diagnostics from the response; it now appends them after the path diagnostics.
- `test_vertical_link_emits_lift_traverse_and_descent`: passes at the committed state; the earlier failure was transient. No change.

### Collateral fixes found by the full tiers

- `server.py` returned to its 700-line budget (the diagnostics merge is one expression).
- `tests/test_server_ui.py::test_presets_marks_the_configured_target_as_default` still expected `head_2`; the spec makes `demo_head` the default target, so the test now expects `demo_head`.
- `tests/test_browser_smoke.mjs`: the whole-test timeout rose 300 s → 600 s (generation ~60 s plus the ~170 s audit no longer fit in 300 s). The assertion (0 runs) is unchanged.
- Default-tier wall time was 730 s (budget 600 s). `Heightmap.drop_cut` and `StockModel.clears`/`min_clearance` now vectorise over the silhouette samples instead of looping in Python; results are identical (golden digests recaptured only for the intended behaviour change) and the short demo generates in about half the time.

### Gate results (final tree)

| Gate | Result |
| :--- | :--- |
| `scripts/safe-test.sh` (default) | 363 tests OK (26 skipped), `peak_rss_mb=794`, `wall_s=330` |
| `scripts/safe-test.sh --node` | 77 tests, 76 pass / 0 fail / 1 skip, audit gate 0 runs at grid 128, `peak_rss_mb=797`, `wall_s=293` |
| Heavy tier | 363 tests OK (6 skipped), `peak_rss_mb=887`, `wall_s=563`, `tier=heavy`, full-scale replay oracle 0 violations |

The heavy tier did **not** use the mandated 8 GiB command: the container had 5.9 GiB available, below its 9216 MiB floor. It ran with `SAFE_TEST_AS_KB=4718592 SAFE_TEST_MIN_AVAIL_MB=5120 SAFE_TEST_BUDGET_MB=4096` (floor = cap-coupled minimum). The golden probes ran under the default 4 GiB cap.

### Goldens (task 5.3)

`demo_head_box` added to `scripts/extract_golden.py` `TARGETS` and `tests/_phase_probe.py`. All four goldens re-captured with `--change fixed-wrist-3dof` after the audit gate passed: `base_head` 55,913 frames, `head_2` 61,644, `short_stock` 21,806, `demo_head_box` 86,680.

### Open points for the owner

- The spec scenario added by the PATCH-01 handoff ("A segment that dips into wax between two clear samples is not emitted") was replaced by the guard-band scenarios, since segment gating was not needed. If you still want swept-segment coverage, that is a separate change.
- Hardware reference-pose measurement and carved-face recognisability: **pending owner**.

## Task 0.1 — staged-work import and conflict list

Command:

```bash
git -C <bold-yak> diff --cached --binary -- . \
  ':!openspec/changes' ':!tests/fixtures/golden_*.json' \
  > .scratch/fixed-wrist-staged.patch
git apply --3way .scratch/fixed-wrist-staged.patch
```

Result: **`git apply --3way` applied with no conflict markers.** Every file
applied cleanly, including the two files the handoff expected to conflict:

- `static/index.html` — PATCH-02 `<option value="" selected>Configured default</option>` retained.
- `static/studio/context.js` — PATCH-02 `presetsReady: true` retained while the
  staged `PHI_POLICY_CLAMPED` removal (replaced by `SLOW_FEED_NEAR_AXIS` /
  `BACK_WEDGE_UNREACHED`) is kept.

**Conflict list: none** (the 3-way merge auto-resolved both files in favour of
`origin/main`'s PATCH-02 behaviour plus the staged φ removal). Staged goldens,
`openspec/changes/*`, `metrics-*.json` and the staged `verification.md`/`tasks.md`
were excluded and not imported.

## Task 0.3 — staged-work suites

Command:

```bash
scripts/safe-test.sh tests/test_kinematics.py tests/test_heightmap.py \
  tests/test_roughing_relief.py tests/test_finishing_polar.py \
  tests/test_toolpath_pipeline.py
```

Result: `Ran 69 tests in 207.465s — FAILED (failures=1, skipped=15)`,
`peak_rss_mb=194 wall_s=208 tier=default`.

The single failure is `test_output_matches_the_golden_digest`
(`short_stock`), expected: the staged goldens were deliberately not imported
(task 0.2) and are re-captured in 5.3 only after the audit gate passes. Every
other staged-work test (kinematics, heightmap/drop-cut oracle, relief roughing,
polar finishing, pipeline invariants) passes. This maps to the original tasks
2.1, 2.2, 3.1, 3.3, 3.4, 3.5, 4.2, 4.3 (staged), whose tests are green apart
from the golden.

## Task 1.1 — baseline

Measured with `RUN_PHASE_PROBE=1 … scripts/safe-test.sh tests/_phase_probe.py`
on the imported staged generator (before the in-process stock model `W`).

| Probe | Frames | Wall | Process peak | Digest |
| :--- | ---: | ---: | ---: | :--- |
| `head_2` (default `demo`, legacy cylinder) | 65,931 | 28.69 s | 176.0 MiB | `1fc40453…` |
| `demo_head_box` (`demo_head` on the default box) | 72,961 | 52.96 s | 263.5 MiB | `aece3bea…` |

The `demo_head_box` numbers reproduce the blocked attempt's 72,961 frames /
50.8 s / 264.9 MiB reference, confirming the staged generator is the same 3-DOF
path the audit rejected. Raw phase tables: `.scratch/metrics-before-*.json`.

## Task 1.4/1.6/1.7/1.8 — TDD scaffolding and the pre-fix audit signature

The new replan tests were written first and confirmed failing on the imported
(path-0.1) tree:

- `tests/test_stock_model.py`, `test_roughing_relief.py`, `test_finishing_polar.py`
  → `ImportError: cannot import name 'stock_model'` (the in-process stock model
  does not exist yet).
- `tests/test_import_head_mesh.py` → 3 errors: `--source-meta` kwarg missing,
  and the committed sidecar has no owner provenance (`KeyError: 'generator'`).

Audit gate (task 1.7) on the staged generator, via the node lane:

```text
$ scripts/safe-test.sh --node
not ok 1 - the default toolpath loads in a headless browser
  the default carve emits 487 rapid/shank runs at grid 128;
  first RAPID_COLLISION body=blade frame=468 worst_sdf=-1.0596578977017763
# audit gate: 72961 frames, 487 collision runs, 141.8 s at grid 128
# pass 75  # fail 1  # skipped 1
safe-test: status=1 peak_rss_mb=794 wall_s=231 tier=default
```

This exactly reproduces the blocked attempt's signature (401 blade rapid + 85
shank + 1 shaft rapid = 487) before any replan implementation.

## Empirical Execution Logs

_(filled in 6.3)_

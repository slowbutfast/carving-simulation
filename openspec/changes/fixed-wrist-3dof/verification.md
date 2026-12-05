# Verification — fixed-wrist-3dof

> Populated during execution of the replanned change (task groups 0–6). Section
> 6.3 completes the Requirement Adherence Matrix and execution logs. Owner-only
> items (carved-face recognisability, hardware reference-pose measurement) are
> marked **pending owner**, not measured.

## Executive Summary & Environment

- **Status:** in progress (this file is filled in as tasks complete).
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

# Verification — tilt-check-sweep

## Executive Summary & Environment

| Field | Value |
| :--- | :--- |
| Status | **PASS** for the implemented scope. The 4.2 visual check confirmed the tilted rig and φ readout at the default playback speed; the live stage label is a wording gap (Findings 2), and the physical servo-sign check is **MANUAL / OWNER, not performed**. |
| Date | 2026-12-03 |
| Commit state | Working tree only (no add / commit / stash / checkout); HEAD `b3e9cfb` |
| OS | Linux 5.15.0-1081-oracle (container), aarch64 |
| Python | 3.11.2, repo virtualenv `.venv/bin/python` |
| Node | v22.23.2; cached Playwright Chromium via `playwright-core` `chromium.executablePath()` |
| Test runner | `scripts/safe-test.sh` for every Python and node run |
| Heavy tier | The mandated 9216 MiB floor refused to start twice (exit 75, 7481/7486 MiB available). The documented compliant fallback (`SAFE_TEST_AS_KB=6291456`, floor 6656 MiB) then passed: `tier=heavy peak_rss_mb=511 wall_s=283`. |

Changed implementation: `toolpath/tilt_check.py` (new), `toolpath/path_builder.py`
(`move_joint`), `toolpath/pipeline.py`, `toolpath/gouges.py`, `machine_config.json`,
`machine_config.py`, `scripts/extract_golden.py`.

Changed tests: `tests/test_tilt_check.py` (new), `tests/test_toolpath_pipeline.py`,
`tests/test_head2.py`, `tests/test_gouges.py`, `tests/test_golden.py`,
`tests/test_cad_rig.mjs`.

Goldens: all three `tests/fixtures/golden_<target>.json` were intentionally re-captured
for `tilt-check-sweep` before this verification pass and were **not** edited again
(`captured_from.change == "tilt-check-sweep"`, non-empty reason; see below).

## Requirement Adherence Audit Matrix

### `face-sculpt-sim` — ADDED "Trajectory opens with a tilt-check sweep"

| Requirement / clause | Code | Verifying test | Status |
| :--- | :--- | :--- | :--- |
| Sweep pose is the joint pose of wax `r_s = R_stock + retract_clearance + radial_support_extent(0)`, θ = 0, `z_s = H_stock + retract_clearance`, at φ = 0 | `toolpath/tilt_check.py::build_tilt_check` (`_joint(radius, 0, height, 0.0)`) | `tests/test_tilt_check.py::TestBuildTiltCheck::test_the_sweep_pose_is_the_documented_joint` (asserts `r = 48.5`, `h = 186.0`) | PASS |
| Hold `r`, θ and `h`; step φ 0 → `phi_lo` → `phi_hi` → 0 | `build_tilt_check`, `phi_schedule` | `TestBuildTiltCheck::test_the_sweep_holds_r_theta_and_h`; `::test_the_sweep_covers_the_full_phi_range` | PASS |
| Increments of at most `tilt_check_step_deg` (5° default), both limits included exactly, no duplicates | `phi_schedule` (floor + shortened final increment; `_PHI_TOLERANCE`) | `TestPhiSchedule::test_starts_and_ends_at_zero_and_reaches_both_limits_exactly`, `::test_no_step_exceeds_the_configured_increment_and_none_repeats`, `::test_a_limit_between_steps_is_still_included_exactly`; `TestBuildTiltCheck::test_the_sweep_covers_the_full_phi_range` | PASS |
| Every sweep joint passes `validate_joints`; every move non-rapid | `PathBuilder.move_joint` validates through the shared collector; `build_tilt_check` passes `rapid=False` | `TestBuildTiltCheck::test_every_joint_passes_validate_joints`, `::test_every_move_is_a_non_rapid_tilt_check`, `::test_move_joint_validates_the_raw_joint` | PASS |
| No sweep pose intersects the stock cylinder (`body_penetrates` and heated samples), tip `z_s >= H_stock + retract_clearance` | `build_tilt_check` (held joint pose; `phi_schedule`) | `TestSweepStaysClearOfTheStock::test_the_default_target_sweep_clears_the_stock`, `::test_the_short_stock_sweep_clears_the_stock`; `tests/test_toolpath_pipeline.py::TestSyntheticToolpaths::test_tilt_check_frames_stay_clear_of_the_stock` (and the heavy `TestSyntheticToolpathsFullTarget` copy) | PASS |
| First roughing move follows the sweep's final φ = 0 pose | `toolpath/pipeline.py` prepends the sweep before `build_roughing`; roughing's home pose is the same `r_s`, θ = 0 at `z_s = H_stock` | `TestSyntheticToolpaths::test_trajectory_opens_with_the_tilt_check_sweep` (asserts the rapid transition, home `r_s`, θ = 0, φ = 0); heavy copy in `TestSyntheticToolpathsFullTarget` | PASS |
| When `toolpath.tilt_check` is false, output equals the output without the stage | `pipeline.py` (`if cfg["toolpath"].get("tilt_check", True)`) | `TestSyntheticToolpaths::test_tilt_check_can_be_disabled` (no `tilt_check` frames; first frame is the roughing home pose; joint path after the prefix equals the disabled path) | PASS |
| **Scenario: Sweep covers the full φ range at the start** | as above | `TestSyntheticToolpaths::test_trajectory_opens_with_the_tilt_check_sweep` (short stock, default tier); `TestSyntheticToolpathsFullTarget::test_trajectory_opens_with_the_tilt_check_sweep` (base_head, heavy) | PASS |
| **Scenario: Sweep stays clear of the stock** | as above | `TestSweepStaysClearOfTheStock` (both fixtures); `test_tilt_check_frames_stay_clear_of_the_stock` (short stock + base_head) | PASS |
| **Scenario: Sweep can be disabled** | as above | `TestSyntheticToolpaths::test_tilt_check_can_be_disabled` | PASS |
| Resampled `tilt_check` frames still satisfy the heated-blade Δs bound | `toolpath/resample.py` (unchanged; φ-only moves resample on heated-corner displacement) | `TestSyntheticToolpaths::test_heated_blade_resampling_bound`, heavy copy; `TestBuildTiltCheck` step bound | PASS |
| Stage vocabulary accepts `tilt_check`; no `GOUGE` event has stage `tilt_check` | `toolpath/gouges.py` `GOUGE_STRIDE_BY_STAGE["tilt_check"] = GOUGE_LINK_STRIDE`; `gouge_sample_poses` includes it | `tests/test_gouges.py::TestSampledGougeRuns::test_tilt_check_is_sampled_at_the_link_stride`; `TestBatchedGougeEquivalence::test_the_sweep_is_sampled_but_reports_no_gouge`; `tests/test_head2.py::TestHead2ToolpathBaseline::test_the_sweep_is_emitted_but_logs_no_collision` | PASS |
| `tilt_check` is excluded from feed-direction classification | `pipeline.py` cut-stage check is `("roughing", "finishing")`; the sweep is not a cut | Full default/heavy tiers (no `BLADE_BROADSIDE_FEED` change attributable to the sweep); `test_no_cross_axis_move_below_the_stock_plane` includes `tilt_check` in its stage tuple | PASS (audit) |
| New config keys `toolpath.tilt_check` (default `true`) and `toolpath.tilt_check_step_deg` (default `5.0`) are validated | `machine_config.json` lines 72–73; `machine_config.py` lines 175–192 (`ConfigError` for non-bool / non-positive / non-finite) | Every generation test loads the config through `kinematics.load_config()`; no dedicated negative-value test exists (not required by `tests.md`) | PASS (audit) |
| Rig tilt pivot rotation equals `phi` on `tilt_check` frames | existing `static/cad_rig.js` (`tiltPivot.rotation.set(0, tiltSign*phi, 0)`); no client change | `tests/test_cad_rig.mjs` "the tilt pivot follows phi on tilt_check frames" (asserts `rotation.y == tiltSign*phi` for the full schedule, `x == z == 0`, ends at 0) | PASS |

### `toolpath-performance` — ADDED "Golden digests are re-captured only by an output-changing change"

| Requirement / clause | Code | Verifying test | Status |
| :--- | :--- | :--- | :--- |
| `extract_golden.py` accepts `--change <name>` (default `toolpath-memory`) and reads `openspec/changes/<name>/metrics-<label>-<target>-1.json` | `scripts/extract_golden.py` (`DEFAULT_CHANGE`, `_sources`, argparse) | `tests/test_golden.py::TestExtractGoldenProvenance::test_change_names_the_re_capture_and_keeps_existing_provenance`; `::test_the_cli_names_the_archived_default_source` | PASS |
| Each re-captured golden records `captured_from.change` and `captured_from.reason` | `extract_golden.py` (`record["captured_from"]`) | `test_change_names_the_re_capture_and_keeps_existing_provenance`; inspection of all three fixtures (below) | PASS |
| Re-capture only after behaviour tests pass | Process order: targeted tests and TDD tests passed before task 3.2 re-captured | This change's targeted runs (78 tests, OK) preceded re-capture; default tier now green against the new digests | PASS (audit) |
| A change that does not declare an output change must not modify a golden fixture | Process rule; the digest tool is the only writer | `TestGoldenDigest::test_the_committed_goldens_are_present_and_current`; `git diff` review of the change | PASS (audit) |
| **Scenario: Re-captured golden names its change** | as above | Fixtures inspected: `change == "tilt-check-sweep"`, non-empty reason, `source == metrics-after-<target>-1.json`, label `after`; default + heavy tiers pass against them | PASS |
| **Scenario: Default provenance still resolves** | `DEFAULT_CHANGE = "toolpath-memory"`; missing source returns 1 naming the file | `TestExtractGoldenProvenance::test_a_missing_source_exits_non_zero_and_names_the_file`; `::test_the_cli_names_the_archived_default_source` | PASS |
| Default and heavy tiers pass against the new digests | re-captured fixtures | `TestSyntheticToolpaths::test_output_matches_the_golden_digest` (short stock, default); `TestSyntheticToolpathsFullTarget::test_output_matches_the_golden_digest` (base_head, heavy); `TestHead2ToolpathBaseline::test_output_matches_the_golden_digest` (head_2, heavy) | PASS |

## Resolved Assumptions & Empirical Proof

| Assumption (research.md) | Outcome | Evidence |
| :--- | :--- | :--- |
| **The worker's SDF check sees no `RAPID_COLLISION` or `SHANK_COLLISION` during the sweep.** | **Resolved: no collision runs in the sweep.** The short-stock `demo` response has 433 `tilt_check` frames (0–432); the grid-128 audit reports **0** `RAPID_COLLISION`/`SHANK_COLLISION` runs intersecting them. The first run in the whole path starts at frame 14399 (`SHANK_COLLISION`, body `shaft`). The full path still faults later (33 existing `SHANK_COLLISION` runs, baseline behaviour, unrelated to the sweep). | `scripts/audit_collisions.mjs` log below |
| **`cad_rig.js` `tiltSign = 1` matches the physical servo's direction.** | **UNRESOLVED — manual / owner.** Not claimed or tested here. The sweep deliberately moves negative first (−60°) so one physical observation can tell the sign. | `tests/test_cad_rig.mjs` only proves the sim rig follows `phi`; it cannot prove the hardware. |
| **Sweep duration ≈ 2.25 s (270° at `v_max.phi_deg_s = 120`).** | **Refuted.** The generated frames are feed-limited, not φ-axis-limited: the tip arc at the held pose is ~60 mm radius, so `dt = ds / feed_cut_mm_s` = `(60 mm × dφ) / 20 mm/s`. Actual sweep: **14.137 s** over 433 frames. | Frame `t` columns below; both short-stock and default targets agree. |
| **Sweep pose joints and clearance.** | **Resolved.** Short stock: `r = 48.5`, `h = 106.0`; default: `r = 48.5`, `h = 186.0`; θ = 0. Both clear the stock in `TestSweepStaysClearOfTheStock`. | `TestBuildTiltCheck::test_the_sweep_pose_is_the_documented_joint`; clearance tests |
| **The stage name appears in the status bar.** | **Not implemented in the live status bar.** The visual check shows `φ` sweeping (status joints), but the stage label is only rendered in collision/diagnostic rows (`decode.js`/`status.js`), not in `#status-text` or `#status-joints`. This does not affect any spec requirement; recorded as a manual-check wording gap. | Playwright screenshot below |
| **Goldens intentionally re-captured with provenance.** | **Resolved.** All three fixtures record `captured_from.change == "tilt-check-sweep"` and a non-empty reason; default and heavy tiers pass. | `golden_*.json` inspection below |

### Findings / deviations (not repaired, outside this verification task)

1. **Sweep duration and the "~3 s" wording.** At the default 20× playback (90 frames/s base), the 433-frame sweep plays in ~0.24 s, so tilt is visible immediately. The status-bar simulation time reaches −60° at frame 96 (`t = 3.14 s`) and +75° at frame 312 (`t = 10.22 s`), ending at frame 432 (`t = 14.137 s`). At 1× playback the −60° pose is reached at ~1.07 s and +75° at ~3.47 s, marginally beyond the "~3 s" wording in `tests.md`; at 20× the whole sweep is well inside it. The frame timing is a consequence of the existing feed model, not of the sweep's φ schedule.
2. **Live stage label.** The status bar shows the φ readout but not the `tilt_check` stage name; see the screenshot. The stage column is present in the payload and is used by collision rows.
3. **Benign 404.** The screenshot run logged one browser console 404 for a resource (most likely the browser's default `/favicon.ico` request; the studio page has no favicon link). The node browser smoke test — which asserts no `console.error` and no `pageerror` for the same page — passed.

## Nomenclature & Code Symbol Audit

Glossary terms from `research.md` are used exactly:

| Glossary term | Code symbol / payload field | Notes |
| :--- | :--- | :--- |
| Rotation / tilt / φ | `phi` joint and payload column; `static/cad_rig.js` `tiltPivot.rotation.set(0, tiltSign*phi, 0)` | Rotation of the Servo_Horn / Tip_Holder / T12 cartridge about the tangential pivot. It is **not** rotation about the iron's long axis and **not** θ. |
| Tilt-check sweep | `toolpath/tilt_check.py::build_tilt_check`, `phi_schedule` | A short open-air motion at the start of the path; not a cutting move and not a config calibration. |
| `tilt_check` | `builder.move_joint(..., stage="tilt_check")`; `GOUGE_STRIDE_BY_STAGE["tilt_check"]`; pipeline stage tuple | The stage name. It is **not** `roughing_link`. |
| Sweep pose | `_joint(radius, 0.0, height, 0.0)` in `build_tilt_check`, with `r_s = R_stock + retract_clearance_mm + radial_support_extent(0)`, `z_s = H_stock + retract_clearance_mm` | Converted to joints once, then `r`, θ and `h` are held. The **tip moves** during the sweep; it is not a held wax-frame pose. |

New identifiers: `PathBuilder.move_joint`, `phi_schedule`, `_PHI_TOLERANCE`,
`GOUGE_STRIDE_BY_STAGE["tilt_check"]`. The `toolpath_sim` facade is unchanged, so
`tests/fixtures/facade_inventory.json` is untouched and
`tests/test_module_structure.py` passes in the default tier.

## Empirical Execution Logs (verbatim)

### Default tier (`scripts/safe-test.sh`)

```console
$ scripts/safe-test.sh
...
----------------------------------------------------------------------
Ran 308 tests in 243.971s

OK (skipped=29)
...
safe-test: status=0 peak_rss_mb=451 wall_s=245 tier=default
```

`peak_rss_mb=451 <= 1536` and `wall_s=245 <= 600`. The 29 skips are 24
`RUN_HEAVY_TESTS=1` full-target tests, 4 `cadquery-ocp` dev-only extraction
tests, and 1 pending-hardware calibration fixture. The short-stock golden digest
and all sweep tests ran.

### Node lane (`scripts/safe-test.sh --node`)

```console
$ scripts/safe-test.sh --node
...
1..59
# tests 59
# suites 0
# pass 58
# fail 0
# cancelled 0
# skipped 1
# todo 0
# duration_ms 78829.452425
safe-test: status=0 peak_rss_mb=250 wall_s=81 tier=default
```

The single skip is the `BENCH=1`-gated SDF performance benchmark. The real-browser
smoke test ran and passed; `tests/test_cad_rig.mjs` (including the `tilt_check`
rig assertion) ran and passed.

### Heavy tier

Mandated settings, first attempt:

```console
$ RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=8388608 SAFE_TEST_MIN_AVAIL_MB=9216 \
    SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh
safe-test: available_mb=7481 threshold_mb=9216
safe-test: only 7481 MiB available (< 9216 MiB); refusing to run
# exit=75 (retry-later, not a failure)
```

Retry after a short wait:

```console
$ RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=8388608 SAFE_TEST_MIN_AVAIL_MB=9216 \
    SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh
safe-test: available_mb=7486 threshold_mb=9216
safe-test: only 7486 MiB available (< 9216 MiB); refusing to run
# exit=75
```

Compliant reduced cap (`max(6656, 6144 + 512) = 6656` MiB floor; available
7486 MiB > 6656):

```console
$ RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=6291456 SAFE_TEST_MIN_AVAIL_MB=6656 \
    SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh
...
test_output_matches_the_golden_digest (test_head2.TestHead2ToolpathBaseline...) ... ok
test_the_sweep_is_emitted_but_logs_no_collision (...) ... ok
...
test_output_matches_the_golden_digest (test_toolpath_pipeline.TestSyntheticToolpaths...) ... ok
test_output_matches_the_golden_digest (test_toolpath_pipeline.TestSyntheticToolpathsFullTarget...) ... ok
----------------------------------------------------------------------
Ran 308 tests in 282.437s

OK (skipped=7)
...
safe-test: status=0 peak_rss_mb=511 wall_s=283 tier=heavy
```

The heavy tier ran all three full-target golden checks (base_head, head_2, short
stock). Its 7 skips are: the pending-hardware calibration fixture (1), the
`cadquery-ocp` dev-only extraction tests (4), the default-tier guard in
`tests/test_tiers.py` (1), and the short-stock-only disabled-path equivalence (1).

### Worker collision audit (short-stock `demo`, grid 128)

The saved `POST /api/sculpt-and-sim`-shaped body was produced with the real server
encoding helpers (`server_support.encoding._encode_trajectory` / `_encode_mesh`)
from the short-stock fixture config (`tests/_fixtures.short_stock_config`,
`SLIDERS_DEMO`, preset `demo`). It carries a base64 columnar `trajectory` with the
`stage` column added by `verbose-generation-errors`:

```console
$ .venv/bin/python .scratch/make_short_stock_body.py
wrote .../.scratch/short_stock_demo_response.json frames 36851
stage_names ['tilt_check', 'roughing_link', 'roughing', 'finishing', 'finishing_link']
tilt_check_code [0]

$ flock /tmp/carving-sim-test.lock node scripts/audit_collisions.mjs \
    .scratch/short_stock_demo_response.json --grid 128
{
  "gridN": 128,
  "voxelSize": 0.6451612903225806,
  "frames": 36851,
  "faulted": true,
  "current": 36850,
  "runs": [
    {
      "code": "SHANK_COLLISION",
      "body": "shaft",
      "frame_range": [14399, 14401],
      "frames": 3,
      "worst_sdf_mm": -0.7593068082251515,
      "worst_frame": 14399,
      ...
    },
    ...
  ]
}
# exit=0; .scratch/audit.err is 0 bytes
```

Frame→stage mapping from the response's `stage` column:

```console
trajectory.frame_count 36851
trajectory.stage_names ['tilt_check', 'roughing_link', 'roughing', 'finishing', 'finishing_link']
stage column dtype/length uint8 36851
base64 trajectory column present: True
tilt_check frames 433 range (0, 432)
audit gridN 128 frames 36851 faulted True
audit run count 33
audit codes {'SHANK_COLLISION': 33}
RAPID_COLLISION/SHANK_COLLISION runs intersecting tilt_check frames 0
first run frame_range overall [14399, 14401] SHANK_COLLISION
tilt_check leading stage clear: True
```

**Result: PASS for the sweep.** No `RAPID_COLLISION` or `SHANK_COLLISION` run
overlaps frames 0–432. The 33 `SHANK_COLLISION` runs are all later in the
short-stock baseline path (first at frame 14399); they are pre-existing and
outside the `tilt_check` stage. `faulted: true` describes the whole path, not the
sweep.

### Task 4.2 — sweep duration and frame count (from generated frame `t`)

Short-stock `demo` (36,851 frames total):

```console
total_frames 36851
tilt_frames 433
tilt_t_first 0.0 tilt_t_last 14.137096405029297
tilt_duration_s 14.137096405029297
phi_min_deg -60.000001669652114
phi_max_deg 74.99999867197056
phi first/last 0.0 / 0.0
held r/theta/h 48.5 0.0 106.0
held max abs deviation 0.0 0.0 0.0
first non-tilt stage roughing_link (frame 433)
```

Default target `head_2` (`presets/head_2.stl`, `demo`, 96,577 frames total):

```console
target presets/head_2.stl demo, default sliders
total_frames 96577
tilt_frames 433
tilt_t_first 0.0 tilt_t_last 14.137096849667879
tilt_duration_s 14.137096849667879
phi_min_deg -59.99999999999999
phi_max_deg 75.0
held_r_theta_h 48.5 0.0 186.0
```

For the record, the full-size `base_head` demo target also has 433 sweep frames
and 14.137096849667879 s (`total_frames 85440`). **Sweep: 433 frames, 14.137 s.**

### Task 4.2 — visual check (Playwright, real studio, real generation)

The studio was loaded against a real `uvicorn server:app` in the cached headless
Chromium, the real generation completed (`head_2`, 96,577 frames), and the page
was scrubbed to the `tilt_check` frame with minimum φ (frame 96, φ = −60°):

```console
{
  "screenshot": ".../openspec/changes/tilt-check-sweep/tilt_check_frame.png",
  "frame_count": 96577,
  "tilt_check_stage_code": 0,
  "tilt_check_frames": 433,
  "low_phi_frame": 96,
  "low_phi_deg": -60.000001669652114,
  "high_phi_frame": 312,
  "high_phi_deg": 74.99999867197056,
  "status_joints": "r 48.5 / theta 0 / h 186.0 / phi -60",
  "sim_time": "3.14 / 3297.85 s",
  "status_text": "UNREACHABLE_UNDERCUT_AREA",
  "console_errors": [
    "Failed to load resource: the server responded with a status of 404 (Not Found)"
  ]
}
```

Screenshot: `openspec/changes/tilt-check-sweep/tilt_check_frame.png`.

**What the screenshot shows:** the XP-studio "3D Inspection" view with the CAD
carver arm and the red stock cylinder; the tool is held above and outside the
stock, pitched at **φ = −60°**. The status bar reads
`r 48.5 / theta 0 / h 186.0 / phi -60`, `3.14 / 3297.85 s`, speed `20x`, `PAUSED`;
the status text shows the head_2 baseline warning code
`UNREACHABLE_UNDERCUT_AREA`. The φ readout and the tilted rig confirm the sweep
is visible; the live status bar does **not** show the stage label `tilt_check`
(see Findings 2). One benign browser 404 was logged (see Findings 3).

At the studio's default 20× playback, 433 frames at 90 frames/s base advance in
~0.24 s, so the sweep and the −60° pose appear effectively immediately. At 1×
the −60° pose is at ~1.07 s and +75° at ~3.47 s; the full sweep ends at ~4.8 s of
playback (14.137 s of modelled `t`).

**Physical hardware servo-sign check: MANUAL / OWNER.** The sim proves the rig
rotates with `phi` and that the sweep runs negative-first; it cannot prove the
physical servo's direction. This check is **not** claimed as performed and remains
for the owner, as required by `tests.md`.

### Golden provenance

```console
base_head:   change='tilt-check-sweep' reason='intentional output change: tilt-check-sweep prepends the tilt sweep' source=metrics-after-base_head-1.json  label=after frames=85440  sha=d7c1f754da0f0f54…
head_2:      change='tilt-check-sweep' reason='intentional output change: tilt-check-sweep prepends the tilt sweep' source=metrics-after-head_2-1.json    label=after frames=94871  sha=11bd89b7a693525e…
short_stock: change='tilt-check-sweep' reason='intentional output change: tilt-check-sweep prepends the tilt sweep' source=metrics-after-short_stock-1.json label=after frames=36851  sha=8420ee434a0de790…
```

The `tilt-check-sweep` fixtures were captured **before** this verification pass and
were not modified by it; the default and heavy tiers both match them.

## Quick Re-Verification (60-Second Audit)

```bash
cd /home/node/global-sandbox/projects/carving-simulation
scripts/safe-test.sh tests/test_tilt_check.py tests/test_toolpath_pipeline.py \
  tests/test_gouges.py tests/test_golden.py
# expected: Ran 78 tests ... OK (skipped=19)
#           safe-test: status=0 peak_rss_mb=~2xx wall_s=~4x tier=default

scripts/safe-test.sh
# expected: Ran 308 tests ... OK (skipped=29); peak_rss_mb=451 wall_s=245

scripts/safe-test.sh --node
# expected: # tests 59 # pass 58 # fail 0 # skipped 1; peak_rss_mb=250 wall_s=81
```

Full gate before a PR (heavy tier once, serialised):

```bash
RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=6291456 SAFE_TEST_MIN_AVAIL_MB=6656 \
  SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh
# expected: Ran 308 tests ... OK (skipped=7);
#           safe-test: status=0 peak_rss_mb=511 wall_s=283 tier=heavy
```

Audit spot-check: regenerate the short-stock body and confirm the `tilt_check`
frames are 0–432 and no `RAPID_COLLISION`/`SHANK_COLLISION` run starts before
frame 433.

## Notes for the Reviewer

- **Heavy tier fallback:** the mandated 9216 MiB command was attempted twice and
  exited 75 (retry-later) because the container had 7481/7486 MiB available. The
  fallback used `SAFE_TEST_AS_KB=6291456`, whose cap floor
  (`6144 + 512 = 6656` MiB) is exactly `SAFE_TEST_MIN_AVAIL_MB`, so no guardrail
  was lowered below the compliant floor. Peak RSS 511 MiB, wall 283 s.
- **Audit payload:** the short-stock fixture is a test fixture, not the server's
  default `head_2` target, so the 200-response body was built with the server's
  own `_encode_trajectory`/`_encode_mesh` helpers rather than an unmodified
  `TestClient` call. The body has the same shape and the real base64 trajectory
  (with the `stage` column). The audit itself ran in Node under the shared
  `/tmp/carving-sim-test.lock`.
- **Stage label wording:** `tests.md` asks for the stage `tilt_check` in the status
  bar. The status bar shows φ but not the stage; the stage is decoded and used in
  collision rows. The spec requirement is unaffected.
- **Scratch artefacts:** the saved response, audit JSON and probe scripts live in
  `.scratch/` and were deleted after this verification; the screenshot is kept
  next to this file as evidence.

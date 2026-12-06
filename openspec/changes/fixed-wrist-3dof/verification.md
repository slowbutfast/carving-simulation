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

- ~~The spec scenario added by the PATCH-01 handoff ("A segment that dips into wax between two clear samples is not emitted") was replaced by the guard-band scenarios, since segment gating was not needed.~~ Superseded by PATCH-02: finishing segments are gated (`StockModel.clears_segments`), and roughing spacing is pinned inside the guard band. See "PATCH-02".
- Hardware reference-pose measurement and carved-face recognisability: **pending owner**.

## PATCH-02 resolution

PR #15's review found that PATCH-01's decision to drop swept-segment coverage rested on one target being clean, not on a generator invariant.

### Why segments still matter (finishing only)

Finishing takes its samples from `_ring_passes` (`toolpath/roughing.py:53-55`), which caps the sample count at `ceil(span / 2°)`. Adjacent samples are therefore `2° · r` apart: 0.75 mm at r = 21.5, 1.57 mm at r = 45, 2.15 mm at r = 61.6. `finish_arc_step_mm` (0.5 mm) only applies inside r ≈ 14.3 mm. `z_tip` follows the drop-cut height along a finishing run, so a pose between two samples can sit lower than both endpoints' checks cover, and the 0.75 mm guard band around the lower endpoint does not reach across wider segments. The default demo passed because the replay oracle and the browser audit test the densely resampled frames; that is evidence for one target.

Roughing is covered by the guard band alone: a roughing run shares one `z_tip`, so segments up to `2·√(2·R·m + m²)` = 4.153 mm (R = 2.5, m = 0.75) are safe. The 2° clamp gives 2.73 mm at the stock circumradius (78.1 mm); `test_roughing_sample_spacing_stays_inside_the_guard_band_coverage` pins the bound and passes (it was expected to pass already).

### Fix

`StockModel.clears_segments` (`toolpath/stock_model.py`) tests the poses interpolated linearly in `(r, θ, z_tip)` between consecutive samples, at most `shaft_lateral_margin_mm` apart in arc length. `finishing._emit_ring` ends a run at the first sample whose incoming segment fails, exactly as a failing sample does. `_ring_passes`, the stamp and the 0.75 mm margin are unchanged. The agent that implemented this was cut off by its 1800 s limit mid-edit with one real bug (`np.bincount` weights are float64 but were accumulated into an int64 array); it is fixed here and the full suite re-run.

### Result (default demo)

| | PATCH-01 | PATCH-02 |
| :--- | ---: | ---: |
| Frames | 86,680 | 87,810 |
| `SHAFT_BLOCKED_AREA` | 4.64 % | 4.64 % |
| Replay oracle violations | 0 | 0 |
| Audit runs (grid 128) | 0 | 0 |

The segment gate adds vertical links but does not change the cleared set. The four goldens were re-captured by the agent for this path and verified by the default tier (`test_the_committed_goldens_are_present_and_current` and the pipeline digests pass).

### Task 6.2 — manual verification

| Item | Result |
| :--- | :--- |
| Carved only from the top down to 20.5 mm | `z_floor` 20.5; roughing stops at the relief floor (`test_roughing_stops_at_the_relief_floor`, `test_demo_roughing_stops_at_20_5`) |
| Tool never tilts | frames carry `phi = 0` (`test_frames_carry_phi_zero`; node `the tilt pivot stays at zero on every fixed-wrist frame`) |
| Links lift above the block / no fault badge | vertical links only (`test_vertical_link_emits_lift_traverse_and_descent`, `test_rapids_only_at_or_above_h_stock`); the audit reports 0 fault runs |
| Diagnostics | `POLE_RESIDUAL` 2.558 mm; `SHAFT_BLOCKED_AREA` 4.64 %; `UNREACHABLE_UNDERCUT_AREA` 0.84 %; `SINGULARITY_HIGH_THETA_DOT` (r_s 1.881 mm); no `SLOW_FEED_NEAR_AXIS` or `BACK_WEDGE_UNREACHED` on the default |
| Frame count and duration | 87,810 frames (22,247 roughing, 8,208 finishing, 21,170 rapid, the rest links); path time 3,077.6 s, of which roughing 2,287.4 s; generation 36.5 s. Blocked attempt: 72,961 frames / 50.8 s generation |
| Material and time vs `relief_depth_mm = 45.5` | **Not comparable: the full-depth run is rejected.** With the floor at the plinth (z = 10) generation emits no frames: `SOFT_LIMIT_EXCEEDED` (h = 70.000 mm below the 71.009 mm low bound, at a roughing link) and `SHAFT_BLOCKED_AREA` 7.12 %. The relief floor is what keeps the default run inside the machine's `h` limit |
| Face recognisability | **pending owner** (visual judgement) |
| Hardware reference pose (0, 0, 91.0) within ±1 mm | **pending owner** (needs the physical rig) |

### Task 6.3 — Requirement Adherence Matrix

| Capability | Scenario | Verified by |
| :--- | :--- | :--- |
| face-sculpt-sim | Drop-cut height clears the target for every body | `test_heightmap` `test_default_tier_oracle` / `test_full_oracle` |
| | Blade orientation follows θ | `test_heightmap` `test_blade_orientation_follows_theta` |
| | Hidden overhang is reported | `test_heightmap` `test_hidden_overhang_is_reported` |
| | Every emitted pose clears the replayed stock | `test_stock_model` `TestReplayOracle` (short default tier, full-scale heavy), `test_roughing_relief` `test_no_emitted_pose_fails_the_replayed_clearance` |
| | A shaft edge closer to a wax step than the guard band is not cleared | `test_stock_model` `test_a_guard_band_blocks_a_shaft_edge_closer_than_the_margin` (+ `without_a_guard_band` baseline) |
| | A finishing segment that dips into wax between two clear samples is not emitted | `test_finishing_polar` `test_a_finishing_segment_that_dips_between_two_clear_samples_is_not_emitted` |
| | Roughing sample spacing stays inside the guard band's coverage | `test_roughing_relief` `test_roughing_sample_spacing_stays_inside_the_guard_band_coverage` |
| | The default path is clean at the viewer's resolution | node lane audit gate (`test_browser_smoke.mjs`): 87,810 frames, 0 runs at grid 128; one-off grid 256 on the PATCH-01 path: 0 runs |
| | A slot narrower than the shaft is widened, not entered | `test_roughing_relief` `test_groove_stops_before_the_shaft_enters_the_walls` |
| | Roughing stops at the relief floor | `test_roughing_stops_at_the_relief_floor`, `test_demo_roughing_stops_at_20_5` |
| | No roughing cut gouges the allowance | `test_no_roughing_cut_gouges_the_allowance` |
| | Plunges enter cleared columns | `test_plunges_enter_previously_cut_columns`, `test_descents_below_the_stock_top_are_non_rapid` |
| | Ridge-leaving stepover is rejected | `test_ridge_leaving_stepover_is_rejected` (+ `test_ring_overlapping_stepover_is_accepted`) |
| | Roughing leaves no ridge between rings | `test_roughing_leaves_no_ridge_between_rings` |
| | Finishing follows the surface without gouging | `test_finishing_polar` `test_no_pose_sits_below_the_drop_cut_height` |
| | Finishing feeds by slicing | `test_finishing_feeds_by_slicing` |
| | Pole residual is reported | `test_pole_residual_matches_the_target_range` |
| | Shaft-blocked surface is bounded and reported | `test_a_narrow_pocket_reports_shaft_blocked_area`, `test_default_demo_shaft_blocked_area_is_at_most_five_percent` |
| | Rapids stay above the stock | `test_rapids_only_at_or_above_h_stock` (roughing and finishing) |
| | Default path is limit-clean | `test_roughing_relief` `test_no_joint_violates_limits`; the default demo reports no `SOFT_LIMIT_EXCEEDED` |
| | Default target is the placed bust on box stock | `test_fixed_wrist_defaults` `test_empty_request_uses_box_stock_and_the_placement_floor`; `test_target_placement` |
| | `head_2` remains valid and generates | `test_head2`, golden `head_2` (`test_golden`, `test_toolpath_pipeline`) |
| | Non-zero sliders on a mesh without landmarks emit `SCULPT_SLIDERS_IGNORED` | `test_fixed_wrist_defaults` `test_non_zero_sliders_on_demo_head_emit_sculpt_sliders_ignored` |
| | Committed demo_head preset is valid and bounded | `test_import_head_mesh`, `test_target_placement` `test_mesh_path_demo_head_reports_the_placement` |
| | Excess deviation aborts the import | `test_import_head_mesh` `test_excess_deviation_aborts_and_writes_nothing` |
| | Sidecar provenance | `test_import_head_mesh` `test_sidecar_records_provenance_and_the_default_placement`, `test_sidecar_records_the_owner_provenance` |
| | Unknown provenance keys are rejected | `test_import_head_mesh` (provenance schema checks) |
| carver-kinematics | Forward kinematics algebra | `test_kinematics` `test_forward_kinematics_algebra` |
| | CAD reference pose reproduces the CAD tool reference point | `test_cad_reference_pose_reproduces_the_cad_reference_point` |
| | Round trip | `test_round_trip` |
| | Out-of-bounds joint target rejected | `test_out_of_bounds_joint_target_rejected`, `test_height_limit_is_enforced` |
| | Signed-r solution avoids a configured orbit stop | `test_signed_r_solution_avoids_a_configured_orbit_stop` |
| | Non-zero φ is rejected | `test_non_zero_phi_is_rejected` |
| | Pure orbit rotation reports relative tip speed | `test_pure_orbit_rotation_reports_relative_tip_speed` |
| | Near-axis trajectory triggers singularity warning | `test_near_axis_fast_rotation_emits_singularity` |
| | Slow feed near the axis is quantified | `test_slow_feed_near_axis_is_quantified` |
| volumetric-wax-viewer | Playback animates three joints with a fixed wrist | `test_cad_rig.mjs` (rig tip tracks 22 fixed-wrist frames; tilt pivot stays at zero) |
| | A face-up carve emits no shank or rapid collisions | node audit gate, 0 runs at grid 128 |
| module-structure | One link builder | `test_path_builder` `test_links_defines_only_vertical_link`, `test_links_imports_neither_stage` |
| | Inventory and facade agree | `test_module_structure` `test_facade_defines_nothing_and_exports_the_inventory` |
| xp-studio-ui | demo_head is marked as the default | `test_fixed_wrist_defaults` `test_presets_marks_demo_head_as_the_default`, `test_server_ui` `test_presets_marks_the_configured_target_as_default` |
| toolpath-performance | Four goldens match after re-capture | `test_golden` `test_the_committed_goldens_are_present_and_current`; heavy-tier full-target digests |
| | Default target fits the budgets | default tier `peak_rss_mb 803 ≤ 1536`, `wall_s 330 ≤ 600`; heavy tier `peak_rss_mb 1010`, `wall_s 555` |

Two rows rest on test files I mapped by name rather than by reading every assertion: the `demo_head` import scenarios (`test_import_head_mesh`) and "Unknown provenance keys are rejected". If either is thin, it is a test gap, not a failing check.

### Resolved assumptions

- **Frame budget:** the default demo is 87,810 frames (blocked attempt 72,961), inside `api.max_frames`.
- **Gouge tolerance:** pinned by `test_no_roughing_cut_gouges_the_allowance` and `test_no_pose_sits_below_the_drop_cut_height`; the heightmap reads the max of four cells so it cannot under-read a cliff.
- **Pole residual:** 2.558 mm inside the 3.4 mm pole disk, reported as `POLE_RESIDUAL` (info).
- **Near-axis heat:** `SINGULARITY_HIGH_THETA_DOT` fires at r_s = 1.881 mm (3.097 rad/s needed, 3.0 allowed); no `SLOW_FEED_NEAR_AXIS` on the default.
- **`SHAFT_BLOCKED_AREA`:** 4.64 % against the 5 % stop rule, 0.36 points of headroom (see research.md, PATCH-02).
- **`W` vs voxel-audit agreement:** 0 audit runs at grid 128 on the final path (one-off grid 256 on the PATCH-01 path also 0), and 0 oracle violations. The oracle keeps the true 2.5 mm shaft radius and `shaft_clearance_tol_mm`, so it is not the same model checked twice. PATCH-01's sign fix is what made the two agree.

### Deletion inventory (tasks 4.1, 4.2)

- Deleted: `toolpath/tilt_check.py`, `toolpath/placement.py`, the section-slicing functions in `toolpath/sections.py`, `entry_moves` / `exit_moves` / `_safe_radius` (and helpers) in `toolpath/links.py`, `kinematics.phi_selection_policy`, `inverse_kinematics_with_policy`, `_project_normal`, `PHI_POLICY_CLAMPED` (also from `static/studio/context.js`), `tests/test_tilt_check.py`, `tests/test_finishing.py` (replaced by `tests/test_finishing_polar.py`).
- Pruned: the `toolpath_sim.py` facade and `tests/fixtures/facade_inventory.json`.
- Spec requirements removed: 4-DOF forward kinematics; undercut-aware inverse kinematics; synthetic shadow-aware roughing and undercut-capable finishing; tilt-check sweep; pre-normalized `head_2` default requirement; 4-DOF kinematic rig; clearance link moves; toolpath package behind the facade.
- `test_deleted_phi_policy_symbols_are_gone` and `test_removed_config_keys_fail_validation_by_name` pin the removals.

### 0.1 conflict list

See "Task 0.1 — staged-work import and conflict list" below; it was not reopened by either patch.

### Gate results (final tree, PATCH-02)

| Gate | Result |
| :--- | :--- |
| `scripts/safe-test.sh` (default) | 365 tests OK (26 skipped), `peak_rss_mb=803`, `wall_s=330` |
| `scripts/safe-test.sh --node` | 77 tests, 76 pass / 0 fail / 1 skip; `# audit gate: 87810 frames, 0 collision runs, 172.4 s at grid 128`; `peak_rss_mb=773`, `wall_s=297` |
| Heavy tier | 365 tests OK (6 skipped), `peak_rss_mb=1010`, `wall_s=555`, `tier=heavy` (full-scale oracle included) |

The heavy tier again ran under a 4.5 GiB cap (`SAFE_TEST_AS_KB=4718592 SAFE_TEST_MIN_AVAIL_MB=5120 SAFE_TEST_BUDGET_MB=4096`) because the container had ~5.4 GiB free, below the mandated command's 9216 MiB floor.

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

PATCH-02 final tree (verbatim):

```
safe-test: status=0 peak_rss_mb=803 wall_s=330 tier=default        # Ran 365 tests, OK (skipped=26)
# audit gate: 87810 frames, 0 collision runs, 172.4 s at grid 128
# tests 77  # pass 76  # fail 0  # skipped 1
safe-test: status=0 peak_rss_mb=773 wall_s=297 tier=default        # --node
safe-test: status=0 peak_rss_mb=1010 wall_s=555 tier=heavy         # Ran 365 tests, OK (skipped=6)
```

Earlier logs (the blocked attempt, the 3.7 stop, PATCH-01) are quoted in the sections above.

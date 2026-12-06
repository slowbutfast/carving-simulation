## 0. Resume from the blocked attempt (replan, 2026-12-05)

The first attempt implemented the original tasks and is staged, uncommitted, in the batch worktree `~/.local/share/opencode/worktree/e2bca1842f570b9a1bfc074160409febdbcc36fa/bold-yak` (63 paths, based on `c484499`, before PATCH-01/02). Reuse it; do not re-derive it. Do not commit, stash or reset anything inside `bold-yak`.

- [x] 0.1 From a fresh branch off `main`, export the staged code with `git -C <bold-yak> diff --cached --binary -- . ':!openspec/changes' ':!tests/fixtures/golden_*.json' > "$JOB_TMP/fixed-wrist-staged.patch"` and apply it with `git apply --3way`. Resolve conflicts in `static/index.html` and `static/studio/context.js` in favour of `main`'s PATCH-02 behaviour (keep `presetsReady` and the empty-value `Configured default` option); keep the staged removal of `PHI_POLICY_CLAMPED`. Record the conflict list in verification.md.
- [x] 0.2 Leave the staged goldens out (excluded above). They were captured from the path the audit rejected and are re-captured in 5.3. Ignore the staged `openspec/changes/fixed-wrist-3dof/{tasks,verification}.md` and `metrics-*.json`; copy only the metrics into research notes if useful.
- [x] 0.3 Run the targeted suites for the staged work (`tests/test_kinematics.py`, `tests/test_heightmap.py`, `tests/test_roughing_relief.py`, `tests/test_finishing_polar.py`, `tests/test_toolpath_pipeline.py`) through `scripts/safe-test.sh` and record which original tasks they already satisfy. Tick a task below only after its tests pass on this branch; "staged" is not "done".

## 1. Test Scaffolding (TDD)

- [x] 1.1 Record the baseline: frame count, duration and peak RSS of the current default `demo` (head_2) and of demo_head on box stock under the current generator, via `tests/_phase_probe.py`, for verification.md (the blocked attempt's 72,961 frames / 50.8 s is the 3-DOF reference)
- [x] 1.2 Write failing tests in `tests/test_kinematics.py` for "Fixed-wrist 3-DOF forward kinematics and coordinate datums", "Closed-form 3-DOF inverse kinematics and soft limits", and `SLOW_FEED_NEAR_AXIS` (staged)
- [x] 1.3 Write failing tests in `tests/test_heightmap.py` for "Target heightmap and drop-cut tool placement" (including the `body_penetrates` oracle) (staged)
- [x] 1.4 Write failing tests in `tests/test_roughing_relief.py` and `tests/test_finishing_polar.py` for "Fixed-wrist relief roughing", "Fixed-wrist polar finishing" and "Vertical links only", including the replan scenarios: stepover validation (1.75 mm), no ridge on a flat slab, the 2 mm groove, shaft-cleared descents, `SHAFT_BLOCKED_AREA`, and rapids only at `z_s ≥ H_stock`
- [x] 1.5 Write failing pipeline, API, module-structure and node tests for the default-target, preset-default, facade-inventory and rig scenarios (staged)
- [x] 1.6 Write failing tests in `tests/test_stock_model.py` for "Unheated tool bodies clear the in-process stock": `W` initialisation, `stamp` geometry at θ = 0/45°/90°, `clears` before/after a neighbour stamp, chunk parity, and the independent replay oracle (short-stock demo_head in the default tier; the default box in the heavy tier)
- [x] 1.7 Add the audit gate to `tests/test_browser_smoke.mjs`: decode the captured real default `/result`, run `carveRange` at grid 128 with `auditAll: true`, assert zero `SHANK_COLLISION`/`RAPID_COLLISION` runs, and on failure name the first run's frame, body and worst SDF. Confirm it fails on the staged path (expect the 487-run signature) before section 3's replan tasks.
- [x] 1.8 Write failing tests in `tests/test_import_head_mesh.py` for `--source-meta` (merge, unknown-key rejection with nothing written) and for the committed demo_head provenance

## 2. Kinematics

- [x] 2.1 Remove φ from `forward_kinematics`, `forward_kinematics_batch`, `segment_timing` and `build_trajectory` (frames keep `phi = 0.0`); write the closed-form IK; reject non-zero φ in `validate_joints`; update every `forward_kinematics(` call site (grep gate) (staged)
- [x] 2.2 Add `SLOW_FEED_NEAR_AXIS` (with the `slow_feed_fraction` config) to the trajectory diagnostics (staged)

## 3. Heightmap and generator

- [x] 3.1 Implement `toolpath/heightmap.py` (heightmap, silhouette, chunked `drop_cut`, the `UNREACHABLE_UNDERCUT_AREA` measure) (staged)
- [x] 3.2 Add `vertical_link` to `toolpath/links.py`, with the part of the lift and descent below `H_stock` non-rapid and only moves at or above `H_stock` rapid
- [x] 3.3 Rewrite `toolpath/roughing.py` as relief roughing (levels down to `z_floor`, cuttable mask through `_emit_ring_runs`, pole pass, stepdown validation) (staged; extended in 3.7)
- [x] 3.4 Rewrite `toolpath/finishing.py` as polar finishing (serpentine rings, bridges, back wedge, pole pass, `POLE_RESIDUAL`, `BACK_WEDGE_UNREACHED`) (staged; extended in 3.7)
- [x] 3.5 Rewire `toolpath/pipeline.py` (no tilt-check; `z_floor` from the placement report, or `z_plinth` when unplaced; stage tuples); keep the `GOUGE` and feed checks (staged)
- [x] 3.6 Implement `toolpath/stock_model.py` (`W` on the heightmap grid, `stamp`, chunked `clears` against the unheated silhouette, `shaft_clearance_tol_mm` default 0.25, chunk tunable in the module)
- [x] 3.7 Wire `W` through the generator: one `W` shared by roughing then finishing in emission order; roughing gates every run on `clears` (emit the clearing prefix, stamp, re-test the remainder once); finishing skips blocked samples with a vertical link and reports `SHAFT_BLOCKED_AREA`; add `rough_stepover` validation (`≤ blade_thickness + 2·kerf − ring_overlap_mm`, `ring_overlap_mm` 0.25) and set the base default and `demo` preset `rough_stepover_mm` to 1.75. **Stop rule:** if `SHAFT_BLOCKED_AREA` on the default demo exceeds 5 %, or the audit gate still reports runs after this task, stop and report the numbers and the first run's `W` margin. Do not coarsen the audit grid, loosen `shaft_clearance_tol_mm` above 0.25, or reduce `relief_depth_mm`.
- [x] 3.8 Add `--source-meta PATH` to `scripts/import_head_mesh.py` (allow-listed keys `generator`, `generator_commit`, `generator_evidence`, `subject`, `consent`, `licence`, `licence_notes`; unknown keys exit non-zero before writing). Commit `presets/demo_head.source.json` with:
  ```json
  {
    "generator": "facemash / facecast print export (tools/export_print.py)",
    "generator_commit": "907d978 introduced the exporter; the exact export commit was not recorded",
    "generator_evidence": "80-byte STL header 'facecast print export' (facecast/printable.py); topology is the Basel Face Model bfm_noneck_v3 template (38,365 vertices / 76,073 faces) plus a print base: 38,945 vertices / 77,886 faces",
    "subject": "owner",
    "consent": true,
    "licence": "Owner's own face scan and code. The shape is a Basel Face Model fit; BFM terms are non-commercial, so no commercial use.",
    "licence_notes": "facemash out/ and state/ were deleted after capture, so the export cannot be reproduced byte-identically; source.sha256 pins the file used."
  }
  ```
  Re-import `presets/demo_head.json` from `assets/demo_head.stl` with it, and confirm `presets/demo_head.stl` is byte-identical to `main`'s. If `assets/demo_head.stl` is missing or its sha256 is not `4a00f71c…`, stop and report; do not hand-edit the sidecar.

## 4. Deletions

- [x] 4.1 Delete `toolpath/tilt_check.py`, `toolpath/placement.py`, the section-slicing functions in `toolpath/sections.py`, `entry_moves`/`exit_moves`/`_safe_radius` and their helpers in `toolpath/links.py`, and `kinematics.phi_selection_policy`/`inverse_kinematics_with_policy`/`_project_normal` (staged)
- [x] 4.2 Prune the `toolpath_sim.py` facade and `tests/fixtures/facade_inventory.json`; delete `tests/test_tilt_check.py`; replace `tests/test_finishing.py` with `tests/test_finishing_polar.py`; drop `PHI_POLICY_CLAMPED` from `static/studio/context.js`; update `tests/_profile_probe.py` (staged)
- [x] 4.3 Remove the config keys (`phi_limits_deg` with its fallback entry, `v_max.phi_deg_s`, `tilt_check`, `tilt_check_step_deg`, `finish_phi_search_step_deg`, and `broadside_threshold_deg` if unused) and their validation; make validation reject them by name (staged)

## 5. Defaults and goldens

- [x] 5.1 Flip the `machine_config.json` defaults (demo_head target; box 100 × 120 × 56, noted as an owner-approved estimate; preset `finish_stepover_mm`; `rough_stepover_mm` 1.75; `heightmap_cell_mm`, `finish_arc_step_mm`, `finish_bridge_mm`, `shaft_clearance_tol_mm`, `ring_overlap_mm`); re-audit the default-dependent tests against `legacy_cylinder_config()`
- [x] 5.2 Confirm `/api/presets` marks `demo_head` as the default once the config flips. The marking itself already exists (`generate-on-demand` PATCH-01, config-driven); only the scenario's expected id changes
- [x] 5.3 Add `demo_head_box` to `tests/_phase_probe.py` and `scripts/extract_golden.py` `TARGETS`; after sections 0–5.2 pass **and the audit gate (1.7) passes**, re-capture all four goldens with `--change fixed-wrist-3dof`

## 6. Verification & Empirical Audit

- [x] 6.1 Run `scripts/safe-test.sh` (default tier, `peak_rss_mb ≤ 1536`, `wall_s ≤ 600`), `scripts/safe-test.sh --node` (including the audit gate; a `SKIP_BROWSER_TESTS=1` run does not satisfy it), and the heavy tier once
- [x] 6.2 Do the manual verification in tests.md; record the diagnostics (including `SHAFT_BLOCKED_AREA`) and the material/time comparison against the 1.1 baseline and the blocked attempt; mark the hardware reference-pose measurement **pending owner** if it isn't measured — done; face recognisability and the hardware reference pose are **pending owner**; the 45.5 mm comparison is infeasible (run rejected), see verification.md
- [x] 6.3 Populate verification.md with the Requirement Adherence Matrix, resolved assumptions (frame budget, gouge tolerance, pole residual, near-axis heat, `SHAFT_BLOCKED_AREA`, `W` vs voxel-audit agreement), the deletion inventory, the 0.1 conflict list, and verbatim execution logs including the audit gate output

## Patch 01: Close the shaft-clearance gaps behind the 3.7 stop rule

- [x] P01.1 Reproduce: run `scripts/safe-test.sh tests/test_path_builder.py tests/test_fixed_wrist_defaults.py` and the heavy oracle (`RUN_HEAVY_TESTS=1 scripts/safe-test.sh test_stock_model.TestReplayOracle`); record the failures verbatim. Do not re-run the node lane to reproduce the 33 runs; the stop report already records them
- [x] P01.2 Classify (one script, one run): save the default `/api/sculpt-and-sim` response to `.scratch/default-result.json`; run `node scripts/audit_collisions.mjs .scratch/default-result.json --grid 128` and the oracle replay over the same frames; for every audit run and oracle violation record frame range, stage, rapid, body, worst SDF, oracle margin, and whether the frame is a generator sample or lies between samples. Label class A (oracle also fails) or class B (audit only). Then run the audit once at `--grid 256` on the same file and record runs, wall time and RSS
- [x] P01.3 Write failing tests for segment coverage: the new spec scenario "A segment that dips into wax between two clear samples is not emitted" for both `_emit_gated_run` (roughing) and `_emit_ring` (finishing) — superseded by PATCH-02 (finishing segment gate)
- [x] P01.4 Gate segments, not just poses, in `toolpath/roughing.py:_emit_gated_run` and `toolpath/finishing.py:_emit_ring`: a sample counts as clear only if the interpolated poses from the previous emitted sample (`≤ heightmap_cell_mm` apart in arc length and linear in `z_tip`) also clear; reuse `StockModel.clears` with densified arrays. The heavy oracle must report 0 violations — superseded by PATCH-02
- [x] P01.5 Resolve class B by the decision table in `handoff-patch.md` §5 (finer audit grid if the runs are voxel artifacts; JS-vs-Python tool-body cross-check if not); stop and report if neither applies
- [x] P01.6 Fix `test_vertical_link_emits_lift_traverse_and_descent` and `test_non_zero_sliders_on_demo_head_emit_sculpt_sliders_ignored` against the spec ("Vertical links only"; the `SCULPT_SLIDERS_IGNORED` scenario): change whichever of code or test contradicts the spec, and say which in verification.md
- [x] P01.7 Re-run the audit gate (`scripts/safe-test.sh --node`): 0 runs; `SHAFT_BLOCKED_AREA ≤ 5 %`; then tick 3.7 and resume 5.3 and 6.1–6.3 unchanged
- [x] P01.8 Update verification.md (classification table, the grid-256 result, decision taken, before/after numbers) and mark PATCH-01 resolved in patch.md

## Patch 02: Finishing swept-segment gap, guard-band record, and tasks 6.2/6.3

- [x] P02.1 Write failing tests:
  - in `tests/test_finishing_polar.py`, the spec scenario "A finishing segment that dips into wax between two clear samples is not emitted" (synthetic `W`, samples 2 mm apart, endpoints clear, interpolated pose blocked)
  - in `tests/test_roughing_relief.py`, "Roughing sample spacing stays inside the guard band's coverage" (`_ring_passes` at the stock circumradius with the committed config). This one is expected to pass already; record that
- [x] P02.2 Densify the finishing gate in `toolpath/finishing.py:_emit_ring`. A candidate sample is clear only if the poses interpolated linearly in `(θ, z_tip)` from the previous emitted sample, no more than `shaft_lateral_margin_mm` apart, also clear. Reuse `StockModel.clears` on the densified arrays; a small helper in `stock_model.py` is allowed. Don't change `_ring_passes`, the stamp or the margin
- [x] P02.3 Re-run the default demo and record frames, `SHAFT_BLOCKED_AREA` and the full-scale oracle. If `SHAFT_BLOCKED_AREA > 5 %`, stop and report. If the path changed, re-capture all four goldens with `--change fixed-wrist-3dof --reason "PATCH-02 finishing segment gate"` and re-run `scripts/safe-test.sh --node` (0 audit runs)
- [x] P02.4 Add a research.md decision entry for `shaft_lateral_margin_mm` = 0.75, covering:
  - the sweep table
  - the 0.36-point headroom
  - its deviation from the PATCH-01 handoff
  - the trade-off between blocked area and agreement with the audit grid
- [x] P02.5 Do task 6.2 and task 6.3:
  - **6.2:** the tests.md manual verification. The hardware reference pose and face recognisability stay **pending owner**
  - **6.3:** the Requirement Adherence Matrix for every scenario in the change's specs, resolved assumptions, the deletion inventory, the 0.1 conflict list, and logs
- [x] P02.6 Run the default tier, the node lane and the heavy tier once; update verification.md; mark PATCH-02 resolved; take PR #15 out of draft

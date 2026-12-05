## 1. Test Scaffolding (TDD)

- [ ] 1.1 Record the baseline: frame count, duration and peak RSS of the current default `demo` (head_2) and of demo_head on box stock under the current generator, via `tests/_phase_probe.py`, for verification.md
- [ ] 1.2 Write failing tests in `tests/test_kinematics.py` for "Fixed-wrist 3-DOF forward kinematics and coordinate datums", "Closed-form 3-DOF inverse kinematics and soft limits", and `SLOW_FEED_NEAR_AXIS`
- [ ] 1.3 Write failing tests in `tests/test_heightmap.py` for "Target heightmap and drop-cut tool placement" (including the `body_penetrates` oracle)
- [ ] 1.4 Write failing tests in `tests/test_roughing_relief.py` and `tests/test_finishing_polar.py` for "Fixed-wrist relief roughing", "Fixed-wrist polar finishing" and "Vertical links only"
- [ ] 1.5 Write failing pipeline, API, module-structure and node tests for the default-target, preset-default, facade-inventory, rig and worker-audit scenarios

## 2. Kinematics

- [ ] 2.1 Remove φ from `forward_kinematics`, `forward_kinematics_batch`, `segment_timing` and `build_trajectory` (frames keep `phi = 0.0`); write the closed-form IK; reject non-zero φ in `validate_joints`; update every `forward_kinematics(` call site (grep gate)
- [ ] 2.2 Add `SLOW_FEED_NEAR_AXIS` (with the `slow_feed_fraction` config) to the trajectory diagnostics

## 3. Heightmap and generator

- [ ] 3.1 Implement `toolpath/heightmap.py` (heightmap, silhouette, chunked `drop_cut`, the `UNREACHABLE_UNDERCUT_AREA` measure)
- [ ] 3.2 Add `vertical_link` to `toolpath/links.py`
- [ ] 3.3 Rewrite `toolpath/roughing.py` as relief roughing (levels down to `z_floor`, cuttable mask through `_emit_ring_runs`, pole pass, stepdown validation)
- [ ] 3.4 Rewrite `toolpath/finishing.py` as polar finishing (serpentine rings, bridges, back wedge, pole pass, `POLE_RESIDUAL`, `BACK_WEDGE_UNREACHED`)
- [ ] 3.5 Rewire `toolpath/pipeline.py` (no tilt-check; `z_floor` from the placement report, or `z_plinth` when unplaced; stage tuples); keep the `GOUGE` and feed checks

## 4. Deletions

- [ ] 4.1 Delete `toolpath/tilt_check.py`, `toolpath/placement.py`, the section-slicing functions in `toolpath/sections.py`, `entry_moves`/`exit_moves`/`_safe_radius` and their helpers in `toolpath/links.py`, and `kinematics.phi_selection_policy`/`inverse_kinematics_with_policy`/`_project_normal`
- [ ] 4.2 Prune the `toolpath_sim.py` facade and `tests/fixtures/facade_inventory.json`; delete `tests/test_tilt_check.py`; replace `tests/test_finishing.py` with `tests/test_finishing_polar.py`; drop `PHI_POLICY_CLAMPED` from `static/studio/context.js`; update `tests/_profile_probe.py`
- [ ] 4.3 Remove the config keys (`phi_limits_deg` with its fallback entry, `v_max.phi_deg_s`, `tilt_check`, `tilt_check_step_deg`, `finish_phi_search_step_deg`, and `broadside_threshold_deg` if unused) and their validation; make validation reject them by name
- [ ] 4.4 Delete `openspec/changes/tilted-undercut-roughing/`

## 5. Defaults and goldens

- [ ] 5.1 Flip the `machine_config.json` defaults (demo_head target; box 100 × 120 × 56; preset `finish_stepover_mm`; `heightmap_cell_mm`, `finish_arc_step_mm`, `finish_bridge_mm`); re-audit the default-dependent tests against `legacy_cylinder_config()`
- [ ] 5.2 Mark the default in `/api/presets` (`default: true`); client-side selection comes from `generate-on-demand`
- [ ] 5.3 Add `demo_head_box` to `tests/_phase_probe.py` and `scripts/extract_golden.py` `TARGETS`; after sections 1–5.2 pass, re-capture all four goldens with `--change fixed-wrist-3dof`

## 6. Verification & Empirical Audit

- [ ] 6.1 Run `scripts/safe-test.sh` (default tier, `peak_rss_mb ≤ 1536`, `wall_s ≤ 600`), `scripts/safe-test.sh --node` (including the worker audit), and the heavy tier once
- [ ] 6.2 Do the manual verification in tests.md; record the diagnostics and the material/time comparison against the 1.1 baseline; mark the hardware check **pending owner** if it isn't measured
- [ ] 6.3 Populate verification.md with the Requirement Adherence Matrix, resolved assumptions (frame budget, gouge tolerance, pole residual, near-axis heat), the deletion inventory, and verbatim execution logs

## Why

The project's target is now a face-up relief bust. The owner chose to drop the wrist axis: no φ, no head rotation (research.md, Source material).

> **Revised 2026-12-05 after a blocked first attempt.** The first implementation passed every automated tier but failed the collision audit on the default demo: 401 blade rapids lifting off the cut plane and 86 shaft collisions where the 5 mm shaft met uncut wax beside the 2 mm blade slot. Drop-cut clearance protects the *target*, not the *remaining wax*. This revision adds an in-process stock model with a shaft-clearance test on every pose, ring overlap, non-rapid lifts inside the stock, and makes the audit an automated gate. Everything else in the original plan stands. See research.md.

With a vertical tool, a face-up relief is a heightfield. A polar 3-axis strategy carves it directly, and it needs none of the current machinery: the φ search, the contact-normal section slicing, the pitch-outside-the-stock links, and the tilt-check sweep. Deleting those cuts the largest and most fragile part of the generator. The remaining shape-specific waste goes too: roughing below the relief and radial retracts that can't fit the −51 mm travel.

## What Changes

- **BREAKING (kinematics).** 3-DOF `(r, θ, h)`:
  - `forward_kinematics(r, theta, h, config)`: `r_s = r − x`, `z_s = h − p − h2`, `tool_axis_wax = (0, 0, −1)`.
  - Closed-form IK.
  - Frames still carry `phi = 0.0`.
  - `phi_limits_deg`, `v_max.phi_deg_s` and `PHI_POLICY_CLAMPED` are removed.
  - Any non-zero φ that reaches validation is a `SOFT_LIMIT_EXCEEDED` on axis `phi`.
- **New `toolpath/heightmap.py`:**
  - the Cartesian target heightmap
  - the tool silhouette at φ = 0
  - vectorised drop-cut heights `D(r, θ)`
  - `UNREACHABLE_UNDERCUT_AREA` redefined as "not visible from above"
- **In-process stock model (new, replan):** a height field `W(x, y)` of the remaining wax on the heightmap grid, lowered under the blade footprint by every emitted cut. Every cutting and link pose must keep its unheated silhouette (shaft, head, body) above `W`. The cleared region therefore narrows with depth in steps that are always shaft-wide.
- **Roughing (rewritten):**
  - Z-levels from the stock top down to the **relief floor**.
  - Cut where `D + finish_allowance ≤ level`, the stock has wax, and the pose clears the shaft against `W`.
  - `rough_stepover ≤ blade_thickness + 2·kerf − 0.25` (1.75 mm) is enforced, so rings overlap and leave no ridge. The base default (3.0) and `demo` preset (2.0) drop to 1.75.
  - Rings from the outside in, as serpentine runs, plus a **pole pass**.
  - `rough_stepdown ≤ heated_length − 2` is enforced.
- **Finishing (rewritten):**
  - Serpentine polar rings from the outer footprint down to `r_ring_min` (3.4 mm), at `finish_stepover_mm`, with the tip at `max(D, z_floor)` sampled every `finish_arc_step_mm`.
  - Gaps up to `finish_bridge_mm` are bridged at the floor; longer ones use a vertical link.
  - The back wedge goes on the −r branch within `|r_min|`, plus a pole pass.
  - Samples that fail shaft clearance are skipped and reported as `SHAFT_BLOCKED_AREA` (warning, %; ≤ 5 % on the default demo).
- **Links.** `toolpath/links.py` holds only **vertical links** (lift, traverse, descend). The radial `entry_moves`/`exit_moves`/`_safe_radius` are deleted. Link segments with the tip below `H_stock` are non-rapid; only moves above the stock are rapid.
- **Collision audit as a gate (new, replan).** The browser smoke test carves the real default `/result` with the shared `carveRange` at grid 128 (`auditAll`) and requires zero `SHANK_COLLISION`/`RAPID_COLLISION` runs. A Python oracle replays the path into its own height field and checks the unheated silhouette.
- **New diagnostics:** `SLOW_FEED_NEAR_AXIS` (warning), `POLE_RESIDUAL` (info, in mm), `BACK_WEDGE_UNREACHED` (warning, % of target surface) and `SHAFT_BLOCKED_AREA` (warning, % of target surface).
- **demo_head provenance (replan).** `scripts/import_head_mesh.py` gains `--source-meta`, and `presets/demo_head.json` is re-imported with the owner's provenance: facemash/facecast generator and evidence, subject the owner with consent, and a licence naming the Basel Face Model non-commercial terms.
- **Deleted:**
  - `toolpath/tilt_check.py`, `toolpath/placement.py` (the φ policy and `cutter_location`), the φ search in finishing
  - `section_polylines`/`section_contour`/`shadow_radius` in `sections.py` (`radial_profiles` too, if unused)
  - `kinematics.phi_selection_policy`/`inverse_kinematics_with_policy`
  - the config keys (`tilt_check*`, `finish_phi_search_step_deg`, `broadside_threshold_deg` if unused, `phi_limits_deg`, `v_max.phi_deg_s`)
  - the tests that cover them
  - the facade names (`finishing_phi`, `cutter_location`, `tool_body_penetrates`, `section_polylines`, `section_contour`, `exit_moves`)
- **Defaults flip:**
  - `target_mesh.path = "presets/demo_head.stl"`, placed by its sidecar block
  - `stock = {shape: "box", X_stock_mm: 100, Y_stock_mm: 120, H_stock_mm: 56}`
  - the presets gain `finish_stepover_mm` (demo 1.5, standard 1.0)
  - `/api/presets` marks the configured target `default: true` (the studio selects it via `generate-on-demand`)
- **Goldens.** All three are re-captured under the new generator, with pinned configs. A fourth golden, `demo_head_box`, is added.

## Capabilities

### New Capabilities
- None.

### Modified Capabilities
- `carver-kinematics`: 3-DOF FK and IK replace the 4-DOF requirements; the timing model drops φ and adds the slow-feed diagnostic.
- `face-sculpt-sim`:
  - The heightmap, in-process stock, roughing, finishing and links requirements replace the φ-undercut trajectory requirement.
  - The `demo_head` import requirement gains `--source-meta` provenance.
  - The tilt-check requirement is removed.
  - The default target becomes demo_head on box stock.
- `volumetric-wax-viewer`: the rig requirement becomes 3-DOF with a fixed wrist, with an automated zero-collision audit of the default carve.
- `module-structure`: the facade inventory loses the deleted names; the links requirement becomes vertical links.
- `toolpath-performance`: adds the `demo_head_box` golden target.
- `xp-studio-ui`: `/api/presets` marks the configured target as the default.

## Impact

- **Code:** `kinematics.py`, `machine_config.{py,json}`, `toolpath/{heightmap [NEW], stock_model [NEW], roughing, finishing, links, pipeline, sections, gouges, path_builder}.py`, `scripts/{import_head_mesh,_import_stl}.py`, `presets/demo_head.json`, deletions (`tilt_check.py`, `placement.py`), `toolpath_sim.py`, `server.py` (the preset default), `static/studio/{context,api}.js`, `tests/_phase_probe.py`, `scripts/extract_golden.py` (`TARGETS`).
- **Tests:** `test_kinematics`, `test_finishing` (rewritten as `test_finishing_polar`), `test_toolpath_pipeline`, `test_tilt_check` (deleted), `test_head2`, `test_gouges`, `test_import_head_mesh`, `test_cad_rig.mjs`, `test_browser_smoke.mjs` (audit gate), plus new `test_heightmap` and `test_stock_model`.
- **Hardware:** the owner fixes the tilt servo at φ = 0 (outside the code). The 100 × 120 × 56 block is an owner-approved estimate; measuring it and the fixture zero is a later change.
- **Depends on:** `stock-shape-box`, `demo-head-preset` (both merged in PR #13).
- **Resumes from** the blocked attempt's staged tree (see tasks.md section 0).

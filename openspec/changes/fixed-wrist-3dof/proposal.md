## Why

The project's target is now a face-up relief bust. The owner chose to drop the wrist axis: no φ, no head rotation (research.md, Source material).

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
- **Roughing (rewritten):**
  - Z-levels from the stock top down to the **relief floor**.
  - Cut where `D + finish_allowance ≤ level` and the stock has wax.
  - Rings from the outside in, as serpentine runs, plus a **pole pass**.
  - `rough_stepdown ≤ heated_length − 2` is enforced.
- **Finishing (rewritten):**
  - Serpentine polar rings from the outer footprint down to `r_ring_min` (3.4 mm), at `finish_stepover_mm`, with the tip at `max(D, z_floor)` sampled every `finish_arc_step_mm`.
  - Gaps up to `finish_bridge_mm` are bridged at the floor; longer ones use a vertical link.
  - The back wedge goes on the −r branch within `|r_min|`, plus a pole pass.
- **Links.** `toolpath/links.py` holds only **vertical links** (lift, traverse, descend). The radial `entry_moves`/`exit_moves`/`_safe_radius` are deleted.
- **New diagnostics:** `SLOW_FEED_NEAR_AXIS` (warning), `POLE_RESIDUAL` (info, in mm) and `BACK_WEDGE_UNREACHED` (warning, % of target surface).
- **Deleted:**
  - `toolpath/tilt_check.py`, `toolpath/placement.py` (the φ policy and `cutter_location`), the φ search in finishing
  - `section_polylines`/`section_contour`/`shadow_radius` in `sections.py` (`radial_profiles` too, if unused)
  - `kinematics.phi_selection_policy`/`inverse_kinematics_with_policy`
  - the config keys (`tilt_check*`, `finish_phi_search_step_deg`, `broadside_threshold_deg` if unused, `phi_limits_deg`, `v_max.phi_deg_s`)
  - the tests that cover them
  - the facade names (`finishing_phi`, `cutter_location`, `tool_body_penetrates`, `section_polylines`, `section_contour`, `exit_moves`)
  - the `openspec/changes/tilted-undercut-roughing/` directory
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
  - The heightmap, roughing, finishing and links requirements replace the φ-undercut trajectory requirement.
  - The tilt-check requirement is removed.
  - The default target becomes demo_head on box stock.
- `volumetric-wax-viewer`: the rig requirement becomes 3-DOF with a fixed wrist.
- `module-structure`: the facade inventory loses the deleted names; the links requirement becomes vertical links.
- `toolpath-performance`: adds the `demo_head_box` golden target.
- `xp-studio-ui`: `/api/presets` marks the configured target as the default.

## Impact

- **Code:** `kinematics.py`, `machine_config.{py,json}`, `toolpath/{heightmap [NEW], roughing, finishing, links, pipeline, sections, gouges, path_builder}.py`, deletions (`tilt_check.py`, `placement.py`), `toolpath_sim.py`, `server.py` (the preset default), `static/studio/{context,api}.js`, `tests/_phase_probe.py`, `scripts/extract_golden.py` (`TARGETS`).
- **Tests:** `test_kinematics`, `test_finishing` (rewritten as `test_finishing_polar`), `test_toolpath_pipeline`, `test_tilt_check` (deleted), `test_head2`, `test_gouges`, `test_cad_rig.mjs`, plus new `test_heightmap`.
- **Hardware:** the owner fixes the tilt servo at φ = 0 (outside the code).
- **Depends on:** `stock-shape-box`, `demo-head-preset`.

> [!NOTE]
> This document specifies **technical system architecture only** (data flow, storage, APIs, concurrency, state synchronization, and security).
> All visual, aesthetic, and UI design decisions (colors, typography, component styling, responsive layout) must be defined in `design.md`.

## Context

After `stock-shape-box` and `demo-head-preset`:
- the box stock and its helpers exist
- demo_head is placed top-anchored with a relief floor
- the generator is still 4-DOF: tilt-check sweep → shadow roughing at φ = 0 → contact-normal finishing with a φ search, `body_penetrates` and pitch-outside-stock links
- **(replan)** a first 3-DOF implementation passed every tier but failed the collision audit: the shaft hit uncut wax beside the blade slot, and lifts off the cut plane were rapid. Clearance must be checked against the remaining wax, not just the target

The owner removed the wrist (research.md). A face-up relief under a vertical tool is a heightfield, so the generator becomes a polar 3-axis CAM.

## System Architecture Diagram

```mermaid
flowchart TD
  T[placed target + report: z_top, z_floor] --> HM[heightmap.build: Cartesian H x,y via downward rays]
  TM[tool_model: blade, shaft, head, body] --> SIL[heightmap.silhouette φ=0]
  HM --> DC[drop_cut r,θ vectorised, chunked]
  SIL --> DC
  DC --> RO[roughing: levels H−step … z_floor; rings + pole pass]
  DC --> FI[finishing: serpentine rings at max D,z_floor; bridges; pole pass]
  SG[stock_geometry] --> RO
  SG --> W[stock_model W x,y: remaining wax]
  W -->|shaft-clearance gate| RO
  W -->|shaft-clearance gate| FI
  RO -->|stamp blade footprint| W
  FI -->|stamp blade footprint| W
  RO -->|PathBuilder| PB
  FI -->|PathBuilder| PB
  LK[links.vertical_link] --> RO & FI
  PB[as_lists] --> RS[resample] --> TR[kinematics.build_trajectory 3-DOF, phi=0] --> DG[diagnostics: GOUGE, feed class, SLOW_FEED_NEAR_AXIS, POLE_RESIDUAL, BACK_WEDGE_UNREACHED, SHAFT_BLOCKED_AREA, UNREACHABLE]
```

## Goals / Non-Goals

**Goals:**
- One 3-DOF pipeline, collision-free by construction against both the target and the remaining wax, and proven so by the viewer's own collision audit.
- Nothing carved below the relief floor.
- Only vertical links.
- Diagnostics that quantify the polar-machine weak spots: the axis, the back wedge, and hidden surfaces.
- The tilt code deleted.

**Non-Goals:**
- Undercuts.
- Auto axis placement.
- Fixture collision.
- Thermal simulation.
- Physical servo removal.

## Technical Decisions

1. **Kinematics.**
   - `forward_kinematics(r, theta, h, config)` and the batch variant lose φ.
   - `build_trajectory` writes `phi = 0.0` and `tool_axis_wax = (0, 0, −1)`.
   - `segment_timing` drops the φ term.
   - `validate_joints` keeps r, h and θ, and rejects any `phi` key ≠ 0.
   - IK is three lines. `inverse_kinematics_with_policy`, `phi_selection_policy` and `_project_normal` are deleted.
   - `tool_model` keeps its φ parameters (the `blade-tool-model` spec is unchanged) and is always called with 0.
2. **Heightmap.**
   - The grid spans `[−C − s, C + s]²`, where `C = stock_circumradius` and `s` = the silhouette radius. For the default box that's about (2·(78.1 + 5) / 0.25)² ≈ 443k cells, which is 3.5 MB as float64.
   - Rays go through trimesh's ray engine in chunks of 50k. A cell with no hit gets `z_floor`.
   - The silhouette has about 150 samples: a 0.25 mm lattice over the blade box, plus rings at 0.25 mm spacing for the disks.
   - Each `drop_cut` query is bilinear-free: it uses the nearest cell, which is conservative because the cells are small. Gouge tolerance is pinned by test.
3. **Chunking.** `drop_cut` processes positions in chunks of `HEIGHTMAP_CHUNK_POSITIONS` (default 4,096): 4,096 × 150 gathers. The tunable lives in `heightmap.py`, so tests patch it there (`module-structure` rule).
4. **Sampling.**
   - Rings are at radii `r_k`. θ samples go every `finish_arc_step_mm / r_k`, clamped to at least 2° near the axis to bound counts.
   - The +r branch covers θ ∈ `theta_limits`.
   - The back wedge uses `r = −r_k`, with θ shifted by π inside the limits, only when `r_k ≤ |r_min|`.
5. **Roughing reuses `_emit_ring_runs`** with a cuttable mask in place of the shadow comparison. Its link callback becomes `vertical_link`. The `stock-shape-box` azimuth wax filter is subsumed into the mask.
6. **In-process stock model (replan).** New `toolpath/stock_model.py`:
   - `W` is a float64 array on the heightmap grid (same origin and cell size), initialised to `H_stock` inside `stock_contains_points` and `−inf` outside.
   - `stamp(poses)` lowers `W` to the tip z over the kerf-inflated blade rectangle at each pose (rotated by θ; rasterised with the same lattice the silhouette uses).
   - `clears(poses)` gathers `W` at the unheated silhouette samples (`z_offset ≥ heated_length_mm`) and tests `W ≤ z_tip + z_offset − shaft_clearance_tol_mm`. Vectorised and chunked like `drop_cut`; the chunk tunable lives in `stock_model.py`.
   - **Emission order matters.** Roughing evaluates `clears` per run against `W` as it stands before the run, emits the clearing prefix of contiguous samples, stamps them, and re-tests the remainder once (a neighbour in the same run can uncover it). Remaining blocked samples are left: deeper levels see them as uncut wax and narrow automatically. Finishing does the same and accumulates the blocked surface into `SHAFT_BLOCKED_AREA`.
   - Cost: one gather of ~350 unheated samples per candidate pose, the same order as `drop_cut`. The blocked attempt generated the default demo in 50.8 s; the budget stays ≤ 600 s wall for the default tier and ≤ 1,536 MiB.
7. **Plunge and lift safety (replan).**
   - Every level uses the same ring radii and θ samples, so a run start at level L was cut at L_prev, and the destination pose is gated by `clears`.
   - `W` only decreases, so a descent checked at its lowest pose is clear for its whole length, and a lift from a clear pose stays clear.
   - Link segments with the tip below `H_stock` are emitted non-rapid; rapids run only at or above `H_stock`. This removes the 401 blade rapids (lifts starting on the cut plane are a heated-region contact by construction).
8. **Ring overlap (replan).** Validation requires `rough_stepover ≤ blade_thickness + 2·kerf − ring_overlap_mm` (0.25), i.e. 1.75 mm. The base default (3.0) and `demo` (2.0) become 1.75; `standard` (1.5) is unchanged. Arc sampling stays ≤ `finish_arc_step_mm` (0.5), far below the blade's 6.8 mm tangential width.
9. **Finishing gaps and bridges.** Within a run, consecutive off-target samples are bridged at `z_floor` when their arc length is ≤ `finish_bridge_mm`; otherwise the run splits. This avoids lift churn around nostrils and eye sockets while not dragging across large empty floor regions.
10. **Pole pass.**
   - The tool sits at r = 0 and θ sweeps 180°, so the blade's tangential width sweeps the disk.
   - Height is `max(D over the disk, z_floor)`, where D is the max over the disk of `H − 0`.
   - The θ speed cap makes this about 3.1 s. `POLE_RESIDUAL` reports the disk's height range.
11. **Deletion order (keeping every commit green).**
   1. Add the heightmap and the new roughing and finishing behind the pipeline.
   2. Flip the pipeline.
   3. Delete the tilt-check, placement and section-slicing code.
   4. Prune the facade and its inventory.
   5. Remove the config keys and their validation.
   (`openspec/changes/tilted-undercut-roughing/` was already deleted in `a3acfa4`.)
12. **Collision audit gate (replan).** `tests/test_browser_smoke.mjs` already captures the real default `/result`. It decodes it with the studio's decoder and runs `carveRange` from `static/wax_sdf_core.js` at grid 128 with `auditAll: true`, asserting zero `RAPID_COLLISION`/`SHANK_COLLISION` runs. It runs in the node lane (no address-space cap, so V8 starts) under the same lock. A Python oracle (`tests/test_stock_model.py`) replays the emitted path into an independently coded height field and checks the unheated silhouette, so a failure is localised before the slower browser lane.
13. **demo_head provenance (replan).** `import_head_mesh.py --source-meta PATH` merges an allow-listed JSON object into the sidecar's `source` block, rejecting unknown keys before writing. `presets/demo_head.json` is regenerated from `assets/demo_head.stl` with a committed `presets/demo_head.source.json`; the STL bytes are unchanged (the importer is byte-deterministic).
14. **Defaults and goldens.**
    - The defaults flip in `machine_config.json`.
    - `_phase_probe.build_target` gains `demo_head_box`, and `extract_golden.TARGETS` gains it too.
    - All four goldens are captured with `--change fixed-wrist-3dof` after the behaviour tests pass.

## Risks / Trade-offs

- [The nearest-cell heightmap misses a sub-cell spike] → Cells are 0.25 mm against a 0.94 mm voxel, and the independent `GOUGE` report plus the drop-cut test bound it.
- [Heat build-up near the axis] → `SLOW_FEED_NEAR_AXIS` quantifies it. Mitigations, if a real carve over-melts, are a raised `v_max.theta_rad_s` once it's measured, or an axis offset.
- [Back-wedge coverage] → With X = 100, a ring of r ≤ 51 covers the box face at |x| = 50, so `BACK_WEDGE_UNREACHED` should be about 0 on the default. If the block is turned 120 along X, it reports the gap.
- [The block orientation is unverified] → The X = 100 / Y = 120 default is provisional until the CAD bbox and the physical fixture are checked (`stock-shape-box` research).
- [The test rewrite is large] → `test_finishing.py` is rewritten rather than patched. The coverage map in tests.md lists the replacements.
- [The `W` gate blocks too much finishing surface] → `SHAFT_BLOCKED_AREA` is bounded at 5 % on the default demo; above that the implementer stops and reports (no silent tuning). The fallback is a broadside widening pass, which would need its own feed-class exemption.
- [`W`-clean at 0.25 mm but not clean in the 0.97 mm voxel audit] → The audit is the gate, not `W`. If they disagree, the stop rule is to report the first audit run with its `W` margin, not to coarsen or skip the audit.
- [Smoke-test time] → The default demo takes ~51 s to generate plus the audit carve; the smoke test's timeout and the node lane's ≤ 600 s budget are checked in task 6.1.
- [Removing φ from the FK signatures breaks callers] → A grep gate in tasks covers every `forward_kinematics(` call site, and the facade inventory test catches removed names.

## Migration & Rollback Plan

**BREAKING** for any external caller passing φ to `forward_kinematics` (none outside the repo). Configs keeping `phi_limits_deg` or `tilt_check` get a validation error naming the removed key, so stale configs fail loudly. Rollback is reverting the change commit; the goldens revert with it.

## Source material

**2026-12-04, owner:**

> "i think we're gonna make the default model for this project a face-up bust."

> "…it's fine that we don't have this undercut feature. I think for right now, especially if we can reduce it to a degree of freedom model, and that's also simplifying the mechanics and tool generation. … Can you propose the new structure of what and how the tool will work, given this new change to where we don't use phi and we don't rotate the toolhead? if we're just gonna print this geometry."

**2026-12-04, design response (this session), summarised:**
- 3-DOF (θ, h, r) with the wrist locked at φ = 0.
- A polar heightmap dilated by the tool silhouette (drop-cutter).
- Roughing terraced down to a relief floor.
- Serpentine polar finishing that feeds along θ.
- Vertical links only.
- The tilt-specific paths deleted.

The owner was asked "delete the 4-DOF paths, or keep them behind a switch?" and the default relief depth.

**2026-12-04, owner:** "deleting it is fine. and that default looks good. ff the specs for the change."

This is change 3 of 3: `stock-shape-box` → `demo-head-preset` → `fixed-wrist-3dof`.

### Raised but not acted on

- **`tilted-undercut-roughing`.** It is deleted unapplied. Its premise (undercuts on upright heads) doesn't apply to a face-up relief with a fixed wrist.
- **A flattest-patch axis placement.** Rejected as the default in `demo-head-preset` (scale cost).
- **Spiral finishing.** It can't wrap continuously with θ limited to ±170°, so it's replaced by a serpentine.
- **Fixture collision bodies.** Out of scope; the fit margin keeps cuts inside the block.
- **Physical servo removal.** That's a mechanical task for the owner. The sim's rig keeps the `tilt` link static at φ = 0.

## Glossary

| Term | Means | Does NOT mean |
| :--- | :--- | :--- |
| Fixed wrist / 3-DOF | Joints `(r, θ, h)`; the tool axis is always −Z. Frames still carry `phi = 0.0` for payload compatibility. | A wrist that's merely limited. No code path may produce φ ≠ 0. |
| Heightmap | `H(x, y)`: the highest target-surface z under each cell of a Cartesian grid (`heightmap_cell_mm`, default 0.25 mm), from downward rays; `z_floor` where there's no surface. | A polar grid. Polar sampling happens at query time. |
| Tool silhouette | The tool's horizontal cross-sections at φ = 0, as `(a_n, a_w, z_offset)` samples: the blade box (`blade_thickness+2·kerf` × `blade_width+2·kerf`) over `[0, heated_length]`, the shaft disk (r 2.5) from 14 mm, the head envelope from `head_clearance_mm`, and the body disk (r 3.5) from 75 mm. | The heated region alone. |
| Drop-cut height | `D(r, θ) = max over silhouette samples (H(xy_sample(r, θ)) − z_offset)`: the lowest tip height at which no part of the tool lies below the target surface. | The surface height at (r, θ). |
| Relief floor | `z_floor` from the placement report (`demo-head-preset`); `z_plinth` for unplaced targets. | The stock seat. |
| Ring | The set of tool positions at one radius r, swept along θ. | A full 360° circle. θ is limited to ±170°, and the back wedge goes on the −r branch. |
| Run | A contiguous θ interval of one ring where cutting is allowed. | A whole ring. |
| Pole pass | A tool at r = 0 sweeping θ by 180°, so the blade's tangential width spins through the disk r ≤ `r_ring_min`. | A plunge. |
| `r_ring_min` | `blade_width/2 + melt_kerf` = 3.4 mm: the smallest ring radius. | `r_s_min_mm` (the singularity warning threshold). |
| Vertical link | Lift to `z_safe = H_stock + retract_clearance_mm`, traverse in (r, θ), descend. | A radial retract. Those no longer exist. |

## External research

| Source | What it establishes | Licence | Accessed |
| :--- | :--- | :--- | :--- |
| The drop-cutter / heightmap tool-placement pattern (standard CAM technique; e.g. OpenCAMLib documentation) | The tool tip height is the maximum of (surface − tool profile offset) over the tool footprint. | Pattern only; no code used | 2026-12-04 |

## Candidate tech

| Option | Decision | Reason | Date |
| :--- | :--- | :--- | :--- |
| A Cartesian heightmap plus silhouette sampling at query time | Adopted | The blade's orientation varies with θ (a_w = e_θ), so one fixed dilation kernel doesn't work. Sampling ~100 silhouette points per query vectorises well. | 2026-12-04 |
| A polar heightmap | Rejected | The cell size varies with r, and the axis singularity is in the grid itself. | 2026-12-04 |
| Keeping `body_penetrates` and the φ search in the generator | Rejected | At a fixed φ the drop-cut height guarantees clearance by construction. `body_penetrates` stays as a test-side oracle. | 2026-12-04 |
| A `wrist: fixed \| pitch` switch | Rejected (owner, 2026-12-04) | It doubles the test surface. Git history keeps the 4-DOF code. | 2026-12-04 |

## Patterns adopted

- `PathBuilder` and serpentine runs from `toolpath-path-builder`.
- The golden re-capture procedure from `tilt-check-sweep`.
- Located diagnostics from `verbose-generation-errors`.

## Verified facts

| Claim | Value | How verified | Date | Volatility |
| :--- | :--- | :--- | :--- | :--- |
| Tool dimensions | Blade 1.2 × 6.0 × 14.0, kerf 0.4, heated 14.0, shaft r 2.5, body r 3.5, head clearance 46.59 mm | `.venv/bin/python`, `kinematics.load_config()["tool"]` | 2026-12-04 | decays (CAD) |
| Blade orientation at φ = 0 | `a_w = e_θ` (width tangential), `a_n` radial. Feeding along θ is *slice*, and a radial move is broadside | `blade-tool-model` spec; the roughing slice ≥ 90% scenario | 2026-12-04 | stable |
| Vertical-tool Z reach | `z_s = h − 60 ∈ [11.0, 171.0]` | `h_limits [71.0091, 231]`, `p = 60` | 2026-12-04 | decays |
| θ speed cap | `v_max.theta_rad_s = 1.0` → tip speed ≤ r mm/s; below the 20 mm/s cut feed for r < 20 mm | `machine_config.json` | 2026-12-04 | decays |
| Relief depth versus head clearance | 35 mm < 46.59 mm, so the head envelope can't reach the relief | Arithmetic | 2026-12-04 | decays |
| Roughing plunge safety | stepdown 8 (demo 10) < heated length 14, so a vertical plunge into one level keeps the shaft above the previous level | Config | 2026-12-04 | decays |
| Nose at the axis | A 1.99 mm height range in the 4 mm-radius footprint at the centred placement | `demo-head-preset` research | 2026-12-04 | stable |
| φ-specific symbols and their users | `inverse_kinematics_with_policy`/`PHI_POLICY_CLAMPED` (`kinematics.py`, `tests/test_kinematics.py`, `static/studio/context.js`); `finishing_phi`, `cutter_location`, `tool_body_penetrates` (`toolpath/placement.py`, `finishing.py`, `links.py`, the facade); `section_polylines`/`section_contour` (`toolpath/sections.py`, the facade, `tests/test_finishing.py`, `tests/_profile_probe.py`); `entry_moves`/`exit_moves` (`toolpath/links.py`, the facade, tests); `tilt_check` (pipeline, gouges, config, 5 test files); `phi_deg_s` (config, `kinematics.py`) | `grep -rln` | 2026-12-04 | decays |
| The facade inventory pins exported names | `tests/fixtures/facade_inventory.json` | Read | 2026-12-04 | stable |

## Unverified assumptions

- **The demo frame count stays under 250,000.** Estimated at about 34k pre-resample finishing joints with a 1 mm stepover and 0.5 mm arcs. Measured in task 1.
- **Heightmap cells of 0.25 mm keep gouges within 0.1 mm.** Checked by the independent `GOUGE` report (`gouges.py`, unchanged) on demo_head.
- **Leaving 1.99 mm of residual at the pole is visually acceptable.** That needs an owner look after a carve. `POLE_RESIDUAL` reports it.
- **Heat input near the axis is tolerable.** `SLOW_FEED_NEAR_AXIS` quantifies it, but physical over-melt needs a real carve.

## Superseded claims

- *2026-12-02 plans:* "φ moves during roughing (`tilted-undercut-roughing`)". **Superseded** by the owner's fixed-wrist decision (2026-12-04).

## Links out

- `openspec/changes/stock-shape-box/`, `openspec/changes/demo-head-preset/` (prerequisites)
- `openspec/specs/carver-kinematics/spec.md`, `face-sculpt-sim/spec.md`, `volumetric-wax-viewer/spec.md`, `module-structure/spec.md`, `toolpath-performance/spec.md`

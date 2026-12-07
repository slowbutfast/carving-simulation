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

This was change 4 of the relief batch (`generate-on-demand` → `stock-shape-box` → `demo-head-preset` → `fixed-wrist-3dof`). Changes 1–3 merged in PR #13 (`fea1c30`); this change was BLOCKED and is revised below.

**2026-12-05, first implementation attempt (BLOCKED, uncommitted).** The batch implemented every task and passed the default, node and heavy tiers, including the four re-captured goldens. The worker audit on the default `demo` failed: 487 collision runs at grid 128. The staged tree is kept in the batch worktree (`~/.local/share/opencode/worktree/e2bca1842f570b9a1bfc074160409febdbcc36fa/bold-yak`, 63 staged paths); its `verification.md` is the source for the "Blocked attempt" facts below.

**2026-12-05, owner decisions after the block:**

> "For the real block size can you just put in like a rough estimate … for a subsequent change, we can zero in the block or like at least give it real dimensions"

> "And then for phi, we can just set it to zero, and then that's fine. And then the orbits stop. Yeah."

> (on demo_head) "i generated this from an app i made that is supposed to scan a face and then output an stl … its from the facemash project that's also on this machine." Asked whose face it is: **"My face, merge as-is".**

The owner then approved the replan (2026-12-05): revise this change in place, with shaft-wide clearing as the roughing strategy, and delete `tilted-undercut-roughing` (done in the archive cleanup, `a3acfa4`).

### Raised but not acted on

- **`tilted-undercut-roughing`.** It is deleted unapplied. Its premise (undercuts on upright heads) doesn't apply to a face-up relief with a fixed wrist.
- **A flattest-patch axis placement.** Rejected as the default in `demo-head-preset` (scale cost).
- **Spiral finishing.** It can't wrap continuously with θ limited to ±170°, so it's replaced by a serpentine.
- **Fixture collision bodies.** Out of scope; the fit margin keeps cuts inside the block.
- **Physical servo removal.** That's a mechanical task for the owner. The sim's rig keeps the `tilt` link static at φ = 0.
- **Shallower relief near the box faces, or a smaller default relief depth (20 mm).** Rejected in the replan: both make the bust worse to work around a tool-path defect.
- **A coarser audit grid.** Rejected: it hides real collisions instead of removing them.
- **Measuring the real block and fixture zero.** Deferred by the owner to a later change; 100 × 120 × 56 stays as the estimate.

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
| Vertical link | Lift to `z_safe = H_stock + retract_clearance_mm`, traverse in (r, θ), descend. Segments with the tip below `H_stock` are non-rapid. | A radial retract. Those no longer exist. |
| In-process stock (`W`) | `W(x, y)`: the top of the remaining wax on the heightmap grid, starting at `H_stock` inside the stock footprint (and `−∞` outside it), lowered to the tip z under the kerf-inflated blade footprint of every emitted cut pose. | The target heightmap `H`, or the viewer's voxel SDF. |
| Unheated silhouette | The silhouette samples with `z_offset ≥ heated_length_mm`: the shaft, head envelope and body. They must never enter wax. | The heated blade, which is allowed to melt wax. |
| Shaft clearance | A pose clears when every unheated silhouette sample satisfies `W(xy) ≤ z_tip + z_offset − shaft_clearance_tol_mm`. | Drop-cut clearance, which is against the target only. |
| `SHAFT_BLOCKED_AREA` | Warning: the % of target surface above `z_floor` that finishing could not reach because the pose failed shaft clearance. | `UNREACHABLE_UNDERCUT_AREA` (hidden from above). |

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
| **In-process stock model `W` with a shaft-clearance test on every pose** | **Adopted (replan)** | The blocked attempt proved drop-cut clearance against the target is not enough: uncut wax (ring ridges, face slivers) is what the shaft hit. Checking the unheated silhouette against the remaining wax makes the clearance a construction invariant, and makes deeper levels narrower automatically, so the cleared region steps in like a funnel that is always shaft-wide. Same grid and silhouette as the drop-cut, so it vectorises the same way. | 2026-12-05 |
| Ring overlap: `rough_stepover ≤ blade_thickness + 2·kerf − 0.25` | Adopted (replan) | The blade's radial footprint is 2.0 mm. The demo preset's 2.0 mm stepover has zero overlap and the base default of 3.0 mm leaves 1 mm ridges, both of which the shaft later meets. | 2026-12-05 |
| Non-rapid lifts below `H_stock` | Adopted (replan) | The 401 blade `RAPID_COLLISION` runs were lifts starting on the cut plane. The attempt's repair proved this removes all of them. | 2026-12-05 |
| A dedicated broadside channel pass (radial feed, blade flat-on) | Not needed as a separate pass | The `W` gate already widens the cleared region where the shaft needs it; a broadside pass would also break the ≥ 90 % slice-feed rule. Revisit only if `SHAFT_BLOCKED_AREA` exceeds its stop threshold. | 2026-12-05 |
| A coarser audit grid, or a smaller relief depth | Rejected | See "Raised but not acted on". | 2026-12-05 |

### PATCH-02 — keep `shaft_lateral_margin_mm = 0.75`, gate finishing segments

**Decision (2026-12-05):** keep the committed guard band at **0.75 mm** and add an explicit swept-segment gate to finishing. The margin only tightens the pose test; the segment gate is what closes the gap the PR review found. Neither the margin nor any spacing parameter changed.

**Why 0.75 mm.** The 0.25 mm design clearance (`ring_overlap_mm`) is below the resolution of both checkers: the 0.25 mm height field and the viewer's ~0.97 mm grid-128 voxels. Testing the shaft disk at `shaft_radius + margin` makes the generator's decision robust to that quantisation. The sweep on the default demo (PATCH-01, spec sign) was:

| Margin (mm) | Oracle violations | `SHAFT_BLOCKED_AREA` |
| ---: | ---: | ---: |
| 0 | 11 | not recorded |
| 0.5 | 2 | 4.11 % |
| **0.75** | **0** | **4.64 %** |
| 1.0 | 0 | 5.65 % (over the 5 % stop rule) |

0.75 mm is the smallest swept value that reaches 0 oracle violations; it leaves **0.36 percentage points** of headroom under the 5 % stop rule (4.64 %). The trade-off is deliberate: a wider band buys more agreement with the voxel audit at the cost of blocked area, and 1.0 mm already breaches the stop rule. The oracle never inherits the margin — it keeps the true 2.5 mm shaft radius and 0.25 mm tolerance — so agreement is evidence, not the same model checked twice.

**Deviation from the PATCH-01 handoff.** That handoff allowed changing the clearance sample set only under its decision-B2 branch (the JS-vs-Python tool-body cross-check). The band was added without taking B2, because B2 was never needed: the corrected sign plus the band produced 0 runs at grid 128 and 256. PATCH-02 records the deviation and its numbers here rather than leaving the choice unexplained.

**Finishing spacing is governed by `_ring_passes`, not `finish_arc_step_mm`.** `_ring_passes` (`toolpath/roughing.py:53-55`) caps the sample count at `ceil(span / 2°)`, so adjacent finishing samples are `2° · r` apart: 0.75 mm at r = 21.5, 1.57 mm at r = 45 and 2.15 mm at r = 61.6. `finish_arc_step_mm` (0.5 mm) therefore only applies inside r ≈ 14.3 mm (0.5 / 0.0349 rad). Along a finishing run `z_tip` follows the drop-cut height, so a pose between samples can sit lower than the higher endpoint; the 0.75 mm band around the lower endpoint does not cover segments wider than 0.75 mm. That is why a pose-only gate passed the default demo by luck but was not a generator invariant.

**Roughing is already covered.** Roughing runs share one `z_tip`, so the guard band covers their segments while the sample spacing is at most `2·√(2·R·m + m²)` = **4.153 mm** at R = 2.5, m = 0.75. At the committed stock circumradius (78.1 mm) the 2° clamp gives 2.73 mm, and the scenario "Roughing sample spacing stays inside the guard band's coverage" pins the bound.

**Result.** The segment gate adds vertical links but does not change the cleared set: the default demo reports **87,810 frames** (was 86,680), `SHAFT_BLOCKED_AREA` **4.6427 %** (was 4.64 %), `POLE_RESIDUAL` 2.558 mm, 0 oracle violations and 0 audit runs at grid 128. Finishing segments are now safe by construction, not because this target's resampled frames happened to clear.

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
| Blocked attempt: default demo size | 72,961 frames (roughing 21,019, finishing 8,801, rapid 23,402); generation 50.8 s; probe peak 264.9 MiB | Staged `verification.md`, `tests/_phase_probe.py` | 2026-12-05 | decays |
| Blocked attempt: audit result | grid 128 (0.97 mm voxels): 487 runs = 401 `RAPID_COLLISION` (blade, vertical lifts starting on the cut plane), 85 `SHANK_COLLISION` (shaft bottom at `z = level + 14`, tips within ~0.7 mm of the 100 × 120 faces), 1 `RAPID_COLLISION` (shaft). First event frame 468 | Staged `verification.md`, `node scripts/audit_collisions.mjs --grid 128` | 2026-12-05 | decays |
| Blocked attempt: repair | A non-rapid peel to the stock top before each rapid removed all 401 blade rapids; 86 shaft events remained; the repair was reverted | Staged `verification.md` | 2026-12-05 | stable |
| Blocked attempt: diagnostics | `POLE_RESIDUAL` 2.558 mm, `SLOW_FEED_NEAR_AXIS` 1.03 %, `UNREACHABLE_UNDERCUT_AREA` 0.84 %, `BACK_WEDGE_UNREACHED` 0 % | Staged `verification.md` | 2026-12-05 | decays |
| Shaft overhang past the blade slot | Radially the blade footprint is ±1.0 mm (1.2 + 2·0.4) / 2; the shaft disk is ±2.5 mm, so 1.5 mm overhangs each side of the slot | `tool_model` dimensions | 2026-12-05 | decays (CAD) |
| Current roughing stepovers | base default 3.0, `demo` 2.0, `standard` 1.5 mm; stepdowns 8 / 10 / 5 mm | `machine_config.json` | 2026-12-05 | decays |
| demo_head source | `assets/demo_head.stl` (sha256 `4a00f71c…`, 77,886 faces, 38,945 vertices) carries the 80-byte STL header `facecast print export`, written by facemash `facecast/printable.py:368` (commit `907d978`). The topology is BFM `bfm_noneck_v3` (38,365 v / 76,073 f) plus a print base. facemash's `out/` and `state/` were deleted, so the export cannot be re-run byte-identically | `sha256sum`, header bytes, trimesh, facemash git | 2026-12-05 | stable |
| demo_head licence terms | Subject: the owner (consented). Generator: the owner's facemash/facecast (3DDFA_V2 code MIT). The shape is a Basel Face Model fit; BFM terms are non-commercial (facemash `PLAN.md` U8) | Owner answer; facemash `PLAN.md` | 2026-12-05 | stable |
| Stock dimensions | 100 × 120 × 56 mm box is an **owner-approved estimate**; real measurement and fixture zero are a later change | Owner, 2026-12-05 | 2026-12-05 | decays |
| Wrist and orbit stop | φ fixed at 0 (servo locked by the owner); θ ±170° accepted | Owner, 2026-12-05 | 2026-12-05 | stable |
| φ-specific symbols and their users | `inverse_kinematics_with_policy`/`PHI_POLICY_CLAMPED` (`kinematics.py`, `tests/test_kinematics.py`, `static/studio/context.js`); `finishing_phi`, `cutter_location`, `tool_body_penetrates` (`toolpath/placement.py`, `finishing.py`, `links.py`, the facade); `section_polylines`/`section_contour` (`toolpath/sections.py`, the facade, `tests/test_finishing.py`, `tests/_profile_probe.py`); `entry_moves`/`exit_moves` (`toolpath/links.py`, the facade, tests); `tilt_check` (pipeline, gouges, config, 5 test files); `phi_deg_s` (config, `kinematics.py`) | `grep -rln` | 2026-12-04 | decays |
| The facade inventory pins exported names | `tests/fixtures/facade_inventory.json` | Read | 2026-12-04 | stable |

## Unverified assumptions

- **The demo frame count stays under 250,000.** The blocked attempt measured 72,961; the 1.75 mm roughing stepover and the `W` gate add frames. Re-measured in task 1.
- **`SHAFT_BLOCKED_AREA` stays ≤ 5 % on the default demo.** If it doesn't, the implementer stops and reports (task 3.7) rather than tuning silently; the fallback is a broadside widening pass.
- **The `W` grid (0.25 mm) is fine enough that a `W`-clean path is also clean in the viewer's 0.97 mm voxel audit.** Pinned by the automated audit gate (task 1.6).
- **Heightmap cells of 0.25 mm keep gouges within 0.1 mm.** Checked by the independent `GOUGE` report (`gouges.py`, unchanged) on demo_head.
- **Leaving ~2.6 mm of residual at the pole is visually acceptable** (measured 2.558 mm in the blocked attempt). That needs an owner look after a carve. `POLE_RESIDUAL` reports it.
- **Heat input near the axis is tolerable.** `SLOW_FEED_NEAR_AXIS` quantifies it, but physical over-melt needs a real carve.

## Superseded claims

- *2026-12-04, this change:* "Roughing plunge safety: stepdown < heated length keeps the shaft above the previous level." **Superseded** (2026-12-05): true vertically, but the shaft overhangs the 2 mm slot by 1.5 mm each side, and the blocked attempt's 85 shaft collisions were lateral. Replaced by the `W` shaft-clearance gate.
- *2026-12-04, this change:* "At a fixed φ the drop-cut height guarantees clearance by construction." **Superseded** (2026-12-05): it guarantees clearance from the *target*, not from uncut wax.
- *2026-12-04, this change:* the worker audit as a manual check. **Superseded**: it is an automated node-lane gate (task 1.6).
- *2026-12-02 plans:* "φ moves during roughing (`tilted-undercut-roughing`)". **Superseded** by the owner's fixed-wrist decision (2026-12-04).

## Links out

- `openspec/changes/stock-shape-box/`, `openspec/changes/demo-head-preset/` (prerequisites)
- `openspec/specs/carver-kinematics/spec.md`, `face-sculpt-sim/spec.md`, `volumetric-wax-viewer/spec.md`, `module-structure/spec.md`, `toolpath-performance/spec.md`

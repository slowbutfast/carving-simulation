## MODIFIED Requirements

### Requirement: Synthetic shadow-aware roughing and undercut-capable finishing trajectories
The system SHALL generate synthetic joint-space trajectories (`generate_synthetic_carve_path`) in three cutting stages, after the optional `tilt_check` sweep. All tool geometry comes from `tool_model.py` (blade-tool-model), never from local constants:
1. **Shadow-Aware Cylindrical Roughing ($\phi = 0^\circ$)**: Z-level terracing from $H_{\text{stock}}$ down to $z_{\text{plinth}}$ using `rough_stepdown_mm` and `rough_stepover_mm`. Each level SHALL be clipped so that the heated region, placed with `place_on_contact` against the top-down shadow $r_{\text{shadow}}(\theta, z) = \max_{z' \ge z} r_{\text{target}}(\theta, z') + \text{finish\_allowance\_mm}$, never enters the shadow. Each level's passes SHALL run along θ at constant `r` (slice feed), with radial stepovers between passes. Each pass's final radius per (θ, level) SHALL be recorded in the **stock model**, which is initialised to $R_{\text{stock}}$.
2. **Tilted Undercut Roughing (stage `roughing_tilt`)**: when `toolpath.rough_tilt` is true (default), for each level (top-down) and each φ magnitude in `toolpath.rough_tilt_phis_deg` (default `[30, 55, 75]`):
   - φ SHALL be signed inward per branch (+ on the +r branch, − on the −r branch) and SHALL be skipped when it falls outside `phi_limits_deg` on that branch.
   - The candidate tip radius SHALL be $r_\phi = \sigma_\phi + e(\phi)$, where $\sigma_\phi$ is the **tilted shadow**, with $p$ = `pivot_to_tip_mm`, $S$ = the stock model (never less than $r_{\text{target}}$ + `finish_allowance_mm`), and $e(\phi)$ = `radial_support_extent(φ)`:
     $r_\phi(\theta, z) = \max\Big(\max_{z \le z' \le z + p\cos\phi} \big[S(\theta, z') - (z'-z)\tan\phi\big],\; \max_{z' > z + p\cos\phi} S(\theta, z') - p\sin\phi\Big) + e(\phi)$
     The bracketed maximum (written $\sigma_\phi$) is the **tilted shadow**, before the tool-support offset; $r_\phi = \sigma_\phi + e(\phi)$ is the **candidate radius**. At φ = 0 with $S = r_{\text{target}}$ + `finish_allowance_mm`, $\sigma_0$ SHALL equal the vertical shadow $r_{\text{shadow}}$ element-wise. $r_0$ then equals the vertical-roughing lowest radius, `shadow + radial_support_extent(0)`.
   - Only the **residual** SHALL be cut: θ positions where $r_\phi$ is at least `rough_stepover_mm` below the vertical final radius. Rings step from the vertical final radius down to $r_\phi$ by `rough_stepover_mm`, as θ runs at constant φ.
   - Each run SHALL be entered and left with `links.entry_moves` / `links.exit_moves` (pitch outside the stock), with stage `roughing_link`.
   - Every cut pose SHALL be confirmed with `placement.tool_body_penetrates` against the target mesh. Rejected poses SHALL be dropped, and a `TILT_ROUGH_BODY_CLEARANCE` warning SHALL report their count.
   - Levels where $h = z_s + p\cos\phi + h_2 < h_{\min}$ SHALL be skipped for that φ and reported once in an informational `TILT_ROUGH_H_LIMIT` diagnostic, with the skipped z range and φ. They SHALL NOT raise `SOFT_LIMIT_EXCEEDED`.
   - Each emitted run SHALL lower the stock model to its final radius.
3. **Undercut-Capable Finishing**: Sampled across 2D $r$–$Z$ cross-section slices per $\theta$ step (supporting multi-valued overhangs). For each contact point the generator SHALL:
   - select $\phi$ from the projected surface normal via the IK policy
   - place the tool with `tool_model.place_on_contact` (support-function CC→CL, including `melt_kerf_mm`)
   - accept the pose only if `tool_model.body_penetrates` is false against the target mesh, otherwise retry $\phi$ candidates within `phi_limits_deg` at `finish_phi_search_step_deg` (default 5°) ordered by distance from $\phi_{\text{ideal}}$
   - flag points with no collision-free candidate as `UNREACHABLE_UNDERCUT_AREA`, with the unreachable surface percentage
   - flag heated-region intersections with the target beyond `finish_allowance_mm` as `GOUGE`

   The closed-form cone bound ($\beta > \phi_{\max} - \alpha$) SHALL NOT be used.
4. **Safe-by-Construction Rapids & Engaged-Length Sampling**:
   - `is_rapid` transitions retract radially until the heated region and shaft clear the stock cylinder by `retract_clearance_mm` (that is, $|r_s| \ge R_{\text{stock}} + \text{retract\_clearance\_mm} + $ the tool's radial support extent at the current $\phi$) before traversing.
   - All segments are resampled so the maximum displacement of any point on the heated region satisfies $\Delta s_{\max} \le 0.5 \cdot (\text{blade\_thickness\_mm} + 2 \cdot \text{melt\_kerf\_mm})$, with continuous unwrapped $\theta$ (`rad`).
   - Frames are returned as `(t, r, theta, h, phi, r_s, theta_s, z_s, v_tip, is_rapid, tip_xyz_wax, tool_axis_wax)`.
5. **Feed-Direction Diagnostics**: Every cutting segment (stages `roughing`, `roughing_tilt`, `finishing`) SHALL be classified with `tool_model.feed_class`. Trajectories containing `broadside` cutting segments SHALL emit a `BLADE_BROADSIDE_FEED` warning reporting the broadside fraction of cutting path length and the first offending frame index. `roughing_tilt` frames SHALL be gouge-checked at the finishing stride.

#### Scenario: Swept sampling prevents coarse step gaps across steep and near-axis moves
- **WHEN** a trajectory moves across steep facial contours or rotates near $r_s \to 0$
- **THEN** consecutive sampled poses satisfy $\Delta s_{\max} \le 0.5 \cdot (\text{blade\_thickness\_mm} + 2 \cdot \text{melt\_kerf\_mm})$ for every point of the heated region, with continuous unwrapped $\theta$ and valid `is_rapid` retract clearances

#### Scenario: Unreachable steep chin overhang reports diagnostic
- **WHEN** a target face contains an overhang for which every $\phi$ candidate within `phi_limits_deg` makes `body_penetrates` true
- **THEN** the generator emits `UNREACHABLE_UNDERCUT_AREA` with the unreachable surface percentage while completing reachable passes

#### Scenario: Roughing passes slice rather than plow
- **WHEN** the `demo` preset roughing stages are generated on the base head
- **THEN** ≥ 90 % of `roughing` and `roughing_tilt` cutting path length is classified `slice`, and any `broadside` segments are reported through `BLADE_BROADSIDE_FEED`

#### Scenario: CL placement uses the blade support point
- **WHEN** a finishing contact point lies on a surface whose normal has a tangential component ($|n_\theta| > 0.3$)
- **THEN** the emitted `tip_xyz_wax` equals `place_on_contact(cc, n, pose)` within 1e-6 mm, and is not `cc + (ρ + kerf)·n`

#### Scenario: Tilted roughing cuts under a ledge
- **WHEN** the target is a cylinder of radius 20 mm with a 10 mm-deep annular ledge (radius 30 mm) from z = 60 to 70 mm, inside a 40 mm stock
- **THEN** `roughing_tilt` frames exist with $|\phi| > 0$ and tip $z_s$ in [h-reachable floor, 60) mm, their tip radius is below the vertical final radius at the same (θ, level), and no `roughing_tilt` pose makes `tool_body_penetrates` true

#### Scenario: No tilted roughing without an undercut
- **WHEN** the target is a plain cylinder (no overhang)
- **THEN** no frame has stage `roughing_tilt`

#### Scenario: Branch-signed φ and h-limit skip
- **WHEN** tilted roughing runs on the −r branch with candidate 75°, and on any branch at a level below the h-reachable floor for a candidate
- **THEN** no −r branch `roughing_tilt` frame has $|\phi| > |\text{phi\_lo}|$, every `roughing_tilt` joint passes `validate_joints`, and `TILT_ROUGH_H_LIMIT` (severity `info`) names the skipped z range

#### Scenario: Tilted shadow reduces to vertical at φ = 0
- **WHEN** `_level_shadow` is evaluated with `tan_phi = 0` and a stock model equal to the target profile plus allowance
- **THEN** its return value (the shadow $\sigma_0$, **without** the tool-support offset) equals the vertical-roughing shadow element-wise
- **AND** adding `radial_support_extent(0)` to it gives the vertical pass's lowest cut radius for that level

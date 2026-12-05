## Source material

**2026-12-01, owner:**

> "the sautering iron/rod is connected and can rotate. can you propose we can add/rig that rotation to generated toolpaths?"

**2026-12-01, owner, choosing a direction:** "Tilted roughing + sweep (Recommended)". The option read: "…Then add a tilted undercut roughing pass after the vertical roughing, so phi actually moves during roughing under the nose, brow and chin."

This is change 4 of 4. It comes after `verbose-generation-errors`, `toolpath-path-builder` and `tilt-check-sweep`. Planning (2026-12-02) recommended handing it off alone, with the heavy tier in verification.

### Raised but not acted on

- **Reaching the low chin undercut (z ≈ 12–55 mm) by tilting.** The h-axis lower limit makes this geometrically impossible at large φ (see Verified facts). It stays `UNREACHABLE_UNDERCUT_AREA` territory. Fixing it needs hardware (more Z travel or a longer `pivot_to_tip`), not toolpath work.
- **Per-point φ optimisation in roughing**, the way finishing does it. Roughing uses a small fixed candidate set (`rough_tilt_phis_deg`) to keep the frame count and runtime bounded.
- **A transient thermal model.** Still deferred (`HANDOFF.md`).

## Glossary

| Term | Means | Does NOT mean |
| :--- | :--- | :--- |
| Vertical roughing | The existing shadow-aware roughing at φ = 0 (stage `roughing`). | Roughing with a vertical *feed*. Its passes feed along θ. |
| Tilted roughing | New roughing passes at a constant φ ≠ 0 per ring run (stage `roughing_tilt`), run after vertical roughing. | Finishing. It leaves `finish_allowance_mm`. |
| Inward tilt | A pitch that puts the tip closer to the axis than the pivot: +φ on the +r branch, −φ on the −r branch. | Positive φ in all cases. |
| Branch | The sign of the joint `r` used to reach an azimuth (`_azimuth_passes` sign). The −r branch covers azimuths beyond `theta_limits_deg`. | The θ direction of travel. |
| Tilted shadow | For a pitch φ at level z: the stock-clearance radius σ_φ from the pitched body geometry, before adding the tool-support offset. The unheated body leaves the tip outward and upward at slope `tanφ` per mm of height, and the radial arm sits above the pivot. | The candidate tip radius `r_φ = σ_φ + radial_support_extent(φ)`, and not merely the vertical shadow `max_{z'≥z} profile(z')` (the φ = 0 special case). |
| Candidate radius | `r_φ = σ_φ + radial_support_extent(φ)`, the tip radius the tilted ring is cut at. | The shadow σ_φ before the tool-support offset. |
| Stock model | A per-(θ, Z level) radius array of the material remaining after each roughing pass. Initialised to `R_stock`; vertical passes set it to their final cut radius, and tilted passes lower it further. | The worker's voxel SDF (the client-side truth used for collision audit). |
| Residual | Places where the tilted cut radius is at least `rough_stepover_mm` below the vertical pass's final radius at the same (θ, level). These are the undercut pockets tilted roughing targets. | Finishing allowance. |
| h-limited level | A level where `h = z_s + p·cosφ + h2 < h_min` for the candidate φ, so the tilt can't reach it. | A soft-limit error. It is skipped and reported as info. |

## External research

None. The tilted-shadow geometry is derived from the existing FK (`kinematics.forward_kinematics`: `u = −sinφ·e_r − cosφ·e_z`).

## Candidate tech

| Option | Decision | Reason | Date |
| :--- | :--- | :--- | :--- |
| Fixed φ candidate set per level (`[30, 55, 75]`, clamped per branch) | Adopted | Bounded cost: candidates × levels × θ. Shallower angles remove more under shallow overhangs, steeper ones reach deeper undercuts. | 2026-12-02 |
| Per-θ φ optimisation | Rejected | Changing φ mid-run means pitching inside the stock. Every φ change needs a link out to the clearance radius. | 2026-12-02 |
| Analytic tilted shadow plus `placement.tool_body_penetrates` confirmation against the target mesh | Adopted | The shadow gives the candidate radius cheaply. The mesh test is the authority the finishing stage already trusts. | 2026-12-02 |
| Reuse `links.entry_moves`/`exit_moves` for pitching outside the stock | Adopted | They already handle the `h_min` pitch height and the `p·sinφ` arm offset (`finishing.py:219-260`, moved by change 2). | 2026-12-02 |

## Patterns adopted

- The finishing φ search and body check (`finishing.build_finishing`) is adapted to a fixed candidate list.
- The vertical roughing serpentine `_emit_ring_runs` (change 2) is called with φ ≠ 0.

## Verified facts

| Claim | Value | How verified | Date | Volatility |
| :--- | :--- | :--- | :--- | :--- |
| Machine constants | `p = 60`, `x = 0`, `h2 = 0`, `h_limits = [71.0091, 231]`, `r_limits = [−51, 135]`, `phi_limits = [−60, 75]` | `.venv/bin/python`, `machine_config.load_config()` | 2026-12-02 | decays (config) |
| Radial support extent by φ | 0°: 2.50; 30°: 7.92; 55°: 12.21; 75°: 14.08 mm | `tool_model.radial_support_extent(φ, cfg)` | 2026-12-02 | decays (CAD) |
| Lowest wax z reachable at tilt (from `h ≥ h_min`) | 0°: 11.0; 30°: 19.0; 55°: 36.6; 75°: 55.5 mm | `71.0091 − p·cosφ − h2`, same script | 2026-12-02 | decays (config) |
| The unreachable undercut band in the last demo run | z 12.5–67.2 mm, θ over the full range, 19.94% of points | `logs/last_collision_report.json` `UNREACHABLE_UNDERCUT_AREA` event | 2026-12-01 | decays |
| −r branch inward tilt is capped at 60° | `phi_lo = −60` | config | 2026-12-02 | decays (config) |
| Demo frame budget | 96,141 of the 250,000 `api.max_frames` | collision log `frames`, config | 2026-12-01 | decays |
| Feed classification and gouge checks key on stage names | `pipeline.py:191` checks `("roughing", "finishing")`; `gouges.GOUGE_STRIDE_BY_STAGE` | Read the code | 2026-12-02 | stable |

## Unverified assumptions

- **The residual filter keeps tilted roughing to a few thousand pre-resample joints on `demo`.** Checking costs one generation run, done in task 1.
- **The stock-model approximation (per-level terrace radii) is conservative enough that the worker sees no `SHANK_COLLISION` on `roughing_tilt` frames.** The heated length (14 mm) cuts the lowest part of the body's path. Checking costs one worker audit, done in verification. If it fails, add a margin of `0.5·voxel` to the stock model.
- **Tilted roughing measurably reduces the material left for finishing under the nose and brow.** Checking costs a before/after voxel-volume comparison in the worker audit.

## Superseded claims

- *Planning, 2026-12-01:* "the tilted shadow only needs the target profile". **Wrong.** The unheated body also has to clear wax that vertical roughing *left* (allowance and terraces), not just the target. Replaced by the stock-model constraint.

## Links out

- `openspec/specs/face-sculpt-sim/spec.md`: roughing and finishing trajectory requirement
- `openspec/specs/volumetric-wax-viewer/spec.md`: `SHANK_COLLISION` against the current stock
- `openspec/changes/toolpath-path-builder/`, `openspec/changes/tilt-check-sweep/`

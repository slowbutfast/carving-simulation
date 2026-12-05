## Source material

**2026-12-03, owner (a pasted plan: "Demo Head Preset, Rectangular Prism Stock & Orientation Plan"):** proposed replacing the default cylindrical wax with "an axis-aligned rectangular prism matching the physical CAD fixture (Block_Fixture_PLA:1 / Wax_Block_Cast_120x100x56:1), while preserving 'cylinder' support for backward compatibility and existing tests."

**2026-12-03, review of that plan (this session):**
- Box stock should ship first, with the default left as `cylinder` and the goldens untouched.
- The head_2 golden probe must be pinned to an explicit mesh and stock before any default changes.
- On the −r branch, a radial retract beyond `r_min = −51` must become a vertical lift.

**2026-12-04, owner:**

> "i think we're gonna make the default model for this project a face-up bust."

> "deleting it is fine. and that default looks good. ff the specs for the change."

This is change 1 of 3: `stock-shape-box` → `demo-head-preset` → `fixed-wrist-3dof`.

### Raised but not acted on

- **Making box stock the default.** That happens in `fixed-wrist-3dof`, together with the generator change.
- **An off-axis block (`center_xy_mm`).** The CAD block position is unverified (see Unverified assumptions). The box is centred on the orbit axis until it's measured.
- **Collision bodies for the fixture (`Block_Fixture_PLA`).** Noted as a risk; it isn't modelled in this change.

## Glossary

| Term | Means | Does NOT mean |
| :--- | :--- | :--- |
| Stock shape | `stock.shape`: `"cylinder"` (radius `R_stock_mm`) or `"box"` (`X_stock_mm` × `Y_stock_mm`). Both span z ∈ [0, `H_stock_mm`] and are centred on the orbit axis. | The target mesh's shape. |
| Box stock | An axis-aligned rectangular prism: x ∈ [−X/2, X/2], y ∈ [−Y/2, Y/2] in the machine frame at θ = 0. | A box that rotates with θ. The wax is static. |
| `stock_radius_at(θ)` | Distance from the orbit axis to the stock's side wall along azimuth θ. For a cylinder it is `R_stock`; for a box it is `min(X/2/|cosθ|, Y/2/|sinθ|)`. | The joint `r`. |
| Circumradius | `max_θ stock_radius_at(θ)`: `R_stock`, or `hypot(X/2, Y/2)` for a box. | The block's half-diagonal in Z. |
| Back wedge | Azimuths outside `theta_limits_deg` (170°–190° with the current fallback), reached with negative joint `r`. | All negative-r motion. |
| Vertical retract | Lifting to `z = H_stock + retract_clearance_mm` at the current (r, θ) before any traverse. | A radial retract. |

## External research

None. The box SDF is the standard exact box distance (Inigo Quilez's formulation; the pattern is adopted, no code is copied).

## Candidate tech

| Option | Decision | Reason | Date |
| :--- | :--- | :--- | :--- |
| A shared `stock_geometry.py` used by every Python consumer | Adopted | `R_stock_mm` is read in 9 Python modules and 8 JS/script files (grep); one helper keeps shape branching in one place. | 2026-12-04 |
| Box `R_stock` fallback (the circumradius cylinder) | Rejected | It would hide the shape from the SDF and carve air at the flat faces. | 2026-12-04 |
| A 422 on a shape/field mismatch in `stock_cfg` | Adopted | Otherwise an old client sending only `R_stock_mm` over a box default would be silently ignored. | 2026-12-04 |

## Patterns adopted

- The exact box SDF, in `static/wax_sdf_core.js` next to `cylinderSDF` (L90).
- Stock helpers mirror the `tool_model` single-source pattern: Python owns the geometry, and JS gets only the dimensions.

## Verified facts

| Claim | Value | How verified | Date | Volatility |
| :--- | :--- | :--- | :--- | :--- |
| `R_stock_mm` consumers | Python: `face_sculpt.py:244`, `tool_model.py:396`, `toolpath/{roughing,finishing,links,tilt_check}.py`, `scripts/sweep_path.py`, `tests/_fixtures.py`, several tests. JS: `static/wax_sdf_core.js:205-273`, `static/wax_worker.js:225`, `static/studio/{context,simulation}.js`, `static/index.html:120`, `scripts/{sweep_path,audit_collisions}.mjs` | `grep -rln R_stock` | 2026-12-04 | decays |
| `StockCfg` forbids unknown keys | `extra="forbid"`; the fields are `R_stock_mm`, `H_stock_mm`, `z_plinth_mm`, `finish_allowance_mm`, `retract_clearance_mm` | Read `server_support/models.py` | 2026-12-04 | stable |
| The SDF grid span is cylinder-based | `span = max(2·R_stock, H_stock)` | `static/wax_sdf_core.js:217` | 2026-12-04 | stable |
| Radial travel | `r_limits_mm = [−51, 135]` (CAD-derived) | `machine_geometry.json` `r_travel_mm` | 2026-12-04 | stable |
| The orbit stop is unmeasured | `theta_travel_deg: null`; ±170° is a labelled config fallback | `machine_geometry.json`, `machine_config.json` `limits.fallbacks` | 2026-12-04 | decays |
| A cylinder retract fits within r_min today | 40 + 6 + 2.5 = 48.5 < 51 | Arithmetic from config | 2026-12-04 | decays |
| The head_2 golden probe uses the default config | `tests/_phase_probe.py` `build_target("head_2")` calls a bare `kinematics.load_config()` | Read the code | 2026-12-04 | stable |
| Tests that call a bare `load_config()` | 34 call sites in `tests/*.py` | grep | 2026-12-04 | decays |

## Unverified assumptions

- **The physical wax block is 120 × 100 × 56 mm and centred on the orbit axis.** Only the part *name* is known: extraction skipped `stock_placeholder` (`models.stock_placeholder.skipped: true`). Checking costs one extraction with the placeholder bbox recorded.
- **The fixture walls sit outside the carve region.** `Block_Fixture_PLA` (158×138 outer) is not collision-modelled. Checking costs a CAD bbox read.

## Superseded claims

- *Pasted plan:* "rotate +90° so chin-to-crown aligns with the longer X axis". **Superseded**, because that puts the long dimension into the back wedge, where `r_min = −51`. The block's long side goes on Y (decided in `demo-head-preset` and `fixed-wrist-3dof`).

## Links out

- `openspec/specs/face-sculpt-sim/spec.md`, `openspec/specs/volumetric-wax-viewer/spec.md`, `openspec/specs/xp-studio-ui/spec.md`
- Follow-ups: `openspec/changes/demo-head-preset/`, `openspec/changes/fixed-wrist-3dof/`

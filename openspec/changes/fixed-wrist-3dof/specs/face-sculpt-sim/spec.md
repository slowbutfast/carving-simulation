## ADDED Requirements

### Requirement: Target heightmap and drop-cut tool placement
`toolpath/heightmap.py` SHALL build, once per generation:
- a Cartesian heightmap `H(x, y)` of the target, with cell size `toolpath.heightmap_cell_mm` (default 0.25), covering the stock's XY bounds plus the tool silhouette radius. Each cell holds the highest target z hit by a downward ray from above the stock, or `z_floor` where there is no hit.
- the **tool silhouette** at φ = 0, as samples `(a_n, a_w, z_offset)` in the tool frame:
  - the blade box `(blade_thickness + 2·kerf) × (blade_width + 2·kerf)` at `z_offset = 0`
  - the shaft disk (`shaft_radius_mm`) at `blade_length_mm`
  - the head envelope at `head_clearance_mm`
  - the body disk (`body_radius_mm`) at 75 mm

  Spacing SHALL be ≤ `heightmap_cell_mm`.

`drop_cut(r, θ)` SHALL return `D = max over samples (H(xy) − z_offset)`, where `xy = r·e_r(θ) + a_n·n̂ + a_w·e_θ(θ)` (with `n̂ = −e_r`). It SHALL be vectorised over arrays of positions and processed in bounded chunks.

The generator SHALL also report `UNREACHABLE_UNDERCUT_AREA` (warning) as the percentage of target surface area above `z_floor` that lies more than `2·heightmap_cell_mm` below `H` at its own XY, that is, hidden from a vertical tool.

#### Scenario: Drop-cut height clears the target for every body
- **WHEN** `drop_cut` is evaluated at 2,000 random positions over a demo_head placement, and each resulting pose is tested with `tool_model.body_penetrates` and the heated-region SDF against the target
- **THEN** no unheated body penetrates, and the heated region's deepest target penetration is ≤ `heightmap_cell_mm`

#### Scenario: Blade orientation follows θ
- **WHEN** a 1 mm-wide, 5 mm-tall ridge runs radially, and `drop_cut` is evaluated beside it at the same r with θ offsets of ±2 mm of arc
- **THEN** the drop-cut height is raised by the ridge (the blade's 6.8 mm tangential width overlaps it), while a radially offset position 1.5 mm away is not raised

#### Scenario: Hidden overhang is reported
- **WHEN** the target is a slab with a 5 mm cantilevered lip
- **THEN** `UNREACHABLE_UNDERCUT_AREA` reports the lip's underside share of the surface area within 1 percentage point

### Requirement: Fixed-wrist relief roughing
`build_roughing` SHALL cut Z-levels from `H_stock − rough_stepdown_mm` down to `z_floor` (always including `z_floor`). Configuration validation SHALL require `rough_stepdown_mm ≤ heated_length_mm − 2`.

At each level L, a position (r, θ) is cuttable when:
- `drop_cut(r, θ) + finish_allowance_mm ≤ L`, and
- the stock has wax there (`r ≤ stock_radius_at(θ) + blade radial half-extent`).

Rings SHALL run from `stock_circumradius + blade radial half-extent` down to `r_ring_min = blade_width/2 + melt_kerf` at `rough_stepover_mm`, with θ sampled at ≤ `finish_arc_step_mm` of arc, as serpentine runs of contiguous cuttable θ:
- along θ ∈ `theta_limits_deg` on the +r branch, and
- on the −r branch for the back wedge where `|r| ≤ |r_limits_mm[0]|`.

When the pole disk (r ≤ `r_ring_min`) is cuttable at L, a **pole pass** SHALL sweep θ by 180° at r = 0. All cuts are stage `roughing`. Runs SHALL be entered and left with vertical links. No roughing joint SHALL have `z_s < z_floor`.

#### Scenario: Roughing stops at the relief floor
- **WHEN** demo_head is roughed on the default box (z_floor 20.5)
- **THEN** the lowest roughing `z_s` equals 20.5 within 1e-6, and no level lies below it

#### Scenario: No roughing cut gouges the allowance
- **WHEN** every roughing cut pose is tested
- **THEN** `z_s ≥ drop_cut(r_s, θ_s) + finish_allowance_mm − 1e-6`

#### Scenario: Plunges enter cleared columns
- **WHEN** a roughing run begins at level L below the first level
- **THEN** its descent position was cut at the previous level (the same ring and θ sample), so the shaft never descends into uncut wax

### Requirement: Fixed-wrist polar finishing
`build_finishing` SHALL emit serpentine rings from the placed target's outer footprint radius (plus the blade radial half-extent) down to `r_ring_min`, at `finish_stepover_mm` (preset; demo 1.5, standard 1.0). At each θ sample (≤ `finish_arc_step_mm`, default 0.5 mm of arc), the tip SHALL be at `z_s = max(drop_cut(r, θ), z_floor)`.
- Samples where `drop_cut < z_floor + 0.05` (off-target) SHALL be bridged at `z_floor` within a run when the gap is ≤ `finish_bridge_mm` (default 8). Longer gaps SHALL split the run with a vertical link.
- The back wedge SHALL be covered on the −r branch for rings with `r ≤ |r_limits_mm[0]|`. Target surface in the wedge beyond that radius SHALL be reported as `BACK_WEDGE_UNREACHED` (warning, % of target surface).
- A finishing pole pass SHALL sweep θ by 180° at r = 0, at `max(drop_cut over the pole disk, z_floor)`. The height range of the target inside the pole disk SHALL be reported as `POLE_RESIDUAL` (info, `value` in mm).
- Cuts are stage `finishing`, and links `finishing_link`.

#### Scenario: Finishing follows the surface without gouging
- **WHEN** demo_head is finished on the default box
- **THEN** every finishing pose satisfies `z_s ≥ drop_cut(r_s, θ_s) − 1e-6`, and the independent `GOUGE` report has no event deeper than `heightmap_cell_mm + finish_allowance_mm`

#### Scenario: Finishing feeds by slicing
- **WHEN** the demo finishing path is feed-classified
- **THEN** ≥ 90% of finishing cutting length is `slice`

#### Scenario: Pole residual is reported
- **WHEN** demo_head is finished with the centred axis
- **THEN** `POLE_RESIDUAL` is emitted with `value` within 0.25 mm of the target's height range inside the 3.4 mm pole disk

### Requirement: Vertical links only
Every transition between runs, levels and stages SHALL be a vertical link:
1. lift at the current (r, θ) to `z_safe = H_stock + retract_clearance_mm` (rapid)
2. traverse in r and θ at `z_safe` (rapid)
3. descend at the destination (non-rapid) to the run's first pose

No emitted joint SHALL violate `r_limits_mm`, `h_limits_mm` or `theta_limits_deg`. The path SHALL begin and end at `z_safe` above the roughing home `(stock_circumradius + retract_clearance_mm, θ = 0)`.

#### Scenario: Rapids never pass through wax
- **WHEN** every rapid segment of the demo path is checked against the stock shape
- **THEN** every rapid lies at `z_s ≥ H_stock + retract_clearance_mm`, apart from the vertical lift segments, which run through already-cut columns

#### Scenario: Default path is limit-clean
- **WHEN** the default configuration generates `demo`
- **THEN** there are zero `error` diagnostics

### Requirement: Bundled targets with the face-up bust as default
`machine_config.json` SHALL default to:
- `target_mesh.path = "presets/demo_head.stl"`, placed by its sidecar placement block (`demo-head-preset`)
- `stock = {shape: "box", X_stock_mm: 100, Y_stock_mm: 120, H_stock_mm: 56, z_plinth_mm: 10, finish_allowance_mm: 1.5, retract_clearance_mm: 6}`

`face_sculpt.load_base_head(config)` SHALL resolve the mesh from `config["target_mesh"]["path"]`, and fall back to `presets/base_head.stl` when `target_mesh` is `None`. The landmark-sidecar and `SCULPT_SLIDERS_IGNORED` behaviour is unchanged.

`presets/head_2.stl` SHALL remain bundled and valid: watertight, consistently wound, positive volume, `max_r ≤ 32.0 + 1e-3`, flat base at `z_plinth_mm`. It SHALL generate with zero errors under `legacy_cylinder_config()`.

#### Scenario: Default target is the placed bust on box stock
- **WHEN** `POST /api/sculpt-and-sim` runs with an empty request
- **THEN** the payload's `config.stock.shape` is `box`, `config.target_placement.z_floor` is 20.5, and generation completes with zero `error` diagnostics

#### Scenario: `head_2` remains valid and generates
- **WHEN** `head_2` is loaded and generated with `legacy_cylinder_config()`
- **THEN** the mesh checks hold, and the `demo` toolpath has non-empty frames and zero `error` diagnostics

#### Scenario: Non-zero sliders on a mesh without landmarks emit `SCULPT_SLIDERS_IGNORED`
- **WHEN** `POST /api/sculpt-and-sim` runs on the default demo_head with `{"nose": 0.8}`
- **THEN** `sliders_enabled` is `false` and the info diagnostic `SCULPT_SLIDERS_IGNORED` is emitted

## REMOVED Requirements

### Requirement: Synthetic shadow-aware roughing and undercut-capable finishing trajectories
**Reason**: The φ-undercut finishing, contact-normal section slicing, radial retracts and the φ search are deleted with the wrist axis (owner decision, 2026-12-04).
**Migration**: Replaced by "Target heightmap and drop-cut tool placement", "Fixed-wrist relief roughing", "Fixed-wrist polar finishing" and "Vertical links only". The resampling bound (Δs ≤ 0.5·(blade_thickness + 2·kerf)), the frame tuple and `BLADE_BROADSIDE_FEED` keep their existing behaviour in `toolpath/resample.py` and the pipeline feed check.

### Requirement: Trajectory opens with a tilt-check sweep
**Reason**: There is no wrist to sweep. `toolpath/tilt_check.py`, `toolpath.tilt_check*` and stage `tilt_check` are deleted.
**Migration**: None. Paths start at the vertical-link home.

### Requirement: Pre-normalized default target head mesh (`head_2`) with mesh-keyed landmarks
**Reason**: The default target is now the face-up bust on box stock.
**Migration**: Replaced by "Bundled targets with the face-up bust as default", which keeps the head_2 validity and generation checks under `legacy_cylinder_config()`.

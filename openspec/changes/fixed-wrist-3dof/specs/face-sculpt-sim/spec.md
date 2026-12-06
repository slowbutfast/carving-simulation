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

### Requirement: Unheated tool bodies clear the in-process stock
The generator SHALL maintain an in-process stock height field `W(x, y)` on the heightmap grid:
- It starts at `H_stock` for cells inside the stock footprint (`stock_contains_points` in XY) and at `−∞` outside it.
- After each emitted cutting pose, every cell under the kerf-inflated blade footprint `(blade_thickness + 2·kerf) × (blade_width + 2·kerf)` at that pose is lowered to `min(W, z_tip)`.
- Roughing and finishing SHALL share one `W`, in emission order.

A pose **clears the shaft** when every unheated silhouette sample (`z_offset ≥ heated_length_mm`: shaft, head envelope, body) satisfies `W(xy) ≤ z_tip + z_offset − shaft_clearance_tol_mm` (default 0.25). The generator SHALL emit no cutting or link pose that fails this test. The shaft's disk SHALL be tested at `shaft_radius_mm + shaft_lateral_margin_mm` (default 0.75 mm, under one ~0.97 mm voxel at the viewer's grid 128): the design clearance between a shaft edge and a wax step is only `ring_overlap_mm` (0.25 mm), below the resolution of every checker that audits a path (the 0.25 mm height field and the ~0.97 mm voxels), so the same pose could otherwise pass one checker and fail another. The margin only tightens the gate: the blade footprint that each cut removes from `W` is unchanged, and the independent replay oracle keeps the true shaft radius and `shaft_clearance_tol_mm`. **Swept segments.** Within a finishing run `z_tip` changes from sample to sample, and sample spacing is up to 2° of arc (2.15 mm at r = 61.6 mm), which is wider than the guard band. A finishing pose SHALL therefore count as clear only if the segment from the previous emitted finishing pose in the same run also clears. The segment is tested at poses interpolated linearly in `(θ, z_tip)` no more than `shaft_lateral_margin_mm` apart. Roughing runs share one `z_tip`, so the guard band already covers their segments while the sample spacing is at most `2·√(2·shaft_radius_mm·m + m²)` (4.15 mm at m = 0.75); a test SHALL pin that bound at the stock circumradius.

Because `W` only decreases, checking the destination pose of a vertical descent is sufficient for the whole descent, and a pose that clears stays clear while it lifts.

#### Scenario: Every emitted pose clears the replayed stock
- **WHEN** an independent oracle in the test replays the emitted demo_head path on the default box into its own height field (the same blade footprint, coded separately from the generator) and tests every pose's unheated silhouette against it
- **THEN** no sample lies more than `shaft_clearance_tol_mm` below the replayed wax top

#### Scenario: A shaft edge closer to a wax step than the guard band is not cleared
- **WHEN** rings stamped into a synthetic `W` leave its wax step 0.5 mm outside the bare 2.5 mm shaft disk
- **THEN** the pose clears with `shaft_lateral_margin_mm` 0 and does not clear with 1.0

#### Scenario: A finishing segment that dips into wax between two clear samples is not emitted
- **WHEN** two adjacent finishing samples 2 mm apart each clear, but the pose interpolated between them (its `z_tip` lower than the higher endpoint's) puts the shaft into a wax ridge left in a synthetic `W`
- **THEN** the run stops at the first sample, and the second is emitted only after a vertical link, or not at all

#### Scenario: Roughing sample spacing stays inside the guard band's coverage
- **WHEN** `_ring_passes` samples a ring at the stock circumradius with the committed config
- **THEN** the arc length between adjacent samples is at most `2·√(2·shaft_radius_mm·shaft_lateral_margin_mm + shaft_lateral_margin_mm²)`

#### Scenario: The default path is clean at the viewer's resolution
- **WHEN** the default demo is generated and carved at grid 128 with every colliding frame audited
- **THEN** the audit reports zero shaft or rapid runs, and the replay oracle reports zero violations

#### Scenario: A slot narrower than the shaft is widened, not entered
- **WHEN** a synthetic target leaves a 2 mm-wide, 20 mm-deep groove of cuttable positions between two target walls
- **THEN** roughing does not cut the groove below the depth at which the shaft would enter the walls' remaining wax

### Requirement: Fixed-wrist relief roughing
`build_roughing` SHALL cut Z-levels from `H_stock − rough_stepdown_mm` down to `z_floor` (always including `z_floor`). Configuration validation SHALL require:
- `rough_stepdown_mm ≤ heated_length_mm − 2`
- `rough_stepover_mm ≤ blade_thickness_mm + 2·melt_kerf_mm − ring_overlap_mm` (`ring_overlap_mm` default 0.25, so ≤ 1.75 mm for the current blade), so adjacent rings overlap radially and leave no ridge

At each level L, a position (r, θ) is cuttable when:
- `drop_cut(r, θ) + finish_allowance_mm ≤ L`,
- the stock has wax there (`r ≤ stock_radius_at(θ) + blade radial half-extent`), and
- the pose at tip height L **clears the shaft** against the current `W`.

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
- **THEN** its descent position was cut at the previous level, and the destination pose clears the shaft

#### Scenario: Ridge-leaving stepover is rejected
- **WHEN** the configuration sets `rough_stepover_mm = 2.0` with the current blade
- **THEN** validation fails, naming `rough_stepover_mm` and the 1.75 mm limit

#### Scenario: Roughing leaves no ridge between rings
- **WHEN** a flat slab target (so every position has the same lowest cuttable level `L*`) is roughed on a 60 × 60 × 30 box
- **THEN** after roughing, every `W` cell whose XY lies inside the box shrunk by 3 mm is at most `L* + heightmap_cell_mm`

### Requirement: Fixed-wrist polar finishing
`build_finishing` SHALL emit serpentine rings from the placed target's outer footprint radius (plus the blade radial half-extent) down to `r_ring_min`, at `finish_stepover_mm` (preset; demo 1.5, standard 1.0). At each θ sample (≤ `finish_arc_step_mm`, default 0.5 mm of arc), the tip SHALL be at `z_s = max(drop_cut(r, θ), z_floor)`.
- Samples where `drop_cut < z_floor + 0.05` (off-target) SHALL be bridged at `z_floor` within a run when the gap is ≤ `finish_bridge_mm` (default 8). Longer gaps SHALL split the run with a vertical link.
- A sample whose pose does not **clear the shaft** against `W` SHALL be skipped, splitting the run with a vertical link. The skipped share of target surface above `z_floor` SHALL be reported as `SHAFT_BLOCKED_AREA` (warning, `value` in %).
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

#### Scenario: Shaft-blocked surface is bounded and reported
- **WHEN** the default demo is generated
- **THEN** `SHAFT_BLOCKED_AREA` is emitted only when its value is > 0, its value is ≤ 5 %, and no finishing pose fails the shaft-clearance test

### Requirement: Vertical links only
Every transition between runs, levels and stages SHALL be a vertical link:
1. lift at the current (r, θ) to `z_safe = H_stock + retract_clearance_mm`. The part of the lift with the tip below `H_stock` SHALL be non-rapid (stage `<stage>_link`); the rest is rapid.
2. traverse in r and θ at `z_safe` (rapid)
3. descend at the destination to the run's first pose: rapid down to `H_stock`, then non-rapid. The destination pose SHALL clear the shaft.

No emitted joint SHALL violate `r_limits_mm`, `h_limits_mm` or `theta_limits_deg`. The path SHALL begin and end at `z_safe` above the roughing home `(stock_circumradius + retract_clearance_mm, θ = 0)`.

#### Scenario: Rapids stay above the stock
- **WHEN** every rapid segment of the demo path is checked
- **THEN** both endpoints of every rapid have `z_s ≥ H_stock − 1e-6`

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

## MODIFIED Requirements

### Requirement: `demo_head` preset import with bounded decimation and provenance
`scripts/import_head_mesh.py` SHALL accept a `.stl` source (alongside the existing archive input), and produce `presets/<name>.stl` and `presets/<name>.json` from it.

The produced mesh SHALL:
- be watertight, consistently wound, and of positive volume
- have at most `--target-faces` faces (default 10,000)
- have its XY footprint bbox centred on the origin, with min z = 0
- keep the source orientation (no rotation by default)
- deviate from the source by a symmetric Hausdorff distance ≤ 0.3 mm, estimated on ≥ 20,000 surface samples per side; otherwise the importer SHALL exit non-zero and write nothing

The importer SHALL accept `--source-meta PATH`, a JSON object merged into the sidecar's `source` block. Its allowed keys are `generator`, `generator_commit`, `generator_evidence`, `subject`, `consent`, `licence` and `licence_notes`; any other key SHALL make the importer exit non-zero and write nothing.

The sidecar SHALL record:
- `source.path` and `source.sha256`
- `source.licence`: the supplied value, or the literal `"unverified"` when none is supplied
- the supplied `--source-meta` keys
- `decimation` (`faces_before`, `faces_after`, `hausdorff_max_mm`, `hausdorff_mean_mm`)
- `transform` (translation)
- a default `placement` block

`presets/demo_head.stl` and `presets/demo_head.json` SHALL be committed. Decimation dependencies SHALL be listed only in `requirements-cad.txt`.

#### Scenario: Committed demo_head preset is valid and bounded
- **WHEN** `presets/demo_head.stl` is loaded
- **THEN** it is watertight with positive volume, has ≤ 10,000 faces, has min z = 0 within 1e-6, its XY bbox centre is (0, 0) within 1e-6, and its extents equal the source extents within 0.3 mm

#### Scenario: Excess deviation aborts the import
- **WHEN** the importer is run with `--target-faces 200`
- **THEN** it exits non-zero, names the measured Hausdorff deviation, and leaves existing preset files untouched

#### Scenario: Sidecar provenance
- **WHEN** `presets/demo_head.json` is read
- **THEN** it contains `source.sha256` equal to the sha256 of the source used, the `decimation` stats, and a `placement` block with `mode: "top_anchored"` and `relief_depth_mm: 35`, and its `source` block records `generator` (facemash / facecast print export), `generator_evidence` (the `facecast print export` STL header and the BFM `bfm_noneck_v3` topology), `subject: "owner"`, `consent: true`, and a `licence` that names the Basel Face Model non-commercial terms instead of `"unverified"`

#### Scenario: Unknown provenance keys are rejected
- **WHEN** the importer is run with a `--source-meta` file containing `{"author_email": "x"}`
- **THEN** it exits non-zero, names the key, and leaves existing preset files untouched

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

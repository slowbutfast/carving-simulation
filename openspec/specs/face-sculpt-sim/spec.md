# face-sculpt-sim Specification

## Purpose
Define parametric facial modification on a procedural watertight base head mesh, synthetic shadow-aware roughing and $\phi$-undercut finishing trajectory generation, and the FastAPI simulation endpoint contract.
## Requirements
### Requirement: Watertight parametric facial deformation with stock containment
The system SHALL bundle a procedurally generated, watertight `presets/base_head.stl` (facing `+X` at $\theta = 0$, seated on a cylindrical plinth $z \in [0, z_{\text{plinth}}]$) with `presets/base_head_landmarks.json`. `apply_facial_modifications` SHALL apply smooth `scipy.spatial.cKDTree` RBF/Gaussian normal deformations (`nose`, `brow`, `cheeks`, `jaw`, `chin`), bounded by a per-landmark max displacement guard to prevent self-intersection. It SHALL preserve watertightness, positive volume, and **shape-aware stock containment**: every vertex SHALL satisfy `stock_geometry.stock_contains_points(v, stock, allowance=finish_allowance_mm)`. For a cylinder that means $r \le R_{\text{stock}} - \text{finish\_allowance\_mm}$; for a box, $|x| \le X/2 - \text{allowance}$ and $|y| \le Y/2 - \text{allowance}$; for both, $z \in [0, H_{\text{stock}}]$.

#### Scenario: Facial slider deformation preserves watertightness and non-self-intersection
- **WHEN** non-zero facial modification parameters are applied to `presets/base_head.stl`
- **THEN** the output mesh remains a closed, positive-volume, non-self-intersecting `trimesh.Trimesh` contained in the stock shrunk by `finish_allowance_mm`

#### Scenario: Out-of-stock deformation returns structured error
- **WHEN** facial parameters or stock dimensions cause the sculpted mesh to leave the shrunk stock
- **THEN** the system returns a `STOCK_BOUNDS_EXCEEDED` diagnostic instead of silently clipping the face, naming the axis (`r` for a cylinder; `x` or `y` for a box; `z` for either) and the worst value

#### Scenario: Box containment uses the faces, not a radius
- **WHEN** a mesh vertex lies at (49, 0, 30) inside a 100 × 120 × 56 box with allowance 1.5
- **THEN** `STOCK_BOUNDS_EXCEEDED` is reported with `axis: "x"`, while a vertex at (40, 55, 30), radius 68 but inside both face bounds, is accepted

### Requirement: Synthetic shadow-aware roughing and undercut-capable finishing trajectories
The system SHALL generate synthetic joint-space trajectories (`generate_synthetic_carve_path`) in two stages. All tool geometry comes from `tool_model.py` (blade-tool-model), never from local constants:
1. **Shadow-Aware Cylindrical Roughing ($\phi = 0^\circ$)**: Z-level terracing from $H_{\text{stock}}$ down to $z_{\text{plinth}}$ using `rough_stepdown_mm` and `rough_stepover_mm`. Each level SHALL be clipped so that the heated region, placed with `place_on_contact` against the top-down shadow $r_{\text{shadow}}(\theta, z) = \max_{z' \ge z} r_{\text{target}}(\theta, z') + \text{finish\_allowance\_mm}$, never enters the shadow. Each level's passes SHALL run along θ at constant `r` (slice feed), with radial stepovers between passes.
2. **Undercut-Capable Finishing**: Sampled across 2D $r$–$Z$ cross-section slices per $\theta$ step (supporting multi-valued overhangs). For each contact point the generator SHALL:
   - select $\phi$ from the projected surface normal via the IK policy
   - place the tool with `tool_model.place_on_contact` (support-function CC→CL, including `melt_kerf_mm`)
   - accept the pose only if `tool_model.body_penetrates` is false against the target mesh, otherwise retry $\phi$ candidates within `phi_limits_deg` at `finish_phi_search_step_deg` (default 5°) ordered by distance from $\phi_{\text{ideal}}$
   - flag points with no collision-free candidate as `UNREACHABLE_UNDERCUT_AREA`, with the unreachable surface percentage
   - flag heated-region intersections with the target beyond `finish_allowance_mm` as `GOUGE`

   The closed-form cone bound ($\beta > \phi_{\max} - \alpha$) SHALL NOT be used.
3. **Safe-by-Construction Rapids & Engaged-Length Sampling**:
   - `is_rapid` transitions retract radially until the heated region and shaft clear the stock cylinder by `retract_clearance_mm` (that is, $|r_s| \ge R_{\text{stock}} + \text{retract\_clearance\_mm} + $ the tool's radial support extent at the current $\phi$) before traversing.
   - All segments are resampled so the maximum displacement of any point on the heated region satisfies $\Delta s_{\max} \le 0.5 \cdot (\text{blade\_thickness\_mm} + 2 \cdot \text{melt\_kerf\_mm})$, with continuous unwrapped $\theta$ (`rad`).
   - Frames are returned as `(t, r, theta, h, phi, r_s, theta_s, z_s, v_tip, is_rapid, tip_xyz_wax, tool_axis_wax)`.
4. **Feed-Direction Diagnostics**: Every cutting segment SHALL be classified with `tool_model.feed_class`. Trajectories containing `broadside` cutting segments SHALL emit a `BLADE_BROADSIDE_FEED` warning reporting the broadside fraction of cutting path length and the first offending frame index.

#### Scenario: Swept sampling prevents coarse step gaps across steep and near-axis moves
- **WHEN** a trajectory moves across steep facial contours or rotates near $r_s \to 0$
- **THEN** consecutive sampled poses satisfy $\Delta s_{\max} \le 0.5 \cdot (\text{blade\_thickness\_mm} + 2 \cdot \text{melt\_kerf\_mm})$ for every point of the heated region, with continuous unwrapped $\theta$ and valid `is_rapid` retract clearances

#### Scenario: Unreachable steep chin overhang reports diagnostic
- **WHEN** a target face contains an overhang for which every $\phi$ candidate within `phi_limits_deg` makes `body_penetrates` true
- **THEN** the generator emits `UNREACHABLE_UNDERCUT_AREA` with the unreachable surface percentage while completing reachable passes

#### Scenario: Roughing passes slice rather than plow
- **WHEN** the `demo` preset roughing stage is generated on the base head
- **THEN** ≥ 90 % of roughing cutting path length is classified `slice`, and any `broadside` segments are reported through `BLADE_BROADSIDE_FEED`

#### Scenario: CL placement uses the blade support point
- **WHEN** a finishing contact point lies on a surface whose normal has a tangential component ($|n_\theta| > 0.3$)
- **THEN** the emitted `tip_xyz_wax` equals `place_on_contact(cc, n, pose)` within 1e-6 mm, and is not `cc + (ρ + kerf)·n`

### Requirement: Simulation API endpoint and columnar payload contract
`server.py` SHALL expose `GET /api/health` and `POST /api/sculpt-and-sim` accepting `{ sliders, stock_cfg, tool_cfg, preset }` (`"demo"` or `"standard"`), returning the sculpted target mesh, the merged machine config (including the `machine_geometry.json` provenance block), diagnostics, and columnar base64-encoded `Float32Array` trajectory buffers capped at `max_frames` (default `250,000`). `tool_cfg` SHALL accept only `melt_kerf_mm` and `heated_length_mm` (≤ `blade_length_mm`). Blade dimensions are CAD-derived and not client-overridable. Removed cone keys (`tip_radius_mm`, `cone_half_angle_deg`, `engaged_length_mm`, `tip_width_mm`, `shank_radius_mm`, `shank_length_mm`) SHALL be rejected with HTTP 422 naming the key. Both `POST /api/sculpt-and-sim` and `POST /api/sculpt-and-sim/jobs` SHALL acquire the shared per-process `_GEN_SEMAPHORE(1)` non-blockingly and return HTTP 429 if a generation is already active.

#### Scenario: Sculpt-and-sim endpoint returns valid columnar trajectory and diagnostics
- **WHEN** a client sends a valid `POST /api/sculpt-and-sim` request with `preset: "demo"`
- **THEN** the response returns HTTP 200 with decodable columnar frame buffers, target mesh geometry, structured diagnostics, and `config.geometry_provenance.step_sha256`

#### Scenario: Legacy cone tool keys are rejected
- **WHEN** a client sends `tool_cfg: { "cone_half_angle_deg": 30 }`
- **THEN** the response is HTTP 422 and the error names `cone_half_angle_deg`

#### Scenario: Concurrent sync request rejected with 429
- **WHEN** a client sends `POST /api/sculpt-and-sim` while `_GEN_SEMAPHORE` is held by another sync or async generation
- **THEN** the endpoint returns HTTP 429 immediately without blocking a FastAPI worker thread


### Requirement: Pre-normalized default target head mesh (`head_2`) with mesh-keyed landmarks
`face_sculpt.load_base_head(config)` SHALL resolve the active mesh from `config["target_mesh"]["path"]` (`presets/head_2.stl` by default in `machine_config.json`) when `target_mesh` is configured, and SHALL fall back to `presets/base_head.stl` only when `target_mesh` is `None` or omitted. `face_sculpt.load_landmarks` SHALL resolve the landmark sidecar `presets/<stem>_landmarks.json` keyed to the resolved mesh path (not `config.target_mesh.landmarks`). When no landmark sidecar exists for the active mesh, `apply_facial_modifications` SHALL skip RBF deformation cleanly with zero displacement, emit an info diagnostic `SCULPT_SLIDERS_IGNORED` if any slider is non-zero, and `server.py` SHALL return `sliders_enabled: false`. `presets/head_2.stl` SHALL be watertight, consistently wound, have positive volume, fit within `max_radius_mm = 32.0 + 1e-3`, and have a flat extruded neck-wall base seated at `z_plinth_mm` (`10.0 ± 1e-3`).

#### Scenario: `head_2.stl` is watertight, flat-seated, and within stock bounds
- **WHEN** `face_sculpt.load_base_head(kinematics.load_config())` is called
- **THEN** the returned mesh is `is_watertight`, `is_winding_consistent`, has `volume > 0`, `abs(min_z - z_plinth_mm) < 1e-3`, and `max_r <= 32.0 + 1e-3`

#### Scenario: Ellipsoid tests remain pinned to `base_head.stl` while API tests exercise `head_2.stl`
- **WHEN** `config` sets `target_mesh = None`
- **THEN** `load_base_head(config)` loads `presets/base_head.stl` and `presets/base_head_landmarks.json`
- **AND** `TestSimulationAPI` / `TestPatch10APIRegressions` calling `server.py` exercise the configured default `head_2.stl`

#### Scenario: Non-zero sliders on a mesh without landmarks emit `SCULPT_SLIDERS_IGNORED`
- **WHEN** `apply_facial_modifications` or `POST /api/sculpt-and-sim` runs on `head_2.stl` (no `head_2_landmarks.json`) with `{"nose": 0.8}`
- **THEN** `sliders_enabled` is `false`, displacement is `0.0`, and an info diagnostic `SCULPT_SLIDERS_IGNORED` is emitted

#### Scenario: `head_2` generates the expected baseline `demo` toolpath with zero errors
- **WHEN** `toolpath_sim.generate_synthetic_carve_path(head2_mesh, config, preset="demo")` is called
- **THEN** it completes with non-empty frames, zero `error`-severity diagnostics, and produces the expected baseline `GOUGE` and `UNREACHABLE_UNDERCUT_AREA` warnings

### Requirement: Structured, run-grouped backend `CollisionEventLog`
`toolpath_sim.generate_synthetic_carve_path` SHALL populate `ToolpathResult.collision_events` (default `[]` on early-return paths other than the soft-limit path below) via `CollisionEventLog` without altering `DiagnosticCollector` deduplication or `detect_gouges` return type. Events SHALL be capped per code in **runs** (`max_events_per_code: 200`), keeping the deepest/worst `N` runs and recording `truncated: true, dropped: k` on overflow:
- `GOUGE` events SHALL group consecutive **sampled** frames (accounting for `GOUGE_FINISHING_STRIDE = 4` and `GOUGE_LINK_STRIDE = 50`) and include `frame_range`, `stage`, worst-frame `joints` (`r_mm`, `theta_deg`, `h_mm`, `phi_deg`), `pose` (`tip_xyz_wax`, `tool_axis_wax`), `deepest_sample_xyz_wax`, `surface_point_xyz_wax`, `depth_mm`, and `excess_mm`.
- `BLADE_BROADSIDE_FEED` events SHALL group contiguous broadside cutting frames with `frame_range`, `stage`, and `length_mm`.
- `UNREACHABLE_UNDERCUT_AREA` SHALL emit summary angle/z/theta ranges.
- `SOFT_LIMIT_EXCEEDED` SHALL be collected by two post-passes that share one limit-check implementation:
  - `soft_limit_runs(frames, config)` SHALL keep its existing frame-index semantics and success-path call. It reports contiguous emitted-frame runs with `frame_range`.
  - `soft_limit_joint_runs(joints, stages, config)` SHALL run over the **pre-resample joint list and its stages**, only when the collector holds an error and before the early return. It reports contiguous joint-index runs with `joint_range`.
  - Both SHALL group violations by (axis, stage, side), where `side` is the violated bound (`low` or `high`), and use the same `1e-9` tolerance and θ wrap as `validate_joints`.
  - Each joint-run event SHALL carry `axis`, `stage`, `side`, `joint_range`, `bound`, `limits`, and the worst run member's `value`, `overshoot`, `joints` (`r_mm`, `theta_deg`, `h_mm`, `phi_deg`) and `wax` (`r_s_mm`, `z_s_mm`).

  `frame_range` SHALL be `null` for joint-run events, because no frames exist on that path.

`server.py` SHALL handle the four HTTP `422` paths explicitly:
- Tool/stock config validation, sculpt fatal (`STOCK_BOUNDS_EXCEEDED`), and `FrameCapExceededError` SHALL include `collision_log: null` in `detail`.
- Trajectory errors (`SOFT_LIMIT_EXCEEDED`, etc.) SHALL build `collision_log` before raising `422`, write it atomically (`tempfile` + `os.replace`) to `config["logging"]["collision_log_path"]`, and include `collision_log` in `detail` (just as `200` responses do). `SimulationRequest.mesh_path` SHALL be restricted to `presets/` (returning HTTP `422` on path traversal).

An uncaught exception in a generation job SHALL finish the job with `error_kind: "internal"` and a `detail` that contains:
- `exception: {"type": <class name>, "message": <str(exception)>}`, always
- `traceback`, a list of at most 15 formatted lines from the end of the traceback, only when `config["logging"]["verbose_errors"]` is true (default `true`)

#### Scenario: `collision_log` is written atomically on 200 and trajectory-error 422
- **WHEN** `POST /api/sculpt-and-sim` completes or raises `422` from trajectory errors (with `logging.collision_log_path` overridable to a temp path in tests)
- **THEN** `collision_log` is present in the response/detail and written atomically to the configured path
- **AND** non-trajectory `422` responses return `collision_log: null`

#### Scenario: `mesh_path` rejects path traversal outside `presets/`
- **WHEN** `POST /api/sculpt-and-sim` receives `mesh_path: "../machine_config.json"`
- **THEN** the server rejects the request with HTTP `422`

#### Scenario: Soft-limit error log contains located runs
- **WHEN** generation fails with `SOFT_LIMIT_EXCEEDED`
- **THEN** the written collision log contains at least one `SOFT_LIMIT_EXCEEDED` event with `axis`, `stage`, `side`, `joint_range`, `bound`, `overshoot > 0`, `joints` and `wax`

#### Scenario: Internal error exposes the exception
- **WHEN** generation raises `ValueError("boom")` inside the job worker
- **THEN** the job status is `error` with `error_kind: "internal"`, and `detail.exception` equals `{"type": "ValueError", "message": "boom"}`
- **AND** `detail.traceback` is a non-empty list of at most 15 strings when `logging.verbose_errors` is true, and is absent when it is false

### Requirement: Trajectory payload carries per-frame stage
The encoded trajectory SHALL include:
- a `stage` column (`uint8`, one entry per frame)
- a `stage_names` list, where `stage_names[stage[i]]` is the generator stage of frame `i` (for example `roughing`, `roughing_link`, `finishing`, `finishing_link`)

`stage_names` SHALL be in order of first appearance. Existing columns SHALL be unchanged.

#### Scenario: Stage column round-trips
- **WHEN** a `demo` trajectory is encoded and decoded
- **THEN** the `stage` column has `frame_count` entries, and mapping each one through `stage_names` reproduces `frame["stage"]` for every frame

### Requirement: Trajectory opens with a tilt-check sweep
When `toolpath.tilt_check` is true (default), `generate_synthetic_carve_path` SHALL begin the joint path with a `tilt_check` stage:
- The **sweep pose** SHALL be the joint pose of wax `r_s = R_stock + retract_clearance_mm + radial_support_extent(0)`, θ = 0, `z_s = H_stock + retract_clearance_mm`, at φ = 0.
- The sweep SHALL hold that pose's `r`, θ and `h` constant and step φ through 0 → `phi_lo` → `phi_hi` → 0, in increments of at most `toolpath.tilt_check_step_deg` (default 5°), including both limit values exactly.
- Every sweep joint SHALL pass `validate_joints`, and every sweep move SHALL be non-rapid.
- At no sweep pose SHALL `tool_model.body_penetrates` or the heated region intersect the initial stock cylinder.
- The first roughing move SHALL follow the sweep's final φ = 0 pose.

When `toolpath.tilt_check` is false, the output SHALL equal the output without this stage.

#### Scenario: Sweep covers the full φ range at the start
- **WHEN** the short-stock fixture is generated with defaults
- **THEN** the first frames have stage `tilt_check`, their `r`, `theta` and `h` are constant within 1e-9, their `phi` reaches `phi_lo` and `phi_hi` (radians) within 1e-9, and the first and last `tilt_check` frames have φ = 0

#### Scenario: Sweep stays clear of the stock
- **WHEN** every `tilt_check` frame's tool pose is tested against the initial stock cylinder (radius `R_stock`, height `H_stock`)
- **THEN** no unheated body or heated-region sample lies inside the cylinder, and the tip `z_s` is never below `H_stock + retract_clearance_mm`

#### Scenario: Sweep can be disabled
- **WHEN** `toolpath.tilt_check` is false
- **THEN** no frame has stage `tilt_check`, and the first frame equals the roughing home pose

### Requirement: `demo_head` preset import with bounded decimation and provenance
`scripts/import_head_mesh.py` SHALL accept a `.stl` source (alongside the existing archive input), and produce `presets/<name>.stl` and `presets/<name>.json` from it.

The produced mesh SHALL:
- be watertight, consistently wound, and of positive volume
- have at most `--target-faces` faces (default 10,000)
- have its XY footprint bbox centred on the origin, with min z = 0
- keep the source orientation (no rotation by default)
- deviate from the source by a symmetric Hausdorff distance ≤ 0.3 mm, estimated on ≥ 20,000 surface samples per side; otherwise the importer SHALL exit non-zero and write nothing

The sidecar SHALL record:
- `source.path` and `source.sha256`
- `source.licence`, the literal `"unverified"` until supplied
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
- **THEN** it contains `source.sha256` equal to the sha256 of the source used, `source.licence`, the `decimation` stats, and a `placement` block with `mode: "top_anchored"` and `relief_depth_mm: 35`

### Requirement: Top-anchored relief placement
When the resolved target mesh's sidecar, or `config.target_mesh.placement` (which takes precedence key by key), contains a `placement` block with `mode: "top_anchored"`, `face_sculpt.load_base_head` SHALL return `target_placement.place_target(mesh, stock, placement)`. That function SHALL, in order:
1. translate XY so `axis_xy_mm` (default `[0, 0]`) lies on the orbit axis
2. apply the largest uniform scale `s` such that every vertex satisfies `stock_contains_points(v, stock, allowance=fit_margin_mm)` in XY, with `fit_margin_mm` defaulting to `finish_allowance_mm`
3. translate z so the maximum z equals `z_top = H_stock − top_margin_mm` (default 0.5)
4. slice at `z_floor = z_top − relief_depth_mm` (default 35) and cap, returning a watertight solid

It SHALL raise a `PLACEMENT_INVALID` error diagnostic, without generating, when `z_floor < z_plinth_mm` or `s ≤ 0`. It SHALL return a placement report: `scale`, `z_top`, `z_floor`, `axis_xy_mm`, `footprint_mm` (placed XY extents) and `relief_depth_mm`. Meshes without a placement block SHALL load unchanged.

#### Scenario: Default placement on a 100 × 120 × 56 box
- **WHEN** `demo_head` is placed with the default block in `stock = {shape: box, X 100, Y 120, H 56, finish_allowance 1.5}`
- **THEN** `scale` is 0.630 ± 0.005, max z equals 55.5 within 1e-6, min z equals 20.5 within 1e-6, the placed mesh is watertight, and every vertex lies within |x| ≤ 48.5 and |y| ≤ 58.5

#### Scenario: Placement follows stock changes
- **WHEN** the same preset is placed in a box with `H_stock_mm = 70`
- **THEN** max z is 69.5, min z is 34.5, and `scale` is unchanged

#### Scenario: Floor below the plinth is rejected
- **WHEN** `relief_depth_mm` is 50 with `H_stock 56`, `top_margin 0.5` and `z_plinth 10`
- **THEN** generation fails with `PLACEMENT_INVALID`, naming `z_floor = 5.5 < z_plinth = 10`

#### Scenario: Unplaced meshes are unchanged
- **WHEN** `head_2` or `base_head` is loaded
- **THEN** the returned vertices equal the file's vertices exactly, and no placement report is produced

#### Scenario: Placement report reaches the client and the log
- **WHEN** `POST /api/sculpt-and-sim` runs with `mesh_path: "demo_head.stl"`
- **THEN** the response's `config.target_placement` and the collision-log header both contain the placement report

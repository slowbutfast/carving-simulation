# volumetric-wax-viewer Specification

## Purpose
Define the Three.js primitive 4-DOF rig, playback/scrub transport, Web Worker chunked volumetric SDF Marching Cubes wax subtraction, current-stock rapid/shank collision diagnostics, and carved surface fidelity.
## Requirements

### Requirement: Chunked volumetric SDF wax subtraction with undercut and scrub support
The web viewer SHALL represent the wax stock, seated on the stock seat plane `z = 0`, in a Web Worker (`wax_worker.js` wrapping `wax_sdf_core.js`) as a 3D float32 grid (default `128³`, partitioned into `16³` chunks). The stock is a cylinder (`R_stock`, `H_stock`) or an axis-aligned box (`X_stock` × `Y_stock` × `H_stock`, centred on the orbit axis), selected by the payload's `config.stock.shape` (default `cylinder`).

The grid is initialised to the exact Euclidean SDF of that shape (`cylinderSDF` or `boxSDF`) for $z \in [0, H_{\text{stock}}]$, with $\ge 2$ voxels of exterior padding on all sides. The grid span is `max(2·R_stock, H_stock)` for a cylinder and `max(X_stock, Y_stock, H_stock)` for a box. `query()` outside the modified region SHALL return the same analytic shape SDF.

Each step SHALL subtract the **blade heated region**: the oriented prism (`blade_thickness_mm` × `blade_width_mm` × `heated_length_mm`) in the tool frame $(a_n, a_w, u)$, inflated by `melt_kerf_mm`, using `max(sdf, -d_heated)`. The worker SHALL:
- build the tool frame from the frame's `tool_axis_wax` and `theta_s` ($a_w = \hat{e}_\theta$)
- mark touched chunks and adjacent boundary-neighbor chunks dirty
- remesh via Marching Cubes with a 1-voxel apron and global SDF gradient normals

Periodic SDF snapshots SHALL allow backward and forward scrubbing without freezing the main thread.

#### Scenario: Undercut carving updates dirty chunks and neighbors without seams
- **WHEN** a $\phi$-tilted finishing segment sweeps beneath a nose or chin overhang across a chunk boundary
- **THEN** `wax_sdf_core.js` subtracts the tilted blade envelope, marks both the touched chunk and adjacent boundary-sharing chunks dirty, preserves upper overhang voxels (`sdf < 0` above the cavity within `1e-3` tolerance), and produces a seam-free Marching Cubes mesh

#### Scenario: Blade kerf is direction-dependent
- **WHEN** a single cutting move of 20 mm at φ = 0 is subtracted along $+\hat{e}_\theta$ in one grid and along $+\hat{e}_r$ in another
- **THEN** the carved slot width perpendicular to the motion is `blade_thickness_mm + 2·melt_kerf_mm` (± 1 voxel) for the θ move and `blade_width_mm + 2·melt_kerf_mm` (± 1 voxel) for the r move

#### Scenario: Scrubbing restores from nearest SDF snapshot
- **WHEN** the user drags the timeline scrubber backward or forward to an arbitrary percentage
- **THEN** the rig updates immediately while the Web Worker restores the nearest preceding SDF snapshot and replays intervening steps asynchronously

#### Scenario: Box stock initialises exactly
- **WHEN** a `WaxSDFCore` is created with `shape: "box"`, `X_stock: 100`, `Y_stock: 120`, `H_stock: 56`
- **THEN** grid samples match `boxSDF` within 1e-3 at face centres, edges and corners, the initial mesh is a box of those dimensions within one voxel, and the Python `stock_signed_distance` agrees with `boxSDF` within 1e-6 on a shared point set

### Requirement: Current-stock rapid and shank collision diagnostics
The simulator SHALL evaluate both `is_rapid` moves (`RAPID_COLLISION`, heated region plus unheated bodies) and cutting-move unheated tool bodies (`SHANK_COLLISION`) against the **current** carved SDF stock state using threshold `sdf < -0.5 * voxel_size`. The unheated bodies are the ⌀`2·shaft_radius_mm` shaft over $[\text{heated\_length}, 75]$ mm, the ⌀`2·body_radius_mm` cartridge body over $[75, 140]$ mm, and the explicitly dimensioned tilt-head box or capsule hull. All axial spans are measured from the tool reference point along `−u`; dimensions and poses are recorded in `machine_geometry.json` and sampled in the tool frame defined by `blade-tool-model`.

#### Scenario: Rapid through already-carved pocket succeeds while uncarved rapid fails
- **WHEN** an `is_rapid` traverse passes through voxels previously subtracted by roughing
- **THEN** no `RAPID_COLLISION` error is raised, whereas an `is_rapid` traverse entering uncarved stock (`sdf < -0.5 * voxel_size`) raises `RAPID_COLLISION`

#### Scenario: Unheated shank intersecting uncarved overhang raises shank collision
- **WHEN** a $\phi$-tilted cutting pose causes the shaft, cartridge body, or tilt-head envelope to enter uncarved stock (`sdf < -0.5 * voxel_size`)
- **THEN** the simulator emits a `SHANK_COLLISION` diagnostic with the offending frame index and the body name (`shaft`, `body`, or `head`)

### Requirement: Carved SDF surface fidelity on reachable target regions
The zero-isosurface of the carved `VolumetricWaxGrid` after a complete `demo` or `standard` trajectory SHALL match reachable target face surface points within `2.0 * voxel_size`.

#### Scenario: Completed carve approximates target face
- **WHEN** a full roughing + finishing trajectory finishes on `VolumetricWaxGrid`
- **THEN** sampled points on reachable regions of the target face mesh exhibit $|\text{sdf}(\vec{p})| \le 2.0 \cdot \text{voxel\_size}$

### Requirement: CAD-derived carver rig with orbiting ring and static wax
The web viewer SHALL replace `PrimitiveCarverRig` with `CadCarverRig` (`static/cad_rig.js`). It loads `static/models/{static,orbit,z,radial,tilt,unassigned}.glb` into a nested link hierarchy `static ⊃ orbit ⊃ z ⊃ radial ⊃ tilt` inside the existing `-90°` X-rotated root group. Per frame it SHALL set only:
- the `orbit` rotation about machine Z by `+theta`
- the `z` translation by `h − cad_reference_pose.h`
- the `radial` translation along the orbit link's local `+X` by `r − cad_reference_pose.r`
- the `tilt` rotation about the pivot axis (from `machine_geometry.json`) by `phi`

These use `.position.set` / `.rotation.set` / pre-baked pivot offsets only, with no kinematic trigonometry in JS. The wax stock mesh SHALL be parented to `static` and SHALL NOT rotate. `unassigned` parts SHALL be rendered ghosted (parented to `static` at their CAD placement), with an on-screen note listing their names. `stock_placeholder` parts SHALL NOT be rendered. If any GLB fails to load, the viewer SHALL fall back to rendering only the tool (from `tool_model` constants) and the wax, and show a non-blocking error.

#### Scenario: Rig tip coincides with the backend reference point
- **WHEN** a trajectory is played and paused at 20 frames sampled across `demo`, including frames with φ ≠ 0 and r < 0
- **THEN** the world position of the cartridge's lowest-point marker in `CadCarverRig` matches the frame's `tip_xyz_wax` (mapped through the root group) within 0.1 mm

#### Scenario: Wax stays still while the ring orbits
- **WHEN** θ advances by 90° during playback
- **THEN** the wax mesh's world transform is unchanged and the orbit link's world rotation about Z has changed by 90°

### Requirement: Shared `carveRange` SDF loop, worker audit runs, and headless Node audit
`static/wax_sdf_core.js` SHALL export a pure function `carveRange(core, poses, rapidFlags, tool, { from, to, auditAll })` returning `{ current, runs, faulted }` so `static/wax_worker.js` and `scripts/audit_collisions.mjs` share one implementation:
- With `auditAll: false` (default), halt-on-first-fault behavior SHALL remain byte-for-byte unchanged.
- With `auditAll: true`, `carveRange` SHALL group contiguous `(code, body)` collisions into runs (`frame_range`, `code`, `body`, `worst_sdf_mm`, `worst_frame`, `pose`, `post_fault`) and mark runs after the first fault with `post_fault: true` without halting.
- In `static/wax_worker.js`, collision messages SHALL include `pose` (`tip`, `axis`, `theta`, plus `previous` for `RAPID_COLLISION`); toggling `auditAll` mid-playback SHALL reset the carve to frame `0`; `restoreNearest` SHALL truncate runs straddling the restore index and drop runs starting after it.
- `scripts/audit_collisions.mjs <response_json_path> [--grid N]` SHALL decode the base64 columnar trajectory, run `carveRange(..., { auditAll: true })`, and output JSON including `gridN`, `voxelSize`, and `runs`.

#### Scenario: `auditAll` groups consecutive shank collisions, marks `post_fault`, and truncates on `restoreNearest`
- **WHEN** a trajectory triggers `SHANK_COLLISION` across multiple consecutive frames with `auditAll: true`
- **THEN** `carveRange` emits grouped runs with `post_fault: true` after the first fault
- **AND** `restoreNearest` truncates any run straddling the restore index

### Requirement: Red default wax color with high-contrast collision highlight
Default wax material color (`SCENE_COLORS.wax`, `VolumetricWaxGrid` material, CSS `--wax`) SHALL be `#b91c1c`, and `SCENE_COLORS.error` SHALL be renamed to `SCENE_COLORS.collision` (`#22d3ee`, high-contrast cyan) in `static/cad_rig.js` (`L34`, `L79-80`).

#### Scenario: Wax and collision highlight colors are distinct
- **WHEN** `SCENE_COLORS` is inspected
- **THEN** `SCENE_COLORS.wax === '#b91c1c'` and `SCENE_COLORS.collision === '#22d3ee'`

### Requirement: Fixed-wrist rig and transport controls driven by backend poses
The web viewer SHALL render the carver rig described by "CAD-derived carver rig with orbiting ring and static wax", driven only by Python-sampled joint poses and `tip_xyz_wax` / `tool_axis_wax`, with no kinematic trigonometry in JavaScript.
- The `tilt` link SHALL stay at its CAD reference rotation: frames carry `phi = 0`, and the rig SHALL NOT be given a non-zero φ.
- The viewer SHALL provide `Play/Pause`, `Scrub`, `1x–20x` speed, and `Carve to End`.
- It SHALL auto-pause on `RAPID_COLLISION`, `SHANK_COLLISION` or `SOFT_LIMIT_EXCEEDED`.

#### Scenario: Playback animates three joints with a fixed wrist
- **WHEN** the default `demo` job is played
- **THEN** the orbit ring (`+theta`), the Z-carriage (`h`) and the radial carriage (`r`) follow the backend poses, the tilt pivot's rotation stays at 0 on every frame, and the rig tip matches `tip_xyz_wax` within 0.1 mm at 20 sampled frames

#### Scenario: A face-up carve emits no shank or rapid collisions
- **WHEN** the node-lane browser smoke test captures the real default `demo` `/result` payload and carves it headlessly with the shared `carveRange` at grid 128 with `auditAll: true` (the same loop as `scripts/audit_collisions.mjs`)
- **THEN** it reports zero `SHANK_COLLISION` and zero `RAPID_COLLISION` runs, and otherwise the test fails naming the first run's frame, body and worst SDF

### Requirement: Headless precheck worker command without meshing
`static/wax_worker.js` SHALL handle `{ type: 'precheck', requestId }` by resetting to frame 0, sweeping `carveRange` across all loaded frames with `auditAll: false` in chunks without calling `meshDirtyChunks()` or storing snapshots, posting `{ type: 'precheck_progress', requestId, index, frames }`, resetting back to an uncarved frame 0, and posting `{ type: 'precheck_done', requestId, clean, collision, frames }`. `static/wax_sdf.js` SHALL expose `precheck({ onProgress })` returning a Promise that resolves cleanly and aborts any superseded pending precheck on `setPath`, `setStock`, or `dispose`.

#### Scenario: Clean trajectory precheck emits no meshes and resets to frame 0
- **WHEN** `{ type: 'precheck', requestId }` runs on a collision-free trajectory
- **THEN** `precheck_done` reports `clean: true, collision: null`, zero `meshes` messages are emitted during the sweep, and the worker SDF is restored to frame 0

#### Scenario: Colliding trajectory precheck fails fast and restores frame 0
- **WHEN** `{ type: 'precheck', requestId }` runs on a trajectory with a buried shaft
- **THEN** `precheck_done` reports `clean: false` with `collision.code === 'SHANK_COLLISION'` and `collision.body === 'shaft'`, zero `meshes` messages are emitted, and the worker SDF is restored to frame 0

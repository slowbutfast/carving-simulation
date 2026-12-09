## ADDED Requirements

### Requirement: Registration into face space
For each depth frame, `scan_relief.fuse` SHALL treat samples that are finite and within 0.15-1.0 m as valid, unproject each valid sample to a depth-camera-space point using the rescaled intrinsics, convert it to the ARKit camera convention, map it through `camera_world_from_camera` and then through the inverse of `anchor_world_from_face`, and convert to millimetres. The result SHALL depend only on the relative pose between face and camera, not on the world frame.

#### Scenario: World-frame invariance
- **WHEN** every pose in a synthetic bundle is left-multiplied by the same rigid transform
- **THEN** the fused relief grid is identical within 1e-6 mm

#### Scenario: Out-of-range depth is dropped
- **WHEN** a depth map contains samples of 0.05 m, 2.0 m, NaN and 0
- **THEN** none of them contribute to any cell

### Requirement: Median fusion onto a relief grid
Fusion SHALL bin face-space points into a square grid of pitch `pitch_mm` (default 0.75) centred on the face-space origin projected to XY, keeping the highest face-space Z per cell within one frame, then take the median across frames per cell. A cell with fewer than `max(3, ceil(0.2 * frame_count))` observations SHALL be unobserved (NaN). The grid window SHALL be derived from the face mask (see below) plus the taper plus 2 mm, and SHALL NOT exceed 400 cells per side.

#### Scenario: Noise rejection
- **WHEN** 30 synthetic frames of a spherical cap each carry independent Gaussian depth noise of 1 mm
- **THEN** the median-fused heights deviate from the true cap by an RMS of at most 0.35 mm over observed cells

#### Scenario: Outlier frame
- **WHEN** one of 30 frames has a cell displaced by 20 mm
- **THEN** that cell's fused height equals the median of the other frames within 0.1 mm

#### Scenario: Sparse cell
- **WHEN** a cell is observed in only 2 of 30 frames
- **THEN** it is unobserved after fusion

### Requirement: Face mask from face vertices
When the bundle carries face vertices, the mask SHALL be the XY convex hull of those vertices (face space, as supplied), inflated by `mask_margin_mm` (default 6). When it carries none, the mask SHALL be the ellipse inscribed in the bounding box of the cells observed in at least 25 % of the frames. Cells inside the mask are "face cells".

#### Scenario: Hull mask
- **WHEN** the bundle supplies vertices spanning x in [-60, 60] mm and y in [-80, 80] mm
- **THEN** the mask contains the origin and excludes (90, 0) mm

#### Scenario: Fallback mask
- **WHEN** the bundle supplies zero face vertices
- **THEN** the mask is the inscribed ellipse and the report records `mask_source: "ellipse"`

### Requirement: Hole fill, smoothing and quality gates
Unobserved face cells SHALL be filled by normalised Gaussian convolution of the observed cells, then the whole grid SHALL be smoothed with a Gaussian of `smooth_sigma_cells` (default 1.0). Before filling, `coverage` SHALL be computed as observed face cells over face cells; below `min_coverage` (default 0.6) the run SHALL fail with `QualityError` code `coverage_low`. After filling, the face-cell height range (max minus min) SHALL be at least `min_relief_mm` (default 8) and at most `max_relief_mm` (default 120), else `QualityError` with code `relief_flat` or `relief_extreme`. `QualityError` SHALL carry the measured value and the threshold.

#### Scenario: Pinhole holes are filled
- **WHEN** 3 % of face cells are unobserved in scattered 1-3 cell clusters
- **THEN** the filled heights differ from the true surface by at most 0.5 mm in the filled cells

#### Scenario: Low coverage
- **WHEN** only 50 % of face cells are observed
- **THEN** the run fails with `QualityError` code `coverage_low`, reporting 0.5 against 0.6

#### Scenario: Flat input
- **WHEN** the fused face cells span 3 mm of height
- **THEN** the run fails with `QualityError` code `relief_flat`

### Requirement: Z gain
`z_gain` (default 1.0, accepted range 0.5-2.0) SHALL scale face-cell heights about their median: `h' = median + z_gain * (h - median)`. A value outside the range SHALL be refused before any work.

#### Scenario: Gain doubles relief
- **WHEN** `z_gain = 2.0` is applied to a grid whose face-cell range is 30 mm
- **THEN** the resulting range is 60 mm within 1e-6 mm and the median is unchanged

#### Scenario: Out-of-range gain
- **WHEN** `z_gain = 3.0`
- **THEN** the call raises `ValueError` naming `z_gain` and writes nothing

### Requirement: Taper and fixed base thickness
Cells outside the mask SHALL blend from the face-cell edge height to the floor over `taper_mm` (default 8) using a smoothstep, and cells further out SHALL sit exactly on the floor. The floor SHALL lie `base_thickness_mm` (default 90) below the highest filled-and-smoothed cell, so the solid is thick enough that `target_placement.place_target` always has material to slice at `z_top - relief_depth_mm` after its uniform fit scale.

#### Scenario: Skirt reaches the floor
- **WHEN** the grid is built from any accepted bundle
- **THEN** every border cell is exactly at the floor height and no cell is below it

#### Scenario: A face deeper than the base rests on the floor
- **WHEN** the filled grid contains cells lower than the floor, for example a steep undercut fringe at the mask edge on a capture whose relief exceeds `base_thickness_mm`
- **THEN** `taper_to_floor` raises every such cell to the floor height, so no cell is ever below the floor and the solid cannot intersect its own bottom cap

#### Scenario: Placement slice has material
- **WHEN** the produced preset is placed into the default 100 x 120 x 56 mm stock with the default 35 mm relief
- **THEN** `place_target` returns a watertight target and no `PlacementInvalid`

### Requirement: Watertight face-up solid
The relief grid SHALL be extruded into a closed triangle mesh in millimetres: top surface from the grid, vertical walls along the border down to the floor, and a flat bottom capped as a fan from the centre point. Before decimation the mesh SHALL be watertight, winding-consistent and of positive volume, with the face looking toward +Z and the subject's forehead toward +Y.

#### Scenario: Closed solid
- **WHEN** a mesh is built from any accepted grid
- **THEN** `mesh.is_watertight`, `mesh.is_winding_consistent` and `mesh.volume > 0` all hold

#### Scenario: Orientation
- **WHEN** a synthetic face with the nose at face-space (0, 0, +40) mm and the brow at y = +40 mm is processed
- **THEN** the highest vertex of the preset lies near x = 0 and the brow lies at a larger y than the chin

### Requirement: Decimation keeps the solid watertight
Every decimation of a relief solid, in `write_scan_preset`'s source reduction and in `import_stl`'s `target_faces` step, SHALL go through `scripts._import_stl.decimate_solid(mesh, face_count)`. That function SHALL try the aggressions in `DECIMATION_AGGRESSIONS` (7, 6, 5, 4) in order and return the first result that is watertight, winding-consistent and within the face budget. When none qualifies it SHALL raise `ValueError` naming the aggressions it tried, and nothing SHALL be written. The quadric simplifier does not guarantee a manifold result, so a single fixed pass is not sufficient.

#### Scenario: A non-watertight pass is retried more gently
- **WHEN** the first decimation pass returns a mesh that is not watertight and a later pass returns one that is
- **THEN** `decimate_solid` returns the later result and does not raise

#### Scenario: No pass is watertight
- **WHEN** every aggression returns a non-watertight mesh
- **THEN** `decimate_solid` raises `ValueError` naming the aggressions tried

#### Scenario: Missing dependency is a declared runtime requirement
- **WHEN** the server is installed from `requirements.txt`
- **THEN** `fast_simplification` is installed, because scan uploads decimate on the request path

### Requirement: Scan preset output reuses the preset importer
`scan_relief.write_scan_preset` SHALL write the solid through `scripts._import_stl.import_stl` so decimation (10,000 faces), the Hausdorff gate, XY centring, min-z-on-zero normalisation, the atomic STL-plus-sidecar write and `placement` defaults are the importer's own. `import_stl` SHALL gain one optional keyword, `source_override`, a mapping with `path` and `sha256` that replaces those two fields of the sidecar `source` block; when omitted, behaviour and output SHALL be byte-identical to today. The sidecar SHALL record the bundle's SHA-256 as `source.sha256`, `source.path` as `bundle:<preset id>`, `subject`, `consent`, `generator: "scan_relief"`, and the optional bundle `expression` and `device`. The preset id SHALL be `scan_<UTC yyyymmdd_hhmmss>_<first 6 hex of the bundle SHA-256>`.

#### Scenario: Preset appears in the list
- **WHEN** a scan preset is written into a temporary presets directory and `/api/presets` is called with that directory
- **THEN** the list includes an entry whose slug equals the preset id

#### Scenario: Importer unchanged by default
- **WHEN** `import_stl` is called without `source_override` on the existing test fixtures
- **THEN** the tests in `tests/test_import_head_mesh.py` pass unchanged

#### Scenario: Provenance recorded
- **WHEN** a scan preset is written
- **THEN** its sidecar `source.sha256` equals the SHA-256 of the bundle bytes and `source.consent` is `true`

### Requirement: Determinism and no side effects on failure
For the same bundle bytes, parameters and library versions, the written STL and sidecar (other than the timestamp in the id) SHALL be byte-identical across runs. Any failure (`BundleError`, `QualityError`, importer refusal) SHALL leave the presets directory unchanged.

#### Scenario: Reproducible output
- **WHEN** the golden bundle is processed twice with the id's timestamp pinned
- **THEN** both STL files and both sidecars are byte-identical

#### Scenario: Failure leaves no files
- **WHEN** a low-coverage bundle is processed
- **THEN** the presets directory has the same file list and modification times as before

### Requirement: Command-line importer
`scripts/scan_to_preset.py <bundle>` SHALL run the same pipeline with `--out-dir` (default `presets/`), `--z-gain`, `--pitch-mm`, `--base-thickness-mm`, `--taper-mm`, `--mask-margin-mm` and `--name`, print the preset id and quality metrics, and exit 0 on success, 2 for a bundle or parameter error, 3 for a quality failure.

#### Scenario: CLI success
- **WHEN** the CLI is run on the golden bundle with a temporary `--out-dir`
- **THEN** it exits 0 and the directory contains the STL and its sidecar

#### Scenario: CLI quality failure
- **WHEN** the CLI is run on a low-coverage bundle
- **THEN** it exits 3, prints the failing code, and writes nothing

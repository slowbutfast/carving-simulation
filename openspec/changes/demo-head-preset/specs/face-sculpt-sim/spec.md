## ADDED Requirements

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

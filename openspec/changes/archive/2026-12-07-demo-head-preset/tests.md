## Automated Tests

- `scripts/safe-test.sh tests/test_target_placement.py` (new):
  - The default block on a 100 × 120 × 56 box gives scale 0.630 ± 0.005, z_top 55.5 and z_floor 20.5, with a watertight result inside the XY bounds.
  - `H_stock = 70` moves the z values and leaves the scale unchanged.
  - A cylinder stock fit uses the radius.
  - `axis_xy_mm` puts the given point on the axis and shrinks the scale accordingly.
  - `PLACEMENT_INVALID` when `z_floor < z_plinth`.
  - Config placement keys override sidecar keys one by one.
  - Unplaced meshes (head_2, base_head) are returned unchanged.
- `scripts/safe-test.sh tests/test_head2.py tests/test_face_sculpt.py`:
  - The committed `presets/demo_head.stl` is watertight, has ≤ 10,000 faces, has min z 0, and its bbox is centred.
  - The sidecar holds `source.sha256`, `licence`, `decimation` and `placement`.
  - Non-zero sliders on demo_head give `SCULPT_SLIDERS_IGNORED`.
- `scripts/safe-test.sh tests/test_import_head_mesh.py` (new, or an extension of the existing import tests; it needs `fast_simplification` and is skipped with a reason when that's absent):
  - `--target-faces 200` aborts with the deviation named and writes no files.
  - On a small synthetic watertight STL, the `.stl` path is deterministic.
- `scripts/safe-test.sh tests/test_server_api.py`:
  - `GET /api/presets` lists `demo_head`.
  - `POST /api/sculpt-and-sim` with `mesh_path: "demo_head.stl"` and box stock returns `config.target_placement`, and the collision-log header has it too.
  - The default request (head_2) has no `target_placement`.
- `scripts/safe-test.sh` (default tier) and the heavy tier once: all goldens are unchanged.
- `scripts/safe-test.sh --node`: the browser smoke still loads, and the presets list renders demo_head.

## Manual Verification

- **Regenerate the preset (owner machine with `requirements-cad.txt`)**:
  - **WHEN** `python scripts/import_head_mesh.py --source assets/demo_head.stl --name demo_head` is run
  - **THEN** it reports the face count and Hausdorff max/mean, and the written files match the committed ones byte for byte (the import is deterministic)
- **Top-anchored placement is visible**:
  - **WHEN** demo_head is generated on box stock (100 × 120 × 56) with Show Target Ghost on
  - **THEN** the ghost's nose tip sits just under the block top (0.5 mm), the relief's flat underside sits at 20.5 mm, and no part of the ghost passes through the block's side faces

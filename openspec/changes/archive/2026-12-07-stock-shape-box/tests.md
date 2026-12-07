## Automated Tests

- `scripts/safe-test.sh tests/test_stock_geometry.py` (new):
  - Config validation for both shapes, including missing dimensions.
  - `stock_radius_at` at cardinal and diagonal azimuths, and `stock_circumradius`.
  - `stock_contains_points` with an allowance.
  - Exact `stock_signed_distance` at faces, edges and corners, and inside.
  - `stock_trimesh` volume.
  - The single-branching-point structure scan.
- `scripts/safe-test.sh tests/test_face_sculpt.py`: box containment by face axes, and the `STOCK_BOUNDS_EXCEEDED` axis naming (`x`/`y`/`z`); the cylinder cases are unchanged.
- `scripts/safe-test.sh tests/test_toolpath_pipeline.py`:
  - Roughing on a 100 × 120 box: rings start at the circumradius, and no cutting pass lies outside `stock_radius_at + reach + stepover`.
  - A 120 × 100 box: no joint violates `r_limits_mm`, and back-wedge links are vertical lifts.
  - The cylinder output is unchanged.
- `scripts/safe-test.sh tests/test_server_api.py`:
  - A 422 naming `R_stock_mm` (box) and `X_stock_mm` (cylinder).
  - A shape switch via `stock_cfg`.
  - The payload `config.stock` carries `shape`.
- `scripts/safe-test.sh tests/test_golden.py` plus the default tier, and the heavy tier once: all three digests are unchanged, with the `head_2` probe built from `legacy_cylinder_config()`.
- `scripts/safe-test.sh --node`:
  - `tests/test_wax_sdf.mjs`: `boxSDF` exactness, the grid span for a box, and Python/JS parity on the shared point set.
  - `tests/test_wax_worker.mjs`: the worker forwards the shape.
  - `tests/test_studio_modules.mjs`: the selector shows/hides rows, and the `stock_cfg` carries only the selected shape's fields.
  - The browser smoke still loads.
  - The lint stays clean.

## Manual Verification

- **Box wax renders**:
  - **WHEN** Stock shape is set to `Box` (X 100, Y 120, H 56) and `SCULPT & SIMULATE` is run with `head_2`
  - **THEN** the initial wax is a rectangular block, centred on the orbit axis, with its long side along the viewer's Y. Playback carves it with no `SOFT_LIMIT_EXCEEDED`.
- **Cylinder unchanged**:
  - **WHEN** `Cylinder` is selected with the defaults
  - **THEN** the frame count and diagnostics equal the pre-change run

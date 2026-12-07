## Why

The project's default model becomes a face-up bust (`assets/demo_head.stl`). Two things stand in the way:

- **The source is too heavy to use directly.** It has 77,886 faces and isn't tracked.
- **Today's placement wastes material and time.** Head meshes are seated on the plinth, so wax above the model gets carved off as a dead plane, and roughing always terraces down to `z_plinth`.

The owner asked for the model's highest point to sit at the top of the block, with nothing carved that the relief doesn't need (research.md, Source material).

## What Changes

- **Importer.** `scripts/import_head_mesh.py` accepts `.stl` sources. It:
  - verifies the mesh is watertight
  - decimates offline to `--target-faces` (default 10,000), failing if the Hausdorff deviation exceeds 0.3 mm
  - centres the XY footprint bbox and puts the flat back on z = 0
  - writes `presets/demo_head.stl` plus a `presets/demo_head.json` sidecar (source sha256, licence placeholder, decimation stats, default `placement` block)
- **New `target_placement.py`.** Runtime **top-anchored relief placement** (`place_target(mesh, stock, placement)`):
  1. axis offset
  2. fit scale to the stock footprint, with `fit_margin_mm`
  3. top anchor at `H_stock − top_margin_mm`
  4. slice and cap at `z_floor = z_top − relief_depth_mm`

  It returns the placed watertight target and a `placement` report.
- **`face_sculpt.load_base_head`** applies placement when the resolved mesh's sidecar (or `config.target_mesh.placement`, which takes precedence) has a `placement` block. head_2 and base_head have none, so they are unchanged.
- **Placement defaults:** `mode: "top_anchored"`, `relief_depth_mm: 35`, `top_margin_mm: 0.5`, `axis_xy_mm: [0, 0]`, `fit_margin_mm: null` (meaning `finish_allowance_mm`).
- **Errors:**
  - `PLACEMENT_INVALID` when `z_floor < z_plinth`, or the fit scale is ≤ 0.
  - `STOCK_BOUNDS_EXCEEDED` stays the guard after placement.
- **Payload and log.** The API payload's `config.target_placement` and the collision-log header carry the placement report: scale, `z_top`, `z_floor`, axis offset and footprint.
- `requirements-cad.txt` adds `fast_simplification` (importer only).

## Capabilities

### New Capabilities
- None.

### Modified Capabilities
- `face-sculpt-sim`: adds the `demo_head` preset requirements (import, decimation, provenance) and top-anchored relief placement, and exposes the placement report. The default target is **not** changed here.

## Impact

- **Code:** `scripts/import_head_mesh.py`, `target_placement.py` [NEW], `face_sculpt.py`, `server.py` (the placement report in the payload), `toolpath/collision_log.py` (header field), `requirements-cad.txt`.
- **Assets:** `presets/demo_head.stl` and `presets/demo_head.json` [NEW, committed]. `assets/demo_head.stl` stays ignored; its sha256 is recorded.
- **Presets list:** demo_head appears automatically in the studio's preset select, through the existing presets API.
- **Goldens:** unchanged. No default changes, and head_2 has no placement block.
- **Depends on:** `stock-shape-box` (`stock_geometry` fit helpers).

## Why

The project is moving to a face-up bust carved from a cast rectangular wax block. Today every layer assumes a cylinder: the config, the containment check, roughing, the links, the clearance logic, the worker SDF and the UI. A box can't be expressed at all. Box support has to exist, and be testable, before the generator and default changes in `fixed-wrist-3dof`.

The cylinder must stay exact so the current goldens remain a valid regression baseline. The default `head_2` golden probe also has to stop depending on mutable defaults (research.md, Verified facts).

## What Changes

- **Config.** `stock.shape` is `"cylinder"` (default) or `"box"`. Box stock takes `X_stock_mm` and `Y_stock_mm`, with `H_stock_mm` shared. `R_stock_mm` is required only for a cylinder.
- **New `stock_geometry.py`**: `stock_shape`, `stock_radius_at`, `stock_circumradius`, `stock_contains_points`, `stock_trimesh`, and `stock_signed_distance` (for tests).
- **Consumers move to the helpers:**
  - `face_sculpt.stock_violations`
  - `toolpath/roughing.py`: rings start at the circumradius, and azimuths with no wax are filtered out
  - `toolpath/links.py`, `toolpath/finishing.py`, `toolpath/tilt_check.py`
  - `tool_model.py` clearance
  - `scripts/sweep_path.py`
- **Negative-branch retracts.** Any link whose radial retract would put the joint `r` outside `r_limits_mm` uses a **vertical retract** instead: lift to `H_stock + retract_clearance_mm`, traverse, descend. Cylinder configs never trigger this, so their output is unchanged.
- **API.** `StockCfg` gains `shape`, `X_stock_mm` and `Y_stock_mm`. A mismatch (a box with `R_stock_mm`, or a cylinder with `X`/`Y`) gets HTTP 422 naming the key.
- **Worker and SDF.** `boxSDF`, with shape dispatch in `WaxSDFCore` and the grid span set from the shape. The worker, `sweep_path.mjs` and `audit_collisions.mjs` forward the shape.
- **Studio UI.** A Stock shape selector (`Cylinder`/`Box`) that shows the R or X/Y inputs.
- **Test hardening.**
  - A `legacy_cylinder_config()` fixture pins the cylinder `head_2` config explicitly.
  - The `head_2` golden probe and the tests that rely on cylinder defaults use it, so `fixed-wrist-3dof` can flip defaults without silently retargeting goldens.

## Capabilities

### New Capabilities
- `stock-geometry`: stock shape configuration, the shared geometry helpers, shape-consistent overrides, and r-limit-aware retracts.

### Modified Capabilities
- `face-sculpt-sim`: stock containment is shape-aware.
- `volumetric-wax-viewer`: the wax SDF is initialised from the stock shape (exact cylinder or exact box).
- `xp-studio-ui`: the stock controls expose a shape selector and per-shape dimensions.

## Impact

- **Python:** `stock_geometry.py` [NEW], `machine_config.py`, `machine_config.json` (the `shape` key, default `cylinder`), `server_support/models.py`, `face_sculpt.py`, `tool_model.py`, `toolpath/{roughing,finishing,links,tilt_check}.py`, `scripts/sweep_path.py`.
- **JS:** `static/wax_sdf_core.js`, `static/wax_worker.js`, `static/index.html`, `static/studio/{context,simulation}.js`, `scripts/{sweep_path,audit_collisions}.mjs`.
- **Tests:** `tests/_fixtures.py`, `tests/_phase_probe.py` and the default-dependent tests.
- **Goldens:** unchanged (byte-identical gate).

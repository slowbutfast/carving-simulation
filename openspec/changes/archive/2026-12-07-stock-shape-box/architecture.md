> [!NOTE]
> This document specifies **technical system architecture only** (data flow, storage, APIs, concurrency, state synchronization, and security).
> All visual, aesthetic, and UI design decisions (colors, typography, component styling, responsive layout) must be defined in `design.md`.

## Context

Stock is an implicit cylinder everywhere: config validation, `face_sculpt.stock_violations`, roughing's starting radius and clearance radius, `links._safe_radius`, `tool_model`'s clearance, `tilt_check`'s sweep pose, the worker SDF, the UI and the scripts (research.md lists the files). The next two changes need a box: first an opt-in demo_head preset, then the face-up, fixed-wrist default. This change adds the box and keeps the cylinder byte-identical.

## System Architecture Diagram

```mermaid
flowchart LR
  CFG[machine_config.json stock.shape] --> MC[machine_config.validate_config]
  REQ[StockCfg override] -->|shape-consistency 422| MERGE[server merge]
  MC --> MERGE --> SG[stock_geometry.py]
  SG --> FS[face_sculpt.stock_violations]
  SG --> RO[roughing: circumradius start, azimuth wax filter]
  SG --> LK[links / finishing / tilt_check / tool_model clearance]
  LK --> VR{joint r within r_limits?}
  VR -->|yes| RAD[radial retract, unchanged]
  VR -->|no| VERT[vertical retract]
  MERGE -->|payload config.stock| WK[wax_worker → WaxSDFCore shape dispatch]
  WK --> BOX[boxSDF] & CYL[cylinderSDF]
```

## Goals / Non-Goals

**Goals:**
- Box stock end to end: generation, containment, collision and viewer.
- One Python branching point.
- Exact SDFs that agree between Python and JS.
- Retracts that never violate `r_limits_mm`.
- Goldens unchanged.
- Goldens and tests no longer depend on mutable defaults.

**Non-Goals:**
- Changing defaults.
- An off-axis block centre.
- Fixture collision bodies.
- The face-up generator (`fixed-wrist-3dof`).

## Technical Decisions

1. **`stock_geometry.py` at the root.**
   - It holds pure functions over the `stock` mapping. NumPy-vectorised where it takes points.
   - The root sits alongside `tool_model.py`, which avoids a `toolpath → face_sculpt` import edge.
2. **Roughing with a box.**
   - Rings start at `stock_circumradius + reach`, instead of `R_stock + reach`.
   - A ring's active azimuths are additionally filtered to `radius ≤ stock_radius_at(az) + reach + stepover`, so no passes cut air outside the flat faces. Corners are still reached.
   - For a cylinder the filter is always true, so the output is identical.
3. **Clearance radius.**
   - `links._safe_radius`, `finishing` and `tool_model` (L396) use `stock_circumradius`.
   - `tilt_check` uses `stock_radius_at(0)`.
   - For a cylinder all of these reduce to `R_stock`.
4. **Vertical retract.**
   - The check sits at the single place where links compute a clearance radius: `links._safe_radius` callers, and roughing's link-out through `_emit_ring_runs`.
   - When `sign·(clearance radius) + p·sinφ` would violate `r_limits_mm`, the move becomes lift → traverse → descend, using `PathBuilder` with stage `<stage>_link` and the lift marked rapid.
   - The −r branch is the only case that can trigger it, and only when `stock_circumradius + clearance + reach > |r_min|`.
5. **SDF.**
   - `boxSDF(x, y, z, X, Y, H)` is the exact box distance over x ∈ [−X/2, X/2], y ∈ [−Y/2, Y/2], z ∈ [0, H].
   - The `WaxSDFCore` constructor takes `{shape, R_stock, X_stock, Y_stock, H_stock}` and stores a single `this.stockSDF` closure used by `_initialize` and `query`.
   - Parity with Python is checked on a fixed point set in `tests/test_wax_sdf.mjs`, reading points written by a Python fixture.
6. **API.**
   - `StockCfg` gains `shape: Literal["cylinder","box"] | None`, `X_stock_mm` and `Y_stock_mm`.
   - A `model_validator` cannot see the configured default, so shape consistency is checked in `server.py` after merging with the config, returning 422 with the `_error_detail` shape and code `STOCK_CFG_INVALID`.
7. **Test pinning.**
   - `tests/_fixtures.py` gains `legacy_cylinder_config()`: an explicit `target_mesh: presets/head_2.stl`, `stock.shape: "cylinder"`, R 40, H 120.
   - `tests/_phase_probe.py` `build_target("head_2")` uses it, as does every test whose assertions depend on cylinder or head_2 defaults (34 bare `load_config()` call sites are audited; ones that don't depend on defaults stay as they are).
   - Goldens are unchanged, which proves the pinning is behaviour-neutral today.

## Risks / Trade-offs

- [Physical block dimensions and position are unverified] → Box dims are config; the default doesn't change here. Recorded in research.md (Unverified assumptions).
- [The 34-call-site audit misses a default-dependent test] → `fixed-wrist-3dof` flips the defaults, and a missed test fails loudly there. Its tasks include a re-audit.
- [The grid span grows for a wide box, so resolution drops] → 120/128 ≈ 0.94 mm voxels compared with 0.94 mm for today's cylinder (`max(80, 120)`). Neutral.
- [The fixture walls are not modelled] → Flagged; the margin is handled in `fixed-wrist-3dof` placement.

## Migration & Rollback Plan

The default stays `cylinder`; configs without `shape` behave exactly as before. To roll back, revert the commit. No goldens move.

> [!NOTE]
> This document specifies **technical system architecture only** (data flow, storage, APIs, concurrency, state synchronization, and security).
> All visual, aesthetic, and UI design decisions (colors, typography, component styling, responsive layout) must be defined in `design.md`.

## Context

- `face_sculpt.load_base_head` loads a pre-placed mesh: head_2 is baked onto the plinth by the importer.
- `scripts/import_head_mesh.py` (434 lines) handles a glTF archive: it caps holes, extrudes the neck and seats on the plinth.
- demo_head is a face-up, flat-backed bust, at raw scale and already in the right orientation (research.md).

## System Architecture Diagram

```mermaid
flowchart LR
  SRC[assets/demo_head.stl, ignored] -->|import_head_mesh.py --source .stl| IMP[decimate + verify + normalize]
  IMP --> PRE[presets/demo_head.stl]
  IMP --> SIDE[presets/demo_head.json: source, decimation, placement]
  REQ[config.target_mesh / mesh_path] --> LBH[face_sculpt.load_base_head]
  PRE --> LBH
  SIDE --> LBH
  CFG[config.target_mesh.placement overrides] --> LBH
  LBH -->|placement block?| TP[target_placement.place_target]
  STK[stock_geometry] --> TP
  TP -->|placed mesh + report| SC[apply_facial_modifications → stock_violations → generator]
  TP -->|report| PAY[payload config.target_placement, collision-log header]
```

## Goals / Non-Goals

**Goals:**
- A committed, light, provenance-tracked demo_head preset.
- Runtime top-anchored placement that follows stock edits.
- No change to existing presets or goldens.

**Non-Goals:**
- Making demo_head the default.
- Generator changes (the relief floor used by roughing is `fixed-wrist-3dof`).
- Landmarks.
- Auto axis placement.

## Technical Decisions

1. **The importer is split by source type.**
   - The `.stl` path is `load_stl → verify watertight → decimate (fast_simplification via trimesh) → repair/verify → measure Hausdorff (trimesh.proximity on sampled points, both directions) → normalize → write`.
   - The existing archive path is unchanged.
   - The `.stl` path goes in a separate function (`import_stl`), keeping the file under the 700-line budget. If needed, split it into `scripts/_import_stl.py`.
   - Writes are atomic (temp files, then `os.replace`) and happen only after every check passes.
2. **Placement at runtime, defaults in the sidecar.**
   - Placement needs the current stock (UI overrides), so it can't be baked.
   - The defaults live with the mesh, so `mesh_path` selection picks them up. Config overrides merge key by key.
   - `target_placement.py` sits at the root and is pure: `(mesh, stock, placement) → (mesh, report)`.
3. **Fit scale.**
   - After the axis offset, compute `s = min over footprint vertices` of the per-vertex bound.
   - For a box: `s ≤ (X/2 − m)/|x_i|` and `(Y/2 − m)/|y_i|`, using the convex hull of the XY projection for speed.
   - For a cylinder: `s ≤ (R − m)/|xy_i|`.
   - Fit uses only the footprint; z is not bounding, because the floor slice discards what lies below.
4. **Slice and cap.** `trimesh.intersections.slice_plane(mesh, [0,0,z_floor], [0,0,1], cap=True)`, followed by a watertight check. If the cap fails (a non-manifold section), raise `PLACEMENT_INVALID` with the reason.
5. **Order with sculpting.** Placement runs before `apply_facial_modifications`. With no landmarks for demo_head this is a no-op, and `stock_violations` checks the placed mesh.
6. **Reporting.** `server.py` adds `config.target_placement` to the success payload and to the 422 detail's config echo where there is one. `collision_log._collision_log_header` takes an optional `target_placement`.
7. **Cost.** Placement is O(faces) plus one slice: about 10k faces, well under a second. It is computed once per job.

## Risks / Trade-offs

- [The `fast_simplification` wheel isn't available on the dev machine] → It's only needed to regenerate the preset; the committed preset makes runtime independent of it.
- [A licence-unknown asset gets committed in derived form] → The sidecar flags `licence: "unverified"`. The owner confirms before anything is published (tasks 5.2).
- [The axis is on the nose] → Measured as a modest effect (1.99 mm of variation in the footprint). Handled by `fixed-wrist-3dof`'s pole pass and slow-feed diagnostic. `axis_xy_mm` stays configurable.
- [A capped slice changes the target's appearance at the floor] → Intentional. The floor is wax that isn't carved.

## Migration & Rollback Plan

This is additive: a new preset and opt-in placement. To roll back, revert. The committed preset files go with the revert.

> [!NOTE]
> This document specifies **technical system architecture only** (data flow, storage, APIs, concurrency, state synchronization, and security).
> All visual, aesthetic, and UI design decisions (colors, typography, component styling, responsive layout) must be defined in `design.md`.

## Context

Three independent defects share one symptom ("parts floating in mid-air") and are fixed in three places (see `research.md` for evidence):

1. **Link assignment (data).** `cad_part_roles.json` has one prefix rule `Switch_SS-5GL → static` covering three instances mounted on three links. The extractor (`scripts/extract_machine.py`, `_prefix_link`) is `startswith` over ordered rules on names that include the `:N` suffix, so instance-pinned rules work with no code change. The GLBs and `machine_geometry.json` are generated artifacts that must be regenerated; the extractor needs OCP, which only the CAD machine has. The runtime never imports OCP.
2. **Ghost visibility (viewer state).** `CadCarverRig.ghostsVisible` defaults to `true`; the unassigned group hangs under `links.static`, so it is only correct at the CAD reference pose. The `Cold_Tool` exclusion from simulation is spec-mandated and stays.
3. **Wax islands (viewer core).** `WaxSDFCore` holds a 128³ `Float32Array` SDF (inside `< 0`), carves by min/max update, and meshes chunk-wise via marching cubes. `static/wax_worker.js` calls `core.meshDirtyChunks()` after each carve batch and keeps full-array snapshots for backward seeks (`snapshot()` / `restore()`). Nothing detects disconnected solid.

## System Architecture Diagram

```mermaid
flowchart TD
  STEP[Wax+Face+Carver+v2.stp] -->|extract_machine.py + cad_part_roles.json| GLB[static/models/*.glb + machine_geometry.json]
  GLB --> RIG[CadCarverRig: links + unassignedGroup]
  RIG -->|ghostsVisible=false default| VIS[unassigned ghosts hidden until note clicked]

  subgraph Worker[wax_worker.js]
    CARVE[carveRange: SDF min/max update] --> DATA[(core.data Float32 128^3)]
    DATA -->|solid = data&lt;0| LABEL[refreshConnectivity: 6-neighbour flood fill from base voxels]
    LABEL --> MASK[(core._attached Uint8 mask)]
    LABEL -->|diff vs previous mask| DIRTY[mark chunks of changed voxels + neighbours dirty]
    MASK --> MESH[_meshChunkWithMap: effective value]
    DIRTY --> MESH
    DATA --> MESH
    SNAP[snapshot / restore] --> DATA
    SNAP -->|restore: mask = all attached, allDirty| MASK
  end
  MESH -->|positions/normals/indices| MAIN[main thread VolumetricWaxGrid]
```

## Goals / Non-Goals

**Goals:**
- Every `Switch_SS-5GL` instance moves with the link it is mounted on, enforced by a test rather than by convention.
- Unassigned ghosts are not drawn unless the user asks.
- The rendered wax shows only base-connected material, for all carve paths (forward, scrub back, headless audit), without changing carve, collision or snapshot semantics.
- Cull cost bounded and measured so playback batches stay responsive.

**Non-Goals:**
- Changing where the carve halts (first-collision policy), planner diagnostics, or the unreachable-undercut/gouge warnings.
- Assigning `Dowel_3x37` to a link (open question, needs the user).
- Mutating the SDF to physically remove islands (deferred, see Decision 3).
- Rendering "falling chips" or any physics.
- Changing the Python API, request/response schema, or collision reporting.

## Technical Decisions

### 1. Pin switch instances by full occurrence name in `cad_part_roles.json`
Add `Switch_SS-5GL:1 → z`, `:2 → z`, `:3 → orbit` above everything and delete the generic `Switch_SS-5GL → static` rule. **Why:** zero extractor code change; first-match-wins already supports it; deleting the generic rule means a renumbered export lands in `unassigned` (reported by name) instead of silently on `static`. **Alternatives:** (a) geometric inference of link from nearest part, as `FST_*` fasteners already do. Rejected for non-fasteners: the spec states fastener proximity is the only geometric inference. (b) A per-instance `Switch_SS-5GL:1` rename in the STEP. Rejected: edits the CAD source of truth for a viewer concern. **Guard:** a placement-invariant test (switch / stop parts resolve to the link of the moving part they overlap) catches renumbering.

### 2. Ghost default off, toggle stays on the note
Set `ghostsVisible = false` in the `CadCarverRig` constructor; `updateUnassignedNote` already derives `aria-pressed` from it. **Why:** one-line change, spec-compatible, user can still inspect the parts. **Alternatives:** reparent ghosts under the tilt pivot (rejected, makes a non-simulated spare look like part of the tool path); move `Cold_Tool` to `tilt` (rejected, contradicts the spec); delete the ghost group (rejected, loses the provenance cue).

### 3. Island handling: derived mask applied at meshing, not mutation of `data`
`WaxSDFCore` gains `_attached` (`Uint8Array`, 1 = solid voxel connected to base, or not solid) and `refreshConnectivity()`:
- seeds: solid voxels in the lowest stock layer (first layer index with `z >= 0`); if none are solid, set mask to all-1 and return;
- iterative 6-neighbour flood fill with a preallocated `Int32Array` stack (no per-voxel JS arrays; 128³ = 2.1 M cells);
- diff the new mask against the previous one; for each changed voxel mark the containing chunk and the neighbours the existing `_markDirty` marks, so a pocket in chunk B severed by a cut in chunk A re-meshes (the failure mode of naive per-chunk filtering);
- record `islandCount` and `islandVoxels` for diagnostics.

Meshing (marching tetrahedra over `CORNERS`/`TETS`) reads an effective value: `attached ? data : max(data, +ε)`. There are two read sites that must both use it: the corner values in `_meshChunkWithMap` and the central-difference `_gradient` used for normals (so shading matches the culled surface). A single `meshVoxel(i, j, k)` helper used by both keeps them in step. `data` itself is never written. **Why:** the worker's `snapshot()` / `restore()` and `carveRange` assume `data` is the carve state; a mutating cull would have to be replayed or baked into snapshots, and a backward seek past the severing frame would have to un-cull. The mask is cheap to recompute and trivially correct after restore (`restore` resets the mask to all-attached and `_allDirty`, and the next refresh recomputes it). **Alternatives:** (a) destructive cull (rejected for now: couples to snapshot semantics, see Unverified assumptions); (b) drop components below N voxels (rejected: a large severed chunk should also not float, and N would be a tuning knob); (c) post-process the triangle soup into mesh components (rejected: needs vertex welding across chunks, and the SDF flood fill is simpler and exact); (d) a dependency such as `scipy.ndimage.label` (rejected: the grid lives in JS).

### 4. When to run the refresh
`meshDirtyChunks()` calls `refreshConnectivity()` first, but only when carving has removed material since the last refresh (the dirty set is non-empty or `_allDirty`). It does not run per frame, only per mesh payload. `meshAll()` calls it unconditionally. The headless `scripts/audit_collisions.mjs` may call it once at the end to print the island report. **Why:** the worker already batches carve → mesh; the cost is amortised per batch. **Budget:** ≤ 60 ms per refresh at N = 128 on the CI machine, measured in tests; if exceeded, fall back to an incremental or coarsened (2× downsampled) labelling as a follow-up rather than shipping a stutter.

### 5. Island diagnostics on the core, not a new API field
`core.islandStats()` returns `{ islands, voxels }`. No Python or HTTP change. Surfacing it in the UI is out of scope. **Why:** the user's report is visual; the numbers are for tests and the audit script.

## Risks / Trade-offs

- [Flood fill cost per batch spikes playback] → refresh only when material was removed; typed-array stack; measured ≤ 60 ms budget; documented fallback (coarsened labelling).
- [A large legitimately severed piece vanishes abruptly] → this is the physically correct outcome (it would fall); noted in the spec scenario; counts are exposed for diagnostics.
- [Island appears/disappears across chunk boundaries (stale chunk mesh)] → mask diff marks changed voxels' chunks dirty; dedicated cross-chunk test.
- [Normals disagree with culled surface, leaving shading seams] → normal estimation uses the same effective value as the surface extraction; test compares culled mesh to a mesh built from an SDF with the island explicitly removed.
- [Base seed assumption wrong when the plinth region is carved] → guard: no solid base voxel ⇒ no culling; documented.
- [Renumbered STEP occurrences] → generic rule removed so failure is visible (`unassigned`), plus a placement-invariant test.
- [Regeneration needs OCP, absent here] → the change lists regeneration as a task for the CAD machine; tests that read the committed artifacts fail until the regenerated files are committed (TDD red → green).
- [Ghosts hidden by default hides the provenance cue] → the note stays visible and clickable.

## Migration & Rollback Plan

1. Land the failing tests (tasks §1).
2. Edit `cad_part_roles.json`; regenerate GLBs and `machine_geometry.json` on a machine with `requirements-cad.txt` (`python scripts/extract_machine.py`); commit the regenerated files with the rule change (they must travel together).
3. Apply the viewer changes (`ghostsVisible` default, core connectivity mask, worker call path).
4. Run `scripts/safe-test.sh` (default tier), `scripts/safe-test.sh --node`, then the heavy tier once for verification.

Rollback: revert the commit. There is no data migration or API change; the previous GLBs and JSON are in git history. The island mask can be disabled by a single flag (`cullIslands: false` constructor option) if a performance regression is found in the field.

> [!NOTE]
> This document specifies **technical system architecture only** (data flow, storage, APIs, concurrency, state synchronization, and security).
> All visual, aesthetic, and UI design decisions (colors, typography, component styling, responsive layout) must be defined in `design.md`.

## Context

The carver consumes face targets as normalised preset STLs in `presets/` (`/api/presets` globs them; `mesh_path` resolves inside that directory; `target_placement.place_target` fit-scales, top-anchors and slices them). Today the only producers are `scripts/import_head_mesh.py` / `scripts/_import_stl.py`. This change adds a second producer: a Face ID iPhone uploads TrueDepth depth frames and the Mac turns them into a preset. Only the Mac side is built here; the Swift app is a follow-up change that emits the bundle defined in `specs/face-scan-capture-bundle`.

Constraints that shape the design (all verified in research.md):

- `server.py` is exactly 700 lines, the module size budget, and `tests/test_module_structure.py` forbids `@app` routes outside it. The route stays in `server.py`; logic goes elsewhere.
- Presets are held to 10,000 faces; a 0.75 mm grid solid is about 140k faces, so decimation is required.
- `place_target` scales Z with the XY fit scale and slices at `z_top - relief_depth_mm`, so the solid must be thick.
- The project also deploys read-only on Vercel; a write path into `presets/` must be off by default.
- The sandbox is Linux with no iPhone; every algorithm must be testable on synthetic depth.
- Test runs go through `scripts/safe-test.sh` (default tier: peak RSS <= 1536 MB, wall <= 600 s).

## System Architecture Diagram

```mermaid
flowchart LR
    subgraph Phone["iPhone (follow-up change)"]
        AR["ARKit face tracking<br/>depth + poses + face vertices"]
        W["bundle writer (Swift)"]
        AR --> W
    end
    subgraph Mac["Mac: carving-simulation"]
        R["server.py<br/>POST /api/scans (route only)"]
        H["server_support/scan_upload.py<br/>gate, auth, body cap, lock, error map"]
        B["scan_bundle.py<br/>read_bundle: parse, CRC, validate"]
        F["scan_relief.py<br/>fuse, mask, fill, smooth, taper"]
        S["scan_solid.py<br/>heightfield -> watertight solid"]
        I["scripts/_import_stl.import_stl<br/>decimate, Hausdorff gate, normalise,<br/>atomic STL + sidecar"]
        P[("presets/scan_*.stl + .json")]
        L["/api/presets glob"]
        E["toolpath editor<br/>mesh_path -> place_target"]
        C["scripts/scan_to_preset.py (CLI)"]
        R --> H --> B --> F --> S --> I --> P
        C --> B
        P --> L --> E
    end
    W -- "HTTP POST octet-stream + X-Scan-Token" --> R
    W -. "AirDrop / Files" .-> C
```

```mermaid
sequenceDiagram
    participant Ph as Phone
    participant S as server.py route
    participant H as scan_upload.handle
    participant T as worker thread
    Ph->>S: POST /api/scans (bundle)
    S->>H: handle(request, PRESET_DIR)
    H->>H: env flag? (404) token set? (503) token ok? (401)
    H->>H: Content-Length > cap? (413)
    H->>H: try-acquire scan lock (429)
    H->>H: stream body with running cap (413)
    H->>T: run_in_threadpool(process)
    T->>T: read_bundle -> fuse -> build solid
    T->>T: import_stl(..., source_override)
    T-->>H: preset id + metrics (or BundleError / QualityError)
    H-->>Ph: 201 {id, path, metrics} or 422 {code, ...}
```

## Goals / Non-Goals

**Goals:**

- A stable, versioned wire contract between phone and Mac, pinned by one golden fixture read by Python now and Swift later.
- Geometry entirely on the Mac, in numpy/scipy/trimesh, deterministic and unit-testable with synthetic depth.
- Output indistinguishable from any other preset: same STL/sidecar contract, picked up by existing listing and placement with no `static/` change.
- A closed-by-default, authenticated, size-bounded write path into `presets/`.
- No change to toolpath generation, `place_target`, the viewer, or any existing preset's bytes.

**Non-Goals:**

- The Swift app, signing, Info.plist keys, Bonjour discovery (follow-up change).
- Multi-view stitching, full-head scans, undercuts (the relief grid is single-valued in Z by construction).
- Texture, colour or expression recognition; blendshape gating (only reserved as optional metadata).
- Real-time preview, progress streaming, or a job queue for scans (one at a time, synchronous).
- Hosted (Vercel) operation of the upload route.
- Metric accuracy: `place_target` fit-scales uniformly, so proportions matter, absolute size does not.

## Technical Decisions

### D1. Phone sends raw depth; the Mac does all geometry
The bundle carries unprocessed depth maps plus intrinsics and the two poses per frame. Alternatives: on-device meshing (untestable here, slow to iterate, Swift-heavy for a first-time iOS developer) and sending a finished mesh (loses the ability to retune fusion without re-scanning). Raw frames cost bandwidth, bounded by float16 payloads and a 60-frame cap inside the 50 MiB limit.

### D2. Bundle is a custom binary container, not JSON/base64 or a ZIP
A flat header plus raw arrays has no parse ambiguity, needs no decompression (no zip-bomb surface), and is trivially writable from Swift with `Data`. JSON/base64 adds 33% size against a hard cap; a 3MF/ZIP would reuse `mesh_formats.py` hardening but is the wrong shape for arrays. Integrity comes from a trailing CRC-32; sizes are validated before any allocation (spec: size limits). The format reserves `version` and `reserved` fields so a v2 can coexist.

### D3. Conventions are fixed by the contract; deviations are fixed in the writer
Depth space is CV-style (+Z forward), poses are ARKit-style; the reader converts once. Only `depth_mirrored` is a reader-side switch, because front-camera orientation is the one convention we cannot verify without a device. Alternative: heuristics that detect a flipped or mirrored scan on the Mac. Rejected: a mirrored face is undetectable (faces are near-symmetric), and silent auto-correction hides writer bugs. The iOS change owns on-device verification of handedness.

### D4. Three modules: `scan_bundle.py`, `scan_relief.py` and `scan_solid.py`
`scan_bundle.py` has only numpy and zlib; `scan_relief.py` adds scipy and trimesh. Both stay under the 700-line source budget, the reader can be imported by lightweight tools, and the fixture generator depends only on the reader's layout constants. `scan_relief` re-exports `read_bundle` and `BundleError`. The heightfield-to-solid builder (`_border_ring`, `solid_from_grid`, `build_solid`) lives in `scan_solid.py` — numpy and trimesh only, no import of `scan_relief` at run time (the `Relief` argument is a typing-only `TYPE_CHECKING` import) — so the pipeline module stays under the same 700-line budget; `scan_relief` imports `build_solid` and `solid_from_grid` from it, which keeps the existing callers and tests unchanged.

### D5. Fusion: per-frame top surface, then per-cell median across frames
Within a frame, the highest Z per cell (a depth camera sees the top surface). Across frames, a median in face space after registration through `inv(anchor) * camera`. This cancels head motion that ARKit tracks, rejects speckle and one-frame outliers, and needs no iterative alignment (no ICP). Memory: the stack is `frames x cells` float32; at the 60-frame and 400x400-cell caps that is about 38 MB. Frames are unprojected one at a time and discarded, so peak memory is the 50 MiB blob plus under 120 MB of arrays, far below the 1536 MB test cap.

### D6. Mask from the ARKit face vertices, ellipse fallback
`ARFaceGeometry` is a poor shape source but a good outline: its XY convex hull, inflated by 6 mm, marks where the face is. This is what suppresses hair and ear garbage. If the phone omits vertices the Mac falls back to an inscribed ellipse over well-observed cells and records `mask_source`.

### D7. Fixed 90 mm base thickness, skirt tapered to the floor
`place_target` slices at `z_top - 35` mm *after* scaling Z by the XY fit scale, so a thin solid could sit wholly above the slice plane. A 90 mm-thick solid (roughly nose to ear) guarantees material, and the 8 mm taper turns the cut-off scan edge into a steep skirt rather than a cliff of noise. Alternative: size the thickness from the stock and scale at write time. Rejected: it would couple a stored preset to one stock configuration, which `target_placement` deliberately avoids.

### D8. Reuse `import_stl` for decimation, normalisation and the atomic write
One definition of "valid preset", one sidecar schema, the same Hausdorff gate and atomic write. The only change to the importer is an optional `source_override` mapping (`path`, `sha256`) so the sidecar names the bundle instead of a temp STL. When omitted, output is byte-identical (pinned by the existing `tests/test_import_head_mesh.py`). The solid is written to a temp directory, imported, and the temp file removed; `import_stl` writes into the final directory only after every check passes, so failure leaves nothing behind.

### D9. Route in `server.py`, always registered, gated at request time
The structure guard requires the route in `server.py`; the guard's `_route_names` only walks top-level statements of `server.py`, so a route defined inside `if env:` would be invisible to it (and absent from `/openapi.json`). The route is registered unconditionally and `scan_upload.handle` returns 404 when `CARVER_ALLOW_SCAN_UPLOAD != "1"` (verified before any body read, so a hosted deployment never buffers an upload). `server.py` gains an import and five lines; headroom comes from collapsing the double blank lines between its module-level constants (no AST change, so the move-only guarantee in `module-structure` is untouched).

### D10. Auth is a shared secret, because the API is otherwise open on the LAN
Running uvicorn on `0.0.0.0` exposes every endpoint to the network, and the sim endpoints have no auth today. The new route is the only one that writes files, so it gets `X-Scan-Token` compared with `hmac.compare_digest`, and refuses to run if the token env is unset (503) rather than falling back to open. This does not secure the other endpoints and is not meant to; binding policy stays with the operator. Alternative: mTLS or per-device pairing. Rejected as disproportionate for a personal tool; revisit if the app ever leaves the owner's LAN.

### D11. One scan at a time, outside `_GEN_SEMAPHORE`
A non-blocking `threading.Lock` in `scan_upload` returns 429 with `Retry-After` on contention. Scans do not take `_GEN_SEMAPHORE`, so they neither block nor are blocked by toolpath generation; the cost is that a scan and a generation can overlap in CPU and memory. Bounded by: scans are about 10-30 s of single-thread numpy on a few hundred MB, and a human triggers them.

### D12. Body handling: cap enforced twice
`Content-Length` is checked up front (413), and the stream is counted while read (413) because the header can lie. The body is assembled in memory (cap 50 MiB) because `read_bundle` needs the whole blob for the CRC; a spool-to-disk path is unnecessary at this size.

### D13. Scan presets are ignored by git
`.gitignore` gains `presets/scan_*`. These are personal biometric data with a consent flag in their sidecar; committing one by accident is the failure to prevent. The sidecar's `source.path` is `bundle:<id>` so no local path leaks into it.

## Risks / Trade-offs

- [Hausdorff gate (0.3 mm at 10k faces) may reject a noisy real scan that decimates poorly] -> the gate runs on the smoothed, built solid, not raw depth; calibrate on synthetic faces in the default tier, expose `max_hausdorff_mm` and `target_faces` as parameters, raise `target_faces` before loosening tolerance, and record the calibration in verification.md.
- [Wrong handedness or mirroring in the Swift writer yields a mirrored or inverted face that passes every gate] -> contract states conventions explicitly with a numeric fixture (a lopsided synthetic head with an asymmetric mole-like bump); the iOS change must reproduce that fixture's orientation on a real capture before it is trusted.
- [Single-view relief cannot carry undercuts, so open-mouth expressions lose the mouth interior] -> documented limitation; hole fill plus smoothing gives a plausible blob; expression is recorded in metadata so such scans can be recognised later.
- [Face anchor jitter blurs fusion at sub-millimetre scale] -> median across frames; frame count is a phone-side knob; measure on real data.
- [A write path into `presets/` on a shared network] -> disabled by default, token-gated, size-capped, one at a time, no body read before auth; documented that other endpoints remain open.
- [`server.py` at 700 lines leaves no headroom for future routes] -> this change recovers about 7 lines by whitespace compaction and spends about 6; the real fix (a router layout that the structure spec allows) is a separate change and is called out, not smuggled in.
- [`scripts/` may not exist in a hosted bundle, so a top-level import of `scripts._import_stl` could break server start] -> imported lazily inside the worker function, only reachable when the gate is open.
- [Preset label is the title-cased slug, e.g. "Scan 20261208 153012 Ab12Cd", which is ugly] -> accepted for v1; a sidecar `label` read by `/api/presets` is listed under Open Questions rather than widening this change.
- [Median over few frames cannot remove structured noise] -> `min_frames_per_cell` and the `coverage_low` gate reject captures that are too sparse rather than papering over them.

## Migration & Rollback Plan

- **Deploy:** none for hosted environments (the route 404s with the flag unset). Locally, run the server with `CARVER_ALLOW_SCAN_UPLOAD=1 CARVER_SCAN_TOKEN=<secret>`; the CLI needs neither.
- **Data:** no schema or config migration. New files only under `presets/scan_*`, which existing code already ignores unless listed.
- **Compatibility:** `import_stl` gains an optional keyword; existing callers and tests are unaffected. No existing preset sidecar changes.
- **Rollback:** revert the change. The route disappears; any `presets/scan_*` files remain on disk and keep working as ordinary presets, or can be deleted by hand. Nothing else depends on them.
- **Format evolution:** a future bundle v2 bumps `version`; v1 readers refuse it with `unsupported_version` rather than misreading it.

## Open Questions

- Does `NSAllowsLocalNetworking` cover raw `192.168.x.x`, or must the app use a `.local` name? (iOS change; lookup failed in research.)
- Does ARKit front-camera depth arrive mirrored relative to the face anchor, and what is the true `ref_width`? (iOS change, first real capture.)
- Should `/api/presets` read a `label` from the sidecar so scans show a human name? (Small follow-up; touches `server.py` budget.)
- Which `max_hausdorff_mm` and `target_faces` pass real expression scans? (Calibrate once real bundles exist; defaults are the demo head's.)
- Do we want a CLI/endpoint to delete a scan preset? (Out of scope; deleting the two files by hand works.)

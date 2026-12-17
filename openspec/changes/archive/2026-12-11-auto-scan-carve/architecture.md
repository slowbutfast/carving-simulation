> [!NOTE]
> This document specifies **technical system architecture only** (data flow, storage, APIs, concurrency, state synchronization, and security).
> All visual, aesthetic, and UI design decisions (colors, typography, component styling, responsive layout) must be defined in `design.md`.

## Context

`CarverScan` (iOS) already uploads TrueDepth `CSCN` bundles to `POST /api/scans` (`server_support/scan_upload.py`), which converts them into `presets/scan_*.stl`. Previously, the iPhone user manually tapped Send, manually reloaded the Web Studio (`GET /api/presets` ran once at startup), manually ran Sculpt & Simulate, and manually pressed Play—and any 3D voxel `SHANK_COLLISION` was only discovered lazily when the browser Web Worker carved up to that frame.

Deployment runs single-process `uvicorn server:app --workers 1`, `server.py` has a strict 700-line module budget, `server_support/*` and `toolpath/*` modules must import in isolation under `python -I`, `stock_geometry.py` is the single Python branching point for stock dimensions, and `CarverScanKit` imports stay platform-neutral.

## System Architecture Diagram

```mermaid
sequenceDiagram
    participant Phone as CarverScan (iOS)
    participant API as FastAPI (server.py)
    participant Auto as server_support/auto_carve.py
    participant Pipe as toolpath/pipeline.py + sdf_audit.py
    participant Web as static/studio/auto_carve.js
    participant Worker as static/wax_worker.js

    Web->>API: POST /api/auto-carve { client_id, state: "listening" }
    API->>Auto: update_session (10s TTL) + return latest_scan
    Note over Web: Snapshots baseline latest_scan.seq

    Phone->>Phone: Capture 30 frames -> save CSCN locally
    Phone->>API: POST /api/scans (X-Scan-Token)
    API->>Auto: is_busy() -> (False, None)
    API->>API: scan_relief -> presets/scan_<id>.stl
    API->>Auto: record_scan -> seq++, set pending_pickup (15s TTL)
    API-->>Phone: 201 { id, slug, label, path, metrics }

    Note over Phone,API: Overlapping scan during pickup/generation/playback:
    Phone->>API: POST /api/scans
    API->>Auto: is_busy() -> (True, phase)
    API-->>Phone: 429 { code: "carve_in_progress", phase } (Retry-After: 5)

    Web->>API: POST /api/auto-carve (2s poll) -> latest_scan.seq > baseline
    Web->>API: POST /api/auto-carve { state: "generating", scan_id }
    Web->>API: GET /api/presets -> select scan_<id>
    Web->>API: POST /api/sculpt-and-sim/jobs { mesh_path: "scan_<id>.stl" }
    API->>Pipe: roughing -> finishing -> resample -> trajectory -> gouges -> feed_class + sdf_audit
    alt Volumetric collision detected in backend
        Pipe-->>API: SHANK_COLLISION / RAPID_COLLISION error diagnostic
        API-->>Web: Job error (HTTP 422 + collision_log)
        Web->>API: POST /api/auto-carve { state: "listening" }
    else Clean trajectory
        API-->>Web: Trajectory + target mesh payload
        Web->>Worker: { type: "precheck", requestId } (no meshing, resets to frame 0)
        Worker-->>Web: { type: "precheck_done", clean: true }
        Web->>API: POST /api/auto-carve { state: "carving", scan_id }
        Web->>Web: play() until COMPLETE (stops at final frame)
        Web->>API: POST /api/auto-carve { state: "listening" }
    end
```

## Goals / Non-Goals

**Goals:**
- Hands-free opt-in loop from iPhone capture completion through Web Studio 3D carving completion.
- Reject overlapping iPhone sends (`429 carve_in_progress`) across relief processing, browser pickup handoff, generation, and playback without deadlocking if a browser closes unexpectedly.
- Preserve 100% existing manual upload and `generate-on-demand` behavior when toggles are OFF.
- Catch `SHANK_COLLISION` and `RAPID_COLLISION` upfront during backend generation (~0.84 s NumPy 128³ SDF audit) and via headless worker `precheck` before auto-play.

**Non-Goals:**
- Streaming G-code to physical GRBL hardware (`machine/sender.py`).
- Multi-worker shared state (Redis/DB); single-worker deployment remains the documented contract.
- Modifying `machine_config.json` shaft clearance margins (`shaft_lateral_margin_mm`).

## Technical Decisions

1. **Single 2 s `POST /api/auto-carve` heartbeat/poll (chained `setTimeout`) instead of SSE:** Keeps `server.py` at 684/700 lines, avoids `cloudflared` proxy idle stream drops and `uvicorn` shutdown hangs, serves both lease renewal and scan discovery in one call, and renews `generating` leases during 30–90 s generation + precheck without using `setInterval`.
2. **Self-healing leases (`10 s` tab TTL + `15 s` pickup reservation) independent of `_GEN_SEMAPHORE`:** Preserves the `scan-upload-endpoint` requirement that `POST /api/scans` never acquires `_GEN_SEMAPHORE`, and guarantees crashed tabs never wedge future phone sends.
3. **Pure NumPy `toolpath/sdf_audit.py` with 2D+1D vertical blade separation + Z-height body culling:** Matches `WaxSDFCore` 128³ geometry and `-0.5 * voxelSize` threshold in ~0.84 s (~8 MB float32) while delegating stock bounds/SDF to `stock_geometry.py`.
4. **Headless `precheck` in `static/wax_worker.js`:** Sweeps `carveRange` with `auditAll: false`, zero meshing, and frame-0 reset as defense-in-depth before Auto-Carve calls `play()`.
5. **Acyclic Studio ES module graph & dedicated Model Manager (`static/viewer_manager.js`):** `static/studio/auto_carve.js` imports only `context.js`, `api.js`, and `status.js`. Keeping Model CRUD inside `/viewer.html` ("Model Manager") via `static/viewer_manager.js` keeps the Studio `Model Source` sidebar uncluttered (grouped `#preset-select` + `Manage Models...` link) while preserving full 3D preview and CRUD (`POST /api/models`, `PATCH /api/models/{id}`, `DELETE /api/models/{id}`) with zero passive polling.
6. **Storage layout in `presets/` with `scan_*` / `import_*` git-ignored prefixes (`server_support/model_library.py`):** Preserves `/presets/<name>.stl` serving, `_resolve_preset_mesh`, and `viewer_core.js` regex compatibility while protecting bundled presets (`HTTP 403`) and read-only deployments (`VERCEL` / `CARVER_READ_ONLY=1`).
7. **Automatic atomic iOS Keychain token persistence (`Settings.swift`, `AppModel.swift`):** `AppModel.token` persists immediately on every change in `didSet` (matching `Settings` `UserDefaults` fields) while keeping secrets strictly in Keychain (`kSecAttrAccessibleWhenUnlockedThisDeviceOnly`). `KeychainTokenStore.save(_:)` uses in-place `SecItemUpdate` (falling back to `SecItemAdd` when `errSecItemNotFound`) and deletes when cleared, eliminating transient delete-then-add gaps and preventing token loss across app reloads.
8. **Bounded SwiftUI camera preview (`CaptureScreen.swift`):** `CaptureScreen` delegates to stateless `CaptureScreenContent` (enabling `#Preview` fixtures without `ARSession`) and places `.scaledToFill()` inside `Color.clear.overlay { ... }.clipped()` so portrait ARKit frames never inflate the enclosing `VStack` layout pass.

## Risks / Trade-offs

- **Stale server / cached browser after branch switch** → Documented `--workers 1` restart and surfaced `scan_upload_enabled` via `/api/health`.
- **Background browser tab pauses timers** → `visibilitychange` immediately resumes polling; `pagehide` sends `navigator.sendBeacon('/api/auto-carve', state: 'off')`; 10 s server TTL self-heals ungraceful exits.
- **Keyframe stride (`0.35 * voxelSize`) in `sdf_audit.py`** → Always preserves every rapid move, stage boundary, and ≥0.35-voxel cutting step; browser worker `precheck` still audits every single frame on `gridN = 128` before auto-play.

## Migration & Rollback Plan

- No database or config migrations; all new toggles default to `false` (opt-in).
- Rollback is a clean `git revert` of commits `bce3012`, `b2de47e`, and `48a84a3` with zero persistent schema impact (`localStorage` key `carver.autoCarve`, `UserDefaults` key `carver.autoSend`, and git-ignored `presets/import_*` are safely ignored if removed).

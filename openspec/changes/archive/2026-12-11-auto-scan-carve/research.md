## Source material

- **2026-12-10 — Owner request (initial feature):**
  > "Can you propose a new automatic model feature where as soon as a scan is done on the iPhone app, Carver Scanner, As long as it automatically sends it using the send feature and then the web app automatically imports it, which it already does, but it runs the carving and then starts the carve automatically. So it functions more like an autonomous robot after you initiate the scan?"
- **2026-12-10 — Owner answers to scoping questions:**
  - Start-carve target: Web studio simulation playback (auto-import scan, run Sculpt & Simulate, then auto-start 3D Play).
  - Toggle strategy: Explicit toggles on both sides — `"Auto-send"` toggle in CarverScan + `"Auto-carve"` toggle in the Web Studio (default off on Web, opt-in).
  - Contention, iOS feedback, and playback completion:
    > "1. if in auto mode, and you try to start a new scan while the previous one is still going, reject the send from the iphone.
    > 2. yeah just show a confirmation banner
    > 3. stop at the finished complete"
- **2026-12-10 — Owner live hardware feedback & follow-up:**
  > "All right, actually, I think it works. I wasn't doing the full restart. I think it works, but there's like shank collisions, but I wish we could capture that or detect that error during the toolpath generation versus running it and then waiting for it to run and then finding out that it can't actually get carved. ... SHANK_COLLISION: Worker SDF collision at frame 66676 (shaft) · finishing · r 43.57 θ 34.00 h 92.26 φ 0.00 · sdf -0.58"
  > "can we go ahead and try to implement two and three: 2. Fail fast before playback starts (pre-play worker audit) ... 3. Backend SDF audit during generation"
- **2026-12-10 — Owner model management request:**
  > "And then finally also within this branch as well, can you make it so that the presets are easier to manage and can you propose that we can do that? Just basic like CRUD features for the models. perhaps separate imported models vs bundled presets? Like in my head, I don't think a model that you import should be a preset. I feel like that should be, uh, presented separately as in like a imported model or something or like a face scan or something."

### Raised but not acted on

- **Physical GRBL hardware streaming (`machine/sender.py`) from the web app:** Deliberately out of scope. `server.py` has no serial/GRBL routes and driving physical hardware autonomously requires hardware safety interlocks beyond simulation playback.
- **Tightening `shaft_lateral_margin_mm` / `shaft_clearance_tol_mm` in `machine_config.json` (Option #1):** Discussed with its fidelity trade-off (0 mm change on clear surfaces; slightly wider uncarved fillets inside deep >14 mm vertical crevices), intentionally deferred while upfront volumetric collision detection (#2 + #3) lands first.
- **Server-Sent Events (`GET /api/scans/events`):** Considered and rejected in favor of a 2 s foreground heartbeat/poll on `POST /api/auto-carve` (see Candidate tech below).

## Glossary

| Term | Means | Does NOT mean |
| :--- | :--- | :--- |
| **Auto-Carve** | Opt-in Web Studio mode (`#autoCarve`, persisted in `localStorage`) that heartbeats its state to `POST /api/auto-carve`, detects newly arrived scans, selects them, runs generation + pre-play collision check, and auto-plays until `COMPLETE`. | Always-on auto-generation on page load (the `generate-on-demand` idle-open invariant remains intact). |
| **Auto-Send** | Opt-in CarverScan iOS mode (`Settings.autoSend`, toggled on `CaptureScreen` and `SettingsView`) that saves a finished capture locally first and immediately uploads it to `POST /api/scans`. | Skipping local `CaptureStore` persistence or auto-retrying `429` rejections in the background. |
| **Carve lease** | Self-healing 10 s in-memory session record (`server_support/auto_carve.py`) refreshed every 2 s by an armed browser tab; expired tabs release automatically so a closed browser cannot deadlock future iPhone sends. | Holding `_GEN_SEMAPHORE` during playback or blocking manual uploads when Auto-Carve is OFF. |
| **Pickup reservation (`pending_pickup`)** | Short 15 s server-side lock set when `POST /api/scans` returns `201` while at least one armed studio tab is listening, closing the 0–2 s gap before the browser's next poll. | A permanent lock; expires automatically if no studio claims the scan. |
| **Precheck** | Headless worker sweep (`wax_worker.js` `precheck`) running `carveRange` across all frames without marching-tetrahedra meshing or snapshot copies, then resetting the SDF cleanly back to frame 0 before playback. | Clicking "Carve to End" (which leaves the rendered wax at the final frame). |
| **Backend volumetric SDF audit** | Vectorized NumPy 128³ volumetric replay (`toolpath/sdf_audit.py`) matching `WaxSDFCore` inside `toolpath/pipeline.py` so `SHANK_COLLISION` / `RAPID_COLLISION` fail generation with HTTP `422`. | Replacing Python's 0.25 mm `StockModel` clearance gate during roughing/finishing construction. |

## External research

No external code or third-party packages were adopted. All backend, web studio, and iOS additions use existing standard libraries (`threading`, `numpy`, browser Fetch/`localStorage`/`sendBeacon`, Apple `Foundation`/`SwiftUI`).

## Candidate tech

| Option | Decision | Reason | Date |
| :--- | :--- | :--- | :--- |
| 2 s foreground heartbeat + scan cursor on `POST /api/auto-carve` | **Adopted** | Combines lease liveness and scan-arrival polling in one small JSON request; proxy/cloudflared-safe; zero open streaming connections that hang `uvicorn` reload or Playwright shutdown; fits cleanly inside `server.py`'s 700-line budget. | 2026-12-10 |
| Server-Sent Events (`GET /api/scans/events`) | **Rejected** | Adds long-lived connection management, keepalives for `cloudflared`, and shutdown complexity for ~1 s latency difference on a 20–60 s scan+toolpath pipeline. | 2026-12-10 |
| Pure NumPy 128³ volumetric SDF audit (`toolpath/sdf_audit.py`) with 2D+1D vertical blade separation & Z-height body culling | **Adopted** | Runs in ~0.84 s on 87,810 frames using ~8 MB float32 RAM; zero Node subprocess dependency; reuses `stock_geometry` single branching point and passes `python -I` isolation. | 2026-12-10 |
| Spawning `node scripts/audit_collisions.mjs` from FastAPI | **Rejected** | Takes ~180 s in Node on container CPU and couples Python backend generation to a Node runtime. | 2026-12-10 |

## Patterns adopted

- **Lease-based distributed busy lock with `pagehide` `sendBeacon` cleanup:** Prevents browser crashes from deadlocking iPhone sends while keeping immediate release on normal tab close or `COMPLETE`.
- **Single-stock-branching-point reuse (`stock_geometry.py`):** `toolpath/sdf_audit.py` delegates stock extent and analytic signed distance to `stock_geometry` instead of reading `R_stock_mm`/`X_stock_mm`/`Y_stock_mm` directly.

## Verified facts

| Claim | Value | How verified | Date | Volatility |
| :--- | :--- | :--- | :--- | :--- |
| `server.py` size budget | `<= 700` lines (684 after model library refactor) | `scripts/safe-test.sh tests/test_module_structure.py` | 2026-12-10 | stable |
| XP footer status bar cell count | Exactly 5 `.status-cell` elements, zero emojis in HTML/CSS/JS | `scripts/safe-test.sh --node` (`tests/test_xp_ui_lint.mjs`) | 2026-12-10 | stable |
| Studio ES module graph | Acyclic across `app.js` + 11 `static/studio/*.js` modules | `scripts/safe-test.sh --node` (`tests/test_studio_modules.mjs`) | 2026-12-10 | stable |
| `CarverScanKit` platform-neutral imports | Only `{Foundation, simd, CoreVideo, AVFoundation, CoreGraphics, Security, os}` | `scripts/safe-test.sh tests/test_ios_project_files.py` + `swift test` on macOS (81/81 pass) | 2026-12-10 | stable |
| Optimized NumPy 128³ volumetric audit latency | `0.84 s` on clean 87,810-frame path; `peak_rss_mb=107` in unit/structure run | Timed benchmark + `scripts/safe-test.sh` | 2026-12-10 | decays (scales with frame count) |
| Real iPhone auto-send to Mac server | `201` upload succeeded; mid-playback `SHANK_COLLISION` observed at frame 66,676 (`sdf -0.58`) before upfront audit landed | Owner hardware test on iPhone + Mac | 2026-12-10 | stable |

## Unverified assumptions

- Live iPhone + Mac re-test with the newly added backend volumetric SDF audit (#3) and worker pre-play audit (#2) on the same steep face scan that triggered frame 66,676 `SHANK_COLLISION` (expected to fail fast with HTTP 422 during generation; low cost to verify on next hardware run).

## Superseded claims

- **Initial belief:** "The web app already automatically imports new scans." **Why wrong:** `POST /api/scans` wrote `presets/scan_*.stl` to disk, but `static/studio/api.js` only fetched `GET /api/presets` once at startup (requiring a manual page reload). **Replaced by:** Live scan cursor (`latest_scan.seq`) polled via `POST /api/auto-carve` with automatic `/api/presets` refresh and selection when Auto-Carve is armed.
- **Initial belief:** "`toolpath/sdf_audit.py` can read `R_stock_mm` / `X_stock_mm` / `Y_stock_mm` directly." **Why wrong:** `tests/test_stock_geometry.py::test_only_the_stock_modules_reference_the_dimensions` enforces `stock_geometry.py` as the sole Python branching point. **Replaced by:** Calling `stock_geometry.stock_radius_at` and `stock_geometry.stock_signed_distance`.

## Links out

- [openspec/specs/xp-studio-ui/spec.md](../../specs/xp-studio-ui/spec.md)
- [openspec/specs/volumetric-wax-viewer/spec.md](../../specs/volumetric-wax-viewer/spec.md)
- [openspec/specs/toolpath-loading-bar/spec.md](../../specs/toolpath-loading-bar/spec.md)
- [openspec/specs/stock-geometry/spec.md](../../specs/stock-geometry/spec.md)
- [openspec/changes/add-face-scan-relief-pipeline/specs/scan-upload-endpoint/spec.md](../add-face-scan-relief-pipeline/specs/scan-upload-endpoint/spec.md)
- [openspec/changes/add-ios-face-scan-app/proposal.md](../add-ios-face-scan-app/proposal.md)

## Why

Capturing a face on CarverScan and carving it in 4-DOF Wax Carver Studio previously required four manual handoffs: tapping Send on the iPhone, reloading the browser to discover the new preset, selecting it and clicking Sculpt & Simulate, and pressing Play—only to potentially discover a `SHANK_COLLISION` mid-playback tens of thousands of frames later. Autonomous Scan-to-Carve turns the phone-to-studio loop into a single opt-in hands-free workflow with busy rejection for overlapping scans and upfront volumetric collision detection before carving begins.

## What Changes

- **iPhone App (`ios/CarverScanKit`, `ios/CarverScan`):**
  - Add persisted `Settings.autoSend` (default `false`) and pure gating helper `AutoSendPolicy` (imports `Foundation` only).
  - Trigger automatic upload in `AppModel.finishCapture` *after* saving the `CSCN` bundle locally to `CaptureStore`.
  - Add a quick **Auto-send to studio** toggle on `CaptureScreen` and in `SettingsView`, plus a non-blocking, manually dismissed `AutoSendBannerView` floated over the bottom of the camera preview (green confirmation banner on `201`; amber/red rejection or error banner with **Retry Send** on `429 carve_in_progress` or failures).
  - Fix `CaptureScreen` overlapping layout by bounding the `.scaledToFill()` camera preview inside `Color.clear.overlay(...).clipped()`, switching to an `.inline` navigation title, compacting the bottom control panel with `ViewThatFits` fallbacks and full-width 50 pt buttons, and adding Xcode `#Preview` canvases.
  - Auto-persist the scan token to the iOS Keychain on every edit (`AppModel.token` `didSet` + atomic `SecItemUpdate`/`SecItemAdd` in `KeychainTokenStore.save`) with live Keychain status feedback in `SettingsView`, and polish `ResultSheet` (full-width `Done` + metrics card) and `CapturesList` (single disabled notice + VoiceOver button separation).
  - Install the full-bleed `1024×1024` opaque RGB `AppIcon.png` in `AppIcon.appiconset`, declare `ASSETCATALOG_COMPILER_APPICON_NAME: AppIcon` in `ios/project.yml`, guard it in `tests/test_ios_project_files.py`, and ignore local `media/` in `.gitignore`.
  - Map `429` with `code == "carve_in_progress"` in `ScanResponse` to `.retry` with clear studio-busy guidance.
- **FastAPI Backend (`server.py`, `server_support/auto_carve.py`, `server_support/models.py`, `server_support/scan_upload.py`):**
  - Track the latest uploaded scan cursor (`seq`, `id`, `slug`, `label`, `path`, `received_at`) and short-TTL Auto-Carve browser session leases (10 s heartbeat TTL, 15 s post-upload pickup reservation).
  - Add `POST /api/auto-carve`, expose `latest_scan` on `GET /api/presets`, and expose `scan_upload_enabled` (boolean only) on `GET /api/health`.
  - Reject `POST /api/scans` with HTTP `429` (`code: "carve_in_progress"`, `Retry-After: 5`) before reading the body whenever an armed Auto-Carve studio is busy (`pending_pickup`, `generating`, or `carving`), without touching `_GEN_SEMAPHORE` or affecting manual mode when Auto-Carve is OFF.
- **Web Studio (`static/studio/auto_carve.js` and studio shell/transport/simulation hooks):**
  - Add an opt-in **Auto-carve incoming scans** checkbox (`#autoCarve`), checkable `Simulation` menu item (`#menu-auto-carve`), and `.viewport-toolbar` status badge (`#auto-carve-badge`), persisted in `localStorage` (default OFF).
  - Snapshot the current scan watermark when armed (never re-carving old scans), heartbeat/poll every 2 s while visible, auto-refresh and select incoming scans, run generation + pre-play collision check, auto-start 3D `play()`, stop cleanly at `COMPLETE`, and immediately release the server busy lease on completion, pause, fault, or `pagehide`.
- **Upfront Volumetric Collision Audits (`toolpath/sdf_audit.py`, `toolpath/pipeline.py`, `static/wax_worker.js`, `static/wax_sdf.js`):**
  - Run a fast vectorized NumPy 128³ volumetric SDF replay matching `WaxSDFCore` inside `toolpath/pipeline.py` so `SHANK_COLLISION` and `RAPID_COLLISION` fail generation upfront with HTTP `422` and structured collision diagnostics.
  - Add headless `precheck` mode to `static/wax_worker.js` and `view.wax.precheck()` so Auto-Carve verifies all frames without meshing and resets to frame 0 before starting playback.

- **Model Library Separation & CRUD (`server_support/model_library.py`, `server.py`, `static/`, `.gitignore`):**
  - Classify models into read-only **Bundled Presets** (`category: "preset"`), mutable **Face Scans** (`scan_*`, `category: "scan"`), and mutable **Imported Models** (`import_*`, `category: "imported"`, git-ignored via `presets/import_*`).
  - Add `POST /api/models` (watertight STL/OBJ/3MF import + XY-centering/min-Z=0 normalization), `PATCH /api/models/{model_id}` (atomic sidecar `display_name` rename), and `DELETE /api/models/{model_id}` (removing user models while refusing bundled presets with `403`), plus `models_writable` on `GET /api/health` and `GET /api/presets` (`CARVER_READ_ONLY=1` / `VERCEL` read-only safety).
  - Keep the Studio `Model Source` sidebar uncluttered with a grouped `#preset-select` (`Bundled Presets`, `Face Scans`, `Imported Models`), grouped `#menu-presets`, and `File -> Model Manager...` / `Manage Models...` links; move full Model Library CRUD (Import, Rename, Delete, Refresh, and `Carve` deep links) into `/viewer.html` renamed **Model Manager** (`static/viewer_manager.js`), and remove the retired **Facial Sculpt** sliders panel (`#nose`, `#brow`, `#cheeks`, `#jaw`, `#chin`) and `#sliderNote` from the Studio sidebar.
  - Renew the 2 s `generating` heartbeat with chained `setTimeout` during generation + precheck so the 10 s server lease never expires mid-generation.

## Capabilities

### New Capabilities
- `auto-scan-carve`: Opt-in end-to-end autonomous scan-to-carve orchestration across iOS Auto-send, server carve-lease tracking and `429 carve_in_progress` rejection, and Web Studio live import → generate → play → stop-on-`COMPLETE`.
- `upfront-collision-audit`: Backend vectorized NumPy volumetric SDF audit during toolpath generation and headless pre-play worker audit so `SHANK_COLLISION` and `RAPID_COLLISION` fail fast before playback begins.
- `model-library-crud`: Three-way separation of Bundled Presets, Face Scans, and Imported Models with watertight upload/import, sidecar rename, delete, and read-only bundled/hosted protection.

### Modified Capabilities
- `xp-studio-ui`: Adds the `#autoCarve` Simulation panel toggle, `#menu-auto-carve` checkable menu option, `.viewport-toolbar` `#auto-carve-badge` pill, grouped `#preset-select` / `#menu-presets` categories, and the `Model Manager...` File-menu / `Manage Models...` sidebar link while preserving strictly 5 footer status cells and zero emojis.
- `volumetric-wax-viewer`: Adds the headless `precheck` worker command (`precheck` / `precheck_progress` / `precheck_done`) and `VolumetricWaxGrid.precheck()` promise API.
- `model-viewer-page`: Renames `/viewer.html` to **Model Manager**, adds the split-pane `#manager-pane` library separating **Bundled Presets**, **Face Scans**, and **Imported Models** with Import, Rename, Delete, Refresh, and Studio deep-link actions, and groups `#viewer-select` into `<optgroup>` sections when multiple categories exist.

## Impact

- **Backend:** New `server_support/auto_carve.py`, `server_support/model_library.py`, and `toolpath/sdf_audit.py`; edits to `server.py` (688/700 lines), `server_support/models.py`, `server_support/scan_upload.py`, `toolpath/pipeline.py`, `.gitignore`.
- **Web Studio & Model Manager:** New `static/studio/auto_carve.js` and `static/viewer_manager.js`; edits to `static/app.js`, `static/index.html`, `static/xp.css`, `static/viewer.html`, `static/viewer.js`, `static/wax_worker.js`, `static/wax_sdf.js`, `static/studio/{api,context,model_panel,shell,simulation,transport}.js`.
- **iOS:** New `ios/CarverScanKit/Sources/CarverScanKit/AutoSendPolicy.swift` and `ios/CarverScan/Assets.xcassets/AppIcon.appiconset/AppIcon.png`; edits to `Settings.swift`, `ScanResponse.swift`, `AppModel.swift`, `CaptureScreen.swift`, `CapturesList.swift`, `SettingsView.swift`, `ResultSheet.swift`, `AppIcon.appiconset/Contents.json`, `ios/project.yml`, `.gitignore`.
- **Tests:** New `tests/test_auto_carve_api.py`, `tests/test_model_library.py`, `tests/test_sdf_audit.py`, `tests/test_auto_carve.mjs`, `ios/CarverScanKit/Tests/CarverScanKitTests/AutoSendPolicyTests.swift`; updates to `tests/test_studio_modules.mjs`, `tests/test_wax_worker.mjs`, `tests/test_ios_project_files.py`, `package.json`, `ScanResponseTests.swift`.

## Automated Tests

- `scripts/safe-test.sh tests/test_model_library.py`: Verifies three-way model classification (`preset` / `scan` / `imported`), ordering, custom `display_name` sidecar reading/updating, STL/OBJ upload normalisation (`XY` centred, `min(z)=0`), watertight & extension rejection, user-model delete, `403 immutable_preset` on bundled presets, and `CARVER_READ_ONLY=1` read-only enforcement.
- `scripts/safe-test.sh tests/test_auto_carve_api.py tests/test_scan_upload.py`: Verifies `server_support/auto_carve.py` lease lifecycle, `pending_pickup` handoff window, 10 s / 15 s TTL expiry via patched `_monotonic`, `POST /api/auto-carve` validation, `GET /api/presets` `latest_scan` cursor, `GET /api/health` `scan_upload_enabled` without token leakage, `POST /api/scans` `429 carve_in_progress` body-skipping rejection, `401`-before-busy auth precedence, and unaffected manual upload mode when Auto-Carve is OFF.
- `scripts/safe-test.sh tests/test_sdf_audit.py tests/test_toolpath_pipeline.py tests/test_stock_geometry.py tests/test_module_structure.py tests/test_ios_project_files.py`: Verifies `toolpath/sdf_audit.py` catches buried-shaft `SHANK_COLLISION` and `RAPID_COLLISION` (both tip-first blade hit and side-wall shaft hit), passes top-down carved pockets and cylinder/box stocks, propagates cooperative `JobCancelled`, preserves `golden_digest` and `TestProgressWeights`, uses `stock_geometry` as the single stock-dimension branching point, keeps `server.py <= 700` lines and `python -I` isolation green, keeps `CarverScanKit` imports platform-neutral, and checks `AppIcon.appiconset/AppIcon.png` is a `1024×1024` opaque RGB PNG.
- `scripts/safe-test.sh --node`: Runs `eslint .`, `tests/test_auto_carve.mjs` (arming baseline watermark, arrival → import → generate + `precheck: true` → auto-play → `COMPLETE` lease release, fatal fault non-play, manual intervention suppression), `tests/test_wax_worker.mjs` (headless `precheck` clean and `SHANK_COLLISION` fail-fast without meshing + frame-0 reset), `tests/test_studio_modules.mjs` (acyclic ES module graph including `auto_carve.js`), `tests/test_xp_ui_lint.mjs` (5 status cells, zero emojis, `[hidden]`), and real Chromium `tests/test_browser_smoke.mjs`.
- `scripts/safe-test.sh`: Full default Python regression tier (`peak_rss_mb <= 1536`, `wall_s <= 600`).
- `cd ios/CarverScanKit && swift test` *(macOS Lane B)*: Verifies `AutoSendPolicyTests` (auto-send off, busy send, invalid host/token, approved send, `Settings.autoSend` `UserDefaults` persistence) and `ScanResponseTests` (`429 carve_in_progress` maps to `.retry` with `code == "carve_in_progress"`).
- `xcodebuild -project ios/CarverScan.xcodeproj -scheme CarverScan -destination 'generic/platform=iOS' CODE_SIGNING_ALLOWED=NO build` *(macOS Lane C)*: Compiles all SwiftUI views, `#Preview` fixtures, `KeychainTokenStore` updates, and `Assets.xcassets` including `AppIcon.png`.

## Manual Verification

- **End-to-end Autonomous Loop (iPhone + Mac Server + Browser):**
  - **WHEN** the Mac server runs with `CARVER_ALLOW_SCAN_UPLOAD=1 CARVER_SCAN_TOKEN=<secret> .venv/bin/uvicorn server:app --host 0.0.0.0 --port 8000 --workers 1`, **Auto-carve incoming scans** is checked in Web Studio (`AUTO-CARVE: LISTENING` badge visible), and **Auto-send to studio** is on in CarverScan, and the user completes a face capture
  - **THEN** CarverScan saves locally, uploads automatically (`201`), shows the non-blocking confirmation banner, and the Web Studio automatically selects the scan, runs generation + volumetric audit + worker precheck, starts 3D playback, and stops cleanly on `COMPLETE` (`AUTO-CARVE: LISTENING`).
- **Overlapping Scan Rejection (`429 carve_in_progress`):**
  - **WHEN** a second capture finishes on the iPhone while the Web Studio is still generating or playing the previous scan
  - **THEN** the server rejects the send with `429 carve_in_progress`, CarverScan keeps the capture saved locally as `.failed` and shows the amber rejection banner with **Retry Send**, and tapping **Retry Send** after the Studio reaches `COMPLETE` succeeds with `201`.
- **Model Library Separation & CRUD (Web Studio + 3D Viewer):**
  - **WHEN** a watertight `.stl`/`.obj`/`.3mf` is dropped in `#upload-zone`, or a Face Scan arrives from CarverScan
  - **THEN** Bundled Presets stay in `#preset-select`, Face Scans and Imported Models appear in their own sections under **Your Models** (and `<optgroup>`s in `/viewer.html`), inline Rename updates the label without breaking carving, Delete removes user models cleanly, and bundled presets cannot be modified or deleted.
- **Upfront Volumetric Collision Failure:**
  - **WHEN** a steep face scan causes a `SHANK_COLLISION`
  - **THEN** generation fails fast with HTTP `422` (or worker precheck halts before playback), displays the exact frame/body/SDF diagnostic immediately, skips playback, and releases Auto-Carve back to `LISTENING`.
- **iOS CaptureScreen Layout, Floating Banner, Token Persistence & AppIcon (iPhone 16 Pro / Xcode Canvas):**
  - **WHEN** a capture finishes with a portrait preview image frozen on screen and an auto-send success or error banner appears
  - **THEN** `AlignmentChip` sits below the inline `"Capture"` title, `AutoSendBannerView` floats cleanly over the bottom of the preview until manually dismissed (`×`), and `Auto-send to studio` + full-width `Start` stay completely clear of the floating tab bar.
  - **WHEN** a scan token is entered in `Settings` and the app is force-quit and relaunched without tapping any separate save button
  - **THEN** the token reloads automatically from the Keychain with `"Saved in the Keychain."` shown inline, and the Home Screen displays the new full-bleed wax-carver icon with zero white corner slivers.

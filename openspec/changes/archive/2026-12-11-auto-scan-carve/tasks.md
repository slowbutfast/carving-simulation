## 1. Test Scaffolding & Guards

- [x] 1.1 Add Python tests in `tests/test_auto_carve_api.py` covering leases, `pending_pickup`, `/api/auto-carve`, `/api/presets` `latest_scan`, `/api/health` `scan_upload_enabled`, and `429 carve_in_progress`
- [x] 1.2 Add Python tests in `tests/test_sdf_audit.py` covering `SHANK_COLLISION`, `RAPID_COLLISION`, carved pockets, box/cylinder stocks, and cooperative cancellation
- [x] 1.3 Add Node tests in `tests/test_auto_carve.mjs` and worker `precheck` tests in `tests/test_wax_worker.mjs`, and register `auto_carve.js` in `tests/test_studio_modules.mjs` and `package.json`
- [x] 1.4 Add Swift tests in `ios/CarverScanKit/Tests/CarverScanKitTests/AutoSendPolicyTests.swift` and update `ScanResponseTests.swift` for `429 carve_in_progress`

## 2. Backend Leases, Rejection Gate & Volumetric SDF Audit

- [x] 2.1 Implement isolated `server_support/auto_carve.py` (10 s session TTL, 15 s pickup reservation, `latest_scan` cursor)
- [x] 2.2 Add `AutoCarveStateRequest` in `server_support/models.py`, busy rejection and `is_configured()` in `server_support/scan_upload.py`, and route/endpoint updates in `server.py` (≤ 700 lines)
- [x] 2.3 Implement vectorized NumPy 128³ `toolpath/sdf_audit.py` delegating stock dimensions/SDF to `stock_geometry.py`, and wire into `toolpath/pipeline.py`

## 3. Web Studio Autonomous Mode & Worker Precheck

- [x] 3.1 Implement `static/studio/auto_carve.js` and wire `context.js`, `api.js`, `simulation.js`, `transport.js`, `shell.js`, and `app.js`
- [x] 3.2 Add XP Luna Auto-Carve controls (`#autoCarve`, `#menu-auto-carve`, `#auto-carve-badge`) to `static/index.html` and `static/xp.css`
- [x] 3.3 Implement headless `precheck` in `static/wax_worker.js` and `VolumetricWaxGrid.precheck()` in `static/wax_sdf.js`, wired into `simulation.js` / `auto_carve.js`

## 4. iOS CarverScan Auto-Send & Banners

- [x] 4.1 Add `Settings.autoSend`, `AutoSendPolicy.swift`, and `ScanResponse.swift` `429 carve_in_progress` handling in `CarverScanKit`
- [x] 4.2 Wire auto-send, `AutoSendBannerView`, `CaptureScreen` toggle/sending state, `SettingsView` toggle, and `ResultSheet` copy in `ios/CarverScan/`

## 5. Model Library Separation & CRUD

- [x] 5.1 Implement `server_support/model_library.py` (classification, listing, watertight STL/OBJ/3MF import, atomic sidecar rename, delete, read-only gating), `ModelRenameRequest`, `/api/models` routes and `models_writable` on `/api/presets` in `server.py` (688/700 lines), and `presets/import_*` in `.gitignore`
- [x] 5.2 Move Model Library CRUD (separated Bundled Presets, Face Scans, Imported Models, Import, inline Rename, Delete, Refresh, and Studio `Carve` deep links) into `/viewer.html` renamed **Model Manager** (`static/viewer_manager.js`), keeping Studio `Model Source` uncluttered with grouped `#preset-select`, `#menu-presets`, and `Model Manager...` / `Manage Models...` links
- [x] 5.3 Fix `auto_carve.js` generation heartbeat renewal using chained `setTimeout` and add tests in `tests/test_model_library.py`, `tests/test_auto_carve.mjs`, `tests/test_xp_ui_lint.mjs`, and `tests/test_viewer_states.mjs`
- [x] 5.4 Remove the retired `Facial Sculpt` slider panel (`#nose`, `#brow`, `#cheeks`, `#jaw`, `#chin`) and `#sliderNote` from the Studio sidebar, rename the mobile tab to `Stock`, submit `sliders: {}`, and update `tests/test_xp_ui_lint.mjs` and `tests/test_browser_smoke.mjs`

## 6. iOS UI Overlap Fixes, Token Persistence & AppIcon

- [x] 6.1 Refactor `CaptureScreen.swift` into stateless `CaptureScreenContent` with bounded `Color.clear.overlay(...).clipped()` preview, `.inline` nav title, floating manual-dismiss `AutoSendBannerView` (`44×44 pt` close button), compacted `ViewThatFits` bottom panel, full-width `50 pt` buttons, and 5 Xcode `#Preview` canvases
- [x] 6.2 Auto-persist `AppModel.token` to `KeychainTokenStore` on `didSet` with atomic `SecItemUpdate`/`SecItemAdd` in `Settings.swift`, show inline Keychain status in `SettingsView.swift`, and polish `ResultSheet.swift` and `CapturesList.swift`
- [x] 6.3 Generate full-bleed `1024×1024` opaque RGB `AppIcon.png` in `AppIcon.appiconset`, wire `Contents.json` and `ios/project.yml`, add `test_app_icon_asset_is_present_and_valid` in `tests/test_ios_project_files.py`, and ignore `media/` in `.gitignore`
- [x] 6.4 Add 5-second `ScanClient.checkHealth` (`GET /api/health`) and cancellable `ScanClient.send` (`URLError.cancelled` mapping) with unit tests in `ScanClientTests.swift`, a **Test connection** button in `SettingsView.swift`, and **Cancel** send buttons in `CaptureScreen.swift` and `CapturesList.swift`

## 7. Verification & OpenSpec Record

- [x] 7.1 Run full `scripts/safe-test.sh` (621/621), `scripts/safe-test.sh --node` (142/142), `swift test` (86/86), and `xcodebuild -project ios/CarverScan.xcodeproj -scheme CarverScan -destination 'generic/platform=iOS' CODE_SIGNING_ALLOWED=NO build` (`BUILD SUCCEEDED`) with zero failures
- [x] 7.2 Record empirical results and requirement adherence matrix in `verification.md` and pass `openspec validate auto-scan-carve --strict`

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

## 5. Verification & OpenSpec Record

- [x] 5.1 Run `scripts/safe-test.sh`, `scripts/safe-test.sh --node`, and `swift test` (macOS Lane B) with zero failures
- [x] 5.2 Record empirical results and requirement adherence matrix in `verification.md`

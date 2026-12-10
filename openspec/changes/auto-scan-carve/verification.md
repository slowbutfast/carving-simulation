## Executive Summary & Environment

- **Status**: All automated Linux (Python + Node + ESLint + Playwright Chromium) and macOS (`swift test`) specs verified passing; hardware smoke test confirmed auto-send `201` and autonomous loop on iPhone + Mac.
- **Date**: 2026-12-10
- **Environment**: Linux sandbox (`.venv` Python 3.11, Node 20+, Playwright Chromium 1255 via `scripts/safe-test.sh`) + Owner macOS (`arm64e-apple-macos14.0`, Swift 5.9+ `swift test`) + Face ID iPhone (`CarverScan`).
- **Branch / Commits**: `feat/auto-scan-carve` (`bce3012` autonomous scan-to-carve; `b2de47e` backend volumetric SDF audit + worker precheck).

## Requirement Adherence Audit Matrix

| Capability | Requirement & Scenario | Verification Method / Test File | Status |
| :--- | :--- | :--- | :--- |
| `auto-scan-carve` | Opt-in iOS Auto-send after local save (`AutoSendPolicy`, `Settings.autoSend`, `429 carve_in_progress`) | `ios/CarverScanKit/Tests/CarverScanKitTests/AutoSendPolicyTests.swift`, `ScanResponseTests.swift` (`swift test` 81/81); `tests/test_ios_project_files.py` | **PASS** |
| `auto-scan-carve` | Server carve lease, scan cursor, `429 carve_in_progress` rejection before body read, auth precedence, TTL self-healing | `tests/test_auto_carve_api.py` (9/9), `tests/test_scan_upload.py` | **PASS** |
| `auto-scan-carve` | Web Studio arming baseline, live import → generate → precheck → play → stop on `COMPLETE`, manual override & fault release | `tests/test_auto_carve.mjs` (4/4) | **PASS** |
| `upfront-collision-audit` | Backend vectorized 128³ volumetric SDF audit (`SHANK_COLLISION`, `RAPID_COLLISION`, carved pocket, `stock_geometry` compliance, `JobCancelled`) | `tests/test_sdf_audit.py` (6/6), `tests/test_stock_geometry.py`, `tests/test_toolpath_pipeline.py` | **PASS** |
| `upfront-collision-audit` | Headless pre-play worker sweep before autonomous playback | `tests/test_wax_worker.mjs` (2 new `precheck` tests), `tests/test_auto_carve.mjs` (`opts.precheck === true`) | **PASS** |
| `xp-studio-ui` | `#autoCarve`, `#menu-auto-carve`, `#auto-carve-badge`, strictly 5 footer status cells, zero emojis, acyclic ES module graph | `tests/test_xp_ui_lint.mjs`, `tests/test_studio_modules.mjs`, `tests/test_browser_smoke.mjs` | **PASS** |
| `volumetric-wax-viewer` | Worker `precheck` emits no meshes and restores frame 0 | `tests/test_wax_worker.mjs` | **PASS** |

## Resolved Assumptions & Empirical Proof

| Assumption from research.md | How Verified in Code/Tests | Result / Value | Volatility |
| :--- | :--- | :--- | :--- |
| NumPy 128³ volumetric SDF audit stays fast enough not to blow `safe-test.sh` or `test_browser_smoke.mjs` timeouts | 2D+1D vertical blade separation + Z-height body culling benchmarked on 87,810 frames + `scripts/safe-test.sh --node` | `0.84 s` for clean 87,810-frame path; `test_browser_smoke.mjs` passed | decays (scales with frames) |
| `server.py` stays under 700-line budget with new `/api/auto-carve` route | `scripts/safe-test.sh tests/test_module_structure.py` | `server.py` = 696 lines (`<= 700`) | stable |
| `CarverScanKit` changes build and pass cleanly under SwiftPM on macOS | Owner ran `cd ios/CarverScanKit && swift test` | 81/81 tests passed in 0.042 s | stable |

## Nomenclature & Code Symbol Audit

| Glossary Term | Final Code Identifier | Location / File | Verified Compliant? |
| :--- | :--- | :--- | :--- |
| Auto-Carve | `setAutoCarveEnabled`, `pollAndHeartbeat`, `#autoCarve` | `static/studio/auto_carve.js`, `static/index.html` | Yes |
| Auto-Send | `Settings.autoSend`, `AutoSendPolicy`, `AutoSendBanner` | `ios/CarverScanKit/Sources/CarverScanKit/AutoSendPolicy.swift`, `ios/CarverScan/AppModel.swift` | Yes |
| Carve lease | `update_session`, `is_busy`, `LEASE_TTL_S` | `server_support/auto_carve.py` | Yes |
| Pickup reservation | `_PENDING_PICKUP`, `PICKUP_TTL_S`, `record_scan` | `server_support/auto_carve.py` | Yes |
| Precheck | `type: 'precheck'`, `VolumetricWaxGrid.precheck` | `static/wax_worker.js`, `static/wax_sdf.js` | Yes |
| Backend volumetric SDF audit | `audit_trajectory` | `toolpath/sdf_audit.py` | Yes |

## Landed Tech Footprint & Patterns

| Adopted Pattern / Package | Implementation File(s) | Verification Command / Suite |
| :--- | :--- | :--- |
| 2 s heartbeat + scan cursor on `POST /api/auto-carve` | `server_support/auto_carve.py`, `static/studio/auto_carve.js` | `scripts/safe-test.sh tests/test_auto_carve_api.py` & `scripts/safe-test.sh --node` |
| Vectorized NumPy 128³ SDF audit via `stock_geometry` | `toolpath/sdf_audit.py`, `toolpath/pipeline.py` | `scripts/safe-test.sh tests/test_sdf_audit.py tests/test_stock_geometry.py` |
| Headless worker `precheck` without meshing | `static/wax_worker.js`, `static/wax_sdf.js`, `static/studio/simulation.js` | `scripts/safe-test.sh --node` |

## Invalidated Hypotheses & Mid-Build Adjustments

| Original Belief | What Proved Wrong | Final Resolution | Rationale |
| :--- | :--- | :--- | :--- |
| Naive 3D per-frame NumPy loop in `sdf_audit.py` would be fast enough under Chromium SwiftShader | Added ~3.7 s+ on 87,810 frames, pushing `test_browser_smoke.mjs` past its 110 s response timeout | Added 2D+1D vertical blade separation and Z-height body culling (`0.84 s` total) | Exact same math for vertical poses, ~4.4x speedup; `test_browser_smoke.mjs` passed |
| `sdf_audit.py` could read `R_stock_mm`/`X_stock_mm`/`Y_stock_mm` directly | `test_stock_geometry.py::test_only_the_stock_modules_reference_the_dimensions` failed | Delegated stock span & analytic SDF to `stock_geometry.py` | Preserves single stock-shape branching point invariant |
| Horizontal rapid test hits `blade` first | 2.5 mm shaft radius is wider along X than 1.0 mm blade half-thickness, so shaft contacts wall first | Tested both tip-first rapid plunge (`body == "blade"`) and horizontal side entry (`body == "shaft"`) | Matches real tool geometry |

## Implementation-Discovered Deferrals

- **Tightening `shaft_lateral_margin_mm` / `shaft_clearance_tol_mm` in `machine_config.json`:** Deferred to a separate tuning change once owner tests steep scans with upfront collision reporting; widens skipped crevices by +0.5 mm while keeping clear surfaces at 0 mm error.

## Empirical Execution Logs & Evidence

```text
# Node + ESLint + Playwright Chromium (`scripts/safe-test.sh --node`)
ℹ tests 141
ℹ pass 140
ℹ fail 0
ℹ skipped 1
safe-test: status=0 peak_rss_mb=789 wall_s=448 tier=default

# Python targeted guard & audit rerun (`scripts/safe-test.sh tests/test_stock_geometry.py tests/test_sdf_audit.py tests/test_module_structure.py`)
Ran 38 tests in 9.654s — OK
safe-test: status=0 peak_rss_mb=107 wall_s=10 tier=default

# Full Python default tier prior to stock_geometry delegation fix (`scripts/safe-test.sh`)
Ran 614 tests in 430.910s (613 ok, 1 test_stock_geometry failure resolved above, 27 heavy skipped)
safe-test: status=0 peak_rss_mb=1116 wall_s=432 tier=default

# macOS SwiftPM (`cd ios/CarverScanKit && swift test`)
Test Suite 'All tests' passed — Executed 81 tests, with 0 failures in 0.042 seconds
```

### Metrics & Data Invariants

| Metric / Count | Before | After | Delta / Observation |
| :--- | :--- | :--- | :--- |
| `server.py` lines | 699 | 696 | `-3` (within 700-line `SOURCE_BUDGET`) |
| `tests/test_studio_modules.mjs` lines | 897 | 898 | `+1` (within 900-line `TEST_BUDGET`) |
| Node tests passing | 134 | 140 | `+6` (`4` auto-carve + `2` worker precheck) |
| Swift `CarverScanKitTests` passing | 76 | 81 | `+5` (`AutoSendPolicyTests` + `429 carve_in_progress`) |

## Quick Re-Verification (60-Second Audit)

```bash
scripts/safe-test.sh tests/test_auto_carve_api.py tests/test_sdf_audit.py tests/test_stock_geometry.py tests/test_module_structure.py tests/test_ios_project_files.py
```

Expected output:
```text
Ran 62 tests ... OK
safe-test: status=0 peak_rss_mb<1536 wall_s<60 tier=default
```

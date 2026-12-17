## ADDED Requirements

### Requirement: Opt-in iOS Auto-send after local save
`CarverScanKit` SHALL persist `Settings.autoSend` in `UserDefaults` (default `false`) and expose `AutoSendPolicy.evaluate(autoSend:host:token:isSending:)` importing `Foundation` only. In `AppModel.finishCapture`, the capture SHALL always be written to `CaptureStore` before any network request; only if `AutoSendPolicy` returns `.send` SHALL the app upload it immediately.

#### Scenario: Auto-send off keeps manual workflow
- **WHEN** `Settings.autoSend` is `false` and a capture completes
- **THEN** the capture is saved locally as `.notSent` and no upload request is started

#### Scenario: Auto-send on saves locally then uploads and shows non-blocking banner
- **WHEN** `Settings.autoSend` is `true`, host and token are valid, no other send is running, and `POST /api/scans` returns `201`
- **THEN** the capture is marked `.sent` and `CaptureScreen` shows a non-blocking confirmation banner without presenting a modal `ResultSheet`

#### Scenario: Auto-send rejected while studio is busy preserves capture and offers Retry
- **WHEN** an auto-send receives `HTTP 429` with `{"code":"carve_in_progress"}`
- **THEN** `ScanResponse` maps it to `.retry` with `code == "carve_in_progress"`, the capture remains saved locally as `.failed`, and `CaptureScreen` displays a floating rejection banner over the preview bottom with a Retry Send button and manual dismiss control without shifting the bottom panel or Start button

### Requirement: Non-overlapping iOS CaptureScreen layout, automatic Keychain token persistence, and full-bleed AppIcon
`CaptureScreen` SHALL bound its `.scaledToFill()` camera preview inside a zero-intrinsic-size container (`Color.clear.overlay(...).clipped()`) with `.layoutPriority(1)` on the bottom control panel and float `AutoSendBannerView` over the preview bottom so `AlignmentChip` stays below the navigation bar and `Auto-send` / full-width `Start` stay above the bottom tab bar across capture completion and banner display. `AppModel.token` SHALL automatically persist edits to `KeychainTokenStore` (using atomic `SecItemUpdate`/`SecItemAdd`, deleting on empty) so the scan token survives app reloads without a manual save button, while never writing the token to `UserDefaults` or logs. `AppIcon.appiconset` SHALL ship a `1024×1024` opaque RGB full-bleed PNG icon referenced by `Contents.json` and `ios/project.yml`.

#### Scenario: Completed scan with banner keeps Start accessible above the tab bar
- **WHEN** a capture completes with a portrait camera preview frozen on screen and an `AutoSendBannerView` (success, rejected, or failure) appears
- **THEN** the banner floats over the bottom of the camera preview, `AlignmentChip` stays pinned inside the preview below the inline `"Capture"` title, and both the `Auto-send to studio` toggle and full-width `Start` button remain completely clear of the bottom tab bar until the banner is manually dismissed or a new capture starts

#### Scenario: Scan token persists automatically across app relaunches
- **WHEN** the user enters or pastes a scan token in `SettingsView` and terminates/reloads the app without tapping a separate save button
- **THEN** `AppModel` writes the token immediately via `KeychainTokenStore.save`, shows inline `"Saved in the Keychain."` status, and reloads the same token from the Keychain on the next app launch

### Requirement: Server carve lease, scan cursor, and 429 busy rejection
`server_support/auto_carve.py` (isolated stdlib-only module) SHALL maintain a monotonic `latest_scan` cursor (`seq`, `id`, `slug`, `label`, `path`, `received_at`) and per-tab Auto-Carve leases (`LEASE_TTL_S = 10.0`, `PICKUP_TTL_S = 15.0`). `server.py` SHALL expose `POST /api/auto-carve`, add `latest_scan` to `GET /api/presets`, and add boolean `scan_upload_enabled` (never leaking the token) to `GET /api/health`. While an armed studio is in `pending_pickup`, `generating`, or `carving`, `POST /api/scans` SHALL reject uploads after auth and `Content-Length` checks (and before reading the body or acquiring `_SCAN_LOCK`) with `HTTP 429`, `code: "carve_in_progress"`, and `Retry-After: 5`.

#### Scenario: Second phone scan rejected while autonomous carve is running
- **WHEN** an armed studio is in `pending_pickup`, `generating`, or `carving` and an authenticated `POST /api/scans` arrives
- **THEN** the server returns `429` with `code: "carve_in_progress"` and `Retry-After: 5` without consuming the request body stream

#### Scenario: Auth precedence and unaffected manual mode
- **WHEN** an armed studio is busy and a request arrives with a wrong `X-Scan-Token`
- **THEN** the server returns `401` before the busy check; and when Auto-Carve is OFF in all tabs, `POST /api/scans` is never blocked by `auto_carve.is_busy()`

#### Scenario: Expired browser lease self-heals
- **WHEN** an armed browser tab stops heartbeating for more than `LEASE_TTL_S` (10 s)
- **THEN** `auto_carve.is_busy()` returns `(False, None)` and subsequent phone uploads are accepted

### Requirement: Opt-in Web Studio autonomous watch, import, generate, play, and stop at COMPLETE
`static/studio/auto_carve.js` SHALL default Auto-Carve to OFF, persist the toggle in `localStorage`, snapshot the baseline `latest_scan.seq` on arming so pre-existing scans are never re-carved, and heartbeat/poll `POST /api/auto-carve` every 2 s while visible (plus `pagehide` `sendBeacon` release). When a newer `latest_scan.seq` arrives while listening, the studio SHALL immediately claim `generating`, refresh and select the new preset, clear custom preview, run `sculptAndSimulate({ autoPlay: true, precheck: true, presetId })`, start 3D playback only if clean and uninterrupted, stop at the finished model (`COMPLETE`), and immediately transition back to `listening` on `COMPLETE`, `Pause`, or any fault.

#### Scenario: Arming never re-carves an older scan
- **WHEN** Auto-Carve is turned ON while `latest_scan.seq` is already `5`
- **THEN** the studio snapshots `5` as the watermark and starts zero generations until `seq > 5`

#### Scenario: New scan runs end-to-end and stops on COMPLETE
- **WHEN** `latest_scan.seq` advances while the studio is `listening`
- **THEN** the studio posts `generating`, refreshes presets, selects the new scan, generates and prechecks, posts `carving` and plays, and upon reaching `COMPLETE` stays at the final frame and posts `listening`

#### Scenario: Manual override or fault suppresses auto-play and releases lease
- **WHEN** generation faults, precheck detects a collision, or the user manually changes preset/uploads a file during generation
- **THEN** playback does not auto-start and the studio immediately posts `listening`

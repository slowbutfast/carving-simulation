## Automated Tests

Tests run in three lanes, because no single machine here can run all of them. **Lane A** runs in this Linux sandbox (Python only). **Lane B** runs on the owner's Mac with Xcode installed, with no phone and no Simulator. **Lane C** also needs only the Mac but compiles the app target. Anything needing the camera is in Manual Verification.

Every Lane A run goes through `scripts/safe-test.sh` (never raw `unittest`, never backgrounded). Swift cannot be built here, so **Lane B and C results can only be produced by the owner**, and the verification record must say which lane produced each result.

### Lane A: Linux sandbox, `scripts/safe-test.sh`

- `scripts/safe-test.sh tests/test_ios_writer_vector.py`: the wire format, pinned from the Python side.
  - `read_bundle(ios_writer_vector.bin)` succeeds and returns exactly the inputs recorded in `ios_writer_vector.json`: metadata (including `depth_mirrored`), four face vertices, two frames of 16x16, dtypes float32 then float16, both pose matrices per frame, intrinsics at the stated reference size, and depth samples equal to `0.25 + i/256`.
  - Regenerating the vector with `scripts/make_ios_writer_vector.py` reproduces the checked-in bytes and the JSON (drift fails the test).
  - Column-major order is real: the translation of each pose lands in floats 12-14 of its sixteen, and the intrinsics row-major order puts `cx` at index 2 and `cy` at index 5.
  - The metadata bytes are compact, key-sorted JSON with no escaped slash and raw UTF-8 for a non-ASCII `subject` (the vector uses `Zoë` and a `/`-bearing `device` string to make the Swift encoder prove both).
  - Mutating one byte in the vector's depth payload fails `read_bundle` with `crc_mismatch` (so the vector is a real CRC test for the Swift side).
  - `depth_mirrored` true and false produce vectors that differ only in metadata, `meta_len` and CRC.
- `scripts/safe-test.sh tests/test_ios_project_files.py`: text-level checks of `ios/`, no Swift needed.
  - Every `import` line in `ios/CarverScanKit/Sources` is one of Foundation, simd, CoreVideo, AVFoundation, CoreGraphics, Security, os; none is ARKit, UIKit, SwiftUI or a third-party module.
  - `Package.swift` lists no dependencies and declares `.iOS(.v17)` and `.macOS(.v14)`; `project.yml` references exactly one package, the local Kit path.
  - The app plist source has exactly `NSCameraUsageDescription` and `NSLocalNetworkUsageDescription` as usage keys, `NSAllowsLocalNetworking` true, no `NSAllowsArbitraryLoads`, `UIRequiredDeviceCapabilities` with `front-facing-camera` and `arkit`, and portrait only.
  - No `DEVELOPMENT_TEAM` value, `.mobileprovision` or `.p12` anywhere under `ios/`.
  - `.gitignore` ignores `ios/CarverScan.xcodeproj`, `ios/CarverScanKit/.build`, `xcuserdata/`, `DerivedData/` (checked with the same `git check-ignore` approach as the scan-preset test).
  - `ios/README.md` contains `Developer Mode`, `xcodegen`, `Personal Team`, `7 days`, `Simulator`, `CARVER_ALLOW_SCAN_UPLOAD`, `CARVER_SCAN_TOKEN`.
  - The Swift sources contain no token-like logging: no `print(` or `NSLog(` call whose arguments mention `token` (a crude guard, not a proof).
- `scripts/safe-test.sh tests/test_module_structure.py`: still green; no Swift file is counted by its size budget and no new Python module is added beyond the two test files and one script.
- `scripts/safe-test.sh` (default tier, once before the PR): all green with `peak_rss_mb <= 1536` and `wall_s <= 600`; the new tests add seconds, not minutes.
- `scripts/safe-test.sh --node`: unchanged; run once to prove no regression.

### Lane B: owner's Mac, `swift test` (no phone, no Simulator)

Run in `ios/CarverScanKit`: `swift test`. Every **[Kit]** scenario in the four iOS specs maps to one test.

- `CRC32Tests`: `123456789` gives `0xCBF43926`; empty input; incremental updates equal one-shot.
- `CaptureBundleWriterTests`: container order; intrinsics transposed from `simd_float3x3`; pose matrices column-major; both dtypes; metadata determinism, optional keys omitted, Unicode subject, consent refused; every limit refused with a typed error naming the frame (frame count, dimensions, reference size, skew, non-orthonormal pose, oversized metadata, size cap); streaming equals in-memory; failed write leaves no file; the `depth_mirrored` flag changes only metadata, `meta_len` and CRC.
- `ContractVectorTests`: rebuild the inputs from `tests/fixtures/ios_writer_vector.json` and assert byte equality with `ios_writer_vector.bin`. This is the Swift half of the parity pair.
- `FrameGateTests`: admitted frontal frame; `tooFar`, `tooClose`, `turnedAway`; `notTracked`, `noDepth`, `noCalibration` in that order; constants named and exposed.
- `DepthAgreementTests`: synthetic depth rendered from the same vertices agrees (at least 0.99); an off-centre face distinguishes a flipped map (below 0.4 against at least 0.99); vertices outside the image score zero.
- `AlignmentCheckTests`: aligned, probably mirrored, inconclusive (centred face), no depth; the check never mutates settings or the bundle.
- `CaptureCollectorTests`: de-duplication on depth timestamp (90 candidates, 30 distinct, exactly 30 held); finish at 30; timeout with 15 finishes with 15; timeout with 8 fails and names the dominant reason; calibration missing for 3 s aborts; no frames kept on failure.
- `FramePlanTests`: 640x480 x 30 is float32 x 30; 1024x1024 x 30 is float16 x 24; nothing-fits fails with a budget error; never fewer than 12.
- `DepthMapTests`: a `CVPixelBuffer` with padded `bytesPerRow` yields the logical rows; NaN, 0 and -1 survive; Float32 conversion path is exercised on a synthetic buffer (the real `AVDepthData` conversion is Manual).
- `HostURLTests`: accepted and rejected forms, trailing slash and path stripped, specific messages.
- `ScanClientTests` (with a `URLProtocol` stub, no real network): request is a POST to `<host>/api/scans` with `application/octet-stream`, `X-Scan-Token` and the file's bytes; exactly one request on a 429; the 180 s timeout is set.
- `ScanResponseTests`: 201 success with metrics; 401, 404, 503, 413, 429 with `Retry-After`; 422 for `crc_mismatch`, `coverage_low` (value and threshold in the text), `relief_flat`, `consent_required`; 500; unknown status 418 with a non-JSON body; the token `s3cret-token` never appears in any message; `URLError` mapping for `cannotFindHost`, `cannotConnectToHost`, `timedOut`, `notConnectedToInternet` (mentions Local Network), `appTransportSecurityRequiresSecureConnection`, and an unknown code.
- `CaptureStoreTests`: file-name sanitising (`Very Happy!` becomes `very-happy`), empty expression becomes `capture`, newest-first listing, delete, a failed send leaves the file and marks it not sent.
- `CaptureReadinessTests`: `canStart` false when consent is off, permission denied, or the device unsupported, with the reason returned.
- `ShareItemTests`: the share item points at the saved file URL and leaves its bytes unchanged.

### Lane C: owner's Mac, compile the app target

- `cd ios && xcodegen && xcodebuild -project CarverScan.xcodeproj -scheme CarverScan -destination 'generic/platform=iOS' CODE_SIGNING_ALLOWED=NO build`: the app target, including the ARKit session driver and SwiftUI views, compiles with no device attached and no signing. This catches API mistakes in code that no unit test reaches.
- Optional: `xcodebuild test -scheme CarverScanKit -destination 'platform=iOS Simulator,name=<any iPhone>'` as a second proof that the Kit does not depend on macOS-only APIs.

## Manual Verification

All of these need the Face ID iPhone and the Mac. Record each result, with the printed numbers, in `verification.md`.

- **First install**:
  - **WHEN** the owner follows `ios/README.md` (install Xcode and XcodeGen, `xcodegen`, open the project, choose the Personal Team, plug in the phone, enable Developer Mode, run, trust the certificate)
  - **THEN** the app launches on the phone with three tabs and no crash; any signing or bundle-id error is written down and fixed in `project.yml`.

- **Hardware facts** (settles the unverified assumptions):
  - **WHEN** the Diagnostics screen is opened during a live capture
  - **THEN** it shows the depth map size, the calibration reference dimensions, whether calibration is present, `isDepthDataFiltered`, and the depth frame rate over 60 frames; these are copied into `verification.md` and `research.md`.

- **Gate behaviour**:
  - **WHEN** the phone is held at about 80 cm, then at 35 cm, then turned 40 degrees away
  - **THEN** the status line shows "Too far", then "Hold steady", then "Turn toward the camera", and the counter only advances in the second case.

- **Alignment check, off centre**:
  - **WHEN** the face is held in the left third of the preview, then the right third
  - **THEN** the chip shows "Depth matches" in both positions, or "Probably mirrored" in both; if it shows "Probably mirrored", the "Depth is mirrored" setting is turned on and the check now reads "Depth matches".

- **Sticker test** (the acceptance test for orientation, from `ios-writer-contract.md`):
  - **WHEN** a small sticker is placed on the subject's left cheek, a capture is taken and sent (or AirDropped and imported with `scripts/scan_to_preset.py`), and the STL is opened
  - **THEN** the sticker lies on the +X side of the preset (the viewer's right looking at the face from +Z), the nose is the highest point near x = 0, and the forehead is at +Y; if not, the mirror setting is corrected and the capture repeated.

- **Send over the LAN, raw IP**:
  - **WHEN** the Mac server runs with `CARVER_ALLOW_SCAN_UPLOAD=1 CARVER_SCAN_TOKEN=<token>`, the phone's host is `http://<mac-ip>:8000`, and Send is pressed
  - **THEN** iOS shows the local-network prompt once, the result sheet reports success with the preset id and metrics, and the scan appears in the studio's preset list after a reload.

- **Send over the LAN, `.local` name**:
  - **WHEN** the host is `http://<mac-name>.local:8000`
  - **THEN** the send succeeds, or fails with a message that names ATS or the local network; the outcome decides whether `NSAllowsLocalNetworking` was required and is recorded.

- **Server refusals**:
  - **WHEN** the token is wrong, then the server is restarted without the flag, then without a token
  - **THEN** the app shows "token rejected", then the message naming `CARVER_ALLOW_SCAN_UPLOAD=1`, then the message naming `CARVER_SCAN_TOKEN`; the capture stays saved each time.

- **Quality failure**:
  - **WHEN** a capture is taken with the face half out of frame and sent
  - **THEN** the app shows the server's quality message with the measured value and threshold, and advice to move closer and hold still.

- **Offline path**:
  - **WHEN** the phone is in airplane mode, a capture is shared by AirDrop to the Mac, and `scripts/scan_to_preset.py <file>` is run
  - **THEN** the CLI exits 0 and writes a scan preset.

- **Privacy and data handling**:
  - **WHEN** the app is reviewed in iOS Settings and in Files
  - **THEN** it requests only Camera and Local Network; captures sit under the app's Documents; deleting one removes the file; the token is not present in any file the app wrote.

- **Consent gate**:
  - **WHEN** the consent toggle is off
  - **THEN** Start is disabled with the reason shown beneath it.

- **Accessibility and appearance**:
  - **WHEN** the app is run with VoiceOver, at the largest Dynamic Type size, and in dark mode
  - **THEN** every control is reachable and labelled, nothing truncates, and text stays legible in both appearances.

- **Expression capture**:
  - **WHEN** neutral, smile and frown captures are sent and the resulting presets are opened in the studio
  - **THEN** each shows the expected relief; this is a judgement and is recorded with screenshots, not asserted.

- **Weekly signing**:
  - **WHEN** seven days pass on a free profile
  - **THEN** the app stops launching until rebuilt from Xcode; the README step for that is confirmed to work.

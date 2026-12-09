## 1. Test Scaffolding (TDD)

Tag legend, read before ticking anything: **[Linux]** can be done and verified in the sandbox (Python only; every run through `scripts/safe-test.sh`). **[Mac]** needs the owner's Mac with Xcode and cannot be run here. **[Device]** needs the Face ID iPhone. An agent in this sandbox MUST NOT tick a [Mac] or [Device] task: it can write the code or test, but the box is ticked only after the owner has run it and its output is recorded in `verification.md`. There is no Swift toolchain in the sandbox, so Swift written here is uncompiled until the owner builds it.

- [ ] 1.1 [Linux] Write failing `tests/test_ios_writer_vector.py` for the contract vector: `read_bundle` parses `tests/fixtures/ios_writer_vector.bin` into exactly the inputs in `ios_writer_vector.json`, regeneration reproduces the checked-in bytes, matrices are column-major and intrinsics row-major in the stored bytes, metadata is compact key-sorted UTF-8 with an unescaped slash and a non-ASCII subject, a flipped payload byte gives `crc_mismatch`, and `depth_mirrored` true/false differ only in metadata, `meta_len` and CRC
- [ ] 1.2 [Linux] Write failing `tests/test_ios_project_files.py` for the text-level checks of `ios/`: Kit imports, empty dependency lists, plist keys, deployment targets, no signing secrets, `.gitignore` entries, README step words, and no `print(`/`NSLog(` that mentions a token
- [ ] 1.3 [Linux] Write the Kit XCTest files as scaffolds against the API names in the specs (`CRC32Tests`, `CaptureBundleWriterTests`, `ContractVectorTests`, `FrameGateTests`, `DepthAgreementTests`, `AlignmentCheckTests`, `CaptureCollectorTests`, `FramePlanTests`, `DepthMapTests`, `DiagnosticsSnapshotTests`, `HostURLTests`, `ScanClientTests`, `ScanResponseTests`, `CaptureStoreTests`, `CaptureReadinessTests`, `ShareItemTests`); one test per [Kit] scenario, named after it
- [ ] 1.4 [Linux] Run the two new Python test files and confirm they fail for the intended reason (missing vector files and missing `ios/` tree), not a scaffolding typo
- [ ] 1.5 [Mac] After group 4 exists, run `swift test` once in `ios/CarverScanKit` and confirm every scaffolded test either compiles and fails for the intended reason or is fixed; this is the only point where the scaffolds are first compiled

## 2. Contract vector (Python side)

- [ ] 2.1 [Linux] Write `scripts/make_ios_writer_vector.py`: builds the tiny bundle from fixed inputs (two 16x16 frames, one float32 and one float16; four face vertices; fixed intrinsics at a stated reference size; two distinct, valid pose matrices per frame; depth `0.25 + i/256`; metadata with `subject` `Zoë`, a device string containing `/`, `consent` true, `depth_mirrored` false, a pinned `captured_at`), writing it with an independent encoder written from the spec (not by importing `scan_bundle`), plus the JSON describing every input
- [ ] 2.2 [Linux] Generate and commit `tests/fixtures/ios_writer_vector.bin` and `tests/fixtures/ios_writer_vector.json`; confirm `scan_bundle.read_bundle` accepts the `.bin`
- [ ] 2.3 [Linux] Confirm `tests/test_ios_writer_vector.py` is green through `scripts/safe-test.sh`

## 3. Project skeleton

- [ ] 3.1 [Linux] Create `ios/CarverScanKit/Package.swift` (swift-tools-version 5.9, platforms `.iOS(.v17)` and `.macOS(.v14)`, no dependencies, library target and test target) and empty `Sources/CarverScanKit/` and `Tests/CarverScanKitTests/`
- [ ] 3.2 [Linux] Create `ios/project.yml` (XcodeGen): one iOS app target `CarverScan`, local package reference to `CarverScanKit`, iOS 17.0, iPhone only, portrait, automatic signing with no team ID, the bundle identifier set in one place with a comment about changing it if taken, Swift 5 language mode
- [ ] 3.3 [Linux] Create the app plist source with exactly the keys in `specs/ios-app-project/spec.md` (camera and local-network descriptions in plain language, `NSAllowsLocalNetworking`, required device capabilities, portrait only) and the asset-catalog colour set with the `design.md` light and dark tokens
- [ ] 3.4 [Linux] Add the `.gitignore` entries for the generated Xcode project, `xcuserdata/`, `DerivedData/`, `.build/` and `*.xcuserstate`
- [ ] 3.5 [Linux] Write `ios/README.md`: the ordered first-run steps, free-signing and Simulator notes, the two server environment variables, the plain-HTTP warning, the first-capture checks, and the offline AirDrop path
- [ ] 3.6 [Linux] Confirm `tests/test_ios_project_files.py` is green through `scripts/safe-test.sh`

## 4. CarverScanKit: capture and bundle logic

- [ ] 4.1 [Linux] Implement `CRC32` (table-driven, incremental) with no external dependency
- [ ] 4.2 [Linux] Implement the value types `CandidateFrame`, `FaceGeometrySnapshot`, `CaptureMetadata`, the typed error enums, and little-endian append helpers
- [ ] 4.3 [Linux] Implement `CaptureBundleWriter`: container order, frame record layout, `simd_float3x3` to row-major intrinsics, column-major poses, float32 and float16 payloads, deterministic compact metadata (sorted keys, unescaped slashes, raw UTF-8, optional keys omitted), every Python-reader limit validated before any write, consent refusal
- [ ] 4.4 [Linux] Implement the streaming `write(to:)` with a running CRC, a temporary-file-then-move so a failure leaves nothing, complete file protection and backup exclusion, plus the in-memory `data()` used by tests
- [ ] 4.5 [Linux] Implement the geometry helpers: effective intrinsics (`width/ref_width`, `height/ref_height`), face-to-camera transform, camera-space vertex depth, face angle to the camera
- [ ] 4.6 [Linux] Implement `DepthAgreement.measure` (as-is and mirrored) and `AlignmentCheck` with the four states and the 0.15 margin
- [ ] 4.7 [Linux] Implement `FrameGate.evaluate` with its named, documented constants (0.25-0.60 m, 20 degrees, 0.60 agreement, 25 mm) and reasons checked in the stated order
- [ ] 4.8 [Linux] Implement `CaptureCollector`: depth-timestamp de-duplication, the 30-frame target, the 20 s window with the 12-frame minimum, the 3 s calibration abort, and the dominant-rejection-reason report
- [ ] 4.9 [Linux] Implement `FramePlan.make` (float32, then float16, then fewer frames, never below 12, 48 MiB budget)
- [ ] 4.10 [Linux] Implement depth-map extraction from a `CVPixelBuffer` honouring `bytesPerRow`, passing invalid samples through, and the Float32 conversion helper that wraps `AVDepthData`
- [ ] 4.11 [Linux] Implement `DiagnosticsSnapshot` and `CaptureReadiness.canStart(consent:permission:supported:)`
- [ ] 4.12 [Mac] Run `swift test` in `ios/CarverScanKit` and get the group 1-4 tests green; paste compiler errors back for a fix-up round until it passes

## 5. CarverScanKit: storage and delivery

- [ ] 5.1 [Linux] Implement `Settings` (observable store over `UserDefaults`) and a `TokenStore` protocol with a Keychain implementation (`WhenUnlockedThisDeviceOnly`) and an in-memory fake for tests
- [ ] 5.2 [Linux] Implement `HostURL.parse` with the accepted and rejected forms and their messages
- [ ] 5.3 [Linux] Implement `CaptureStore`: `Documents/Captures/` naming and sanitising, listing newest first, delete, send state, protection and backup flags
- [ ] 5.4 [Linux] Implement `ScanClient` (`URLSession` `uploadTask(with:fromFile:)`, POST to `<host>/api/scans`, `application/octet-stream`, `X-Scan-Token`, 180 s timeout, no retry) behind an injectable session so tests use a `URLProtocol` stub
- [ ] 5.5 [Linux] Implement `ScanResponse.interpret(status:body:headers:)` and `interpret(error:)` with every mapping in `specs/ios-scan-delivery/spec.md`, and the guarantee that no message contains the token
- [ ] 5.6 [Linux] Implement the share item for a saved capture
- [ ] 5.7 [Mac] Run `swift test` again and get every [Kit] scenario green

## 6. App target

- [ ] 6.1 [Linux] Implement the `ARSession` driver: `ARFaceTrackingConfiguration` with an `isSupported` check, a delegate that copies each frame into a `CandidateFrame` (depth converted to Float32, both poses, intrinsics and reference dimensions from the calibration data, face vertices, depth timestamp, tracked flag) and never retains the `ARFrame`
- [ ] 6.2 [Linux] Implement the preview renderer from `capturedImage` through `CIImage` to a throttled SwiftUI `Image`, selfie-style, with no effect on any bundle value
- [ ] 6.3 [Linux] Implement the capture screen (status line, counter, progress, Start and Cancel, alignment chip) and wire it to the collector, `FramePlan` and the writer
- [ ] 6.4 [Linux] Implement the captures list (send, share, delete with confirmation, send state) and the result sheet with haptics
- [ ] 6.5 [Linux] Implement the settings form (host, token, subject, expression, consent, mirror) and the Diagnostics screen, with inline validation and no secret shown by default
- [ ] 6.6 [Linux] Add accessibility labels, custom actions, Dynamic Type reflow and Reduce Motion handling per `design.md`
- [ ] 6.7 [Mac] Run the Lane C command from `tests.md` (`xcodegen` then `xcodebuild ... CODE_SIGNING_ALLOWED=NO build`) and get the app target compiling; paste compiler errors back for a fix-up round until it builds

## 7. Documentation

- [ ] 7.1 [Linux] Add a short "iPhone app" pointer to the root `README.md` (what it is, where `ios/README.md` is, the two server variables)
- [ ] 7.2 [Linux] Update `openspec/changes/add-face-scan-relief-pipeline/ios-writer-contract.md` with a pointer to this change and to the vector, without changing its contract text

## 8. Verification & Empirical Audit

- [ ] 8.1 [Linux] Run `scripts/safe-test.sh tests/test_ios_writer_vector.py tests/test_ios_project_files.py tests/test_module_structure.py`, then the default tier once and `scripts/safe-test.sh --node` once; confirm all green with `peak_rss_mb <= 1536` and `wall_s <= 600`
- [ ] 8.2 [Mac] Run Lane B and Lane C from `tests.md` and keep the verbatim output (`swift test`, the `xcodebuild` build, and optionally the Simulator test run)
- [ ] 8.3 [Device] Run the Manual Verification steps in `tests.md` on the phone: install, hardware facts from the Diagnostics screen, gate behaviour, alignment check, **the sticker test**, LAN send by raw IP and by `.local` name, server refusals, quality failure, the offline AirDrop path, consent gate, privacy review, accessibility, expressions; record each result and the printed numbers
- [ ] 8.4 [Linux] Populate `verification.md` with the Requirement Adherence Audit Matrix (every scenario in the four iOS specs mapped to its lane, test or manual step, and result), marking each result as produced in this sandbox, by the owner on the Mac, or on the device; the resolved and still-open items from `research.md` (the unverified-assumptions table, each now checked or carried forward); the first-device facts from task 8.3; and the verbatim logs

# Verification: add-ios-face-scan-app

## 1. Executive Summary & Environment

**Result (updated after the owner's Mac and device runs; see section 11): every [Linux] task is complete and Lane A passes in this sandbox. The Swift Kit has since been compiled and tested on the owner's Mac (76/76, reported) and the app has run on a real iPhone. Tasks 8.2 and 8.3 stay open: the verbatim logs and the full manual checklist (sticker test, Diagnostics numbers, send variants) have not been recorded. The "written, not compiled" labels in sections 3 to 6 describe the state at the time of the implementation run and are superseded by section 11.**

| | |
| :--- | :--- |
| Branch | `worktree-add-ios-face-scan-app` (dedicated worktree, stacked on `feat/add-face-scan-relief-pipeline` at `61989f8`; no push, no PR) |
| Date | 2026-12-09 |
| Environment | Linux aarch64 container; no `swift`, `swiftc`, `xcodebuild` or `xcodegen` (`command -v` returned nothing) |
| Runner | `scripts/safe-test.sh` for every Python run (never raw `unittest`, never backgrounded) |
| Produced here | Lane A: the Python contract-vector test, the text-level `ios/` guards, `tests/test_module_structure.py`, the default tier and the node lane |
| Pending owner (Mac) | Lane B (`swift test` in `ios/CarverScanKit`) and Lane C (`xcodegen` + `xcodebuild`) |
| Pending owner (device) | every manual step in `tests.md`, including the sticker test |

Expected end state for this run: all [Linux] boxes ticked, all [Mac]/[Device] boxes left open with a waiting-on-owner note. That is the state in `tasks.md`.

## 2. Requirement Adherence Audit Matrix

Result vocabulary: **pass (sandbox)** means the check ran green here; **written, not compiled** means the Swift test exists and maps to the scenario but has not been through a compiler; **pending owner (Mac)** and **pending owner (device)** are untouched by design.

### 2.1 `ios-app-project`

| Requirement / Scenario | Lane and evidence | Result |
| :--- | :--- | :--- |
| Repository layout / Kit imports stay platform-neutral | Lane A, `tests/test_ios_project_files.py` `KitImportsTest.test_kit_imports_stay_platform_neutral`; allow-list plus `test_kit_has_no_app_only_framework` | pass (sandbox) |
| Repository layout / Kit builds without a phone | Lane B, `swift test` in `ios/CarverScanKit` (`tests.md` Lane B) | pending owner (Mac) |
| No third-party dependencies / Manifest is empty of dependencies | Lane A, `ManifestTest.test_package_manifest_has_no_external_dependencies`, `ManifestTest.test_project_yml_references_only_the_local_kit` | pass (sandbox) |
| Info.plist and capabilities / Plist content | Lane A, `PlistTest.test_usage_descriptions_are_exactly_camera_and_local_network`, `PlistTest.test_transport_security_allows_only_local_networking`, `PlistTest.test_required_capabilities_and_portrait_only`, `PlistTest.test_no_other_privacy_permission_is_requested` | pass (sandbox) |
| Deployment target and signing / Nothing secret in the project files | Lane A, `ManifestTest.test_no_team_id_or_signing_secret_is_committed`; XcodeGen output itself is untested | pass (sandbox, text-level only) |
| Generated and local files are ignored / Build products are not committed | Lane A, `GitignoreTest.test_build_products_are_ignored` (via `git check-ignore`, same approach as `tests/test_scan_upload.py`) | pass (sandbox) |
| First-run instructions / README names every step | Lane A, `ReadmeTest.test_readme_names_every_step_word`, `ReadmeTest.test_readme_warns_about_plain_http_and_the_manual_fallback` | pass (sandbox) |
| First-device verification gate / Sticker test passes **[Device]** | Manual: `tests.md` "Sticker test"; the bundle orientation is only settled on the phone | pending owner (device) |
| Mac-side parity test stays in default tier / Default tier covers the vector | Lane A, `tests/test_ios_writer_vector.py` in the default tier; run log in section 5 | pass (sandbox) |

### 2.2 `ios-capture-bundle-writer`

All rows are **[Kit]** except the Python-reader rows.

| Requirement / Scenario | Lane and evidence | Result |
| :--- | :--- | :--- |
| Byte-exact container / CRC known answer | Lane B, `CRC32Tests.testKnownAnswerFor123456789`, `testEmptyInputIsZero`, `testIncrementalUpdatesEqualOneShot` | written, not compiled |
| Byte-exact container / Trailer covers everything | Lane B, `CaptureBundleWriterTests.testContainerOrderAndTrailerCoversEverything` | written, not compiled |
| Frame record / Intrinsics transposed from simd storage | Lane B, `CaptureBundleWriterTests.testIntrinsicsAreTransposedFromSimdStorage`; Lane A independently checks the wire bytes in `test_intrinsics_are_row_major_with_cx_and_cy_at_the_python_indices` | written, not compiled; pass (sandbox) for the vector bytes |
| Frame record / Pose matrices are column-major | Lane B, `CaptureBundleWriterTests.testPoseMatricesAreColumnMajor`; Lane A `test_poses_are_column_major_with_translation_in_floats_12_to_14` | written, not compiled; pass (sandbox) for the vector bytes |
| Frame record / Both dtypes | Lane B, `CaptureBundleWriterTests.testBothDtypesWriteTheirSizesAndBytes` | written, not compiled |
| Metadata / Deterministic metadata bytes | Lane B, `CaptureBundleWriterTests.testMetadataIsDeterministicCompactAndUtf8`; Lane A `test_metadata_is_compact_key_sorted_utf8_with_an_unescaped_slash` | written, not compiled; pass (sandbox) for the vector bytes |
| Metadata / Consent refused | Lane B, `CaptureBundleWriterTests.testConsentFalseIsRefused` | written, not compiled |
| Metadata / Optional keys omitted | Lane B, `CaptureBundleWriterTests.testOptionalKeysAreOmitted` | written, not compiled |
| Metadata / Unicode subject | Lane B, `CaptureBundleWriterTests.testMetadataIsDeterministicCompactAndUtf8`; Lane A asserts `Zoë`'s raw UTF-8 in the fixture | written, not compiled; pass (sandbox) for the fixture |
| Never produces a rejected bundle / Too many frames | Lane B, `CaptureBundleWriterTests.testTooManyFramesIsRefused` | written, not compiled |
| Never produces a rejected bundle / Skewed intrinsics | Lane B, `CaptureBundleWriterTests.testSkewedIntrinsicsNameTheFrame` | written, not compiled |
| Never produces a rejected bundle / Non-orthonormal pose | Lane B, `CaptureBundleWriterTests.testNonOrthonormalPoseNamesTheFrame`; the size cap and oversized metadata are also covered by `testBundleSizeCapIsRefused` and `testOversizedMetadataIsRefused` | written, not compiled |
| Streaming write / Streaming equals in-memory | Lane B, `CaptureBundleWriterTests.testStreamingEqualsInMemory` | written, not compiled |
| Streaming write / Failure leaves nothing | Lane B, `CaptureBundleWriterTests.testFailureLeavesNothing` | written, not compiled |
| Contract vector / Swift reproduces the vector | Lane B, `ContractVectorTests.testSwiftReproducesTheCheckedInVector` (re-reads `tests/fixtures/ios_writer_vector.json` and compares to the `.bin`) | written, not compiled |
| Contract vector / Python reads the vector | Lane A, `VectorFixtureTest.test_read_bundle_accepts_the_vector_and_matches_the_json`, `test_the_json_records_the_sha256_and_size_of_the_bin` | pass (sandbox) |
| Contract vector / Vector drift | Lane A, `VectorFixtureTest.test_regeneration_reproduces_the_checked_in_bytes_and_json` | pass (sandbox) |
| Mirrored flag is a declaration / Flag does not touch samples | Lane B, `CaptureBundleWriterTests.testMirroredFlagChangesOnlyMetadataLengthAndCRC`; preview independence is also pinned by `testPreviewMirroringDoesNotLeakIntoTheBundle`; Lane A `test_depth_mirrored_only_changes_metadata_length_and_crc` | written, not compiled; pass (sandbox) for the fixture pair |

### 2.3 `ios-face-capture`

| Requirement / Scenario | Lane and evidence | Result |
| :--- | :--- | :--- |
| Device support and permission / Unsupported device **[Device]** | Manual `tests.md`; app code path is `ARSessionDriver.isSupported` + `CaptureReadiness.check` | pending owner (device) |
| Device support and permission / Camera permission denied **[Device]** | Manual `tests.md`; `AppModel.requestCameraPermission` and the Settings prompt | pending owner (device) |
| Frame admission gates / Tracked frontal frame at 35 cm admitted | Lane B, `FrameGateTests.testTrackedFrontalFrameAtThirtyFiveCentimetresIsAdmitted`, `testTheFrameConvenienceAdmitsATrackedFrame` | written, not compiled |
| Frame admission gates / Too far, too close | Lane B, `FrameGateTests.testTooFarIsRejected`, `testTooCloseIsRejected` | written, not compiled |
| Frame admission gates / Turned away | Lane B, `FrameGateTests.testTurnedAwayIsRejected` | written, not compiled |
| Frame admission gates / Missing inputs | Lane B, `FrameGateTests.testMissingInputsAreCheckedInOrder`, `testConstantsAreNamedAndExposed` | written, not compiled |
| Depth agreement / Synthetic surface agrees | Lane B, `DepthAgreementTests.testSyntheticSurfaceAgrees` | written, not compiled |
| Depth agreement / Off-centre face distinguishes the flip | Lane B, `DepthAgreementTests.testOffCentreFaceDistinguishesTheFlip` | written, not compiled |
| Depth agreement / Outside the image | Lane B, `DepthAgreementTests.testVerticesOutsideTheImageScoreZero`, `testMissingDepthOrCalibrationScoresZero` | written, not compiled |
| Alignment self-check / Mirrored depth is flagged | Lane B, `AlignmentCheckTests.testMirroredDepthIsFlagged` | written, not compiled |
| Alignment self-check / Centred face is inconclusive | Lane B, `AlignmentCheckTests.testCentredFaceIsInconclusiveAndAsksToMove`; `testAlignedWhenUnmirroredWins` and `testNoFramesMeansNoDepth` cover the other states | written, not compiled |
| Alignment self-check / Diagnostic never edits the setting | Lane B, `AlignmentCheckTests.testDiagnosticNeverEditsTheSettingOrTheBundle` | written, not compiled |
| De-duplicated burst / Repeated depth timestamps | Lane B, `CaptureCollectorTests.testRepeatedDepthTimestampsAreDeDuplicated` | written, not compiled |
| De-duplicated burst / Timeout with enough frames | Lane B, `CaptureCollectorTests.testTimeoutWithEnoughFramesFinishesWithTheCount` | written, not compiled |
| De-duplicated burst / Timeout with too few | Lane B, `CaptureCollectorTests.testTimeoutWithTooFewFramesNamesTheDominantReason` | written, not compiled |
| Calibration is required / Calibration never arrives | Lane B, `CaptureCollectorTests.testCalibrationMissingForThreeSecondsAbortsAndKeepsNothing` | written, not compiled |
| Frame budget / Typical 640x480 burst | Lane B, `FramePlanTests.testTypical640x480BurstIsFloat32AtThirty` | written, not compiled |
| Frame budget / Oversized depth maps | Lane B, `FramePlanTests.testOversized1024x1024BurstIsFloat16AtTwentyFour` | written, not compiled |
| Frame budget / Nothing fits | Lane B, `FramePlanTests.testNothingFitsIsABudgetError`; `testNeverGoesBelowTwelveFrames` | written, not compiled |
| Depth values passed through / Row padding is honoured | Lane B, `DepthMapTests.testPaddedBytesPerRowYieldsTheLogicalRowsInOrder` | written, not compiled |
| Depth values passed through / Invalid samples survive | Lane B, `DepthMapTests.testInvalidSamplesSurvive` (the extractor test carries NaN, 0, −1 and infinity); the real `AVDepthData` conversion stays manual | written, not compiled |
| Live preview is display-only / Preview mirroring does not leak into the bundle | Lane B, `CaptureBundleWriterTests.testPreviewMirroringDoesNotLeakIntoTheBundle` | written, not compiled |
| Diagnostics / Fields are formatted from a candidate frame | Lane B, `DiagnosticsSnapshotTests.testFieldsAreFormattedFromTheRecordedValues` | written, not compiled |
| Diagnostics / Missing calibration is explicit | Lane B, `DiagnosticsSnapshotTests.testMissingCalibrationIsExplicit`; `testNoTokenHostOrSubjectIsIncluded` covers the privacy clause | written, not compiled |
| Diagnostics / Read off a real device **[Device]** | Manual: Diagnostics screen during a live session; values go into section 3 | pending owner (device) |
| Diagnostics / Live capture on a real face **[Device]** | Manual `tests.md` "Gate behaviour" and "Live capture" | pending owner (device) |

### 2.4 `ios-scan-delivery`

| Requirement / Scenario | Lane and evidence | Result |
| :--- | :--- | :--- |
| Save first, send second / Name sanitising | Lane B, `CaptureStoreTests.testNameSanitising` | written, not compiled |
| Save first, send second / Capture survives a failed send | Lane B, `CaptureStoreTests.testAFailedSendLeavesTheFileAndDoesNotMarkItSent`; app order is save then `ScanClient.send` | written, not compiled |
| Save first, send second / Protection and backup flags **[Device]** | Manual: Files/resource values on the phone; the code sets `.complete` and `isExcludedFromBackup` | pending owner (device) |
| Host and token / Valid hosts | Lane B, `HostURLTests.testValidHostsAreAcceptedAndNormalised`, `testPathAndTrailingSlashAreStripped` | written, not compiled |
| Host and token / Invalid hosts | Lane B, `HostURLTests.testInvalidHostsAreRejectedWithAMessage`, `testSchemeMustBeHTTPOrHTTPS` | written, not compiled |
| Host and token / Token round trip **[Device]** | Manual: save, relaunch, read; Keychain implementation uses `WhenUnlockedThisDeviceOnly` | pending owner (device) |
| Consent gate / Consent off | Lane B, `CaptureReadinessTests.testConsentOffDisablesStartWithAReason`; the Start button binds to `readiness.canStart` | written, not compiled |
| Consent gate / No other privacy keys | Lane A, `PlistTest.test_usage_descriptions_are_exactly_camera_and_local_network`, `test_no_other_privacy_permission_is_requested` | pass (sandbox) |
| Upload request / Request shape | Lane B, `ScanClientTests.testRequestShape` (URLProtocol stub) | written, not compiled |
| Upload request / No automatic retry | Lane B, `ScanClientTests.testNoAutomaticRetryOn429` | written, not compiled |
| Every response mapped / Success | Lane B, `ScanResponseTests.testSuccessCarriesIdPathAndMetrics` | written, not compiled |
| Every response mapped / Low coverage | Lane B, `ScanResponseTests.testLowCoverageShowsBothNumbersAndAdvice` | written, not compiled |
| Every response mapped / Gate closed and wrong token | Lane B, `ScanResponseTests.testGateClosedAndWrongToken`, `testTokenNotConfigured` | written, not compiled |
| Every response mapped / Unknown status | Lane B, `ScanResponseTests.testUnknownStatusWithNonJSONDoesNotCrash`; `testTooLargeBusyAndServerError` and `testBundleAndQualityCodes` cover the other codes | written, not compiled |
| Every response mapped / Token never echoed | Lane B, `ScanResponseTests.testTheTokenNeverAppearsInAnyMessage`; Lane A `SecretLoggingTest.test_no_log_statement_mentions_a_token`, `test_kit_uses_os_logger_with_fixed_messages` | written, not compiled; pass (sandbox) for the source-level guard |
| Network failures / Unreachable host | Lane B, `ScanResponseTests.testNetworkErrorMappings` | written, not compiled |
| Network failures / Local network permission hint | Lane B, `ScanResponseTests.testNetworkErrorMappings` (offline branch names Settings and Local Network) | written, not compiled |
| Network failures / First send on a real LAN **[Device]** | Manual `tests.md` "Send over the LAN" | pending owner (device) |
| Share a saved capture / Shared file is the saved file | Lane B, `ShareItemTests.testSharedFileIsTheSavedFileUnchanged` | written, not compiled |
| Share a saved capture / Offline import **[Device]** | Manual `tests.md` "Offline path" | pending owner (device) |

## 3. Resolved Assumptions & Empirical Proof

Only items actually checked in this run are called resolved. Everything else is carried forward from `research.md` exactly as open.

| Assumption from `research.md` | How checked here | Result |
| :--- | :--- | :--- |
| The Mac bytes are pinned by the written spec, not by the reader | `tests/test_ios_writer_vector.py` regenerates the fixture with an independent encoder that never imports `scan_bundle`; `test_regeneration_reproduces_the_checked_in_bytes_and_json` passes | **Resolved (sandbox)**: the checked-in `.bin`/`.json` are reproducible byte for byte |
| `scan_bundle.read_bundle` accepts the vector | `test_read_bundle_accepts_the_vector_and_matches_the_json` passes; metadata, vertices, shapes, dtypes, poses, intrinsics and depth all match the JSON | **Resolved (sandbox)** |
| Column-major poses and row-major intrinsics are visible in the stored bytes | `test_poses_are_column_major_with_translation_in_floats_12_to_14` and `test_intrinsics_are_row_major_with_cx_and_cy_at_the_python_indices` pass | **Resolved (sandbox)** |
| A changed payload byte is a CRC failure, and `depth_mirrored` changes only metadata/`meta_len`/CRC | `test_a_flipped_payload_byte_is_a_crc_mismatch` and `test_depth_mirrored_only_changes_metadata_length_and_crc` pass | **Resolved (sandbox)** |
| The iOS tree can be checked without a Swift compiler | all 16 `tests/test_ios_project_files.py` checks pass (imports, manifests, plist, secrets, ignore rules, README, logging, colours) | **Resolved (sandbox)** |
| This sandbox cannot build Swift | `command -v swift swiftc xcodebuild xcodegen` printed nothing | **Resolved (sandbox)**: no Swift claim is made |
| Depth calibration is non-nil and matches the depth grid | needs the phone and the Diagnostics screen | **Open**, carried forward |
| The depth map is aligned to the anchor's grid | needs the sticker test and the on-device alignment check | **Open**, carried forward |
| Consecutive `ARFrame`s repeat a depth map | the collector de-duplicates regardless; the printed frame rate is still needed | **Open**, carried forward |
| Depth is 640x480 on the owner's phone | needs the Diagnostics screen | **Open**, carried forward |
| `converting(toDepthDataType:)` yields metres | needs a device run | **Open**, carried forward |
| `isDepthDataFiltered` is meaningful for ARKit depth | needs the Diagnostics screen | **Open**, carried forward |
| `NSAllowsLocalNetworking` is needed only for `.local` hosts | needs the raw-IP and `.local` device runs | **Open**, carried forward |
| The first request shows the local-network prompt | needs the first device send | **Open**, carried forward |
| iOS 18.4 local-network errors do not affect this phone | needs the actual phone | **Open**, carried forward |
| Keychain works under a Personal Team | needs the phone | **Open**, carried forward |
| `Float16` is available in the owner's Xcode/device | needs the first `swift test` / build | **Open**, carried forward |
| XcodeGen output builds with no manual edits | needs `xcodegen` on the Mac | **Open**, carried forward |
| The owner's iOS/Xcode versions | unknown; deployment target is iOS 17.0 pending | **Open**, carried forward |
| Per-vertex agreement can detect a mirrored map off centre | unit test is written; the first device run decides | **Open**, carried forward |
| The gate constants admit a good face | unverified defaults; tune from Diagnostics | **Open**, carried forward |

There are no first-device facts to record yet: task 8.3 is untouched.

## 4. Nomenclature & Code Symbol Audit

| Glossary term (`research.md`) | Final code symbol | Location | Compliant? |
| :--- | :--- | :--- | :--- |
| Capture bundle (never "app bundle") | `CaptureBundleWriter`, `.cscn`, `CaptureMetadata` | `ios/CarverScanKit/Sources/CarverScanKit/CaptureBundleWriter.swift`, `BundleTypes.swift` | Yes; the app bundle is only `PRODUCT_BUNDLE_IDENTIFIER`/`Info.plist` |
| Depth frame (map + poses, not an `ARFrame`) | `CandidateFrame` (contains `depth`, both poses, timestamp) | `BundleTypes.swift` | Yes |
| Capture session (not `ARSession`) | `CaptureCollector`, `AppModel.beginCapture` | `CaptureCollector.swift`, `AppModel.swift` | Yes; `ARSession` is only the driver type |
| Kit | `CarverScanKit` target; no ARKit/UIKit/SwiftUI imports | `ios/CarverScanKit/` | Yes, guarded by `KitImportsTest` |
| Host | `HostURL.parse`, `Settings.host` | `HostURL.swift`, `Settings.swift` | Yes |
| Token | `TokenStore`, `KeychainTokenStore`, `X-Scan-Token` | `Settings.swift`, `ScanClient.swift` | Yes; never in `UserDefaults` or a message |
| Face space | `faceVertices`, `anchorWorldFromFace`, `facePoint` | `BundleTypes.swift`, `Geometry.swift` | Yes |
| Reference dimensions | `referenceWidth`/`referenceHeight`, `ref_width`/`ref_height` | `BundleTypes.swift`, `CaptureBundleWriter.swift` | Yes |
| Alignment check | `AlignmentCheck`, `AlignmentState`, `DepthAgreement` | `AlignmentCheck.swift`, `DepthAgreement.swift` | Yes; display-only, never writes `Settings` |
| Personal Team | README only; no team ID in `project.yml` | `ios/project.yml`, `ios/README.md` | Yes |
| Writer | `CaptureBundleWriter` (Swift); `make_ios_writer_vector.py` (independent Python encoder) | both, plus `scan_bundle.read_bundle` as the reader | Yes |

One deliberate naming note: `CaptureShareItem` is a Kit value type, not a SwiftUI `Transferable`; the view passes its `URL` to `ShareLink`, so the Kit keeps no UI dependency.

## 5. Verbatim Execution Logs (Lane A)

Logs are kept under the git-ignored `logs/ios-scan-verify/` directory.

### 5.1 Narrow vector + project-file tests

```
$ scripts/safe-test.sh tests/test_ios_writer_vector.py tests/test_ios_project_files.py
safe-test: available_mb=5365 threshold_mb=4608
... 25 tests ...
----------------------------------------------------------------------
Ran 25 tests in 0.047s

OK
safe-test: status=0 peak_rss_mb=34 wall_s=0 tier=default
```

Note on task 1.4: the intended red run was performed by the scaffolding pass before
group 2 (the vector) and group 3 (the `ios/` tree) existed, and is recorded in
`tasks.md`. It is not repeated here because that would mean deleting the committed
artifacts; the green runs above cover the same files after implementation.

### 5.2 Narrow three-file run (before the expensive tiers)

```
$ scripts/safe-test.sh tests/test_ios_writer_vector.py tests/test_ios_project_files.py tests/test_module_structure.py
safe-test: waiting for /tmp/carving-sim-test.lock
safe-test: available_mb=5346 threshold_mb=4608
... 38 tests, all ok ...
----------------------------------------------------------------------
Ran 38 tests in 9.508s

OK
safe-test: status=0 peak_rss_mb=99 wall_s=10 tier=default
```

### 5.3 Default tier (once)

Full log: `logs/ios-scan-verify/default-tier.log`.

```
$ scripts/safe-test.sh
... 593 tests, 28 skipped ...
----------------------------------------------------------------------
Ran 593 tests in 382.184s

OK (skipped=28)
safe-test: status=0 peak_rss_mb=1113 wall_s=383 tier=default
```

Limits are `peak_rss_mb <= 1536` and `wall_s <= 600`; both met.

### 5.4 Node lane (once)

Full log: `logs/ios-scan-verify/node-lane.log`.

```
$ scripts/safe-test.sh --node
1..90
# tests 90
# suites 0
# pass 89
# fail 0
# cancelled 0
# skipped 1
# todo 0
# duration_ms 309409.600568
safe-test: status=0 peak_rss_mb=799 wall_s=311 tier=default
```

### 5.5 OpenSpec validation

```
$ openspec validate add-ios-face-scan-app --strict
Change 'add-ios-face-scan-app' is valid
```

## 6. Landed Tech Footprint & Patterns

| Adopted pattern / technology (`research.md`) | Implementation file(s) | Verification |
| :--- | :--- | :--- |
| `ARSession` + `ARFaceTrackingConfiguration`, copy out and drop the `ARFrame` | `ios/CarverScan/ARSessionDriver.swift` | written, not compiled (Lane C) |
| Pure `CarverScanKit` package testable without a phone | `ios/CarverScanKit/Package.swift`, `Sources/CarverScanKit/` | written, not compiled (Lane B) |
| Frame gate with named, tunable constants | `FrameGate.swift`; constants exposed in `FrameGateTests` | written, not compiled |
| Depth agreement doubles as the mirror detector, display-only | `DepthAgreement.swift`, `AlignmentCheck.swift` | written, not compiled |
| Streaming writer with a running CRC and temp-file-then-move | `CRC32.swift`, `CaptureBundleWriter.swift` | written, not compiled; vector bytes pass (Lane A) |
| Frame budget by dtype, then count | `FramePlan.swift` | written, not compiled |
| Save first, `URLSession` upload from file, no retry | `CaptureStore.swift`, `ScanClient.swift` | written, not compiled |
| Keychain token, `WhenUnlockedThisDeviceOnly` | `Settings.swift` | written, not compiled; device round trip pending |
| XcodeGen project, Swift 5 language mode | `ios/project.yml` | written, not compiled (Lane C) |
| Independent Python encoder + text-level `ios/` guards | `scripts/make_ios_writer_vector.py`, `tests/test_ios_writer_vector.py`, `tests/test_ios_project_files.py` | pass (sandbox) |

## 7. Invalidated Hypotheses & Mid-Build Adjustments

| Original belief | What proved wrong | Final resolution |
| :--- | :--- | :--- |
| The Swift code would be compiled in this run | No Swift toolchain exists in the sandbox | Swift is written but uncompiled; Lane B/C belong to the owner. One fix-up round is expected and was planned for in `architecture.md`. |
| Every [Linux] task implies a verified build | The [Linux] Swift tasks are authoring tasks only | They are ticked as **written, uncompiled**, never as verified. |

| The agent's own static review found the Swift consistent | A separate read-through found a compile error and several behavioural defects the first pass missed | Fixed in the review pass; see section 10. This is evidence that a full fix-up round on the first `swift test` is still likely. |

No design-level decision from `architecture.md` was invalidated: the format, gate, plan, writer, delivery and privacy decisions survived review and the Python parity tests. What remains untested is exactly what needs Apple's compiler and hardware.

## 8. Implementation-Discovered Deferrals

- **First Swift compile and app build**: deferred to the owner's Mac (Lane B and C). The Kit API is intentionally small and plain to keep the expected fix-up round short.
- **All camera, Keychain, file-protection, local-network and orientation behaviour**: deferred to the owner's Face ID iPhone (task 8.3).
- **No attempt was made to render the UI**: there is no Xcode or Simulator here, and the handoff forbids inventing screenshots. The views follow `design.md` for the owner's device review.

## 9. Quick Re-Verification

```bash
cd <repo-root>
scripts/safe-test.sh tests/test_ios_writer_vector.py tests/test_ios_project_files.py
```

Expected: `Ran 25 tests ... OK`, `safe-test: status=0`.

On the owner's Mac:

```bash
cd ios/CarverScanKit && swift test
cd ../ && xcodegen
xcodebuild -project CarverScan.xcodeproj -scheme CarverScan \
  -destination 'generic/platform=iOS' CODE_SIGNING_ALLOWED=NO build
```

## 10. Review Pass (second reader, after the implementation run)

A second reader went through the committed implementation. Reading only: no Swift toolchain was available, so none of the fixes below were compiled. Lane A (38 tests across the vector, project-file and module-structure files) was re-run after the edits and passes.

**Confirmed correct by reading**
- Intrinsics are transposed from simd column storage to row-major; both poses are written column-major; `cx`, `cy` come from column 2.
- The writer's limits match the Python reader's (1e-3 orthonormal tolerance, determinant near 1, 1e-9 identity checks, skew zero, last row `(0,0,1)`).
- `scripts/make_ios_writer_vector.py` imports no `scan_bundle`, so the vector is an independent encoder.
- Camera depth is `-z` of the camera-space point, matching the contract's CV-style depth space.

**Defects found and fixed**

| # | Where | Defect | Fix |
| :--- | :--- | :--- | :--- |
| 1 | `CaptureBundleWriter.write(to:)` | `guard let handle = FileHandle(forWritingTo:)`: that initialiser throws and is not failable, so this would not compile | `do { handle = try FileHandle(forWritingTo:) } catch { ... }` |
| 2 | `AppModel.updateDiagnostics` | "Depth frame rate" was computed from timestamps appended only after the 0.25 s throttle, so it always read about 4 fps regardless of the sensor; this is one of the hardware facts task 8.3 is meant to record | Record every distinct depth timestamp (capture clock) before the throttle; rate is computed from those |
| 3 | `AppModel.receive` | Depth-less video frames flipped the status line to "No depth yet" many times a second | Only show it after one second without a fresh depth map |
| 4 | `Assets.xcassets` | Every colour set existed twice (root and `Colors/`); duplicate asset names are a build warning or error | Removed the nine root duplicates; kept `Colors/` (what the test reads) and the root `AccentColor` |
| 5 | `ResultSheet`, `AlignmentChip` | Status tokens were defined but never used; success was drawn in the accent colour | Success, warning and error tokens wired in; the chip tints only its symbol because it sits on a material over live video |
| 6 | `DepthAgreement.measure` | `Int(floor(u))` traps on a huge finite float from a degenerate projection | Bound `u` and `v` to under 1e6 before converting |

**Found and not changed (owner decides)**
- **`Float16` is unavailable on Intel Macs**, so `swift test` will not compile there. Documented in `ios/README.md`. A hand-written float-to-half conversion would remove the limit but would be unverifiable code in this sandbox.
- **The alignment check runs on every tracked frame with depth**, not only "the first admitted frames" as the spec words it. It is more useful as a live diagnostic and cannot change a bundle, but the spec text and the code differ.
- **The app saves through `writer.data()`**, which builds a second in-memory copy (about 37 MB beside the frames), not the streaming `write(to:)` that D10 describes. `write(to:)` is tested but unused by the app. Acceptable on a phone; worth revisiting if memory warnings appear.
- **`AppModel` never calls `CaptureCollector.tick`.** The 20 s window closes only while frames keep arriving, which holds because the driver also emits depth-less frames.
- **`captured_at` is not validated by the writer**, only checked to be non-empty; the app always produces it with `ISO8601DateFormatter`, which Python 3.11's `fromisoformat` accepts.
- **`AVDepthData` on macOS**: the Kit imports it for the depth conversion helper. If `swift test` reports it unavailable on macOS, wrap the helper in `#if os(iOS)`.

## 11. Owner Mac and Device Results (after the review pass)

Source column: **owner** means reported by the repository owner from their own machine and not reproduced here; **sandbox** means run in this Linux sandbox by this reviewer.

| Commit | What happened | Source |
| :--- | :--- | :--- |
| `8f9e5f5` | Four fixes to make `CarverScanKit` compile; `swift test` then reported **76/76** | owner |
| `c82bdec` | Build, plist and Send fixes for the app target: imports, AppIcon, `project.yml` plist keys, Send and Share buttons, the result sheet, the server command in `ios/README.md` | owner |
| `836413b` | `fix(scan)`: real TrueDepth captures failed to become presets. Adds `fast_simplification` to `requirements.txt`, a `decimate_solid` retry, a floor clamp, three new tests | owner |

The owner reports the app is usable on a phone and the resulting face scan "is looking good". That is a qualitative judgement, not a recorded measurement.

**What the first real captures taught us.** The Python scan pipeline failed on real TrueDepth data in a way no synthetic bundle exposed: the decimated solid was not always watertight, so the importer needed a gentler retry and a floor clamp. This was not predicted by `architecture.md`; it is a case where the synthetic-only calibration of the Hausdorff and decimation gates (noted in the Mac change's verification) did not cover real data. The fix has regression tests.

**Lane A re-run on `836413b` (sandbox, `scripts/safe-test.sh`, foreground):**

| Run | Result |
| :--- | :--- |
| `test_import_head_mesh`, `test_scan_relief`, `test_scan_upload`, `test_module_structure` | 86 tests OK, 1 skipped (`source asset is not present`, the committed demo head), peak 1,052 MB, 56 s |
| `test_ios_project_files`, `test_ios_writer_vector` | 25 tests OK |
| Default tier (`scripts/safe-test.sh`) | **596 tests OK, 28 skipped**, `peak_rss_mb=1114` (limit 1536), `wall_s=382` (limit 600) |

`fast_simplification` is installed in the runner's `.venv`, so the decimation tests ran instead of skipping. The system `python3` does not have it; the tests do not use that interpreter. The node lane was not re-run: no JavaScript changed in these commits.

**Tasks ticked on the owner's report:** 1.5, 4.12, 5.7, 6.7. Each is annotated in `tasks.md` as owner-reported with no verbatim output kept.

**Still open, and why**
- **8.2** wants the verbatim `swift test` and `xcodebuild` output; only the 76/76 count has been reported.
- **8.3** wants the manual checklist with printed numbers. Not recorded: the Diagnostics values (depth map size, calibration reference dimensions, `isDepthDataFiltered`, depth frame rate), the **sticker test** result and whether "Depth is mirrored" had to be set, the LAN send by raw IP versus `.local`, the three server refusals, the AirDrop path, accessibility, and the expression captures. Until the sticker test is recorded, **the orientation of a real capture is unconfirmed** even though the scan "looks good": a mirrored face is plausible-looking and passes every Mac gate.
- The unverified-assumptions table in `research.md` has not been updated from device facts.
- The heavy tier was not run (it needs 9,216 MiB available; this sandbox has about 5.9 GiB).

### 11.1 Patch ledger and device notes

The compiler- and device-driven fixes are in `patch.md` (P-A1 to P-A10). Highlights for this audit:

- **P-A7 is the one that matters most.** `xcodegen` overwrote `Info.plist` with a bare skeleton, which would have crashed the app on first camera use and broken every HTTP send. Lane A could not see it: the committed plist was correct, and the defect exists only after `xcodegen` runs on a Mac. The plist keys now live in `project.yml`; a Linux check that the two agree is task 9.5, not yet written.
- **P-A9 was invisible to every test:** the result sheet was attached to the Capture tab, so every send outcome was swallowed on the Captures tab. Only the device run could show it.
- **P-A5** (missing `import CarverScanKit` in all nine app files) was missed by the review pass, which read the Kit and `AppModel` closely but not imports in files it did not open. This is the case Lane C exists for.

Device facts (owner-reported, not reproduced here):
- Hardware and toolchain: iPhone 16 Pro, iOS 27.2.1, Xcode 27.2 (27B52), Swift 6.3.2, Apple-silicon Mac.
- The first send that reached the Mac came from `169.254.120.129`, a link-local address, so over the cable or Apple's direct Wi-Fi link, not the regular network. Raw-IP and `.local` sends over Wi-Fi are still unchecked.
- First real capture: 30 frames, coverage 0.939, hull mask, relief 118.7 mm. The first send got a 422 whose reason was not captured; the Mac-side failures that real captures exposed are in `openspec/changes/add-face-scan-relief-pipeline/patch.md`.
- Xcode's "needs to be unlocked to enable development services" with an unlocked phone was a missing Developer Disk Image (`devicectl` showed `connected (no DDI)`), fixed with `xcrun devicectl device info ddiServices --device <id> --auto-mount-ddis`. Now in the README.
- The share-sheet log lines `-54 process may not map database` and `cannot add handler to 0 from 0` are harmless iOS system noise.

Not part of this change: the owner also found a false-positive `SHANK_COLLISION` in the wax SDF checker (stale distances after a cut) and a `scripts/sweep_path.py` bug that drops `theta_s`. Both belong in a separate change from `main` and are not claimed here.

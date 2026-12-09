# Patch Ledger: add-ios-face-scan-app

## Status: Patched (compiler- and device-driven fix-up)

The implementation run verified clean at Lane A, then needed a fix-up round on the owner's Mac and iPhone, exactly as `architecture.md` predicted. Source column: **owner** means reported from the owner's own machine and not reproduced in this sandbox; **review** means found by reading in the review pass (`verification.md` section 10); **sandbox** means re-run here.

**Environment of the Mac and device rounds (owner):** Apple-silicon Mac, Xcode 27.2 (27B52), Swift 6.3.2, iPhone 16 Pro on iOS 27.2.1, XcodeGen from Homebrew.

| # | Commit | Area | Found by |
| :--- | :--- | :--- | :--- |
| P-A0 | `9e20122` | Six defects from the review pass (see `verification.md` section 10) | review |
| P-A1 | `8f9e5f5` | Kit: `withUnsafeBytes` shadowed | owner |
| P-A2 | `8f9e5f5` | Kit: typed pointer rebinding | owner |
| P-A3 | `8f9e5f5` | Kit tests: argument order | owner |
| P-A4 | `8f9e5f5` | Kit test: metadata key order read from a Dictionary | owner |
| P-A5 | `c82bdec` | App: missing `import CarverScanKit` | owner |
| P-A6 | `c82bdec` | App: no `AppIcon` | owner |
| P-A7 | `c82bdec` | `xcodegen` wipes `Info.plist` | owner |
| P-A8 | `c82bdec` | Send also opened the share sheet | owner |
| P-A9 | `c82bdec` | Send results were invisible | owner |
| P-A10 | `c82bdec`, `836413b` | README server command did not work | owner |

## P-A1: Kit does not compile, `withUnsafeBytes` shadowed
- **Symptom:** `swift test` failed with "use of 'withUnsafeBytes' refers to instance method rather than global function" at `BundleTypes.swift` lines 167, 172, 182 and 189.
- **Root cause:** the little-endian helpers live in `extension Data`, so the bare name `withUnsafeBytes(of:)` resolved to `Data`'s own instance method, which hides the global function.
- **Fix:** call `Swift.withUnsafeBytes(of:)` explicitly in `appendLittleEndian(UInt16/UInt32)`, `appendFloat32` and `appendFloat16`.
- **Effect on the bytes written:** none. `ContractVectorTests` still matches the checked-in vector byte for byte.

## P-A2: Kit does not compile, typed pointer rebinding
- **Symptom:** `DepthMap.swift:41`: "value of type 'UnsafeMutablePointer<UInt8>' has no member 'assumingMemoryBound'".
- **Root cause:** the code bound the base address to `UInt8`, advanced it, then tried to rebind it. `assumingMemoryBound` exists only on raw pointers.
- **Fix:** do the row offset on the raw base address, `(base + row * bytesPerRow).assumingMemoryBound(to: Float.self)`. Padded `bytesPerRow` rows are still handled.

## P-A3: Kit tests do not compile, argument order
- **Symptom:** `CaptureBundleWriterTests.swift:24`: "argument 'fx' must precede argument 'cx'".
- **Fix:** call `TestSupport.intrinsics(fx:fy:cx:cy:)` in declaration order.

## P-A4: Kit test bug, metadata key order read from a Dictionary
- **Symptom:** `testMetadataIsDeterministicCompactAndUtf8` failed; the keys came back in an order like `["expression","device","depth_mirrored",...]`.
- **Root cause:** the test parsed the JSON into `[String: Any]` and checked `.keys`. Dictionary order is hash order, which Swift randomises per process, so the test would fail on almost every run even though the writer correctly uses `.sortedKeys`.
- **Fix:** find each key's position in the encoded bytes and check the positions are in sorted order. Passed three runs in a row. An unused result (`_ = withUnsafeMutableBytes`) was also discarded to clear a warning.
- **Spec impact:** none. The writer already met `ios-capture-bundle-writer`; only the test was wrong.
- **Result after P-A1 to P-A4:** `swift test` reports 76/76 (owner).

## P-A5: App does not compile, missing `import CarverScanKit`
- **Symptom:** a flood of "cannot find 'CaptureCollector' / 'CandidateFrame' ... in scope" errors from `xcodebuild`.
- **Root cause:** none of the nine app source files imported the Kit. The package was linked in `project.yml`, but nothing imported it. Kit tests use `@testable import`, which hid the gap.
- **Fix:** add `import CarverScanKit` to `ARSessionDriver`, `AppModel`, `CarverScanApp`, `PreviewRenderer` and all five views. No Kit type had to become `public`.
- **Why the review missed it:** the review pass read the Kit and `AppModel` closely but did not check imports in files it did not open. Lane C exists precisely because nothing else compiles the app target.

## P-A6: App does not build, no `AppIcon`
- **Symptom:** "None of the input catalogs contained a matching ... app icon set ... named 'AppIcon'".
- **Root cause:** XcodeGen sets `ASSETCATALOG_COMPILER_APPICON_NAME=AppIcon` for application targets and the catalog had none.
- **Fix:** add an empty single-size `AppIcon.appiconset` (universal, 1024x1024, no image), as a new Xcode project ships with.

## P-A7: `xcodegen` wipes `Info.plist` (a real defect)
- **Symptom:** after `xcodegen`, `CarverScan/Info.plist` lost `NSCameraUsageDescription`, `NSLocalNetworkUsageDescription`, `NSAppTransportSecurity.NSAllowsLocalNetworking`, `UIRequiredDeviceCapabilities`, `UISupportedInterfaceOrientations`, `UILaunchScreen`, `LSRequiresIPhoneOS` and `CFBundleDisplayName`. `CFBundlePackageType` was also hard-coded to `APPL`.
- **Root cause:** in XcodeGen, `info: path:` means *generate* that file from `info.properties`. With no `properties` listed, it overwrote the committed plist with a bare skeleton.
- **Impact if shipped:** iOS terminates an app that opens the camera without a usage description, so it would crash on first capture; without the ATS local-networking exception, every HTTP send would fail.
- **Fix:** all keys now live in `project.yml` under `targets.CarverScan.info.properties`, with a comment explaining why. Regenerating produces a plist byte-identical to the committed one, and `plutil -lint` passes. The built `.app` contains the camera usage string (owner).
- **Spec impact:** `ios-app-project` "Info.plist and capabilities" now states that `project.yml` is the source of truth and the plist is generated (see the spec).
- **Open test gap:** `tests/test_ios_project_files.py` checks only `Info.plist`. The two files can now drift apart; a check that `project.yml`'s `info.properties` yields the same keys is recorded as an open follow-up in `tasks.md` (task 9.5) and was not written in this patch.
- **Why Lane A did not catch it:** the sandbox test read the committed plist, which was correct. The defect only exists after `xcodegen` runs, which only the owner's Mac can do.

## P-A8: Send also opened the share sheet
- **Symptom:** tapping Send opened the share sheet; there was no Local Network prompt and no upload.
- **Root cause:** a `List` row containing more than one button with the default style becomes a single tap target that fires every button in the row, so the `ShareLink` won.
- **Fix:** `.buttonStyle(.borderless)` on both the Send `Button` and the `ShareLink` in `CapturesList`.

## P-A9: Send results were invisible
- **Symptom:** after P-A8, Send seemed to do nothing. The server logged requests but the phone showed nothing.
- **Root cause:** the result `.sheet` was attached only to `CaptureScreen` (the Capture tab). Send runs on the Captures tab, and a sheet attached to an off-screen tab never presents, so every success and failure message was swallowed.
- **Fix:** move the `.sheet` to the `TabView` in `CarverScanApp` and remove it from `CaptureScreen`.
- **Spec impact:** `ios-scan-delivery` now has a scenario that the result is shown from wherever Send was tapped.

## P-A10: README server command did not work
- **Symptom:** `ios/README.md` step 9 said `.venv/bin/python server.py`, but `server.py` has no `__main__` block, so the command starts nothing. The root README's `uvicorn server:app` binds to `127.0.0.1` by default, which the phone cannot reach.
- **Fix:** both READMEs now say `uvicorn server:app --host 0.0.0.0 --port 8000`. The iOS README also tells you to allow incoming connections if macOS asks.
- **Spec impact:** the `ios-app-project` README requirement now requires the bind address.

## Device notes (owner), carried into `verification.md`
- The first send that reached the Mac came from `169.254.120.129`, a link-local address (over the cable or Apple's direct Wi-Fi link), not the regular network. Raw-IP and `.local` sends over Wi-Fi are still unchecked.
- On first run Xcode reported "needs to be unlocked to enable development services" while the phone was unlocked. The real cause was that Xcode had not mounted its Developer Disk Image (`devicectl` showed `connected (no DDI)`). Fixed with `xcrun devicectl device info ddiServices --device <id> --auto-mount-ddis`. Worth adding to the README's troubleshooting.
- The share-sheet log lines `-54 process may not map database` and `cannot add handler to 0 from 0` are harmless iOS system noise.
- The first real capture's numbers: 30 frames, coverage 0.939, hull mask, relief 118.7 mm. The first send got a 422 whose reason was not captured, so that send is not accounted for.

## Not patched here
- The Mac-side failures that real captures exposed are recorded in `openspec/changes/add-face-scan-relief-pipeline/patch.md` (P-B1 to P-B3).
- A separate, unrelated finding about the wax-SDF collision checker is out of scope for this change and is noted only in `verification.md` section 11 as a pointer.

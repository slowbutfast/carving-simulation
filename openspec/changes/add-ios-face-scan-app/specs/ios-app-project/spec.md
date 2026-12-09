## ADDED Requirements

### Requirement: Repository layout and the Kit/app split
The iPhone app SHALL live under `ios/` with this layout: `ios/CarverScanKit/` (a Swift package with `Package.swift`, `Sources/CarverScanKit/`, `Tests/CarverScanKitTests/`), `ios/CarverScan/` (the app target sources and `Info.plist` values), `ios/project.yml` (XcodeGen), and `ios/README.md`. `CarverScanKit` SHALL contain all logic that does not need a camera or a screen: the writer, CRC, geometry and agreement maths, frame gate, frame plan, depth-map extraction, host parsing, Keychain wrapper, request building and response mapping. The app target SHALL contain only the `ARSession` driver, the SwiftUI views and glue.

#### Scenario: Kit imports stay platform-neutral
- **WHEN** every Swift file under `ios/CarverScanKit/Sources` is scanned for `import` lines
- **THEN** none imports `ARKit`, `UIKit`, `SwiftUI` or any third-party module

#### Scenario: Kit builds without a phone
- **WHEN** `swift test` is run in `ios/CarverScanKit` on a Mac
- **THEN** it builds and runs every **[Kit]** scenario in the iOS specs without a Simulator or a device

### Requirement: No third-party dependencies
`Package.swift` SHALL declare no dependencies, and `project.yml` SHALL reference only the local `CarverScanKit` package. The app SHALL link only Apple frameworks: SwiftUI, ARKit, AVFoundation, CoreImage, CoreVideo, Security and Foundation.

#### Scenario: Manifest is empty of dependencies
- **WHEN** `Package.swift` and `project.yml` are parsed
- **THEN** `Package.swift` lists no dependencies and `project.yml` lists exactly one package, the local `CarverScanKit` path

### Requirement: Info.plist and capabilities
The app's plist SHALL set `NSCameraUsageDescription` and `NSLocalNetworkUsageDescription` with plain-language reasons, `NSAppTransportSecurity` with `NSAllowsLocalNetworking` true (and no `NSAllowsArbitraryLoads`), `UIRequiredDeviceCapabilities` containing `front-facing-camera` and `arkit`, and portrait as the only supported orientation. It SHALL contain no other usage-description keys. XcodeGen regenerates `Info.plist` from `info.properties` on every run, so `ios/project.yml` under `targets.CarverScan.info.properties` is the source of truth for every key above, and the committed `Info.plist` is a generated copy that SHALL match it. An `info: path:` entry without `properties` SHALL NOT be used, because XcodeGen then overwrites the file with a bare skeleton and the app crashes on first camera use.

#### Scenario: Plist content
- **WHEN** the plist source is parsed
- **THEN** it has exactly those keys and `NSAllowsArbitraryLoads` is absent

#### Scenario: Regeneration preserves the plist **[Mac]**
- **WHEN** `xcodegen` is run in `ios/`
- **THEN** `CarverScan/Info.plist` is byte-identical to the committed file, `plutil -lint` passes, and the built `.app` contains the camera usage string

#### Scenario: Project file and plist agree
- **WHEN** `project.yml`'s `info.properties` and the committed `Info.plist` are both parsed
- **THEN** they define the same usage-description keys, `NSAllowsLocalNetworking`, required capabilities and orientations (checked on Linux; not yet implemented, see `tasks.md` 9.5)

### Requirement: Deployment target and signing
The deployment target SHALL be iOS 17.0 (an assumption pending the owner's iOS version), the Kit package SHALL declare `.iOS(.v17)` and `.macOS(.v14)`, and the product bundle identifier SHALL be set in `project.yml` in one place with a comment telling the owner to change it if Xcode reports it taken. Signing SHALL use automatic signing with the owner's Personal Team selected in Xcode; no team ID, certificate or provisioning profile SHALL be committed.

#### Scenario: Nothing secret in the project files
- **WHEN** `ios/` is searched for `DEVELOPMENT_TEAM` values, `.mobileprovision` and `.p12` files
- **THEN** none are found

### Requirement: Generated and local files are ignored
`.gitignore` SHALL exclude the generated `ios/*.xcodeproj`, `xcuserdata/`, `DerivedData/`, `.build/` and `*.xcuserstate`.

#### Scenario: Build products are not committed
- **WHEN** `git check-ignore ios/CarverScan.xcodeproj ios/CarverScanKit/.build` runs
- **THEN** both paths are reported as ignored

### Requirement: First-run instructions on the Mac
`ios/README.md` SHALL list, in order, the steps to get the app onto the phone: install Xcode, install XcodeGen, run `xcodegen` in `ios/`, open the project, choose the Personal Team, plug in the phone, enable Developer Mode on the phone, run, trust the developer certificate, start the Mac server with the two environment variables, and run the first-capture checks. The server command SHALL be `uvicorn server:app --host 0.0.0.0 --port 8000`, because `server.py` has no `__main__` block and uvicorn binds `127.0.0.1` by default, which the phone cannot reach; the README SHALL tell the reader to allow incoming connections if macOS asks. It SHALL state that free signing expires after 7 days and that the Simulator has no TrueDepth camera.

#### Scenario: README names every step
- **WHEN** `ios/README.md` is read
- **THEN** it contains `Developer Mode`, `xcodegen`, `Personal Team`, `7 days`, `Simulator`, `CARVER_ALLOW_SCAN_UPLOAD`, `CARVER_SCAN_TOKEN` and `--host 0.0.0.0`

#### Scenario: The documented server command is reachable from the phone **[Device]**
- **WHEN** the Mac server is started exactly as the README says and the phone sends a capture
- **THEN** the request reaches the server; a server started without `--host 0.0.0.0` would not be reachable

#### Scenario: Developer Disk Image troubleshooting
- **WHEN** `ios/README.md` is read
- **THEN** it contains `ddiServices` and `--auto-mount-ddis`, as the fix for Xcode saying the phone "needs to be unlocked to enable development services" while it is unlocked

### Requirement: First-device verification gate
Before the app is trusted for a carve, a real capture SHALL pass the checks in `openspec/changes/add-face-scan-relief-pipeline/ios-writer-contract.md` ("Verifying a real capture"): a sticker on the subject's left cheek must appear at +X in the imported preset, the nose must be the highest point near x = 0 and the forehead at +Y. The result, the printed depth-map size, the printed calibration reference dimensions, and the alignment-check state SHALL be recorded in this change's `verification.md`.

#### Scenario: Sticker test passes **[Device]**
- **WHEN** the owner captures with a sticker on the left cheek and imports the bundle with `scripts/scan_to_preset.py`
- **THEN** the sticker lies on the +X side of the preset, or the "Depth is mirrored" setting is corrected and the capture repeated until it does

### Requirement: Mac-side parity test stays in the default tier
`tests/test_ios_writer_vector.py` SHALL run in the Mac default tier through `scripts/safe-test.sh`, stay under 900 lines, and need no Swift toolchain.

#### Scenario: Default tier covers the vector
- **WHEN** `scripts/safe-test.sh tests/test_ios_writer_vector.py` runs on the Linux sandbox
- **THEN** it passes using only Python

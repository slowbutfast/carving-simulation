> [!NOTE]
> This document specifies **technical system architecture only** (data flow, storage, APIs, concurrency, state synchronization, and security).
> All visual, aesthetic, and UI design decisions (colors, typography, component styling, responsive layout) must be defined in `design.md`.

## Context

The Mac side is finished: `scan_bundle.read_bundle` parses the `CSCN` v1 capture bundle, `scan_relief` turns it into a face-up preset, and `POST /api/scans` (404 unless `CARVER_ALLOW_SCAN_UPLOAD=1`, then `X-Scan-Token`) writes `presets/scan_*.stl` for the existing toolpath editor. This change builds the phone side that produces those bundles. The wire contract is not renegotiated here; it is consumed from `openspec/changes/add-face-scan-relief-pipeline/` and `ios-writer-contract.md`.

Constraints that shape the design (research.md):

- The owner has never built an iOS app; the first build will be done by hand on a Mac, so the project has to be small, dependency-free and boring.
- This sandbox is Linux with no Swift toolchain. Swift written here is **not compiled or tested here**. Everything that can be tested without a phone must therefore be separated from what cannot, and the wire format must be pinned from the Python side.
- Depth is only available in an `ARFaceTrackingConfiguration` session on a TrueDepth device; `capturedDepthData` can be nil; consecutive `ARFrame`s can repeat a depth map.
- The riskiest unknown in the whole feature is whether the depth map is mirrored or misaligned relative to the face anchor. A wrong guess yields a plausible face that passes every Mac gate.
- Free signing: 7-day profiles, 3 apps per device. The Simulator has no TrueDepth camera.
- The server speaks plain HTTP on the LAN.

## System Architecture Diagram

```mermaid
flowchart LR
    subgraph App["CarverScan (app target: needs ARKit, a screen, a device)"]
        S["ARSession driver<br/>ARFaceTrackingConfiguration"]
        P["Preview renderer<br/>capturedImage -> CIImage -> Image"]
        V["SwiftUI views<br/>Capture / Captures / Settings / Result"]
    end
    subgraph Kit["CarverScanKit (pure logic: swift test on a Mac)"]
        C["CandidateFrame<br/>(copied out of ARFrame)"]
        G["FrameGate + DepthAgreement"]
        K["CaptureCollector<br/>dedupe, budget, timeout"]
        F["FramePlan"]
        W["CaptureBundleWriter<br/>CRC-32, streaming"]
        R["CaptureStore<br/>Documents/Captures"]
        N["ScanClient + ScanResponse<br/>URLSession, mapping"]
        T["Settings + Keychain + HostURL"]
    end
    S -- "copy depth, poses, vertices" --> C --> G --> K --> F --> W --> R
    R --> N
    R -- "share sheet" --> SH["AirDrop / Files"]
    T --> N
    S --> P --> V
    K --> V
    N -- "HTTP POST + X-Scan-Token" --> Mac["Mac: POST /api/scans"]
    SH -. "scripts/scan_to_preset.py" .-> Mac2["Mac: CLI import"]
    Vec[("tests/fixtures/ios_writer_vector.bin<br/>(Python-generated)")] -. "byte parity" .-> W
```

```mermaid
sequenceDiagram
    participant U as User
    participant A as App (ARSession delegate)
    participant K as Kit (gate, collector)
    participant W as Writer
    participant M as Mac server
    U->>A: Start (consent on)
    loop each ARFrame
        A->>A: copy depth to Float32, poses, vertices (never retain ARFrame)
        A->>K: CandidateFrame
        K->>K: gate (tracked, depth, calibration, distance, angle, agreement), dedupe on depth timestamp
    end
    K-->>A: 30 frames, or >= 12 after 20 s
    A->>W: plan (float32/float16, count) then write(to:)
    W-->>A: Documents/Captures/<time>-<expr>.cscn
    U->>A: Send
    A->>M: POST /api/scans (file body, X-Scan-Token)
    M-->>A: 201 {id, path, metrics} | 4xx/5xx {code, ...}
    A-->>U: mapped message; reload the studio to see the preset
```

## Goals / Non-Goals

**Goals:**

- A bundle the Mac accepts on the first real capture, with the contract pinned by a byte vector that both sides test.
- A capture flow that catches the three likely failures before upload: face not tracked or too far, depth not matching the face, depth mirrored.
- Maximum logic testable with `swift test` on a Mac, with no phone and no Simulator.
- No third-party code, no analytics, no network traffic except the explicit send.
- Biometric data and the token handled conservatively on the phone.
- An offline path (share sheet plus the Mac CLI) that works when the network or the iOS local-network permission does not.

**Non-Goals:**

- LiDAR, rear camera, multi-view or full-head capture, on-device meshing, colour or texture.
- HTTPS, certificate pinning, device pairing, Bonjour, background uploads.
- App Store or TestFlight distribution, iPad support, landscape.
- Changing the bundle format, the endpoint, or any Mac pipeline parameter.
- Tuning relief quality (`pitch_mm`, gain); that stays on the Mac.

## Technical Decisions

### D1. Kit/app split, with the Kit free of ARKit and UIKit
Everything with a decision in it (gates, dedupe, budget, writer, CRC, agreement maths, request and response handling, host parsing) goes in `CarverScanKit`, importing only Foundation, simd, CoreVideo, AVFoundation, CoreGraphics and Security. The app target keeps only the `ARSession` driver, SwiftUI views and glue. ARKit does not exist on macOS, so keeping it out of the Kit is what lets `swift test` run on a Mac with no phone. Alternative: one app target with an XCTest bundle. Rejected: tests would need the Simulator, and any test touching ARKit types cannot run there anyway.

### D2. ARKit face tracking, not an `AVCaptureSession` pair
ARKit supplies the face anchor pose and `ARFaceGeometry`, which the Mac contract needs (poses, mask vertices) and which the alignment check uses. ARKit owns the front camera during a face-tracking session, so Apple's `AVCaptureDataOutputSynchronizer` sample cannot run beside it. That sample remains the reference for calibration handling. Alternative: capture depth with AVFoundation and estimate pose elsewhere. Rejected: it would reinvent the anchor.

### D3. Copy out of `ARFrame` immediately; never retain it
The session delegate converts each frame to a small value type, `CandidateFrame` (depth as `[Float]`, dimensions, intrinsics, reference dimensions, the two `simd_float4x4`, face vertices, depth timestamp, anchor tracked flag), and drops the `ARFrame`. Holding `ARFrame`s is a known way to starve ARKit's buffer pool and stall the session (a general ARKit caution, not verified for this device). The copy costs about 1.2 MB per 640x480 float32 frame and only admitted frames are kept (30 x 1.2 MB = 37 MB).

### D4. The depth map is converted and copied, never filtered
Depth is converted with `converting(toDepthDataType: kCVPixelFormatType_DepthFloat32)` and copied row by row with `bytesPerRow` honoured. Invalid samples are passed through; the Mac drops them (`scan_relief` valid range 0.15-1.0 m). Filtering on the phone would hide sensor behaviour we need to see in the first captures. `AVDepthData.isDepthDataFiltered` is printed in the diagnostics view for the first-device run.

### D5. Calibration is mandatory; no fallback to colour-camera intrinsics
`cameraCalibrationData.intrinsicMatrix` and `intrinsicMatrixReferenceDimensions` go to the writer unmodified (the Mac rescales). If calibration is nil the capture aborts after 3 s. A silent fallback to `ARCamera.intrinsics` would be wrong if the depth grid is not the colour grid, and the failure would look like a slightly distorted face, which is the worst kind.

### D6. Frame gate by pure function, with named, tunable constants
`FrameGate.evaluate` takes plain values and returns admitted or a reason. Distance 0.25-0.60 m (median face-vertex depth in camera space, because the anchor origin sits behind the face), face angle at most 20 degrees, agreement at least 0.60, tolerance 25 mm. All are constants documented as unverified defaults. The first device run should print them per frame so they can be tuned from data, not guessed.

### D7. The depth-agreement measure doubles as the mirror detector
Projecting the `ARFaceGeometry` vertices into the depth map and counting vertices that land on a matching depth gives a per-frame agreement score. Computing it for the map as-is and horizontally flipped separates the hypotheses when the face is off centre (a centred face is symmetric, so it is inconclusive, and the UI says so). This is the on-device answer to the risk that the Mac cannot detect a mirrored face. It is diagnostic only: the setting `depth_mirrored` is changed by the user, never by the app, so a wrong heuristic cannot silently corrupt a bundle.

### D8. De-duplicate on `capturedDepthDataTimestamp`
Depth arrives at a lower rate than video, so several `ARFrame`s can carry the same depth map. Counting them would give the Mac N copies of one depth frame and make its median meaningless. A frame is skipped when its depth timestamp equals the previous admitted frame's.

### D9. `FramePlan`: fit the 50 MiB cap by dtype, then count
Prefer float32 at 30 frames (a 640x480 map is 36.9 MB). If it does not fit in 48 MiB, use float16, then reduce the count, never below 12. This keeps the common case at full precision (float16 at 0.35 m has a step of about 0.24 mm, adequate but avoidable) while surviving an unexpected 1024x1024 depth map.

### D10. Streaming writer with a running CRC
`write(to:)` appends records to a `FileHandle` and updates a table-driven CRC-32 as it goes, so the phone never holds depth twice. The writer validates every limit the Python reader enforces before touching the disk, so the app cannot produce a bundle the Mac rejects. Metadata is encoded compactly with sorted keys, unescaped slashes and raw UTF-8 so the same input always gives the same bytes, which is what makes a byte-parity test possible.

### D11. Pin the wire format from Python, not from Swift
`scripts/make_ios_writer_vector.py` builds a tiny bundle (two 16x16 frames, one float32 and one float16, four vertices, fixed matrices, depth `0.25 + i/256`, exact in both dtypes) and the JSON that describes its inputs. Swift reproduces the bytes from the JSON; Python reads them with `read_bundle`. Row-major versus column-major matrices and the simd `intrinsicMatrix` transposition are the classic silent bugs, and this test fails on either. Alternative: round-trip tests written in Swift only. Rejected: a writer and reader that share a misunderstanding agree with each other.

### D12. Save first, send second
The capture is written to `Documents/Captures/` before any request, with complete file protection and backup exclusion, so a failed send never costs a re-capture and a saved file can be shared by AirDrop to the CLI. Retention is manual: the app lists and deletes captures but never deletes on its own.

### D13. `URLSession` upload from a file, foreground only
`uploadTask(with:fromFile:)` streams the file; the request timeout is 180 s because the Mac takes 10-30 s to process. No background session (a background upload would outlive the screen the user is watching, and the response matters), no automatic retry (a 429 is the user's cue to try again), no third-party networking.

### D14. Plain HTTP on the LAN, stated openly
The token and the face data cross the Wi-Fi in clear text. This is acceptable for a trusted home network and a personal tool and is not acceptable elsewhere. The README says so, the share-sheet path avoids the network entirely, and HTTPS (a reverse proxy in front of the Mac server) is a recorded follow-up. ATS: raw IPs are outside ATS (Apple's text, one forum report), `.local` names need `NSAllowsLocalNetworking`; the plist sets the latter and never `NSAllowsArbitraryLoads`.

### D15. Settings and secrets
Non-secrets (host, subject, expression, consent, mirror) live in `UserDefaults` behind a small observable store. The token lives in the Keychain (`WhenUnlockedThisDeviceOnly`). No value from either is ever logged; the app uses `os.Logger` with fixed messages only.

### D16. XcodeGen for the project file, Swift 5 language mode
A hand-written `.pbxproj` cannot be authored or checked on this machine and merges badly, so `project.yml` generates it. It is untested here; the fallback is "New iOS App in Xcode, add the folders". Swift 5 language mode (not strict Swift 6 concurrency) keeps a first build free of unrelated concurrency diagnostics. SwiftUI is used with `ARSession` driven from a plain object, with the preview rendered from `capturedImage` instead of `ARSCNView`, to avoid SceneKit and keep mirroring under our control.

## Risks / Trade-offs

- [Depth map is mirrored or misaligned relative to the anchor and the Mac cannot tell] -> D7 on-device check, the `depth_mirrored` setting, the sticker test on the first real capture, and the golden fixture's asymmetric bump. Residual risk: a centred face makes the check inconclusive; the sticker test covers it.
- [`cameraCalibrationData` is nil, or its intrinsics do not describe the depth grid] -> the app refuses to capture instead of guessing; verified on the first device run.
- [Gate constants (0.60 agreement, 25 mm, 20 degrees, distance band) are wrong for real data] -> named constants plus a diagnostics view that prints measured values per frame, so tuning is data-driven.
- [Depth frame rate is low, so 30 distinct frames take a while] -> 20 s budget, finish with at least 12.
- [The Swift code is written without a compiler] -> keep the Kit small and its API plain; every Kit behaviour has a test the owner runs with one command; expect one fix-up round on the first `swift test` and first Xcode build, and treat the compiler output as the review.
- [XcodeGen project file untested] -> documented manual fallback; first-build checklist in `ios/README.md`.
- [Biometric data and the token on the phone] -> file protection, backup exclusion, Keychain, no analytics, no other permissions, manual deletion.
- [Plain HTTP exposes the token and face data on the LAN] -> D14; trusted network only; offline share path.
- [iOS 18.4 local-network permission regressions in the 2025 forum thread] -> the share-sheet path does not need the network; `NSAllowsLocalNetworking` is set regardless.
- [Free signing expires weekly and allows 3 apps] -> documented; rebuild and reinstall; the paid program is a separate decision.
- [`ARFrame` retention stalls the session] -> D3; copy out and drop.
- [Memory: about 37 MB of depth plus the writer] -> streaming write; one frame at a time on disk.

## Migration & Rollback Plan

- **Deploy:** nothing is deployed. The owner builds from `ios/` on a Mac; the Mac server needs only the two existing environment variables.
- **Mac repo changes:** one script and one fixture pair plus a Python test, all additive. No existing file's behaviour changes.
- **Data:** captures live on the phone under `Documents/Captures/`; deleting the app deletes them. Presets created on the Mac stay ordinary presets.
- **Rollback:** delete `ios/` and the three vector files. Nothing on the Mac depends on them.
- **Format evolution:** a bundle v2 on the Mac would bump the version; this app writes v1 and the Mac refuses anything else with `unsupported_version`, so a mismatch fails loudly.

## Open Questions

- ~~Which iOS and Xcode versions does the owner have?~~ **Answered (owner):** Apple-silicon Mac, Xcode 27.2 (27B52), Swift 6.3.2, iPhone 16 Pro on iOS 27.2.1. The 17.0 deployment target is kept as the declared minimum; it builds with this toolchain.
- Is the depth calibration non-nil from ARKit, and is the depth grid the same grid the anchor describes? **Partly answered:** a full capture completed, and the app refuses to capture without calibration, so it was non-nil and usable. Whether the depth grid and the anchor agree is only indirectly supported (the scan looks right to the owner); the Diagnostics numbers and the sticker test have not been recorded.
- What are the real depth size, depth frame rate, and `isDepthDataFiltered` on the owner's phone?
- Do `minAgreement` 0.60 and the 25 mm tolerance admit a good face and reject a bad one? (Tune from the diagnostics output.)
- ~~Is the bundle identifier free, and does Xcode accept the XcodeGen output as is?~~ **Answered (owner): no, not as is.** The first generated project needed fixes: an `AppIcon` set and, more seriously, `xcodegen` overwrote `Info.plist` (see `patch.md` P-A6 and P-A7). The plist keys now live in `project.yml`.
- Does the first send show the local-network prompt, and does a raw IP work without `NSAllowsLocalNetworking`?
- Is HTTPS worth adding if the app is ever used off the home network?
- Should the app expose the Mac's `pitch_mm` and gain? (Deferred until real captures exist.)

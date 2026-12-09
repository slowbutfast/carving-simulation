## Source material

### 2026-12-08, owner (verbatim)

> i'm thinking of developing a standalone IOS app that levereages the front facing camera and lidar sensor to scan faces that can be printed on the machine. at a high level, i just want it to 1. be loadable on iphone 2. connect to a local version of the app, run on a mac 3. scan a face that can printed as a face-up model face on the carving machine, using the built in toolpath editor.
>
> i haven't developed apps for IOS before, but the app doesn't have to do anything more than those three stated features.

> will this app have enough fidelity to scan facial expressions (e.g., broadly happy, sad, mad, etc)? of course, when translated into a textureless, single color expression that'll lead to issues, but is it enough?

> well its paid which i don't like. can you research the architecture of heges on the frontfacing camera to see how we might take inspiration from their project for our front-facing face scanning app?

> are any of these apps opensource enough to where we can just pull from their open source repos for our project?

Conclusions carried into this change:

- The app does three things only: be installable on the owner's iPhone, reach the Mac running this repo's server, and capture a face that becomes a face-up preset for the existing toolpath editor.
- The Mac side already exists (change `add-face-scan-relief-pipeline`, commits `6fc5aa1` and `0715c10`). This change builds the iPhone side against that contract and changes nothing on the Mac except one test vector (see proposal).
- "LiDAR" was a mistake in the original request; the front camera is TrueDepth. LiDAR is out of scope.
- Heges is paid and closed source, so it is a source of ideas only. No code is taken from any of the open-source repos examined (see Candidate tech).
- Expressions are held still for a couple of seconds; fine facial detail is expected to be limited by the carve, not by the scan.

### Raised but not acted on

| Raised | Why not in this change |
| :--- | :--- |
| Rear LiDAR scanning | Lower density, not usable for a self-scan, and the Mac pipeline is single-view TrueDepth relief. |
| Multi-view / full-head stitching (what Heges does) | Wrong shape for a frontal relief; the carve uses the front 35 mm of the face. Would need a different pipeline. |
| On-device meshing | The Mac does all geometry (decided in the pipeline change). |
| Screen sharing / mirror holders for self-scanning the side of the head (Heges) | A frontal self-scan faces the screen, so the live preview is already visible. |
| Bonjour discovery | Manual host entry is enough for v1. |
| Colour / texture capture | The carve is single-colour wax; the bundle format carries no colour. |
| TestFlight / App Store distribution | Needs the paid program; personal sideloading is enough. |
| Heges-style "precision" slider | The Mac exposes `pitch_mm`; surfacing it in the app is deferred until real captures show it is needed. |
| Pulling StandardCyborg fusion code | Heavy C++ multi-view stack for a problem we do not have; licence layout also unresolved (see Candidate tech). |
| Capping an open Heges STL so it can be imported | Separate small tooling change if the owner wants it; not part of the app. |

## Glossary

| Term | Means | Does NOT mean |
| :--- | :--- | :--- |
| Capture bundle (or "bundle") | The single `CSCN` binary file the app uploads: metadata, face vertices, N depth frame records, CRC-32 | An iOS **app bundle** (`.app`, `Bundle.main`). In Swift code the capture bundle is always `CaptureBundle`/`.cscn`, and "app bundle" is always written in full. |
| Depth frame | One `AVDepthData` map plus its intrinsics and the two poses, as stored in one frame record | An `ARFrame`. Several consecutive `ARFrame`s can carry the same depth map because depth arrives at a lower rate than video. |
| Capture session | One run of the app's capture screen from "Start" to a finished or aborted set of depth frames | `ARSession` (the framework object it drives) or an app launch |
| Kit | `CarverScanKit`, the Swift package holding all logic that does not import ARKit or UIKit | A third-party SDK |
| Host | The base URL of the Mac's server, for example `http://my-mac.local:8000` | The device the app runs on |
| Token | The shared secret sent as `X-Scan-Token`, equal to the Mac's `CARVER_SCAN_TOKEN` | An Apple signing token or API key |
| Face space | The `ARFaceAnchor` frame: metres, right-handed, +Y up, +Z out of the face, +X toward the viewer's right (the subject's left) | The machine frame or the preset frame |
| Reference dimensions | The pixel size that `AVCameraCalibrationData.intrinsicMatrix` is expressed at, from `intrinsicMatrixReferenceDimensions` | The depth map's own width and height (they can differ) |
| Alignment check | An on-device diagnostic comparing `ARFaceGeometry` vertex depths with the depth map, to expose a mirrored or shifted depth map | A quality gate that rewrites the bundle (it never does) |
| Personal Team | Xcode's free signing identity for an Apple ID; profiles expire after 7 days | A paid Apple Developer Program membership |
| Writer | The Swift code that serialises a `CaptureBundle` to bytes | `scan_bundle.read_bundle`, the Python reader on the Mac |

## External research

Web results are search snippets or subagent fetches; the pages were not opened by me unless stated.

| Source | What it establishes | Licence | Accessed |
| :--- | :--- | :--- | :--- |
| developer.apple.com/documentation/arkit/arframe/captureddepthdata | Depth map is available only in face-based experiences on the front TrueDepth camera, and is `nil` when no depth was captured with the current frame | Apple docs, reference only | 2026-12-08 |
| developer.apple.com/forums/thread/805839 (and 724790) | On an iPhone 14 Pro the colour image was 1440x1080 while `capturedDepthData` was always 640x480 | Forum, reference only | 2026-12-08 |
| developer.apple.com/documentation/arkit/arfaceanchor | Face anchor space is right-handed: +X to the viewer's right (the face's left), +Y up, +Z out of the face toward the viewer, metres, origin behind the face. A forum thread reports negative Z positions and a commenter suggests left-handed behaviour; no authoritative resolution was found. | Apple docs, reference only | 2026-12-08 |
| developer.apple.com/documentation/arkit/arfacetrackingconfiguration | Call `ARFaceTrackingConfiguration.isSupported` before use; iOS 14+ face tracking works on devices with the Neural Engine, iOS 13 and earlier needed TrueDepth | Apple docs, reference only | 2026-12-08 |
| developer.apple.com/documentation/avfoundation/streaming-depth-data-from-the-truedepth-camera | Apple's sample pairs depth and video through `AVCaptureDataOutputSynchronizer`; intrinsics come from `AVCameraCalibrationData`, with `intrinsicMatrixReferenceDimensions` giving the size they refer to; calibration delivery must be enabled on the video output. Does not build in the Simulator. Sample source not opened. | Apple sample code, reference only | 2026-12-08 |
| Apple documentation for `NSAllowsArbitraryLoads` / ATS (search snippet) | "The system does not provide ATS protection to connections made to ... Internet protocol (IP) addresses"; ATS applies to public host names | Apple docs, reference only | 2026-12-08 |
| developer.apple.com/forums/thread/66417 (ATS and local IP addresses) | A developer reports plain HTTP to `192.168.x.x` worked with no ATS exception in the plist | Forum, reference only | 2026-12-08 |
| CodePath ATS guide (snippet) | `NSAllowsLocalNetworking` removes ATS protections for unqualified domains and `.local` domains without disabling ATS elsewhere | Third-party guide, reference only | 2026-12-08 |
| developer.apple.com/forums/thread/788044 ("Local network prohibited", 2025) | Reports of local-network errors on iOS 18.4 even after permission was granted; the thread's advice is to add `NSAllowsLocalNetworking` | Forum, reference only | 2026-12-08 |
| developer.apple.com/support/compare-memberships | Free-tier profiles expire after 7 days; 3 apps per device | Apple docs, reference only | 2026-12-08 |
| hege.sh/faq and hege.sh (fetched in full by a subagent) | Heges describes UX only: mirror holder for self-scans with a "Mirror-scanning" toggle for a horizontally flipped model; precision settings 0.5, 0.8, 1, 2, 3, 4 mm (meaning not stated); "the more you scan a certain part ... the less noisy it gets"; the subject "absolutely needs to stay still"; no mesh repair built in (MeshLab/Meshmixer recommended); exports PLY/STL/OBJ via Files, AirDrop or a phone-hosted web page. No source links, no algorithm disclosure, ARKit not named as used. | Proprietary site, reference only | 2026-12-08 |
| github.com/StandardCyborg/StandardCyborgSDK (subagent) | `LICENSE` is MIT, (c) 2024 Standard Cyborg; README adds a prosthetics-field restriction that expired 2023-01-01; fusion code is present as source; `Licenses/` folder lists PoissonRecon, Eigen, libigl, nanoflann and others, not opened | MIT per `LICENSE` | 2026-12-08 |
| github.com/StandardCyborg/StandardCyborgCocoa (subagent) | README says MIT, root `LICENSE` says "Varies by subdirectory"; includes a `libigl/` directory whose licence was not read; maintained by volunteers only | Unresolved | 2026-12-08 |
| github.com/rudy061299/FaceScan-D (subagent) | Swift/ARKit/Metal TrueDepth point-cloud capture exporting PLY; **no LICENSE file** | None, so all rights reserved by default | 2026-12-08 |
| github.com/pycleus/ScandyCoreIOSExample (subagent) | Needs a separate proprietary `ScandyCore.framework` and a licence string obtained from the vendor | Proprietary | 2026-12-08 |
| github.com/Erkaman/StandardCyborgSDK | **Failed lookup:** HTTP 404 | n/a | 2026-12-08 |
| Search for Apple's `NSLocalNetworkUsageDescription` documentation | **Failed lookup (twice):** the key itself is not explained by any result. The 2025 forum thread above is the only local-network evidence. | n/a | 2026-12-08 |
| Search for the TrueDepth depth frame rate under `ARFaceTrackingConfiguration` | **Failed lookup:** no result states it. | n/a | 2026-12-08 |

## Candidate tech

| Option | Decision | Reason | Date |
| :--- | :--- | :--- | :--- |
| Swift 5.9+ with SwiftUI | Adopted | Native, no cross-platform layer; TrueDepth depth is unreachable from Safari or React Native without a native module | 2026-12-08 |
| `ARSession` with `ARFaceTrackingConfiguration` | Adopted | Gives the face-anchor pose and face geometry that the Mac contract needs, plus `capturedDepthData` | 2026-12-08 |
| `AVCaptureSession` + `AVCaptureDataOutputSynchronizer` (Apple sample) | Rejected for capture | ARKit owns the front camera while a face-tracking session runs, and we need `ARFaceAnchor`. Kept as reference for calibration handling. | 2026-12-08 |
| `ARSCNView` / SceneKit for the preview | Rejected | Extra framework for a flat camera image; the preview is `capturedImage` -> `CIImage` -> SwiftUI `Image`, which also keeps mirroring under our control. Whether SceneKit is deprecated on the owner's iOS was not checked. | 2026-12-08 |
| Swift package `CarverScanKit` (pure logic) plus a thin app target | Adopted | Writer, math, gates and networking can be unit-tested with `swift test` on a Mac with no Simulator or phone; only capture needs a device | 2026-12-08 |
| XcodeGen `project.yml` to generate the Xcode project | Adopted, tentative | A hand-written `.pbxproj` cannot be authored or validated on this Linux sandbox and merges badly; XcodeGen is a dev-only tool. Not run here. Fallback: create an iOS App in Xcode and add the folders. | 2026-12-08 |
| Hand-authored `.pbxproj` | Rejected | Cannot be validated here | 2026-12-08 |
| `URLSession` for upload | Adopted | No third-party networking; `uploadTask(with:fromFile:)` streams from disk | 2026-12-08 |
| Keychain for the token | Adopted | A shared secret does not belong in `UserDefaults`; Keychain under free signing is unverified (see assumptions) | 2026-12-08 |
| Any third-party Swift package | Rejected | Nothing needed; every dependency is a maintenance and licence liability for a personal tool | 2026-12-08 |
| StandardCyborgSDK / Cocoa fusion code | Rejected | Multi-view C++ reconstruction we do not need; licence layout (MIT file, README clause, bundled libraries) unresolved; volunteer-maintained | 2026-12-08 |
| FaceScan D | Rejected for reuse; reading allowed | No licence, so no copying | 2026-12-08 |
| ScandyCore | Rejected | Proprietary binary and vendor licence | 2026-12-08 |
| Bonjour / `NWBrowser` discovery | Deferred | Manual host entry first | 2026-12-08 |

## Patterns adopted

- **Mirror toggle** (Heges): a setting that declares a horizontally flipped depth map, mapped to the bundle's existing `depth_mirrored` field. Lands in `Settings` and the writer's metadata.
- **More frames, less noise; hold still** (Heges FAQ): the app collects a fixed burst of de-duplicated depth frames while the face stays steady, rather than one shot. Lands in the capture controller and gates.
- **Synchronised depth with calibration, intrinsics at reference dimensions** (Apple's TrueDepth sample): read `intrinsicMatrixReferenceDimensions` and write it to `ref_width`/`ref_height`; never pre-scale `K`. Lands in the frame builder.
- **Review before send** (Heges "Share/Files" flow): captures are saved to disk first, and sending is a separate action, so a bad scan never has to be re-captured to be retried.
- **Own the file, share it** (Heges, Files app and AirDrop): a saved capture can be handed to any Mac via the share sheet and imported by `scripts/scan_to_preset.py`, with no network needed.

No source code from any examined repository is adopted; every item above is an approach.

## Verified facts

| Claim | Value | How verified | Date | Volatility |
| :--- | :--- | :--- | :--- | :--- |
| The Mac contract the writer must meet | Layout, limits, conventions, `depth_mirrored`, fixture orientation | Read `openspec/changes/add-face-scan-relief-pipeline/ios-writer-contract.md` in full | 2026-12-08 | stable until the bundle version changes |
| Upload route behaviour | `POST /api/scans`; headers `X-Scan-Token`; order 404 / 503 / 401 / 413 / 429 / 413 / 422; success 201 `{id, slug, label, path, metrics}`; errors `{code, message}` plus `value`/`threshold` for quality failures; `Retry-After: 1` on 429; cap 50 MiB | Read `server_support/scan_upload.py` in full | 2026-12-08 | stable |
| The Mac side passes its tests | 568 tests OK, 28 skipped, status 0 | Ran `scripts/safe-test.sh` (default tier) | 2026-12-08 | decays |
| This sandbox cannot build Swift | No `swift`, `swiftc`, `xcodebuild` or `xcodegen`; Linux aarch64 | `which` returned nothing; `uname -sm` | 2026-12-08 | stable for this sandbox |
| Bundle size arithmetic | One 640x480 float32 frame is 1,228,800 bytes; 30 frames is 36.9 MB, under the 52,428,800-byte cap; 60 would not fit | Arithmetic from the format; cap read in `scan_upload.py` | 2026-12-08 | stable |
| Face anchor axes | +X viewer's right, +Y up, +Z out of the face | Apple docs per search summary (page not opened); matches the contract | 2026-12-08 | stable |
| `capturedDepthData` is face-tracking only and can be nil | As stated | Apple docs per search snippet | 2026-12-08 | stable |
| Free signing | 7-day profiles, 3 apps per device | Apple page per search snippet | 2026-12-08 | decays |
| Heges ships no mesh repair and exposes a mirror toggle | As quoted above | Subagent read both Heges pages in full | 2026-12-08 | decays |

## Unverified assumptions

| Assumption | Cost to check |
| :--- | :--- |
| `ARFrame.capturedDepthData.cameraCalibrationData` is non-nil and its `intrinsicMatrix` matches the depth map | One device run, printing the value. The app refuses to capture if it is nil, rather than guessing. |
| ARKit's depth map is aligned to the pixel grid that the face anchor and camera pose describe (not a separate IR frame needing extrinsics) | Device run with the sticker test from `ios-writer-contract.md` plus the on-device alignment check |
| Depth arrives at a lower rate than video, so consecutive `ARFrame`s repeat a depth map | Print `capturedDepthDataTimestamp` over 60 frames; the app de-duplicates on it either way |
| The depth map is 640x480 on the owner's phone | Print `CVPixelBufferGetWidth/Height` on device. The writer handles any size from 16 to 1024. |
| `AVDepthData.converting(toDepthDataType: kCVPixelFormatType_DepthFloat32)` yields metres | Device run; compare with the 0.25-0.5 m face distance |
| `AVDepthData.isDepthDataFiltered` can be influenced for ARKit depth, and filtering is on by default | Print it on device; no API is assumed |
| `NSAllowsLocalNetworking` is needed only for `.local` hosts; raw IPs work without it (Apple's ATS text and one forum post say so) | One device run against `http://192.168.x.x:8000` and one against `http://<mac>.local:8000` |
| The first request triggers the iOS local-network permission prompt, and `NSLocalNetworkUsageDescription` is required | One device run; the key is included regardless |
| iOS 18.4 local-network errors (the 2025 forum thread) do not affect the owner's phone | Run on the actual phone and iOS version |
| Keychain read/write works under a Personal Team | One device run |
| `Float16` is available in Swift on the owner's device and Xcode | Compile and run; float32 is the default, so it is only needed for oversized depth maps. **Result (owner):** compiles and `swift test` passes 76/76 on an Apple-silicon Mac; not available on Intel Macs. The float16 path on a device was not exercised (a normal capture uses float32) |
| XcodeGen output builds and runs with no manual edits | Run `xcodegen` on the Mac. **Result (owner): false.** It needed an AppIcon set and the plist keys moved into `project.yml` (`patch.md` P-A6, P-A7) |
| The owner's iOS version and Xcode version | **Resolved (owner):** Xcode 27.2 (27B52), Swift 6.3.2, iPhone 16 Pro, iOS 27.2.1; deployment target stays iOS 17.0 as the declared minimum |
| Per-vertex agreement between `ARFaceGeometry` and depth can tell a mirrored depth map from an unmirrored one when the face is off centre | Device run with the face deliberately off centre |

## Superseded claims

| Believed | Why wrong | Replaced by |
| :--- | :--- | :--- |
| Heges has "ARKit-less tracking" and "full stitching" | The first part had no source; the FAQ says nothing about ARKit or tracking. Only "stitching into one surface" is reasonable to say, and even that is inferred from the UX. | Heges is treated as a UX reference only; its internals are unknown |
| NSAllowsLocalNetworking may not cover raw `192.168.x.x` addresses, so the app may need a `.local` name or an exception | Apple's ATS text says ATS does not protect IP-address connections at all, and a forum post reports plain HTTP to a LAN IP working. `NSAllowsLocalNetworking` is the key for `.local` and unqualified names. | Both are listed in Info.plist; a device run settles it |
| `ARFaceGeometry` is only useful for the mask | It is also the on-device ground truth for the alignment check (vertex depth vs depth map) | The alignment check requirement |
| The face anchor's handedness is only derived | Apple's docs state +X viewer's right, +Y up, +Z out; a forum thread disputes it | Documented, but still confirmed by the on-device sticker test |
| A Heges STL could be tried as a stand-in for a scan | The Mac importer requires a watertight mesh and Heges has no repair; the stand-in needs a capping step | Out of scope here (Raised but not acted on) |

## Links out

- Mac contract: `openspec/changes/add-face-scan-relief-pipeline/` (`specs/face-scan-capture-bundle/spec.md`, `ios-writer-contract.md`, `verification.md`)
- Mac code: `scan_bundle.py`, `scan_relief.py`, `server_support/scan_upload.py`, `scripts/scan_to_preset.py`
- Fixture: `tests/fixtures/scan_bundle_golden.{bin,json}`, `tests/_scan_synth.py`
- Test policy: `AGENTS.md`, `scripts/safe-test.sh`

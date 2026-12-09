# Carver Scan for iPhone

This is the phone side of the face-scan pipeline. It captures a short burst of
TrueDepth depth frames, writes a `CSCN` version 1 capture bundle, saves it in
the app's Documents directory, and can send it to the Mac server's
`POST /api/scans` endpoint. The Mac does all geometry; this app only captures
and delivers. The bundle format is defined in
`openspec/changes/add-face-scan-relief-pipeline/specs/face-scan-capture-bundle/spec.md`.

The app is deliberately small and dependency-free. `CarverScanKit` holds the
logic that can be tested on a Mac with `swift test`; `CarverScan` holds the
`ARSession` driver and the SwiftUI screens.

## First run, in order

1. **Install Xcode** from the App Store (a current release that supports iOS 17
   or newer) and open it once so it finishes installing components.
2. **Install XcodeGen** with Homebrew: `brew install xcodegen`. It is a
   development tool only; the app does not depend on it at runtime.
3. **Generate the project**: from this `ios/` directory run `xcodegen`. This
   creates `CarverScan.xcodeproj`, which is git-ignored.
4. **Open the project**: `open CarverScan.xcodeproj`.
5. **Choose your Personal Team**: select the `CarverScan` target, open
   *Signing & Capabilities*, tick *Automatically manage signing*, and choose
   your Apple ID's **Personal Team**. If Xcode says the bundle identifier is
   taken, change `PRODUCT_BUNDLE_IDENTIFIER` in `project.yml`, rerun
   `xcodegen`, and try again. No team ID or provisioning profile is committed.
6. **Plug in the iPhone** with a cable and select it as the run destination.
7. **Enable Developer Mode on the phone**: *Settings > Privacy & Security >
   Developer Mode*, turn it on, and restart the phone when asked.
8. **Run** the `CarverScan` scheme from Xcode. On first launch, trust the
   developer certificate under *Settings > General > VPN & Device Management*.
9. **Start the Mac server** from the repository root with the two scan
   variables set:
   `CARVER_ALLOW_SCAN_UPLOAD=1 CARVER_SCAN_TOKEN=<your-token> .venv/bin/uvicorn server:app --host 0.0.0.0 --port 8000`.
   `--host 0.0.0.0` is required: uvicorn binds `127.0.0.1` by default, which the
   phone cannot reach. Allow incoming connections if macOS asks.
10. In the app's Settings, enter the Mac's host (for example
    `http://192.168.1.20:8000` or `http://my-mac.local:8000`), the same token,
    a subject name, and turn consent on.

Free signing (a Personal Team) expires after **7 days**: rebuild and reinstall
from Xcode to renew it. A free account also allows three sideloaded apps per
device. The **Simulator** has no TrueDepth camera, so capture, calibration and
the alignment check only work on a real Face ID iPhone. You can still build and
run the unit tests without a phone.

## Plain HTTP warning

The app sends the token and face depth to the Mac over plain **HTTP** on your
local network. That is acceptable only on a trusted home network and for a
personal tool; the data is not encrypted in transit. Do not use it on public
Wi-Fi. If you need to send off the home network, put an HTTPS reverse proxy in
front of the Mac server first (a recorded follow-up, not part of this version).
The offline share path below avoids the network entirely.

## First-capture checks

Before trusting a scan for a carve, check the first real capture:

- In **Diagnostics**, record the depth map size, the calibration reference
  dimensions (or "missing"), `isDepthDataFiltered`, and the measured depth frame
  rate. `missing` calibration means the app will refuse to capture.
- Hold the phone about 30-50 cm from the face. The counter should rise to 30
  within the 20-second window; if the face is too close or too far the status
  line names the reason.
- Hold the face in the left third, then the right third, of the preview. The
  alignment chip should say "Depth matches" in both positions. If it says
  "Probably mirrored", turn on *Depth is mirrored* in Settings and repeat the
  check; the diagnostic never changes the setting by itself.
- Do the sticker test from `ios-writer-contract.md`: put a sticker on the
  subject's left cheek, capture, import the bundle with
  `scripts/scan_to_preset.py`, and confirm the sticker is on the +X side, the
  nose is the highest point near x = 0, and the forehead is at +Y.
- Send once over the LAN and confirm the local-network prompt appears once and
  the result sheet reports the preset id and metrics.
- Open `http://<mac-ip>:8000/viewer.html` after sending to preview the new scan
  on the Mac; the viewer needs no app change and appears in the preset list.

## Offline path (AirDrop)

Captures are saved before any network request and are never deleted
automatically. To move one without the network: open **Captures**, choose
**Share** on a saved capture, AirDrop it to the Mac (or save it to Files), then
run `scripts/scan_to_preset.py <file>` on the Mac. That path needs no server and
no local-network permission.

## If XcodeGen does not work

The `project.yml` is untested on the owner's Mac; the sandbox has no Xcode. If
`xcodegen` fails, use the manual fallback: in Xcode choose
**File > New iOS App**, name it `CarverScan`, choose SwiftUI and Swift, then add
the `CarverScan` folder to the target and add the local Swift package at
`CarverScanKit`. Keep the plist keys from `CarverScan/Info.plist` and iPhone
portrait only. Then run `swift test` in `CarverScanKit` and build the app as
usual.

## If Xcode says the phone "needs to be unlocked"

If Xcode reports that the iPhone needs to be unlocked to enable development
services while it is unlocked, the usual cause is that Xcode has not mounted the
Developer Disk Image on the phone (`xcrun devicectl list devices` shows
`connected (no DDI)`). Mount it, then run again:

```bash
xcrun devicectl device info ddiServices --device <device-id> --auto-mount-ddis
```

This fix was reported by the owner's own first run; it is not part of the app.

## Tests and build commands

On a Mac, with no phone attached:

```bash
cd ios/CarverScanKit
swift test
```

`swift test` needs an Apple-silicon Mac. The writer uses Swift's `Float16`, which
does not exist on Intel Macs, so on an Intel Mac the Kit fails to compile with a
"'Float16' is unavailable" error. That is a known limit, not a bug in your setup;
the app itself is unaffected because the phone is arm64. The unverified first
build may also need a small fix-up round; paste any compiler errors back.

Then compile the app target:

```bash
cd ios
xcodegen
xcodebuild -project CarverScan.xcodeproj -scheme CarverScan \
  -destination 'generic/platform=iOS' CODE_SIGNING_ALLOWED=NO build
```

On Linux, only the Python parity tests run:

```bash
scripts/safe-test.sh tests/test_ios_writer_vector.py tests/test_ios_project_files.py
```

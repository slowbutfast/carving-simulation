## ADDED Requirements

Scenarios tagged **[Kit]** are unit tests of pure `CarverScanKit` code, runnable with `swift test` on a Mac with no phone or Simulator. Scenarios tagged **[Device]** need a Face ID iPhone.

### Requirement: Device support and permission
Before showing the capture screen the app SHALL check `ARFaceTrackingConfiguration.isSupported`. On an unsupported device it SHALL show a message naming the missing capability and SHALL NOT create an `ARSession`. When camera permission is denied it SHALL show a message with a button that opens the app's page in iOS Settings, and SHALL NOT start a capture. The app SHALL declare `front-facing-camera` and `arkit` in `UIRequiredDeviceCapabilities`.

#### Scenario: Unsupported device **[Device]**
- **WHEN** the app runs on a device where `isSupported` is false
- **THEN** the capture screen shows the not-supported message and no `ARSession` is created

#### Scenario: Camera permission denied **[Device]**
- **WHEN** the user has denied camera access
- **THEN** pressing Start does nothing except show the Settings prompt, and no frames are collected

### Requirement: Frame admission gates
`FrameGate.evaluate` SHALL decide, for each candidate depth frame, whether it is admitted, and SHALL return a reason when it is not. A frame SHALL be admitted only when all of the following hold: the face anchor is tracked; a depth map is present; depth calibration data is present; the median camera-space depth of the face-geometry vertices lies within 0.25-0.60 m; the angle between the face's outward axis and the direction to the camera is at most 20 degrees; and the depth agreement (next requirement) is at least `minAgreement` (default 0.60). The distance, angle and agreement limits SHALL be named constants in the Kit, documented as unverified defaults to be tuned on a device.

#### Scenario: Tracked frontal frame at 35 cm is admitted **[Kit]**
- **WHEN** a frame has a tracked anchor, depth and calibration present, median vertex depth 0.35 m, face angle 5 degrees and agreement 0.9
- **THEN** `evaluate` returns admitted

#### Scenario: Too far, too close **[Kit]**
- **WHEN** median vertex depth is 0.70 m, or 0.15 m, and everything else passes
- **THEN** `evaluate` returns rejected with reasons `tooFar` and `tooClose` respectively

#### Scenario: Turned away **[Kit]**
- **WHEN** the face angle is 35 degrees and everything else passes
- **THEN** `evaluate` returns rejected with reason `turnedAway`

#### Scenario: Missing inputs **[Kit]**
- **WHEN** the anchor is not tracked, or depth is nil, or calibration is nil
- **THEN** `evaluate` returns rejected with reasons `notTracked`, `noDepth` and `noCalibration` respectively, checked in that order

### Requirement: Depth agreement measure
`DepthAgreement.measure` SHALL project each `ARFaceGeometry` vertex into the depth map, using the frame's two poses and the depth intrinsics rescaled by `width / ref_width` and `height / ref_height`, and SHALL return the fraction of vertices whose nearest depth sample is finite, positive and within 25 mm of the vertex's camera-space depth. It SHALL take a `mirrored` flag that samples the horizontally flipped depth map instead. Vertices that project outside the map SHALL count as disagreeing.

#### Scenario: Synthetic surface agrees **[Kit]**
- **WHEN** a depth map is rendered from the same vertices with the same poses and intrinsics
- **THEN** `measure(mirrored: false)` returns at least 0.99

#### Scenario: Off-centre face distinguishes the flip **[Kit]**
- **WHEN** the face is centred 120 px left of the image centre and the depth map is horizontally flipped
- **THEN** `measure(mirrored: false)` is below 0.4 and `measure(mirrored: true)` is at least 0.99

#### Scenario: Outside the image **[Kit]**
- **WHEN** every vertex projects outside the depth map
- **THEN** `measure` returns 0

### Requirement: Alignment self-check
The app SHALL show a diagnostic, computed from the first admitted frames, with exactly one of four states: `aligned` when the un-mirrored agreement exceeds the mirrored agreement by at least 0.15; `probablyMirrored` when the mirrored agreement exceeds it by at least 0.15; `inconclusive` otherwise; and `noDepth` when there is no usable frame. `probablyMirrored` SHALL tell the user to change the "Depth is mirrored" setting. The check SHALL be display-only and SHALL NOT change the setting, the frames or the written bundle.

#### Scenario: Mirrored depth is flagged **[Kit]**
- **WHEN** the un-mirrored agreement is 0.30 and the mirrored agreement is 0.95
- **THEN** the state is `probablyMirrored`

#### Scenario: Centred face is inconclusive **[Kit]**
- **WHEN** both hypotheses score 0.92
- **THEN** the state is `inconclusive` and the message asks the user to move their face off centre

#### Scenario: Diagnostic never edits the setting **[Kit]**
- **WHEN** the state is `probablyMirrored`
- **THEN** `Settings.depthMirrored` is unchanged and a bundle built afterwards reflects the unchanged setting

### Requirement: De-duplicated depth burst
A capture session SHALL collect up to 30 admitted depth frames. A frame SHALL be skipped when its `capturedDepthDataTimestamp` equals that of the previous admitted frame, because consecutive `ARFrame`s can repeat the same depth map. The session SHALL finish when it has 30 frames, or when 20 seconds have elapsed and it has at least 12, in which case it SHALL tell the user the count. With fewer than 12 after 20 seconds it SHALL fail, keep nothing, and say which gate rejected the most frames.

#### Scenario: Repeated depth timestamps **[Kit]**
- **WHEN** 90 candidate frames carry only 30 distinct depth timestamps, all otherwise admissible
- **THEN** the collector holds exactly 30 frames and no two share a timestamp

#### Scenario: Timeout with enough frames **[Kit]**
- **WHEN** 20 seconds elapse with 15 admitted frames
- **THEN** the session finishes with 15 frames and reports "15 frames"

#### Scenario: Timeout with too few **[Kit]**
- **WHEN** 20 seconds elapse with 8 admitted frames, 60 rejected as `tooFar`
- **THEN** the session fails, discards the frames, and names `tooFar`

### Requirement: Calibration is required
When frames have a tracked face and depth but `cameraCalibrationData` is nil for 3 consecutive seconds, the session SHALL abort with a message that depth calibration is unavailable on this device, and SHALL NOT substitute colour-camera intrinsics.

#### Scenario: Calibration never arrives **[Kit]**
- **WHEN** the gate rejects every frame for 3 seconds with reason `noCalibration`
- **THEN** the session aborts with the calibration message and no frames are kept

### Requirement: Frame budget
`FramePlan.make` SHALL choose the depth sample type and frame count so the finished bundle does not exceed 48 MiB. It SHALL prefer float32 at the requested frame count, fall back to float16 when float32 does not fit, then reduce the frame count (never below 12), and SHALL fail with a clear error when even 12 float16 frames do not fit.

#### Scenario: Typical 640x480 burst **[Kit]**
- **WHEN** the depth map is 640x480 and 30 frames are requested
- **THEN** the plan is float32 and 30 frames (about 36.9 MB of depth)

#### Scenario: Oversized depth maps **[Kit]**
- **WHEN** the depth map is 1024x1024 and 30 frames are requested
- **THEN** the plan is float16 with 24 frames

#### Scenario: Nothing fits **[Kit]**
- **WHEN** a 12-frame float16 bundle would exceed 48 MiB
- **THEN** `make` fails with a budget error

### Requirement: Depth values are passed through unfiltered
The app SHALL convert each depth map to Float32 metres (`kCVPixelFormatType_DepthFloat32`) and copy it row by row, honouring `bytesPerRow` padding, with top row first. It SHALL NOT filter, clamp or fill samples: NaN, infinity, zero and negative values are written as received, because the Mac drops them.

#### Scenario: Row padding is honoured **[Kit]**
- **WHEN** a pixel buffer has `bytesPerRow` larger than `width * 4`
- **THEN** the extracted samples equal the unpadded logical rows in order

#### Scenario: Invalid samples survive **[Kit]**
- **WHEN** a map contains NaN, 0 and -1
- **THEN** the extracted array contains the same three values

### Requirement: Live preview is display-only
The capture screen SHALL show the front camera image as a selfie-style preview and SHALL show the gate status and frame count. Preview orientation and mirroring SHALL have no effect on any value written to the bundle.

#### Scenario: Preview mirroring does not leak into the bundle **[Kit]**
- **WHEN** the same captured frames are written with the preview mirrored and with it not mirrored
- **THEN** the two bundles are byte-identical

### Requirement: Diagnostics screen
The app SHALL provide a Diagnostics screen, reachable from Settings, that shows while a session runs: the depth map width and height; the calibration reference dimensions or "missing"; `isDepthDataFiltered`; the measured depth frame rate over the last 60 frames; and, for the latest candidate frame, the median vertex depth, the face angle, the as-is and mirrored agreement values, and the gate result. It SHALL show no token, host or subject value, and SHALL write nothing to disk.

#### Scenario: Fields are formatted from a candidate frame **[Kit]**
- **WHEN** a `DiagnosticsSnapshot` is built from a frame with depth 640x480, reference 1920x1440, median depth 0.352 m, angle 6.4 degrees and agreements 0.91 and 0.34
- **THEN** its text lines read `640x480`, `1920x1440`, `0.352 m`, `6.4 deg`, `0.91` and `0.34`

#### Scenario: Missing calibration is explicit **[Kit]**
- **WHEN** the snapshot is built from a frame with no calibration
- **THEN** the reference dimensions line reads `missing` and the gate result names `noCalibration`

#### Scenario: Read off a real device **[Device]**
- **WHEN** the screen is opened during a live session on the owner's phone
- **THEN** the numbers are readable and are copied into `verification.md` as the first-device facts

#### Scenario: Live capture on a real face **[Device]**
- **WHEN** the owner holds the phone 30-50 cm from their face and presses Start
- **THEN** the frame counter rises to 30 within the timeout and the preview shows their face

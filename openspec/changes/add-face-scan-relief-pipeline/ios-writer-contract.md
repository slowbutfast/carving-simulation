# iOS capture writer contract (follow-up change)

Status: note for the follow-up iOS change. Nothing in this change builds the
Swift app; this file records what the writer must produce so the Mac reader,
`scan_bundle.py`, and the golden fixture are the acceptance test.

Sources of truth, in order: `specs/face-scan-capture-bundle/spec.md` (the
contract), `scan_bundle.py` (the reader), `tests/_scan_synth.py` (the only
writer that exists today, written from the spec rather than the reader), and
`tests/fixtures/scan_bundle_golden.{bin,json}` (the pinned bytes).

## Container bytes (little-endian)

| Offset | Field |
| :--- | :--- |
| 0 | magic `CSCN` (4 bytes) |
| 4 | `u16 version` = `1` |
| 6 | `u16 reserved` = `0` |
| 8 | `u32 meta_len`, then `meta_len` bytes of UTF-8 JSON (one object) |
| — | `u32 vertex_count`, then `vertex_count * 3` `f32` face-space vertices, metres |
| — | `u32 frame_count`, then that many frame records |
| — | `u32` CRC-32 (zlib polynomial) over every preceding byte |

A frame record is `u16 width`, `u16 height`, `u8 dtype` (`0` float32, `1`
float16), `u8 flags` (`0`), `u16 reserved` (`0`); nine `f32` intrinsics
row-major at a reference resolution; `u16 ref_width`, `u16 ref_height`; sixteen
`f32` `anchor_world_from_face` and sixteen `f32` `camera_world_from_camera`,
both **column-major**; then `width * height` depth samples, row-major, top row
first, in metres.

Metadata keys are fixed: `subject` (1-64 chars), `consent` (must be `true`),
`captured_at` (ISO-8601), optional `expression` (<= 32), `device` (<= 64) and
`depth_mirrored` (bool, default false). Unknown keys are refused: a typo cannot
silently drop provenance.

Limits checked before any allocation: blob <= 50 MiB, `vertex_count` <= 4,096,
`frame_count` 1-60, `width`/`height` 16-1024, reference sides 16-8,192,
`meta_len` <= 65,536. Depth samples are **not** filtered on the Mac's behalf of
the writer: NaN, infinity, zero and negative samples are legal payload and are
dropped by `scan_relief` (valid range 0.15-1.0 m).

## Conventions, fixed by the contract

The reader applies each of these exactly once and never auto-detects a
deviation; a phone-side deviation must be fixed in the Swift writer.

- **Depth units and layout**: metres along the camera's optical axis, top row
  first, row-major.
- **Depth space is CV-style**: `+X` right, `+Y` down, `+Z` forward, with
  `u = fx * X / Z + cx` and `v = fy * Y / Z + cy`.
- **Poses are ARKit-style**: `camera_world_from_camera` is `+X` right, `+Y` up,
  `+Z` toward the viewer, so a point at depth `d` sits at `-d` along camera
  `+Z`. `scan_relief.frame_points_mm` converts once by negating Y and Z.
- **`anchor_world_from_face`** is the `ARFaceAnchor` transform, in metres; face
  vertices are in that same face space, in metres. Face space is `+Z` out of
  the face, `+Y` up, right-handed, so `+X` is the subject's left
  (`research.md`); the reader forms `inv(anchor) @ camera @ p_camera` and
  converts to millimetres.
- **Intrinsics are expressed at the reference resolution** and are rescaled by
  `width / ref_width` and `height / ref_height`
  (`FrameRecord.effective_intrinsics`). Fill `ref_width`/`ref_height` from
  `AVCameraCalibrationData.intrinsicMatrixReferenceDimensions`; do not
  pre-rescale `K`.
- **The one reader-side switch is `depth_mirrored`**: when true, each depth map
  is flipped left-to-right (`np.fliplr`) before unprojection, which makes a
  mirrored capture produce the same relief as the unmirrored bundle of the
  flipped data. It is a statement by the writer about its own data, not a Mac
  heuristic.
- **No auto-detect heuristics anywhere.** A mirrored or vertically inverted face
  passes every quality gate, so the only defences are the numeric fixture and
  the on-device check below (architecture.md D3 and Risks).

## The golden fixture's expected orientation

`tests/fixtures/scan_bundle_golden.bin` (SHA-256
`2df8a4cc4e8b587a862764166ff19c0c38fe9d321e55e5ad66f9a30df83c4480`, 1,034,329
bytes) is 8 frames of 224x288 float16, reference 448x576, focal 888, 0.35 mm
noise, 1 % dropout, seed 20261208, with a 48-vertex ring spanning +/-60 mm in x
and +/-80 mm in y.

Its analytic surface (`tests/_scan_synth.FaceSurface`) is a dome plus a nose
apex at `y = +12`, brows at `y = +36`, a mouth groove at `y = -38`, and **one
asymmetric 3.5 mm bump centred at face-space `(x = +35 mm, y = -10 mm)`**.

After the pipeline the preset is face-up: **face toward +Z, forehead toward
+Y, `+X` to the subject's left**. Therefore:

- the highest vertex is the nose, near `x = 0` (the test allows `|x| < 15` and
  `y > -10` to tolerate the 0.75 mm grid);
- the bump is at `(+35, -10)` — **the subject's left cheek, the viewer's right**
  when looking at the face from `+Z`, below and lateral to the nose, between
  the nose base and the mouth.

`tests/test_scan_relief.py::SolidTest::test_orientation_is_face_up_and_forehead_positive`
pins exactly that: `height(35, -10) - height(35, +10) > 2 mm` and
`height(35, -10) - height(-35, -10) > 2 mm`. A writer that mirrors X puts the
bump at `(-35, -10)`; a writer that flips Y puts it at `(+35, +10)`; either
fails the test. The same check, with a physical mark instead of the synthetic
bump, is the acceptance test for a real capture.

Note the fixture's own dimensions are a test compromise (a 224x288 map at 0.4 m
gives about 0.9 mm per pixel, which feeds a 0.75 mm relief grid); they are not a
statement about a real `AVDepthData` resolution.

## Verifying a real capture (writer, first run)

1. Put a small asymmetric mark (a sticker) on the subject's **left** cheek.
2. Capture with `depth_mirrored = false` and import the bundle
   (`scripts/scan_to_preset.py <bundle> --out-dir /tmp/scan-check`).
3. Open the STL: the mark must appear on the cheek at `+X` (viewer's right),
   the nose must be the highest point near `x = 0`, and the forehead must be at
   `+Y`. If the mark lands at `-X`, the depth map is mirrored relative to the
   face anchor: fix the writer's handedness, or declare `depth_mirrored = true`
   only if the flip is exactly that, then re-run.
4. Compare the frame statistics with the fixture (`tests/fixtures/scan_bundle_golden.json`:
   30-32k observed pixels per frame, depth 0.32-0.40 m at a 0.4 m standoff) and
   record the real numbers.

## Open questions inherited (architecture.md risks, research.md unverified)

- **Real depth resolution**: assumed 640x480; confirm `AVDepthData.depthDataMap`
  dimensions on the owner's phone. The bundle already carries width/height and
  reference dimensions, so either value is representable.
- **Noise**: single-frame noise is assumed about 1 mm at 25-50 cm (the fixture
  uses 0.35 mm). If it is much worse, median fusion still works but the default
  frame count (about 30, max 60) and the coverage gate need re-checking.
- **Intrinsics reference dimensions**: assumed to differ from the depth map size
  and to need rescaling. Read
  `AVCameraCalibrationData.intrinsicMatrixReferenceDimensions` on device; the
  Mac rescales from whatever the bundle declares.
- **On-device smoothing**: `AVDepthData` smoothing may or may not be
  disableable on current iPhones. If it cannot be disabled, fusion still works
  but the relief is less sharp; no Mac-side change.
- **Handedness and mirroring on a real capture**: whether front-camera depth
  arrives mirrored relative to the face anchor is unverified; the on-device
  check above settles it. A wrong choice produces a plausible face that passes
  every gate, which is why this cannot be deferred.
- **Depth can be absent**: ARKit's `capturedDepthData` is nil when face
  tracking is lost; the writer should drop those frames (the bundle requires at
  least one frame) rather than pad them.

## Writer implementation and contract vector (follow-up change)

The Swift writer that consumes this contract is specified in
`openspec/changes/add-ios-face-scan-app/` (the `CarverScanKit` package under
`ios/CarverScanKit`). Its byte vector is
`tests/fixtures/ios_writer_vector.bin`, described by
`tests/fixtures/ios_writer_vector.json` and generated by
`scripts/make_ios_writer_vector.py`; the Python test
`tests/test_ios_writer_vector.py` checks that `scan_bundle.read_bundle` parses
it and that regeneration reproduces the checked-in bytes. The Swift
`ContractVectorTests` rebuilds the same inputs from the JSON. This pointer adds
no contract text above and changes nothing in the format.

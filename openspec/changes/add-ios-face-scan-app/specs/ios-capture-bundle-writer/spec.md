## ADDED Requirements

The authoritative format is `specs/face-scan-capture-bundle/spec.md` in change `add-face-scan-relief-pipeline`. This capability only defines how the Swift writer meets it. All scenarios are **[Kit]** unless tagged otherwise: they run with `swift test` on a Mac.

### Requirement: Byte-exact container
`CaptureBundleWriter` SHALL emit the container in this order, little-endian: magic `CSCN`; `u16` version `1`; `u16` reserved `0`; `u32` `meta_len` and the UTF-8 metadata JSON; `u32` `vertex_count` and the face-space vertices as `f32` triples in metres; `u32` `frame_count` and the frame records; a final `u32` CRC-32 (zlib polynomial) over every preceding byte. The CRC SHALL be implemented in the Kit without external dependencies and SHALL equal `0xCBF43926` for the ASCII input `123456789`.

#### Scenario: CRC known answer
- **WHEN** the Kit CRC-32 is computed over the bytes of `123456789`
- **THEN** it returns `0xCBF43926`

#### Scenario: Trailer covers everything
- **WHEN** a bundle is written and one byte before the trailer is changed
- **THEN** recomputing the CRC over all but the last four bytes no longer equals the stored trailer

### Requirement: Frame record layout and matrix order
Each frame record SHALL be written as `u16` width, `u16` height, `u8` dtype (`0` float32, `1` float16), `u8` flags `0`, `u16` reserved `0`; nine `f32` intrinsics in **row-major** order; `u16` `ref_width`, `u16` `ref_height`; sixteen `f32` `anchor_world_from_face` and sixteen `f32` `camera_world_from_camera`, both **column-major**; then `width * height` samples row-major, top row first, in metres. The writer SHALL convert `AVCameraCalibrationData.intrinsicMatrix` (a `simd_float3x3`, stored by column) to row-major `[fx, s, cx, 0, fy, cy, 0, 0, 1]`, and SHALL write each `simd_float4x4` column by column.

#### Scenario: Intrinsics are transposed from simd storage
- **WHEN** an intrinsic matrix with `fx = 888`, `fy = 889`, `cx = 224`, `cy = 288`, skew 0 is written
- **THEN** the nine floats in the record are `888, 0, 224, 0, 889, 288, 0, 0, 1`

#### Scenario: Pose matrices are column-major
- **WHEN** a `simd_float4x4` with translation `(0.1, 0.2, 0.3)` is written
- **THEN** floats 12, 13, 14, 15 of the sixteen are `0.1, 0.2, 0.3, 1`

#### Scenario: Both dtypes
- **WHEN** one frame is written as float32 and another as float16
- **THEN** their payloads are `width * height * 4` and `width * height * 2` bytes and their dtype bytes are `0` and `1`

### Requirement: Metadata encoding
The metadata SHALL be one JSON object with keys `captured_at` (ISO-8601 UTC, whole seconds), `consent`, `depth_mirrored`, `subject`, and, only when non-empty, `device` and `expression`. It SHALL be encoded compactly (no whitespace), with keys in alphabetical order, with `/` unescaped and non-ASCII characters written as raw UTF-8, so the same input always yields the same bytes. `consent` SHALL be `true`; the writer SHALL refuse to write when it is false. `subject` SHALL be 1-64 characters, `expression` at most 32, `device` at most 64.

#### Scenario: Deterministic metadata bytes
- **WHEN** the same metadata is encoded twice
- **THEN** the two byte strings are identical and contain no space or newline outside string values

#### Scenario: Consent refused
- **WHEN** `consent` is false
- **THEN** the writer throws `consentRequired` and produces no bytes

#### Scenario: Optional keys omitted
- **WHEN** `expression` and `device` are empty strings
- **THEN** the encoded JSON has exactly the keys `captured_at`, `consent`, `depth_mirrored`, `subject`

#### Scenario: Unicode subject
- **WHEN** the subject is `Zoë`
- **THEN** the JSON contains the UTF-8 bytes for `Zoë` and no `\u` escape

### Requirement: The writer never produces a bundle the Mac rejects
Before writing, the writer SHALL validate the same limits the Python reader enforces: frame count 1-60; `width` and `height` 16-1024; `ref_width` and `ref_height` 16-8192; vertex count at most 4,096; metadata at most 65,536 bytes; total size at most 50 MiB; every matrix finite; each pose's bottom row `(0,0,0,1)` and rotation block orthonormal within 1e-3; `K` finite with positive focal lengths, zero skew and third row `(0,0,1)`. A violation SHALL throw a typed error naming the field and the frame index, and no file SHALL be created.

#### Scenario: Too many frames
- **WHEN** 61 frames are supplied
- **THEN** the writer throws `badFrameCount` and writes nothing

#### Scenario: Skewed intrinsics
- **WHEN** a frame's `K` has non-zero skew
- **THEN** the writer throws `badIntrinsics(frame: i)`

#### Scenario: Non-orthonormal pose
- **WHEN** a frame's `anchor_world_from_face` has a scaled rotation block
- **THEN** the writer throws `badPose(frame: i)`

### Requirement: Streaming write with a running CRC
`write(to:)` SHALL write the bundle to disk frame by frame, updating the CRC incrementally, so it never holds a second full copy of the depth data in memory. The file SHALL be created with complete file protection and excluded from backup, and a failed write SHALL leave no partial file.

#### Scenario: Streaming equals in-memory
- **WHEN** the same input is written with `write(to:)` and with `data()`
- **THEN** the file bytes equal the `Data`

#### Scenario: Failure leaves nothing
- **WHEN** validation fails for the second frame
- **THEN** no file exists at the destination and no temporary file remains

### Requirement: Contract vector pinned from both sides
The repository SHALL contain `tests/fixtures/ios_writer_vector.bin` and `tests/fixtures/ios_writer_vector.json`, produced by `scripts/make_ios_writer_vector.py`. The JSON SHALL describe the inputs fully: metadata, four face vertices, two frames of 16x16 (one float32, one float16), intrinsics, reference dimensions, both matrices per frame, and a depth formula whose values are exactly representable in both dtypes (`0.25 + i/256` for sample index `i`). The Swift test SHALL rebuild the inputs from the JSON and assert byte equality with the `.bin`; a Python test SHALL assert that `scan_bundle.read_bundle` parses the `.bin` and returns the same inputs, and that regenerating it reproduces the checked-in bytes.

#### Scenario: Swift reproduces the vector
- **WHEN** the Swift test builds the bundle from `ios_writer_vector.json`
- **THEN** the bytes equal `ios_writer_vector.bin` exactly

#### Scenario: Python reads the vector
- **WHEN** `read_bundle` parses `ios_writer_vector.bin`
- **THEN** it succeeds and its metadata, vertices, frame shapes, dtypes, matrices and `depth_mirrored` equal the JSON

#### Scenario: Vector drift
- **WHEN** `scripts/make_ios_writer_vector.py` is changed so its output differs from the checked-in bytes
- **THEN** `tests/test_ios_writer_vector.py` fails

### Requirement: Mirrored flag is a declaration
The writer SHALL write `depth_mirrored` exactly as given by the setting and SHALL NOT flip depth data itself. Flipping is the Mac's job when the flag is true.

#### Scenario: Flag does not touch samples
- **WHEN** the same frames are written with `depth_mirrored` false and true
- **THEN** the two bundles differ only in the metadata JSON, the `meta_len` field, and the CRC trailer

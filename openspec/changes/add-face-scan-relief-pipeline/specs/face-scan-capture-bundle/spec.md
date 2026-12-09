## ADDED Requirements

### Requirement: Bundle container layout
A capture bundle SHALL be a single little-endian binary blob laid out, in order, as: the 4-byte magic `CSCN`; `u16 version` (this change defines `1`); `u16 reserved` (`0`); `u32 meta_len` followed by `meta_len` bytes of UTF-8 JSON (one object); `u32 vertex_count` followed by `vertex_count` face-space vertices of three `f32` each (metres); `u32 frame_count` followed by that many frame records; and a final `u32` CRC-32 (zlib polynomial) over every preceding byte. `scan_bundle.read_bundle(data: bytes)` (in the top-level module `scan_bundle.py`, which has no dependency on trimesh, scipy or the server) SHALL parse it into a `CaptureBundle` and SHALL raise `BundleError` (a `ValueError` subclass carrying a stable `code`) for anything that does not conform. `scan_relief` SHALL re-export both names.

#### Scenario: Golden bundle parses
- **WHEN** `read_bundle` is given `tests/fixtures/scan_bundle_golden.bin`
- **THEN** it returns the metadata, vertex count and per-frame shapes recorded in `tests/fixtures/scan_bundle_golden.json`

#### Scenario: Bad magic
- **WHEN** the first four bytes are not `CSCN`
- **THEN** `read_bundle` raises `BundleError` with code `bad_magic` before reading anything else

#### Scenario: Unsupported version
- **WHEN** the version field is any value other than `1`
- **THEN** `read_bundle` raises `BundleError` with code `unsupported_version`, naming the version found

### Requirement: Integrity and exact length
`read_bundle` SHALL verify the trailing CRC-32 against all preceding bytes and SHALL require that the parsed structure consumes the blob exactly: a truncated blob, trailing bytes after the CRC, or a CRC mismatch SHALL raise `BundleError`.

#### Scenario: Truncated upload
- **WHEN** the last 100 bytes of a valid bundle are removed
- **THEN** `read_bundle` raises `BundleError` with code `truncated`

#### Scenario: Flipped payload byte
- **WHEN** one byte inside a depth payload is changed
- **THEN** `read_bundle` raises `BundleError` with code `crc_mismatch`

#### Scenario: Trailing garbage
- **WHEN** four extra bytes are appended after the CRC
- **THEN** `read_bundle` raises `BundleError` with code `trailing_bytes`

### Requirement: Metadata and consent
The metadata object SHALL contain `subject` (string, 1-64 characters), `consent` (boolean) and `captured_at` (ISO-8601 string). `consent` SHALL be `true`; a bundle with `consent` false or missing SHALL be refused. It MAY contain `expression` (string, at most 32 characters), `device` (string, at most 64 characters) and `depth_mirrored` (boolean, default `false`). Unknown keys SHALL be refused so a typo cannot silently drop provenance. `meta_len` SHALL NOT exceed 65,536.

#### Scenario: Consent missing
- **WHEN** the metadata has no `consent` key, or `consent: false`
- **THEN** `read_bundle` raises `BundleError` with code `consent_required`

#### Scenario: Unknown metadata key
- **WHEN** the metadata contains `"subjct": "me"`
- **THEN** `read_bundle` raises `BundleError` with code `bad_meta`, naming the key

#### Scenario: Oversized metadata
- **WHEN** `meta_len` is 65,537
- **THEN** `read_bundle` raises `BundleError` with code `bad_meta` without allocating `meta_len` bytes

### Requirement: Frame record layout and validation
Each frame record SHALL contain: `u16 width`, `u16 height`, `u8 dtype` (`0` = float32, `1` = float16), `u8 flags` (`0`), `u16 reserved` (`0`); nine `f32` intrinsics `K` row-major, expressed at a reference resolution; `u16 ref_width`, `u16 ref_height`; sixteen `f32` `anchor_world_from_face` and sixteen `f32` `camera_world_from_camera`, both column-major; then `width * height` depth samples in the stated dtype, row-major with the top row first, in metres. `width` and `height` SHALL each be 16-1024; `ref_width` and `ref_height` SHALL each be 16-8192. Both matrices SHALL be finite with bottom row `(0,0,0,1)` and a rotation block that is orthonormal within 1e-3. `K` SHALL be finite with `K[0][0] > 0`, `K[1][1] > 0`, `K[2] = (0,0,1)` and zero skew.

#### Scenario: Singular pose matrix
- **WHEN** a frame's `anchor_world_from_face` has a zero rotation block
- **THEN** `read_bundle` raises `BundleError` with code `bad_pose`, naming the frame index

#### Scenario: Non-finite intrinsics
- **WHEN** a frame's `K[0][0]` is NaN
- **THEN** `read_bundle` raises `BundleError` with code `bad_intrinsics`, naming the frame index

#### Scenario: Invalid depth samples are allowed
- **WHEN** a depth payload contains NaN, infinity, zero or negative samples
- **THEN** `read_bundle` accepts the frame and leaves filtering to the relief stage

### Requirement: Size limits checked before allocation
`read_bundle` SHALL reject a blob larger than `MAX_BUNDLE_BYTES` (50 MiB, the server's `MAX_UPLOAD_BYTES`), `frame_count` outside 1-60, and `vertex_count` above 4,096. It SHALL compute each record's payload size from its validated header and confirm it fits in the remaining bytes before allocating the array, so no field in the blob can cause an allocation larger than the blob.

#### Scenario: Hostile frame dimensions
- **WHEN** a header claims 1024x1024 float32 samples but fewer than 4 MiB remain in the blob
- **THEN** `read_bundle` raises `BundleError` with code `truncated` and allocates no depth array

#### Scenario: Too many frames
- **WHEN** `frame_count` is 61
- **THEN** `read_bundle` raises `BundleError` with code `bad_frame_count`

### Requirement: Declared coordinate conventions
The format SHALL fix these conventions, so the reader never guesses: depth samples are metres along the camera's optical axis; the depth camera space is computer-vision style (+X right, +Y down, +Z forward) with `K` mapping `u = fx*X/Z + cx`, `v = fy*Y/Z + cy`; `camera_world_from_camera` uses the ARKit camera convention (+X right, +Y up, +Z toward the viewer, so a point at depth `d` is at `-d` along camera +Z), which the reader converts by negating Y and Z; `anchor_world_from_face` is the `ARFaceAnchor` transform; face-space vertices are in metres in the same face space. The intrinsics are rescaled to the depth map by `width/ref_width` and `height/ref_height`. A phone-side deviation SHALL be corrected in the writer, never by heuristics in the reader, except the one declared flag `depth_mirrored`, which flips each depth map horizontally before use.

#### Scenario: Intrinsics rescaling
- **WHEN** a frame has `ref_width = 1920`, `width = 640` and `fx = 1500` at the reference size
- **THEN** the effective focal length used for unprojection is 500 px

#### Scenario: Mirror flag
- **WHEN** `depth_mirrored` is true
- **THEN** the relief stage flips each depth map left-to-right before unprojection and produces the same relief as the unmirrored bundle of the flipped data

### Requirement: Golden fixture pins the format
The repository SHALL contain `tests/fixtures/scan_bundle_golden.bin` and `tests/fixtures/scan_bundle_golden.json`, generated by a checked-in script from synthetic geometry, with the JSON recording the SHA-256 of the `.bin` and the expected parsed fields. A test SHALL fail if regenerating the bundle does not reproduce the checked-in bytes, so a format change must update the fixture and this spec together.

#### Scenario: Fixture drift
- **WHEN** the writer in the generator script changes a field order without regenerating the fixture
- **THEN** the fixture test fails, naming the SHA-256 mismatch

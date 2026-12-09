## 1. Test Scaffolding (TDD)

Every test run goes through `scripts/safe-test.sh`; run only the touched files while working. Tests in this group are written first and are expected to fail until their implementation group lands.

- [x] 1.1 Write `tests/_scan_synth.py`: analytic face-space height field (dome, nose, brows, mouth groove, one asymmetric bump), pinhole depth renderer with per-frame yaw/translation, optional Gaussian noise and dropout, and a bundle serialiser that follows `specs/face-scan-capture-bundle` byte for byte (written from the spec, not by importing the reader)
- [x] 1.2 Write failing `tests/test_scan_bundle.py` for the container layout, golden fixture parse, CRC/length/trailing-byte checks, metadata and consent rules, frame-record validation, size limits before allocation, and the declared conventions (intrinsics rescale, `depth_mirrored`)
- [x] 1.3 Write failing `tests/test_scan_relief.py` for registration and world-frame invariance, depth filtering, median fusion (noise, outlier, sparse cell), mask (hull and ellipse fallback), fill/smooth and the three quality gates, Z gain, taper and floor, watertight solid, orientation (asymmetric bump), determinism and atomicity
- [x] 1.4 Write failing preset-output tests in `tests/test_scan_relief.py`: sidecar provenance via `source_override`, face count <= 10,000, normalisation, and `place_target` into the default stock with 35 mm relief
- [x] 1.5 Write failing CLI tests (exit codes 0/2/3, output directory contents, nothing written on failure) using `subprocess` with `-I`
- [x] 1.6 Write failing `tests/test_scan_upload.py` for the gate (404/503), auth (401 before body read), body caps (413 declared and streamed, 422 empty), success (201, listing, `mesh_path`), error mapping (422 codes with value/threshold), concurrency (429 with `Retry-After`), `_GEN_SEMAPHORE` independence, and no token leakage in bodies or logs
- [x] 1.7 Add a failing regression test to `tests/test_import_head_mesh.py`: omitting `source_override` yields a sidecar byte-identical to the pre-change output; supplying it replaces exactly `source.path` and `source.sha256`
- [x] 1.8 Confirm, without editing `tests/test_module_structure.py` and without adding an exemption, that its guards cover the new files automatically (`source_files` globs root `*.py` and `server_support/*.py`; isolation imports every `server_support` module), and put the `.gitignore` assertion (`presets/scan_*` ignored, `presets/demo_head.stl` not) in `tests/test_scan_upload.py`
- [x] 1.9 Run each new test file once and confirm the failures are for the intended reason (missing module or behaviour), not a typo in the scaffolding

## 2. Capture bundle reader and golden fixture

- [x] 2.1 Create `scan_bundle.py` (numpy and stdlib only): layout constants, `BundleError(ValueError)` with a stable `code`, `FrameRecord`/`CaptureBundle` dataclasses, and `read_bundle(data)` validating in the order magic, version, size, metadata, vertices, frames, CRC, exact length
- [x] 2.2 Enforce every limit before allocating: blob <= `MAX_BUNDLE_BYTES` (50 MiB, imported value kept equal to the server's `MAX_UPLOAD_BYTES` by a test), frame count 1-60, vertex count <= 4,096, per-frame payload size computed from the validated header and checked against the bytes remaining
- [x] 2.3 Validate metadata (required keys, consent true, allowed keys only, length caps) and per-frame pose/intrinsics (finite, bottom row, orthonormal rotation within 1e-3, zero skew), each raising a distinct code that names the frame index where relevant
- [x] 2.4 Write `scripts/make_scan_fixture.py` that builds the golden bundle from `tests/_scan_synth.py` with fixed seeds and a pinned timestamp, writes `tests/fixtures/scan_bundle_golden.bin` and `tests/fixtures/scan_bundle_golden.json` (SHA-256 and expected parsed fields); keep the golden small (about 8 frames at 96x72, float16) so the file stays in the low hundreds of KB
- [x] 2.5 Generate and commit the fixture; confirm `tests/test_scan_bundle.py` is green and that regenerating reproduces the bytes

## 3. Relief pipeline

- [x] 3.1 Create `scan_relief.py` with `ReliefParams` (defaults from the spec: pitch 0.75, margin 6, taper 8, sigma 1.0, gain 1.0, base thickness 90, min coverage 0.6, relief 8-120 mm, `max_hausdorff_mm` 0.3, `target_faces` 10,000), parameter validation up front, and `QualityError` carrying `code`, `value`, `threshold`; re-export `read_bundle` and `BundleError`
- [x] 3.2 Implement registration and fusion: per-frame valid-depth filter, `depth_mirrored` flip, intrinsics rescale, unproject, CV-to-ARKit axis flip, `inv(anchor) @ camera`, mm conversion, per-frame max-Z binning, per-cell median with the `max(3, ceil(0.2 * N))` observation floor; process frames one at a time and drop each after binning
- [x] 3.3 Implement the mask (convex hull of face vertices inflated by the margin; inscribed-ellipse fallback) and the grid window sizing with the 400-cell cap
- [x] 3.4 Implement normalised-Gaussian hole fill, global smoothing, the coverage / `relief_flat` / `relief_extreme` gates, and Z gain about the median
- [x] 3.5 Implement taper (smoothstep outside the mask) and the fixed-thickness floor so every border cell sits exactly on the floor
- [x] 3.6 Implement the heightfield-to-solid builder: top surface, border walls, bottom as a fan from the centre point; verify watertight, winding-consistent, positive volume, face toward +Z, forehead toward +Y (flip winding or axes in one place, with a comment citing the spec)
- [x] 3.7 Keep `scan_relief.py` under 700 lines; if it will not fit, move the solid builder into `scan_solid.py` and update the structure notes in `architecture.md`
- [x] 3.8 Confirm `tests/test_scan_relief.py` geometry tests are green (everything except preset output, which needs group 4)

## 4. Preset output via the existing importer

- [x] 4.1 Add the optional `source_override` keyword to `scripts/_import_stl.import_stl` (mapping with `path` and `sha256`, validated, replaces only those two sidecar `source` fields; default `None` leaves output byte-identical) (`scripts/import_head_mesh.py` imports `import_stl` by name at lines 71-84, so it needs no change)
- [x] 4.2 Implement `scan_relief.write_scan_preset(bundle_bytes, out_dir, params, now=None, name=None)`: compute the bundle SHA-256, derive the id (`scan_<UTC yyyymmdd_hhmmss>_<6 hex>` from `now`), build the solid into a temporary directory, call `import_stl(..., source_override=...)`, write nothing to `out_dir` on any failure, and return the id plus a metrics dict (`coverage`, `relief_mm`, `frames`, `faces`, `hausdorff_max_mm`)
- [x] 4.3 Add the scan provenance keys (`subject`, `consent`, `generator: "scan_relief"`, optional `expression` and `device`) through the importer's allow-listed `source_meta`; `subject`, `consent` and `generator` are already allowed, `expression` and `device` are not, so add those two to `ALLOWED_SOURCE_META_KEYS` (`scripts/_import_stl.py:27-36`) and keep the sidecar free of local paths
- [x] 4.4 Calibrate `max_hausdorff_mm` and `target_faces` against the synthetic head and the golden bundle; if 0.3 mm at 10k faces fails on plausible noise, raise `target_faces` first and record the numbers for `verification.md` (do not loosen the tolerance silently)
- [x] 4.5 Confirm the `place_target` test (default stock, 35 mm relief) passes, and that existing `tests/test_import_head_mesh.py` tests pass unchanged

## 5. Command-line importer

- [x] 5.1 Create `scripts/scan_to_preset.py`: argparse for the bundle path, `--out-dir`, `--z-gain`, `--pitch-mm`, `--base-thickness-mm`, `--taper-mm`, `--mask-margin-mm`, `--name`; print the id and metrics; exit 0 / 2 (bundle or parameter error) / 3 (quality failure, with the code)
- [x] 5.2 Confirm the CLI tests are green and that the script runs from a different working directory

## 6. Upload endpoint

- [x] 6.1 Create `server_support/scan_upload.py`: `handle(request, preset_dir)` implementing, in this order, flag check (404), token configured (503), constant-time token check (401), declared-length cap (413), non-blocking lock (429 with `Retry-After`), streamed body with a running cap (413), empty body (422), `run_in_threadpool` processing, error mapping, 201 response; import `scan_relief` and `scripts._import_stl` lazily inside the worker, and never log or return the token
- [x] 6.2 Collapse the redundant double blank lines between the module-level constants in `server.py` (the `PRESET_DIR` ... `PRESET_LABELS` block) to recover headroom without changing any AST
- [x] 6.3 Add the route to `server.py` (top level, always registered): `@app.post("/api/scans", status_code=201)` delegating to `scan_upload.handle(request, PRESET_DIR)`; add the `Request` import and the helper import; confirm `wc -l server.py` is at most 700
- [x] 6.4 Add `presets/scan_*` to `.gitignore`
- [x] 6.5 Confirm `tests/test_scan_upload.py` and `tests/test_module_structure.py` are green, and that the route does not appear to take `_GEN_SEMAPHORE`

## 7. Documentation

- [x] 7.1 Add a short "Face scan pipeline" section to `README.md` (or `HANDOFF.md` if that is where runtime usage lives): the bundle contract in one paragraph with a pointer to the spec, the CLI usage, the two environment variables, the binding warning (the rest of the API has no auth), and the single-view limitation
- [x] 7.2 Write the iOS writer contract note for the follow-up change: the conventions, the golden fixture's expected orientation (which side the asymmetric bump falls on), and the open questions inherited from `architecture.md`

## 8. Verification & Empirical Audit

- [x] 8.1 Run the touched files individually through `scripts/safe-test.sh` (`tests/test_scan_bundle.py`, `tests/test_scan_relief.py`, `tests/test_scan_upload.py`, `tests/test_import_head_mesh.py`, `tests/test_module_structure.py`), then the default tier once (`scripts/safe-test.sh`) and confirm `peak_rss_mb <= 1536` and `wall_s <= 600`; run `scripts/safe-test.sh --node` once for the lint and browser smoke
- [ ] 8.2 Run the heavy tier once, serialised, with the verification settings from `AGENTS.md`, including the end-to-end toolpath on a scan preset (OPEN: only the scan toolpath test ran, at the 4 GiB cap, because the container has about 5.7 GiB available against the 9,216 MiB floor; see verification.md section 5)
- [ ] 8.3 Run the manual verification steps in `tests.md` (CLI, upload, studio listing, closed gate, bad token and body, structure guards) and keep the verbatim output (OPEN: CLI, bad-body and structure steps done; the live-server curl steps were denied by session permissions and the studio dropdown was not checked; see verification.md section 6)
- [x] 8.4 Populate `verification.md` with the Requirement Adherence Audit Matrix (every requirement and scenario across the three specs mapped to a test or manual step and its result), the resolved and still-open items from `research.md` (unverified assumptions, now checked or carried to the iOS change), the Hausdorff calibration numbers from 4.4, the measured peak RSS of the scan tests, and the verbatim execution logs

## 9. Patch: first real TrueDepth capture (see `patch.md`)

- [x] 9.1 Declare `fast_simplification` in `requirements.txt` and correct the comment in `requirements-cad.txt` (P-B1)
- [x] 9.2 Add `scripts/_import_stl.decimate_solid` with the aggression retry and use it at both decimation sites (P-B2); `scan_relief.py` stays under 700 lines (692)
- [x] 9.3 Clamp face cells to the floor in `taper_to_floor` (P-B3)
- [x] 9.4 Add the three regression tests and re-run them with the touched files and the default tier (re-run in the sandbox: 86 OK + 1 skipped; default tier 596 OK + 28 skipped)
- [ ] 9.5 Follow-up: add a synthetic fixture with a steep silhouette fringe and relief between 90 and 120 mm (no real face data) so P-B2 and P-B3 are caught by a fixture, not only by stubs and a unit test
- [ ] 9.6 Follow-up: make the decimation tests fail, not skip, when `fast_simplification` is missing
- [ ] 9.7 Follow-up decision: reconcile `max_relief_mm` (120) with `base_thickness_mm` (90), or exclude the silhouette fringe from the mask

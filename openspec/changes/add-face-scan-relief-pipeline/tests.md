## Automated Tests

All runs go through `scripts/safe-test.sh` (never raw `unittest`, never backgrounded). During implementation run only the touched files; run the default tier once before the PR.

**Shared test support** (not a test file itself): `tests/_scan_synth.py` renders synthetic TrueDepth frames from an analytic face-space height field (head dome plus nose, brows, a mouth groove and one deliberately asymmetric bump). It places a pinhole camera at 0.4 m with small per-frame yaw and translation, adds optional Gaussian noise and dropout, and returns the same `CaptureBundle` the reader yields plus its serialised bytes. `scripts/make_scan_fixture.py` uses it to emit the golden bundle. Tests never need a phone.

- `scripts/safe-test.sh tests/test_scan_bundle.py`: the container contract.
  - Golden bundle parses to exactly the values in `scan_bundle_golden.json`; regenerating it reproduces the checked-in bytes and SHA-256 (fixture drift fails loudly).
  - Rejection codes, one test each: `bad_magic`, `unsupported_version`, `truncated` (tail removed; hostile dimensions with no allocation), `crc_mismatch`, `trailing_bytes`, `consent_required` (missing and false), `bad_meta` (unknown key, oversized `meta_len`, non-object JSON, bad types), `bad_pose`, `bad_intrinsics`, `bad_frame_count` (0 and 61), vertex count over 4,096, dtype other than 0/1, non-zero reserved/flags.
  - NaN, inf, zero and negative depth samples are accepted by the reader.
  - Allocation guard: a header claiming 1024x1024 float32 on a 1 KB blob fails before any large array exists (assert via `tracemalloc` peak under a small bound).
  - float16 and float32 payloads decode to the same values within half-precision rounding.

- `scripts/safe-test.sh tests/test_scan_relief.py`: the geometry.
  - Registration: unprojection at the principal point and at an off-axis pixel matches hand-computed face-space points (pins the CV-to-ARKit axis flip and the intrinsics rescale, including `ref_width` != `width`).
  - World-frame invariance: left-multiplying every pose by one rigid transform leaves the grid identical to 1e-6 mm.
  - Depth filtering: samples at 0.05 m, 2.0 m, NaN and 0 never reach a cell.
  - Median fusion: RMS error at most 0.35 mm for 30 frames of 1 mm noise; a 20 mm single-frame outlier is rejected to within 0.1 mm; a cell seen in 2 of 30 frames is unobserved.
  - Mask: hull from supplied vertices contains the origin and excludes (90, 0) mm; ellipse fallback when none, with `mask_source` recorded.
  - Fill, smooth, gates: 3 % scattered holes filled within 0.5 mm; 50 % coverage fails `coverage_low` (0.5 vs 0.6); 3 mm relief fails `relief_flat`; an absurd range fails `relief_extreme`; the error carries value and threshold.
  - Z gain: 2.0 doubles the range about the median and leaves the median fixed; 3.0 and 0.4 raise `ValueError` naming `z_gain` and write nothing.
  - Taper and floor: every border cell is exactly at the floor, none below it; floor is `base_thickness_mm` under the top.
  - Solid: watertight, winding-consistent, positive volume, for several grids including a grid with a flat region and one with a single-cell spike.
  - Orientation: the asymmetric bump lands on the correct side after the full pipeline (pins handedness end to end, with `depth_mirrored` flipping it); nose near x = 0, brow above chin in y.
  - `depth_mirrored`: mirrored input plus the flag equals unmirrored input.
  - Preset output: STL and sidecar written by `import_stl` with `source_override` (sha256 equals the bundle's, `source.path` is `bundle:<id>`, `consent` true, `generator` is `scan_relief`); face count <= 10,000; min z = 0; XY centred.
  - Placement: the scan preset places into the default 100x120x56 stock with 35 mm relief without `PlacementInvalid`, and the placed target is watertight.
  - Determinism: two runs on the golden bundle with the timestamp pinned give byte-identical STL and sidecar.
  - Atomicity: a low-coverage bundle and an importer refusal each leave the presets directory file list and mtimes unchanged.
  - CLI (`scripts/scan_to_preset.py`) via `subprocess` with `-I`: exit 0 and files on success; 2 on a corrupt bundle or bad flag; 3 on a quality failure with the code printed.

- `scripts/safe-test.sh tests/test_scan_upload.py`: the endpoint (FastAPI `TestClient`, env patched per test, a temporary presets directory injected).
  - 404 with the flag unset, body untouched; 503 with the flag set and no token configured; 401 for missing and wrong tokens before the body is read (assert the body iterator was never consumed).
  - 413 for declared oversize and for a stream that exceeds the cap despite a small `Content-Length`; 422 for an empty body.
  - 201 for the golden bundle: response carries `id`, `slug`, `label`, `path`, `metrics`; the files exist; `GET /api/presets` lists the slug; `_resolve_preset_mesh` accepts `scan_<id>.stl`.
  - 422 with `crc_mismatch` for a flipped byte and with `coverage_low` carrying value and threshold; nothing written in either case.
  - 429 with `Retry-After` when a second request arrives while the first holds the lock (hold the lock with an event inside a patched processor).
  - The scan route does not touch `_GEN_SEMAPHORE` (assert it stays acquirable during a scan).
  - The token appears in no response body and no captured log record on any failure path.
  - `git check-ignore` semantics via a pathspec test of `.gitignore` for `presets/scan_*` versus `presets/demo_head.stl`.

- `scripts/safe-test.sh tests/test_import_head_mesh.py`: regression for the `source_override` kwarg: all existing tests pass unchanged; one new test asserts that omitting the kwarg yields a sidecar byte-identical to the pre-change output, and that supplying it replaces exactly `source.path` and `source.sha256`.

- `scripts/safe-test.sh tests/test_module_structure.py`: `server.py` is at or under 700 lines with no new exemption; `scan_bundle.py`, `scan_relief.py` and `server_support/scan_upload.py` are each under 700 lines; `server_support/scan_upload.py` imports under `python -I` with no `@app` route; `server.py` still defines the job store and at least its previous routes.

- `scripts/safe-test.sh tests/test_server_api.py tests/test_target_placement.py`: untouched behaviour still passes.

- `scripts/safe-test.sh` (default tier, once before the PR): all green with `peak_rss_mb <= 1536` and `wall_s <= 600`. Record the peak RSS of the scan tests specifically; the 60-frame, 400x400-cell worst case must be exercised by one test and stay under the cap.

- `scripts/safe-test.sh --node`: unchanged, but run once to prove no `static/` or lint regression (`eslint .` covers the repo).

- Heavy tier (verification only): `RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=8388608 SAFE_TEST_MIN_AVAIL_MB=9216 SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh`. One `@heavy` test generates a full toolpath on a scan preset built from the synthetic head, proving the preset is carvable end to end, not just placeable.

## Manual Verification

None of this needs a phone; the synthetic golden bundle stands in for one.

- **Pipeline via CLI**:
  - **WHEN** `.venv/bin/python scripts/scan_to_preset.py tests/fixtures/scan_bundle_golden.bin --out-dir /tmp/scan_out` is run (use the scratchpad directory, not `/tmp`, when run by an agent)
  - **THEN** it prints a `scan_<timestamp>_<hash>` id and metrics (coverage, relief, faces <= 10,000, Hausdorff), exits 0, and the directory holds one STL and one sidecar; opening the STL in any viewer shows a face-up relief with the forehead toward +Y and the asymmetric bump on the expected side.

- **Upload to a local server**:
  - **WHEN** the server is started with `CARVER_ALLOW_SCAN_UPLOAD=1 CARVER_SCAN_TOKEN=test-secret`, and `curl --data-binary @tests/fixtures/scan_bundle_golden.bin -H "Content-Type: application/octet-stream" -H "X-Scan-Token: test-secret" http://127.0.0.1:8000/api/scans` is run
  - **THEN** the response is 201 with the preset id, and the new files appear in `presets/` (ignored by git).

- **Preset appears in the studio**:
  - **WHEN** the studio page is reloaded after the upload and the preset dropdown is opened
  - **THEN** an entry for the scan is listed alongside "Base Head" and "Demo Head (face-up)", selecting it previews the relief, and generating a short toolpath completes without a placement error.

- **Gate closed by default**:
  - **WHEN** the server is restarted without the flag and the same `curl` is repeated
  - **THEN** the response is 404 and no file is written.

- **Bad token and bad body**:
  - **WHEN** the token is wrong, then the body is a truncated copy of the golden bundle
  - **THEN** the first returns 401 and the second returns 422 with `code: "truncated"`; neither leaves files behind.

- **Structure guards**:
  - **WHEN** `wc -l server.py` is run after the edit
  - **THEN** it reports 700 or fewer, and `git diff --stat server.py` shows only the import, the route, and blank-line compaction.

- **Added after the first real capture (`patch.md`)**, all in the default tier:
  - `tests/test_scan_relief.py` `TaperTest.test_a_face_deeper_than_the_base_rests_on_the_floor`: cells below the floor are raised to it.
  - `tests/test_import_head_mesh.py` `TestDecimateSolid.test_a_non_watertight_pass_is_retried_more_gently` and `test_no_watertight_pass_raises`: stubbed decimator, no package needed.
  - Known gap: no fixture reproduces a steep fringe or relief between 90 and 120 mm; see task 9.5.

- **Real-device hand-off (deferred to the iOS change)**: when the Swift writer exists, a real capture must reproduce the golden fixture's orientation (asymmetric bump on the same side) before the pipeline is trusted for a carve. Record the result in that change's verification, not here.

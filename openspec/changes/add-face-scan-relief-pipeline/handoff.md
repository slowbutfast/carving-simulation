# OpenCode Orchestration Handoff: OpenSpec Change 'add-face-scan-relief-pipeline'

You are the orchestration agent for OpenSpec change 'add-face-scan-relief-pipeline' running in OpenCode.
Your primary directive is to execute this change using the **`openspec-apply-sub`** skill, which delegates task implementation to the `spec-coder-sub` subagent.

## 1. Orchestration Directive
- **Change Name**: add-face-scan-relief-pipeline
- **Change Directory**: `openspec/changes/add-face-scan-relief-pipeline/`
- **Target Skill**: `openspec-apply-sub` (or `/opsx:apply-sub add-face-scan-relief-pipeline`)
- **Schema**: `tdd-rnd` (apply requires `tasks`; `patch.md` and `verification.md` are produced during and after implementation)
- **Branch**: work is on `feat/add-face-scan-relief-pipeline`, cut from `feat/fix-floating-rig-parts-and-wax-islands` at `3ba6e0d`. **Do not switch to `main` and do not create another branch.** This change depends on code that is not on `main` yet (`source_meta` and `ALLOWED_SOURCE_META_KEYS` in `scripts/_import_stl.py`, `server_support/vendor.mount_three`, the `machine/` package), so it is stacked on that branch. Every file and line number below was read at `3ba6e0d`.
- **Architecture Paradigm**: Vertical Slice Architecture (VSA). The scan feature is one slice: `scan_bundle.py` (format) and `scan_relief.py` (geometry) at the repo root, `server_support/scan_upload.py` (HTTP helper), `scripts/scan_to_preset.py` (CLI). Do not add shared horizontal abstractions, and do not make `toolpath/` or `machine/` import any of it.

## 2. Target Context Map
| File Path (relative to repo root) | Target Lines | Modification Summary |
|---|---|---|
| `scan_bundle.py` | `[NEW]` | Numpy + stdlib only. `BundleError(ValueError)` with stable `code`, `FrameRecord`/`CaptureBundle`, `read_bundle(data)`. Validate before allocating. Binary layout is in `specs/face-scan-capture-bundle/spec.md`. |
| `scan_relief.py` | `[NEW]` | `ReliefParams`, `QualityError(code, value, threshold)`, registration + per-cell median fusion, mask, hole fill, smoothing, gates, Z gain, taper + 90 mm floor, heightfield-to-solid, `write_scan_preset(...)`. Re-exports `read_bundle`, `BundleError`. Must stay <= 700 lines; if not, split the solid builder into `scan_solid.py`. |
| `server_support/scan_upload.py` | `[NEW]` | `handle(request, preset_dir)`: flag (404) -> token configured (503) -> `hmac.compare_digest` (401) -> declared length (413) -> non-blocking lock (429 + `Retry-After`) -> streamed body with running cap (413) -> empty (422) -> `run_in_threadpool` -> 201 / 422. **No `@app` decorator anywhere in this file.** Lazy-import `scan_relief` and `scripts._import_stl` inside the worker. Never log or return the token. |
| `scripts/scan_to_preset.py` | `[NEW]` | argparse CLI over `write_scan_preset`; exit 0 / 2 (bundle or parameter error) / 3 (quality failure, prints the code). |
| `scripts/make_scan_fixture.py` | `[NEW]` | Builds the golden bundle from `tests/_scan_synth.py` with fixed seeds and pinned timestamp; writes the `.bin` and `.json` below. |
| `scripts/_import_stl.py` | `L27-L36` | Add `"expression"` and `"device"` to `ALLOWED_SOURCE_META_KEYS` (`subject`, `consent`, `generator` are already allowed). |
| `scripts/_import_stl.py` | `L203-L284` (signature `L203-L212`, source block `L257-L267`) | Add optional keyword `source_override: Mapping[str, Any] | None = None` (keys `path`, `sha256`; validated). When given it replaces exactly `source.path` and `source.sha256`; when `None` the output must be byte-identical to today. |
| `scripts/import_head_mesh.py` | none | It imports `import_stl` by name (`L71-L84`); no edit needed. Do not touch it. |
| `server.py` | `L42` | Extend the existing `from fastapi import FastAPI, HTTPException, Response` with `Request`. |
| `server.py` | `L51-L55` | Add one import: `from server_support import scan_upload`. |
| `server.py` | `L62-L82` | Whitespace-only: collapse the double blank lines between the module-level constants (`PRESET_DIR`, `PRESETS_DIR`, `LOGGER`, `MAX_UPLOAD_BYTES`, `ACCEPTED_FORMATS`, `PRESET_LABELS`) to recover headroom. No AST change. |
| `server.py` | after the `/api/presets` handler (ends about `L204`) | Add at top level, always registered: `@app.post("/api/scans", status_code=201)` / `async def upload_scan(request: Request) -> dict[str, Any]: return await scan_upload.handle(request, PRESET_DIR)`. **`wc -l server.py` must be <= 700 afterwards.** |
| `.gitignore` | append | `presets/scan_*` |
| `README.md` (or `HANDOFF.md` if that is where runtime usage lives) | new section | "Face scan pipeline": contract pointer, CLI usage, the two env vars, the warning that the rest of the API has no auth, the single-view limitation. |
| `tests/_scan_synth.py` | `[NEW]` | Synthetic face-space height field (dome, nose, brows, mouth groove, one asymmetric bump), pinhole depth renderer with per-frame yaw/translation, noise and dropout, bundle serialiser written **from the spec, not by importing `scan_bundle`**. |
| `tests/test_scan_bundle.py` | `[NEW]` | Container contract, rejection codes, allocation guard, conventions. |
| `tests/test_scan_relief.py` | `[NEW]` | Geometry, gates, orientation, preset output, `place_target` check, determinism, atomicity, CLI via `subprocess` with `-I`. Keep <= 900 lines. |
| `tests/test_scan_upload.py` | `[NEW]` | Gate, auth, caps, success, error mapping, concurrency, `_GEN_SEMAPHORE` independence, token leakage, `.gitignore` assertion. |
| `tests/test_import_head_mesh.py` | append | Regression: no `source_override` => byte-identical sidecar; with it => only `source.path` / `source.sha256` change. |
| `tests/fixtures/scan_bundle_golden.bin`, `tests/fixtures/scan_bundle_golden.json` | `[NEW]` | About 8 frames at 96x72 float16; JSON holds the SHA-256 and expected parsed fields. |
| `tests/test_module_structure.py` | none | Do not edit and do not add exemptions; its guards pick up new files by glob. |
| `openspec/changes/add-face-scan-relief-pipeline/{tasks,verification,patch}.md` | updates | Tick tasks as they pass; populate `verification.md`; use `patch.md` only for post-implementation fixes. |

## 3. Technical & Architectural Boundaries
- **In-Scope Decisions** (from `architecture.md`):
  - Phone sends raw depth frames; all geometry runs on the Mac in numpy/scipy/trimesh (D1).
  - Custom binary container: `CSCN` magic, `u16` version = 1, JSON metadata, face vertices, frame records, trailing CRC-32. No ZIP, no JSON/base64 (D2).
  - Conventions are fixed by the contract: depth space CV-style (+Z forward), poses ARKit-style, reader flips Y and Z once, intrinsics rescaled by `width/ref_width`. The only reader-side switch is `depth_mirrored`. **No heuristics that auto-detect flips or mirroring** (D3).
  - Fusion = per-frame highest Z per cell, then per-cell median across frames in face space (`inv(anchor) @ camera`); observation floor `max(3, ceil(0.2 * N))` (D5).
  - Mask = XY convex hull of supplied face vertices + 6 mm; inscribed-ellipse fallback (D6).
  - Fixed 90 mm base thickness, 8 mm smoothstep taper to the floor, because `place_target` scales Z by the XY fit scale before slicing at `z_top - relief_depth_mm` (D7).
  - Decimation, Hausdorff gate, normalisation and atomic write go through `scripts/_import_stl.import_stl`; never reimplement them (D8).
  - Route lives in `server.py`, always registered, gated at request time; token via `X-Scan-Token`; 503 if the token env is unset; scans do not take `_GEN_SEMAPHORE` (D9-D11).
  - Preset id `scan_<UTC yyyymmdd_hhmmss>_<first 6 hex of bundle SHA-256>`; sidecar `source.path` is `bundle:<id>`, never a local path (D13).
  - Defaults: pitch 0.75 mm, margin 6, taper 8, sigma 1.0 cell, gain 1.0 (range 0.5-2.0), coverage >= 0.6, relief 8-120 mm, `max_hausdorff_mm` 0.3, `target_faces` 10,000.
- **Nomenclature (from `research.md`)**: "relief grid" is **not** `toolpath/heightmap.py` (that samples a finished mesh; ours builds a mesh from depth). Never import one from the other. "Floor" here is the solid's flat back, not `z_floor` in `target_placement`. "Face space" is the `ARFaceAnchor` frame, not the machine or preset frame. "TrueDepth" is not LiDAR.
- **Constraints verified in the repo**:
  - `server.py` is exactly 700 lines, the budget. `tests/test_module_structure.py` forbids `@app` routes in `server_support/` and counts only top-level routes in `server.py`.
  - Every source module is <= 700 lines and every test file <= 900.
  - Every `server_support` module must import alone under `python -I`.
- **Hard Exclusions / No-Go**:
  - Do NOT modify `.env`, `.env.*`, or credential files. Do not hardcode a token anywhere; tests set env vars per test.
  - Do NOT introduce unapproved external dependencies. `numpy`, `scipy`, `trimesh`, `fastapi` are already pinned; nothing else.
  - Do NOT modify anything under `static/`, `toolpath/`, `machine/`, `kinematics.py`, `target_placement.py`, or any existing preset file or sidecar.
  - Do NOT touch `tests/test_module_structure.py`, add a size exemption, or move `server.py` routes or job state.
  - Do NOT edit files under `tests/fixtures/golden_*.json`.
  - Do NOT commit any `presets/scan_*` output, and do not write tests that leave files in the real `presets/` directory; use temporary directories.
  - Do NOT perform code modifications outside the Target Context Map without prior task coverage.
  - Do NOT build, mention as done, or stub the Swift/iOS app; it is a separate change.

## 4. Visual & UI Design Specifications & Vision Verification
- **Status: Non-visual / Backend change.** No user-facing components, layout, or styling affected. Do NOT generate UI components or CSS rules. No screenshots are needed.

## 5. Test Scaffolding & Verification Commands
- **Primary Test Runner**: `scripts/safe-test.sh` (Python via `.venv/bin/python`; this repo's mandatory wrapper per `AGENTS.md`). Never run raw `python -m unittest`, never background or `nohup` a test run, never run `npm run test:node` directly.
  - Per file during implementation: `scripts/safe-test.sh tests/test_scan_bundle.py` (and likewise for each touched file). `tests/<file>.py` targets become dotted module names; dotted `module.Class.test` names pass through.
  - Once before the PR: `scripts/safe-test.sh` (default tier; must pass with `peak_rss_mb <= 1536` and `wall_s <= 600`) and `scripts/safe-test.sh --node` (lint plus browser smoke; set `SKIP_BROWSER_TESTS=1` only if the cached Chromium is missing).
  - Verification only, once, serialised: `RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=8388608 SAFE_TEST_MIN_AVAIL_MB=9216 SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh`
  - Exit status `4` = peak-RSS budget exceeded; `75` = lock or memory floor said "come back later" (retry, not a test failure). Never lower `SAFE_TEST_MIN_AVAIL_MB` below the cap-coupled floor.
- **TDD Requirement**: Task group ## 1 MUST scaffold failing tests before any implementation code changes. Run each new file once and confirm it fails for the intended reason (missing module or behaviour), not a scaffolding typo (task 1.9).
- **Resource & Concurrency Rules**:
  - During task implementation, run ONLY the narrowest test file for the modified code. Do NOT run full discovery or the browser suite per checkbox.
  - Keep the 60-frame / 400x400-cell worst case to one test and record its peak RSS.
  - All test runs are serialised through `scripts/safe-test.sh`'s shared lock.
- **No phone, no network**: everything is verified on synthetic depth. Manual steps in `tests.md` use `curl` against a local server and the CLI; in an agent session put scratch output under the session scratchpad, not `/tmp`.

## 6. Implementation Task Checklist
## 1. Test Scaffolding (TDD)

Every test run goes through `scripts/safe-test.sh`; run only the touched files while working. Tests in this group are written first and are expected to fail until their implementation group lands.

- [ ] 1.1 Write `tests/_scan_synth.py`: analytic face-space height field (dome, nose, brows, mouth groove, one asymmetric bump), pinhole depth renderer with per-frame yaw/translation, optional Gaussian noise and dropout, and a bundle serialiser that follows `specs/face-scan-capture-bundle` byte for byte (written from the spec, not by importing the reader)
- [ ] 1.2 Write failing `tests/test_scan_bundle.py` for the container layout, golden fixture parse, CRC/length/trailing-byte checks, metadata and consent rules, frame-record validation, size limits before allocation, and the declared conventions (intrinsics rescale, `depth_mirrored`)
- [ ] 1.3 Write failing `tests/test_scan_relief.py` for registration and world-frame invariance, depth filtering, median fusion (noise, outlier, sparse cell), mask (hull and ellipse fallback), fill/smooth and the three quality gates, Z gain, taper and floor, watertight solid, orientation (asymmetric bump), determinism and atomicity
- [ ] 1.4 Write failing preset-output tests in `tests/test_scan_relief.py`: sidecar provenance via `source_override`, face count <= 10,000, normalisation, and `place_target` into the default stock with 35 mm relief
- [ ] 1.5 Write failing CLI tests (exit codes 0/2/3, output directory contents, nothing written on failure) using `subprocess` with `-I`
- [ ] 1.6 Write failing `tests/test_scan_upload.py` for the gate (404/503), auth (401 before body read), body caps (413 declared and streamed, 422 empty), success (201, listing, `mesh_path`), error mapping (422 codes with value/threshold), concurrency (429 with `Retry-After`), `_GEN_SEMAPHORE` independence, and no token leakage in bodies or logs
- [ ] 1.7 Add a failing regression test to `tests/test_import_head_mesh.py`: omitting `source_override` yields a sidecar byte-identical to the pre-change output; supplying it replaces exactly `source.path` and `source.sha256`
- [ ] 1.8 Confirm, without editing `tests/test_module_structure.py` and without adding an exemption, that its guards cover the new files automatically (`source_files` globs root `*.py` and `server_support/*.py`; isolation imports every `server_support` module), and put the `.gitignore` assertion (`presets/scan_*` ignored, `presets/demo_head.stl` not) in `tests/test_scan_upload.py`
- [ ] 1.9 Run each new test file once and confirm the failures are for the intended reason (missing module or behaviour), not a typo in the scaffolding

## 2. Capture bundle reader and golden fixture

- [ ] 2.1 Create `scan_bundle.py` (numpy and stdlib only): layout constants, `BundleError(ValueError)` with a stable `code`, `FrameRecord`/`CaptureBundle` dataclasses, and `read_bundle(data)` validating in the order magic, version, size, metadata, vertices, frames, CRC, exact length
- [ ] 2.2 Enforce every limit before allocating: blob <= `MAX_BUNDLE_BYTES` (50 MiB, imported value kept equal to the server's `MAX_UPLOAD_BYTES` by a test), frame count 1-60, vertex count <= 4,096, per-frame payload size computed from the validated header and checked against the bytes remaining
- [ ] 2.3 Validate metadata (required keys, consent true, allowed keys only, length caps) and per-frame pose/intrinsics (finite, bottom row, orthonormal rotation within 1e-3, zero skew), each raising a distinct code that names the frame index where relevant
- [ ] 2.4 Write `scripts/make_scan_fixture.py` that builds the golden bundle from `tests/_scan_synth.py` with fixed seeds and a pinned timestamp, writes `tests/fixtures/scan_bundle_golden.bin` and `tests/fixtures/scan_bundle_golden.json` (SHA-256 and expected parsed fields); keep the golden small (about 8 frames at 96x72, float16) so the file stays in the low hundreds of KB
- [ ] 2.5 Generate and commit the fixture; confirm `tests/test_scan_bundle.py` is green and that regenerating reproduces the bytes

## 3. Relief pipeline

- [ ] 3.1 Create `scan_relief.py` with `ReliefParams` (defaults from the spec: pitch 0.75, margin 6, taper 8, sigma 1.0, gain 1.0, base thickness 90, min coverage 0.6, relief 8-120 mm, `max_hausdorff_mm` 0.3, `target_faces` 10,000), parameter validation up front, and `QualityError` carrying `code`, `value`, `threshold`; re-export `read_bundle` and `BundleError`
- [ ] 3.2 Implement registration and fusion: per-frame valid-depth filter, `depth_mirrored` flip, intrinsics rescale, unproject, CV-to-ARKit axis flip, `inv(anchor) @ camera`, mm conversion, per-frame max-Z binning, per-cell median with the `max(3, ceil(0.2 * N))` observation floor; process frames one at a time and drop each after binning
- [ ] 3.3 Implement the mask (convex hull of face vertices inflated by the margin; inscribed-ellipse fallback) and the grid window sizing with the 400-cell cap
- [ ] 3.4 Implement normalised-Gaussian hole fill, global smoothing, the coverage / `relief_flat` / `relief_extreme` gates, and Z gain about the median
- [ ] 3.5 Implement taper (smoothstep outside the mask) and the fixed-thickness floor so every border cell sits exactly on the floor
- [ ] 3.6 Implement the heightfield-to-solid builder: top surface, border walls, bottom as a fan from the centre point; verify watertight, winding-consistent, positive volume, face toward +Z, forehead toward +Y (flip winding or axes in one place, with a comment citing the spec)
- [ ] 3.7 Keep `scan_relief.py` under 700 lines; if it will not fit, move the solid builder into `scan_solid.py` and update the structure notes in `architecture.md`
- [ ] 3.8 Confirm `tests/test_scan_relief.py` geometry tests are green (everything except preset output, which needs group 4)

## 4. Preset output via the existing importer

- [ ] 4.1 Add the optional `source_override` keyword to `scripts/_import_stl.import_stl` (mapping with `path` and `sha256`, validated, replaces only those two sidecar `source` fields; default `None` leaves output byte-identical) (`scripts/import_head_mesh.py` imports `import_stl` by name at lines 71-84, so it needs no change)
- [ ] 4.2 Implement `scan_relief.write_scan_preset(bundle_bytes, out_dir, params, now=None, name=None)`: compute the bundle SHA-256, derive the id (`scan_<UTC yyyymmdd_hhmmss>_<6 hex>` from `now`), build the solid into a temporary directory, call `import_stl(..., source_override=...)`, write nothing to `out_dir` on any failure, and return the id plus a metrics dict (`coverage`, `relief_mm`, `frames`, `faces`, `hausdorff_max_mm`)
- [ ] 4.3 Add the scan provenance keys (`subject`, `consent`, `generator: "scan_relief"`, optional `expression` and `device`) through the importer's allow-listed `source_meta`; `subject`, `consent` and `generator` are already allowed, `expression` and `device` are not, so add those two to `ALLOWED_SOURCE_META_KEYS` (`scripts/_import_stl.py:27-36`) and keep the sidecar free of local paths
- [ ] 4.4 Calibrate `max_hausdorff_mm` and `target_faces` against the synthetic head and the golden bundle; if 0.3 mm at 10k faces fails on plausible noise, raise `target_faces` first and record the numbers for `verification.md` (do not loosen the tolerance silently)
- [ ] 4.5 Confirm the `place_target` test (default stock, 35 mm relief) passes, and that existing `tests/test_import_head_mesh.py` tests pass unchanged

## 5. Command-line importer

- [ ] 5.1 Create `scripts/scan_to_preset.py`: argparse for the bundle path, `--out-dir`, `--z-gain`, `--pitch-mm`, `--base-thickness-mm`, `--taper-mm`, `--mask-margin-mm`, `--name`; print the id and metrics; exit 0 / 2 (bundle or parameter error) / 3 (quality failure, with the code)
- [ ] 5.2 Confirm the CLI tests are green and that the script runs from a different working directory

## 6. Upload endpoint

- [ ] 6.1 Create `server_support/scan_upload.py`: `handle(request, preset_dir)` implementing, in this order, flag check (404), token configured (503), constant-time token check (401), declared-length cap (413), non-blocking lock (429 with `Retry-After`), streamed body with a running cap (413), empty body (422), `run_in_threadpool` processing, error mapping, 201 response; import `scan_relief` and `scripts._import_stl` lazily inside the worker, and never log or return the token
- [ ] 6.2 Collapse the redundant double blank lines between the module-level constants in `server.py` (the `PRESET_DIR` ... `PRESET_LABELS` block) to recover headroom without changing any AST
- [ ] 6.3 Add the route to `server.py` (top level, always registered): `@app.post("/api/scans", status_code=201)` delegating to `scan_upload.handle(request, PRESET_DIR)`; add the `Request` import and the helper import; confirm `wc -l server.py` is at most 700
- [ ] 6.4 Add `presets/scan_*` to `.gitignore`
- [ ] 6.5 Confirm `tests/test_scan_upload.py` and `tests/test_module_structure.py` are green, and that the route does not appear to take `_GEN_SEMAPHORE`

## 7. Documentation

- [ ] 7.1 Add a short "Face scan pipeline" section to `README.md` (or `HANDOFF.md` if that is where runtime usage lives): the bundle contract in one paragraph with a pointer to the spec, the CLI usage, the two environment variables, the binding warning (the rest of the API has no auth), and the single-view limitation
- [ ] 7.2 Write the iOS writer contract note for the follow-up change: the conventions, the golden fixture's expected orientation (which side the asymmetric bump falls on), and the open questions inherited from `architecture.md`

## 8. Verification & Empirical Audit

- [ ] 8.1 Run the touched files individually through `scripts/safe-test.sh` (`tests/test_scan_bundle.py`, `tests/test_scan_relief.py`, `tests/test_scan_upload.py`, `tests/test_import_head_mesh.py`, `tests/test_module_structure.py`), then the default tier once (`scripts/safe-test.sh`) and confirm `peak_rss_mb <= 1536` and `wall_s <= 600`; run `scripts/safe-test.sh --node` once for the lint and browser smoke
- [ ] 8.2 Run the heavy tier once, serialised, with the verification settings from `AGENTS.md`, including the end-to-end toolpath on a scan preset
- [ ] 8.3 Run the manual verification steps in `tests.md` (CLI, upload, studio listing, closed gate, bad token and body, structure guards) and keep the verbatim output
- [ ] 8.4 Populate `verification.md` with the Requirement Adherence Audit Matrix (every requirement and scenario across the three specs mapped to a test or manual step and its result), the resolved and still-open items from `research.md` (unverified assumptions, now checked or carried to the iOS change), the Hausdorff calibration numbers from 4.4, the measured peak RSS of the scan tests, and the verbatim execution logs

## 7. Post-Implementation & Verification Obligations
When `spec-coder-sub` finishes:
1. Verify all checkboxes in `tasks.md` are marked `- [x]`. Only tick boxes that genuinely ran and passed.
2. Data preservation: confirm no existing preset (`presets/base_head*`, `demo_head*`, `head_2*`) changed (`git status presets/` shows nothing tracked modified) and that `tests/fixtures/golden_*.json` are untouched. Confirm `tests/test_import_head_mesh.py` passes unmodified apart from the one added regression test.
3. Ensure `openspec/changes/add-face-scan-relief-pipeline/verification.md` is populated with:
   - Executive Summary & Environment
   - Requirement Adherence Audit Matrix (every scenario in `face-scan-capture-bundle`, `face-scan-relief` and `scan-upload-endpoint` mapped to its verifying test or manual step)
   - Resolved Assumptions & Empirical Proof (each row of `research.md` "Unverified assumptions": checked, or explicitly carried to the iOS change)
   - Nomenclature & Code Symbol Audit (no `toolpath.heightmap` import from the scan modules; "floor" and "relief grid" used as the glossary defines)
   - Verbatim Execution Logs (including peak RSS, wall time and the Hausdorff calibration numbers)
4. Automatically run verification via `openspec-verify-change`.

## 8. Verification Review & Single-Pass Automated Repair (Max Retries = 1)
- **If verification succeeds with zero critical issues**:
  1. Sync delta specs via the `openspec-sync-specs` skill for `add-face-scan-relief-pipeline`.
  2. **Open a Pull Request**:
     - You are already on `feat/add-face-scan-relief-pipeline`; stay on it.
     - Stage and commit all implementation code and every artifact in the change directory (`git add openspec/changes/add-face-scan-relief-pipeline openspec/specs <implementation-files>`), then push (`git push -u origin HEAD`). Never stage `presets/scan_*` or anything under `.claude/`.
     - Open the PR **against `feat/fix-floating-rig-parts-and-wax-islands`, not `main`**: `gh pr create --base feat/fix-floating-rig-parts-and-wax-islands` with a concise title and a body summarizing `proposal.md` and `verification.md`, and state in the body that the change is stacked on that branch (it needs `source_meta` and the other unmerged work) and should be retargeted to `main` after that branch merges. If that base branch is not on `origin`, stop and ask the user instead of falling back to `main`.
     - Report the PR URL.
- **If CRITICAL issues or failed test verification errors are detected on initial pass**:
  1. Announce: "Verification failed on initial pass. Attempting a single bounded repair pass via subagent..."
  2. Delegate a single-pass repair task to `spec-coder-sub` with the verification failure context:
     > "Fix the specific verification failures and test errors reported for change 'add-face-scan-relief-pipeline'. Refer to the error log, make minimal targeted patches to resolve the failures, run verification commands, and update tasks.md."
  3. Re-run verification via `openspec-verify-change`.
  4. **If verification passes after repair**:
     - Sync delta specs via the `openspec-sync-specs` skill for `add-face-scan-relief-pipeline`.
     - Stage, commit, push the branch, and open the PR as described above.
  5. **If verification STILL fails after the single repair pass**:
     - **HALT**: Do NOT loop or re-run again. Present the Verification Report and remaining blockers to the user for manual guidance.
- **Known judgment calls to surface, not hide**: if the 0.3 mm Hausdorff gate at 10k faces fails on the synthetic head (task 4.4), report the measured numbers and the face-count increase you chose; if `server.py` cannot fit under 700 lines without moving code, HALT and ask rather than adding an exemption or relocating routes.

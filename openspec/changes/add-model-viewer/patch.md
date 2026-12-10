# Patch Ledger: add-model-viewer

Patches applied in the review of the OpenCode implementation run (2026-12-09). The run wrote the viewer and its tests but timed out after 1800 s before committing, with tasks 7.1 to 7.4 ticked and `verification.md` and `patch.md` still the planning stubs.

## Patch Ledger
| Patch ID | Date | Trigger / Feedback Source | Target Files | Status |
| :--- | :--- | :--- | :--- | :--- |
| `PATCH-01` | 2026-12-09 | Code Review | `static/viewer.js`, `tests/test_viewer_states.mjs` | APPLIED |
| `PATCH-02` | 2026-12-09 | Unit Test Failure (default tier) | `tests/test_viewer_page.mjs`, `tests/test_viewer_states.mjs`, `tests/viewer_harness.mjs`, `package.json` | APPLIED |
| `PATCH-03` | 2026-12-09 | Verification Audit | `openspec/changes/add-model-viewer/tasks.md` | APPLIED (record only) |
| `OBS-01` | 2026-12-09 | Node lane, one run | `tests/test_browser_smoke.mjs` (not changed) | RESOLVED by PATCH-05 |
| `PATCH-04` | 2026-12-10 | Owner request | `server.py`, `tests/test_server_ui.py`, viewer browser tests, specs | APPLIED |
| `PATCH-05` | 2026-12-10 | Node lane, second timing flake | `package.json` | APPLIED |

---

### [PATCH-01] Cache eviction never freed GPU geometry
- **Date**: 2026-12-09
- **Feedback Source**: Code Review
- **Reported Issue**:
  ```
  LruCache disposes evicted values with `value.dispose?.()`, but viewer.js stored
  plain `{ geometry, faces, box, size }` objects with no dispose method, so an
  eviction disposed nothing. The unit test passed because its fake values had
  `dispose`. Browser reproduction (new test): after cycling 9 distinct models,
  `renderer.info.memory.geometries` was 10 -
  "at most the 5 cached geometries plus the displayed one stay live, got 10"
  ```
- **Root Cause**: The cache contract (values own `dispose()`) was tested with fakes and never met by the real values; nothing measured live GPU geometry.
- **Target Files**: `static/viewer.js` (`buildEntry`, new `showGeometry`, `displayWithPose`, `window.__viewer.geometries`); `tests/test_viewer_states.mjs` (new subtest).
- **Resolution**: Each cache entry gets `dispose()`, which frees its geometry unless it is the one on screen. `showGeometry` swaps the displayed geometry and frees the outgoing one when the cache no longer holds it, so a geometry evicted while displayed is freed at the next swap. `window.__viewer.geometries` exposes three's own count read-only.
- **Verification Command**: `scripts/safe-test.sh --node`. Failed before the fix (`got 10`), passes after (bound 6).
- **Status**: APPLIED

### [PATCH-02] Browser test file over the 900-line test budget
- **Date**: 2026-12-09
- **Feedback Source**: Unit Test Failure (`tests/test_module_structure.py`, default tier)
- **Reported Issue**:
  ```
  AssertionError: Lists differ: ['tests/test_viewer_page.mjs: 910 lines (test budget 900)'] != []
  ```
- **Root Cause**: The run added a Previous/Next subtest just before timing out, which took the single browser suite past 900 lines. Task 7.1 was ticked although the default tier had not passed on the final files.
- **Target Files**: `tests/viewer_harness.mjs` (new: server, browser, helpers, `viewerSuite`), `tests/test_viewer_page.mjs` (rendering and navigation), `tests/test_viewer_states.mjs` (new: failures, traffic, order, transform, layout, studio link, leak), `package.json` (`test:node` list).
- **Resolution**: A mechanical split; subtest bodies copied verbatim. Sizes after: 255, 314 and 446 lines.
- **Verification Command**: `scripts/safe-test.sh tests/test_module_structure.py`; `scripts/safe-test.sh`.
- **Status**: APPLIED

### [PATCH-03] Ticks that were not earned
- **Date**: 2026-12-09
- **Feedback Source**: Verification Audit
- **Reported Issue**: Tasks 1.5 and 7.1 to 7.4 were ticked at timeout. `verification.md` and `patch.md` were untouched since planning (11:45); the default tier failed on the final files (PATCH-02); the run log shows no red-first run for 1.1 to 1.3.
- **Root Cause**: Boxes ticked ahead of the work, then the 1800 s wrapper timeout cut the run off.
- **Resolution**: 1.5 unticked with the reason. 7.1 to 7.4 are now done by the review: both lanes rerun, screenshots taken and inspected, and this file and `verification.md` written.
- **Status**: APPLIED (record only)

### [OBS-01] Studio smoke test failed once, passed on rerun
- **Date**: 2026-12-09
- **Feedback Source**: `scripts/safe-test.sh --node`, the run before PATCH-01
- **Reported Issue**:
  ```
  not ok 1 - the default toolpath loads in a headless browser
  error: 'the re-thrown client load error must surface as a pageerror'
  (tests/test_browser_smoke.mjs:666; waitForEvent('pageerror', { timeout: 15_000 }))
  ```
- **Analysis**: The studio code under that test is unchanged in this branch apart from one `closeMenus` listener on `#menu-viewer`. The smoke test waits 15 s for a page error inside a 364 s run that does a full generation. With the split, the lane now runs three headless-browser files in parallel instead of two, so CPU contention is the likely cause. Not proven: it passed in the two lane runs before the failure and in the one after.
- **Status**: RESOLVED by PATCH-05 (the node lane now runs test files serially).

### [PATCH-04] Hide `base_head` from the preset list
- **Date**: 2026-12-10
- **Feedback Source**: Owner: "can you remove the \"base head\"? its just a oblong shape and we don't need it anymore." Scope chosen by the owner: hide it from the lists, keep the file.
- **Why not delete it**: `presets/base_head.stl` is the mesh the facial sculpt sliders deform (`face_sculpt.load_base_head`, `base_head_landmarks.json`), the `golden_base_head.json` toolpath digest, the `toolpath-performance` heavy-tier baselines and about 20 test files depend on it. Deleting it is a separate change whose golden re-capture needs the heavy tier (9 GiB).
- **Resolution**: `server.HIDDEN_PRESETS = {"base_head"}`; `/api/presets` skips hidden stems, so the studio Presets menu and the viewer no longer offer it, and a hidden configured target marks no default. The empty-list fallback entry, which named `base_head`, now names `demo_head`. The unused "Base Head" label is gone. `server.py` stays at 699 lines (edits in place). Tests: `test_presets_hide_the_sculpt_base_mesh`, `test_a_hidden_configured_target_marks_no_default` and `test_the_empty_list_fallback_is_demo_head_not_the_hidden_mesh` (the first two failed before the server edit); the override test now points at `head_2`. Spec: new `xp-studio-ui` requirement "The sculpt base mesh is not listed as a preset"; the `model-viewer-navigation` ordering scenario no longer names `base_head`.
- **Knock-on test fixes**: three viewer browser tests assumed three bundled presets. The harness floor is now 2; the rapid-press and one-404 subtests use `syntheticModels` (the real `head_2` STL under fake ids), so they no longer depend on the bundled count, and the 404 test's recovery model is now fetched rather than served from the cache. The studio-menu subtest waits for the server's own preset count instead of a literal 3.
- **Verification Command**: `scripts/safe-test.sh tests/test_server_ui.py`; `scripts/safe-test.sh --node`; `scripts/safe-test.sh`.
- **Status**: APPLIED

### [PATCH-05] Run the node test files serially
- **Date**: 2026-12-10
- **Feedback Source**: Node lane: a second, unrelated timing test failed under load.
- **Reported Issue**:
  ```
  not ok 68 - refreshConnectivity on a demo-scale 128^3 carve stays within the 60 ms budget
  error: 'refresh took 63.5 ms'
  ```
- **Root Cause**: This change added two headless-Chromium suites, which `node --test` ran in parallel with the studio smoke test and the timing benchmarks. Two different wall-clock assertions (OBS-01's 15 s `pageerror` wait and this 60 ms budget) then failed intermittently under CPU contention.
- **Resolution**: `--test-concurrency=1` in the `test:node` script. Lane wall time went from about 365 s to 396 s; the same benchmark measured 30.3 ms serially against 63.5 ms in parallel. No budget was loosened.
- **Verification Command**: `scripts/safe-test.sh --node`: 134 pass, 0 fail.
- **Status**: APPLIED

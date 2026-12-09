# Patch Ledger: add-model-viewer

Patches applied in the review of the OpenCode implementation run (2026-12-09). The run wrote the viewer and its tests but timed out after 1800 s before committing, with tasks 7.1 to 7.4 ticked and `verification.md` and `patch.md` still the planning stubs.

## Patch Ledger
| Patch ID | Date | Trigger / Feedback Source | Target Files | Status |
| :--- | :--- | :--- | :--- | :--- |
| `PATCH-01` | 2026-12-09 | Code Review | `static/viewer.js`, `tests/test_viewer_states.mjs` | APPLIED |
| `PATCH-02` | 2026-12-09 | Unit Test Failure (default tier) | `tests/test_viewer_page.mjs`, `tests/test_viewer_states.mjs`, `tests/viewer_harness.mjs`, `package.json` | APPLIED |
| `PATCH-03` | 2026-12-09 | Verification Audit | `openspec/changes/add-model-viewer/tasks.md` | APPLIED (record only) |
| `OBS-01` | 2026-12-09 | Node lane, one run | `tests/test_browser_smoke.mjs` (not changed) | OBSERVED, not fixed |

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
- **Status**: OBSERVED. If it recurs, raise that 15 s wait or serialise the browser files (`--test-concurrency`); do not paper over it in this change.

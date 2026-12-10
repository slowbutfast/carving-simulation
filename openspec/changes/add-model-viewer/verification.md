## Executive Summary & Environment

- **Status**: Implemented and verified in the sandbox. Every automated scenario passes. Owner checks 6.1 and 6.2 are done (2026-12-10); 6.3 is partly reported (buttons work; touch orbit and pinch not reported) and 6.4 was not reported. At the owner's request `base_head` is now hidden from the preset list (PATCH-04), and the node lane runs serially (PATCH-05). The OpenCode run timed out uncommitted; the review fixed a GPU geometry leak (PATCH-01) and a test-budget failure (PATCH-02) and corrected unearned task ticks (PATCH-03). See `patch.md`.
- **Date**: 2026-12-09
- **Environment**: Linux aarch64 sandbox; Node v22.23.2; Python 3.11.2 (`.venv`); playwright-core 1.65.1 with the cached headless Chromium (SwiftShader WebGL); three.js 0.187.0 from `/vendor`; all runs through `scripts/safe-test.sh`.

## Requirement Adherence Audit Matrix

Browser tests are in `tests/test_viewer_page.mjs` (P) and `tests/test_viewer_states.mjs` (S); unit tests in `tests/test_viewer_core.mjs` (C); lint in `tests/test_xp_ui_lint.mjs` (L). All PASS in the node lane run recorded below, unless stated.

| Capability | Requirement & Scenario | Verification Method / Test File | Status |
| :--- | :--- | :--- | :--- |
| `model-viewer-page` | Static page / The page is served | P: "the page is served and shows the default preset" (HTTP 200, `text/html`, both import-map entries) | **PASS** |
| `model-viewer-page` | Static page / The server gains no route | `git diff origin/main -- server.py` shows only the `HIDDEN_PRESETS` edits (no route, no decorator); `wc -l server.py` = 699; `tests/test_module_structure.py` green | **PASS** |
| `model-viewer-page` | Presets API / Default model | P: "the page is served and shows the default preset" | **PASS** |
| `model-viewer-page` | Presets API / Deep link | P: "a deep link opens the named model and an unknown id is reported" | **PASS** |
| `model-viewer-page` | Presets API / Unknown deep link | same subtest | **PASS** |
| `model-viewer-page` | Presets API / Initial selection rule | C: "initialIndex prefers a known deep link, then the default, then zero" | **PASS** |
| `model-viewer-page` | Machine frame / Forehead appears above the chin | C: "the initial pose puts +Y (forehead) above -Y (chin) on screen"; screenshots (below) | **PASS** |
| `model-viewer-page` | Machine frame / Distance scales with the model | C: "FIT is 1.9 and the initial distance is 1.9 times the largest dimension"; "near and far planes enclose the whole box at both sizes" | **PASS** |
| `model-viewer-page` | Machine frame / Degenerate box | C: "a degenerate or malformed box yields a finite pose, never NaN" | **PASS** |
| `model-viewer-page` | Machine frame / The model is not moved | S: "the mesh transform is the identity for every preset" | **PASS** |
| `model-viewer-page` | Cycling keeps direction / Direction is preserved across models | C: "refit keeps the viewing direction and rescales to the new model" | **PASS** |
| `model-viewer-page` | Cycling keeps direction / Reset | P: "a drag orbits, R restores the initial pose" | **PASS** |
| `model-viewer-page` | Lighting / Light cycles | P: "L cycles the key light through data-light 1, 2, 3, 0, 1" | **PASS** |
| `model-viewer-page` | Lighting / Azimuth maths | C: both `lightDirection` tests | **PASS** |
| `model-viewer-page` | Orbit controls / Arrow keys do not move the camera | P: "a single-model list ignores the arrows and never pans the camera"; L: "...never bind arrow keys" | **PASS** |
| `model-viewer-page` | Orbit controls / Drag orbits | P: "a drag orbits, R restores the initial pose" | **PASS** |
| `model-viewer-page` | Keyboard cycling / Arrow keys cycle | P: "arrow keys, Home and End cycle and wrap" | **PASS** |
| `model-viewer-page` | Keyboard cycling / Focused dropdown is left alone | P: "a focused dropdown moves exactly one entry" | **PASS** |
| `model-viewer-page` | Keyboard cycling / Modified keys are ignored | C: "keyAction ignores ctrl, meta and alt chords" | **PASS** |
| `model-viewer-page` | Keyboard cycling / Key map | C: "keyAction maps the arrow, Home, End, R and L keys and ignores the rest" | **PASS** |
| `model-viewer-page` | Wrapping / Wrap | C: "step wraps both ways, holds with one model and returns -1 with none" | **PASS** |
| `model-viewer-page` | Latest request wins / Rapid presses end on the right model | P: "three quick presses with slow STLs land on the third model" | **PASS** |
| `model-viewer-page` | Latest request wins / LRU eviction disposes | C: "LruCache(5) disposes the least recently used entry exactly once"; S: "cycling past the cache capacity keeps GPU geometry bounded" (real geometry, PATCH-01) | **PASS** |
| `model-viewer-page` | Latest request wins / Recently used entries survive | C: "LruCache reads refresh recency so the second entry is evicted instead" | **PASS** |
| `model-viewer-page` | Says what it shows / Status text | C: "statusText matches the specified status line exactly" | **PASS** |
| `model-viewer-page` | Says what it shows / The note is present | P: "the page is served and shows the default preset" (`#viewer-note` visible, says raw preset, scales and slices) | **PASS** |
| `model-viewer-page` | Errors / Presets API down | S: "a failed presets API shows an error and Retry recovers" | **PASS** |
| `model-viewer-page` | Errors / Empty list | S: "an empty preset list is reported and the arrows do nothing" | **PASS** |
| `model-viewer-page` | Errors / One bad model | S: "one 404 model shows its error and cycling continues" | **PASS** |
| `model-viewer-page` | Touch and keyboard / Buttons cycle | P: "the Previous and Next buttons cycle exactly like the arrow keys" | **PASS** |
| `model-viewer-page` | Touch and keyboard / Phone width | S: "375 px phone width has no horizontal overflow and 44 px controls"; phone screenshot | **PASS** |
| `model-viewer-page` | Touch and keyboard / Touch orbit on a phone | Owner, task 6.3: "the buttons work" on the phone | **PARTIAL (owner)**: buttons confirmed; drag-orbit and pinch not reported |
| `model-viewer-page` | Read-only / No writes | S: "every request is a read-only GET and the viewer never polls" | **PASS** |
| `model-viewer-page` | Read-only / Emoji guard and lint | L: "UI sources are free of Unicode emoji"; ESLint zero errors in the lane | **PASS** |
| `model-viewer-navigation` | File menu / The item exists and opens a new tab | L: "index.html offers 3D Model Viewer in the static File menu" | **PASS** |
| `model-viewer-navigation` | File menu / Opening it keeps a running job alive | S: "the studio File menu opens the viewer without disturbing the studio" | **PASS, partial**: asserts the studio DOM (status, state, preset, canvas) is unchanged after the new tab opens, but with no generation job running. A live job is covered only by the manual check (tests.md) |
| `model-viewer-navigation` | File menu / The item survives a preset reload | same subtest (after `populatePresetMenu`) | **PASS** |
| `model-viewer-navigation` | File menu / Menu dismissal still works | same subtest (Escape, outside click, and close after choosing the item) | **PASS** |
| `model-viewer-navigation` | Back link | P: "the page is served and shows the default preset" (`Open Studio` to `/`, hint names Left, Right, R, L) | **PASS** |
| `model-viewer-navigation` | Order / Scans follow bundled presets | S: "scans follow the bundled presets and a new scan needs a reload" | **PASS**: the scan is injected with `page.route` on `/api/presets`, not written to `presets/` (tests must not write there); the server's sort order is pinned separately by `tests/test_scan_upload.py` |
| `model-viewer-navigation` | Order / A new scan appears after reload | same subtest | **PASS** (same route-injection caveat) |
| `model-viewer-navigation` | Order / No polling | S: "every request is a read-only GET and the viewer never polls" | **PASS** |
| `xp-studio-ui` | XP shell, menu bar / Window chrome, menus, mobile tabs, emoji-free guard | L (emoji guard over the 3 new files and existing ones); `tests/test_browser_smoke.mjs` | **PASS** (see OBS-01 for one intermittent smoke failure) |
| `xp-studio-ui` | Sculpt base mesh not listed / base_head is not listed | `tests/test_server_ui.py::test_presets_hide_the_sculpt_base_mesh` (red first), `::test_presets_lists_the_bundled_targets` | **PASS** |
| `xp-studio-ui` | Sculpt base mesh not listed / A hidden configured target marks no default | `tests/test_server_ui.py::test_a_hidden_configured_target_marks_no_default` (red first) | **PASS** |
| `xp-studio-ui` | Sculpt base mesh not listed / The empty-list fallback is demo_head | `tests/test_server_ui.py::test_the_empty_list_fallback_is_demo_head_not_the_hidden_mesh` | **PASS** |
| `xp-studio-ui` | XP shell, menu bar / The File menu offers the viewer | S: "the studio File menu opens the viewer without disturbing the studio" | **PASS** |

## Resolved Assumptions & Empirical Proof

| Assumption from research.md | How Verified in Code/Tests | Result / Value | Volatility |
| :--- | :--- | :--- | :--- |
| Headless Chromium renders the viewer | Both browser suites pass; screenshots captured | Renders; WebGL via SwiftShader | decays |
| Arrow keys do not double-fire on a focused select | P: "a focused dropdown moves exactly one entry" | Moves one entry | stable |
| `html=True` serves `/viewer.html` with the extension | P: HTTP 200 | Served | stable |
| Default pose reads well | Headless screenshots; owner 2026-12-10 | Diagonal three-quarter view rolls the face about 40 degrees. Owner: "the initial angle is fine cause you can just move the object around." Kept | decays |
| A real scan reads correctly in the viewer | Owner, desktop browser, 2026-12-10 | "the scan looks like me in the model viewer. looks great." Mirroring not assessed separately; the sticker test remains the check | decays |
| Which bundled presets are face-up | Screenshots | `demo_head` is a face relief, face toward +Z. `base_head` renders as a smooth ellipsoid with no features, so "face-up" does not apply. `head_2` (258 faces) captured, not judged | decays |
| Phone Safari handles touch orbit | Owner, phone over the LAN | Buttons work; drag-orbit and pinch not reported | decays |
| A hosted deployment serves the viewer | Not checked | PENDING | decays |

## Nomenclature & Code Symbol Audit

| Glossary Term | Final Code Identifier | Location / File | Verified Compliant? |
| :--- | :--- | :--- | :--- |
| Viewer | `/viewer.html`, `#viewer-window`, `#viewer-stage` | `static/viewer.html`, `static/viewer.js` | Yes |
| Raw solid / Placed target | `#viewer-note`: "This is the raw preset solid. The carve scales and slices it to fit the stock..." | `static/viewer.html` | Yes |
| Machine frame | `camera.up.set(0, 0, 1)`; mesh never transformed | `static/viewer.js` | Yes |
| Preset | `presets` from `/api/presets`; `presetPath` | `static/viewer.js`, `static/viewer_core.js` | Yes |
| Endpoint (owner's word) | none added; `server.py` unchanged | | Yes |

## Landed Tech Footprint & Patterns

| Adopted Pattern / Package | Implementation File(s) | Verification Command / Suite |
| :--- | :--- | :--- |
| three.js `OrbitControls`, `STLLoader` via the `/vendor` import map | `static/viewer.js`, `static/viewer.html` | `scripts/safe-test.sh --node` |
| Pure core module (as `wax_sdf_core.js`) | `static/viewer_core.js` (no imports) | `tests/test_viewer_core.mjs` |
| LRU cache with disposal on eviction | `LruCache` in `static/viewer_core.js`; entry `dispose()` and `showGeometry` in `static/viewer.js` | C and S suites |
| Real-server browser harness (as `test_browser_smoke.mjs`) | `tests/viewer_harness.mjs` | P and S suites |
| Plain anchor menu item with one `closeMenus` listener | `static/index.html`, `static/xp.css`, `static/studio/shell.js` (one line, `document.getElementById`) | L and S suites |

## Invalidated Hypotheses & Mid-Build Adjustments

| Original Belief | What Proved Wrong | Final Resolution | Rationale |
| :--- | :--- | :--- | :--- |
| One browser test file fits the 900-line budget | It reached 910 lines | Split into a harness and two suites (PATCH-02) | Budget is enforced on `*.mjs` |
| The `LruCache` disposal contract covers GPU memory | The real cache values had no `dispose` | Entry `dispose()` plus `showGeometry` (PATCH-01) | Unit fakes hid the gap; a browser test now measures it |
| The menu link needs no JavaScript (architecture D12) | Not established either way: the implementation took the planned fallback without recording whether the menu stayed open | One `closeMenus` listener in `shell.js` (task 4.3); S asserts the menu closes after the item is chosen | Fallback is one line and tested; owner task 6.4 still records the feel |
| `dom['menu-viewer']` would reach the link | The `dom` registry in `context.js` is a fixed id list | `document.getElementById('menu-viewer')` | No registry edit needed |

## Implementation-Discovered Deferrals

- **Double spaces in the status line and hint collapse in HTML.** The text content is exact (what tests assert); the rendering shows single spaces. Reason: cosmetic; `white-space: pre` on `#viewer-status` would fix it.
- **Deleting `base_head` outright** (file, landmarks, golden digest, sculpt-on-base_head paths, ~20 tests). Reason: the owner chose to hide it; deletion needs the heavy tier to re-capture goldens.
- Carried from planning: placed-target preview, iOS "open in viewer" button, polling for new scans.

## Empirical Execution Logs & Evidence

Node lane before the leak fix (leak test red, as intended; one smoke-test flake, OBS-01):

```
not ok 9 - cycling past the cache capacity keeps GPU geometry bounded
  error: 'at most the 5 cached geometries plus the displayed one stay live, got 10'
# tests 135  # pass 131  # fail 3  # skipped 1
safe-test: status=1 peak_rss_mb=806 wall_s=366 tier=default
```

Node lane after the fix:

```
$ scripts/safe-test.sh --node
1..117
# tests 135
# pass 134
# fail 0
# skipped 1          (SDF performance benchmark, opt-in, pre-existing)
safe-test: status=0 peak_rss_mb=807 wall_s=361 tier=default
```

Budget failure before the split, then the default tier after it:

```
$ scripts/safe-test.sh tests/test_module_structure.py
AssertionError: Lists differ: ['tests/test_viewer_page.mjs: 910 lines (test budget 900)'] != []
safe-test: status=1 peak_rss_mb=99 wall_s=10 tier=default

$ scripts/safe-test.sh
Ran 596 tests in 389.708s
OK (skipped=28)
safe-test: status=0 peak_rss_mb=1345 wall_s=391 tier=default
```

Screenshots (headless, `?preset=<id>`, default pose), status lines as rendered:

```
desktop_base_head.png  1 / 3  Base Head  5120 faces  60.0 x 52.0 x 80.0 mm
desktop_demo_head.png  2 / 3  Demo Head (face-up)  10000 faces  154.1 x 180.6 x 123.2 mm
desktop_head_2.png     3 / 3  Head 2  258 faces  63.9 x 55.3 x 77.6 mm
phone_demo_head.png    2 / 3  Demo Head (face-up)  10000 faces  154.1 x 180.6 x 123.2 mm  (375 x 700)
```

The sizes and face counts match an independent `trimesh` load of the same STLs (research.md, Verified facts).

### Metrics & Data Invariants
| Metric / Count | Before | After | Delta / Observation |
| :--- | :--- | :--- | :--- |
| `server.py` lines | 699 | 699 | 0; byte-identical to `origin/main` |
| Default tier tests | 596 OK, 28 skipped | 596 OK, 28 skipped | unchanged (no Python added) |
| Node lane tests | not measured on `origin/main` | 135 (134 pass, 1 opt-in skip) | new: 21 core, 9 page and 9 states subtests, 5 lint tests |
| Live GPU geometries after 9 models | 10 | at most 6 | PATCH-01 |
| `presets/` contents | 3 STLs | 3 STLs | tests never write there |

After the owner follow-ups (PATCH-04, PATCH-05), 2026-12-10:

```
$ scripts/safe-test.sh tests/test_server_ui.py      # before the server edit
FAIL: test_a_hidden_configured_target_marks_no_default
FAIL: test_presets_hide_the_sculpt_base_mesh
Ran 9 tests  FAILED (failures=2)

$ scripts/safe-test.sh --node                       # parallel, base_head hidden
not ok 68 - refreshConnectivity on a demo-scale 128^3 carve stays within the 60 ms budget
  error: 'refresh took 63.5 ms'
safe-test: status=1 peak_rss_mb=795 wall_s=365 tier=default

$ scripts/safe-test.sh --node                       # --test-concurrency=1
# refreshConnectivity 128^3: 30.3 ms (budget 60 ms)
# tests 135  # pass 134  # fail 0  # skipped 1
safe-test: status=0 peak_rss_mb=802 wall_s=396 tier=default

$ scripts/safe-test.sh
Ran 599 tests in 381.362s
OK (skipped=28)
safe-test: status=0 peak_rss_mb=1116 wall_s=382 tier=default
```

`server.py` is 699 lines; its only changes from `origin/main` are the in-place `HIDDEN_PRESETS` edits.

## Quick Re-Verification (60-Second Audit)

```bash
wc -l server.py
scripts/safe-test.sh tests/test_module_structure.py
```
Expected output:
```
699 server.py
OK
safe-test: status=0 ... tier=default
```
The full browser proof is `scripts/safe-test.sh --node` (about 6 minutes; expect `# fail 0`).

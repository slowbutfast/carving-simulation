## 1. Test Scaffolding (TDD)

- [x] 1.1 Write `tests/test_viewer_core.mjs` against a not-yet-existing `static/viewer_core.js`: `step`, `initialIndex`, `keyAction`, `initialPose`, `refit`, `lightDirection`, `LruCache`, `statusText`, `presetPath` (tests.md Lane A). Run `scripts/safe-test.sh --node` and confirm it fails because the module is missing.
- [x] 1.2 Extend `tests/test_xp_ui_lint.mjs` (tests.md Lane B): `#menu-viewer` inside `#menu-file` as the specified anchor and not inside `#menu-presets`; `viewer.html` import map, ids and `Open Studio` link; emoji guard over `static/viewer.html`, `static/viewer.js`, `static/viewer_core.js`; no `listenToKeyEvents` in `viewer.js`; 700-line budget on the new JS files. Confirm the new assertions fail.
- [x] 1.3 Write `tests/test_viewer_page.mjs` (tests.md Lane C; split in review into `tests/viewer_harness.mjs`, `tests/test_viewer_page.mjs` and `tests/test_viewer_states.mjs`), modelled on `tests/test_browser_smoke.mjs` (spawn the real server on an ephemeral port, headless Chromium, `SKIP_BROWSER_TESTS=1` skip, loud failure when Chromium is missing). Cover cycling, focused dropdown, single-model no-pan, rapid presses with delayed STLs, deep link, reset, orbit, light, API 500 with retry, empty list, one 404 model, read-only requests, no polling, 375 px width, coarse-pointer sizing, identity transform and the studio menu link. Confirm it fails (404 for `/viewer.html`).
- [x] 1.4 Add `tests/test_viewer_core.mjs` and `tests/test_viewer_page.mjs` to the explicit file list in the `test:node` script in `package.json` (it enumerates test files; unlisted files never run). Confirm `scripts/safe-test.sh --node` picks them up.
- [ ] 1.5 Record in the commit message that tasks 1.1 to 1.3 failed first, and why. **Not satisfiable:** the tests exist and pass, but the OpenCode run left no red-first evidence (its first recorded node lane already passed the viewer lint tests; patch.md PATCH-03). Only the leak test added in review (PATCH-01) was shown failing first.
- [x] 1.6 (review) Split `tests/test_viewer_page.mjs` (910 lines, over the 900 test budget) into `tests/viewer_harness.mjs`, `tests/test_viewer_page.mjs` and `tests/test_viewer_states.mjs`, and add the new suite to `test:node` (PATCH-02).

## 2. Pure Core Module

- [x] 2.1 Create `static/viewer_core.js` with no imports: `step`, `initialIndex`, `keyAction`, `presetPath`, `statusText` (research.md glossary terms; spec `model-viewer-page`).
- [x] 2.2 Add `initialPose`, `refit` and the shared `FIT = 1.9` constant on plain `{min, max}` boxes, with the finite-for-degenerate-box rule (architecture D8). Pin the initial direction so the forehead is above the chin.
- [x] 2.3 Add `lightDirection(step)` (25 degrees elevation, 90 degree azimuth steps, wrap) and `LruCache` with exactly-once disposal (architecture D7, D9).
- [x] 2.4 Run `scripts/safe-test.sh --node` for `tests/test_viewer_core.mjs` until green; ESLint clean.

## 3. Viewer Page

- [x] 3.1 Create `static/viewer.html`: the shared import map, `/xp.css`, the window structure of design.md section 4 (`#viewer-window`, toolbar, `#viewer-stage` with `tabindex="0"`, `#viewer-note`, `#viewer-status` with `aria-live="polite"`), the keyboard hint line and the `Open Studio` link. Scoped inline `<style>` for the stage colour (`--desktop`), the coarse-pointer 44 px sizing and the phone wrap. ASCII only.
- [x] 3.2 Create `static/viewer.js`: renderer, scene, camera with `up = (0,0,1)`, hemisphere and key lights, `OrbitControls` (damping off under `prefers-reduced-motion`; never `listenToKeyEvents`), `ResizeObserver`, render-on-demand loop (architecture D10, D11).
- [x] 3.3 Load the list once from `/api/presets`, resolve the initial model (`initialIndex`, `?preset=`), and say so in the status when a requested id is unknown. Validate each `path` with `presetPath` before fetching (architecture D14).
- [x] 3.4 Load and show a model: `STLLoader.parse`, zero-triangle check, normals, bounding box, mesh with `0xe8d595` `MeshStandardMaterial`, identity transform, dispose the replaced geometry through the cache, `Loading <label>...` while pending (architecture D6, D7, D15).
- [x] 3.5 Cycling: window `keydown` via `keyAction`, ignoring `input`, `select`, `textarea` and contenteditable targets; `preventDefault` only for handled keys; Previous, Next and dropdown share the same code path; `R` resets; `L` steps the light and sets `data-light`.
- [x] 3.6 Latest-wins loading with an `AbortController` and request ids; background prefetch of the neighbours; failure states from design.md (list error with Retry, empty list, per-model error that still lets cycling continue); no `console.error` on expected failures.
- [x] 3.7 Expose the read-only test state: `data-index`, `data-count`, `data-light` on `#viewer-stage`, and `window.__viewer` (camera position, target, mesh transform).
- [x] 3.8 Run `tests/test_viewer_page.mjs` through `scripts/safe-test.sh --node` until green for everything except the studio-menu case.

## 4. Studio Menu Link

- [x] 4.1 Edit `static/index.html`: add a `.menu-separator` and the `#menu-viewer` anchor (`role="menuitem"`, `class="menu-option"`, `href="/viewer.html"`, `target="_blank"`, `rel="noopener"`, empty `.menu-check` span, label `3D Model Viewer...`) at the end of `#menu-file`. Do not touch `#menu-presets`.
- [x] 4.2 Add the single scoped `a.menu-option` rule to `static/xp.css` (design.md section 4) and nothing else.
- [x] 4.3 Check the File menu's behaviour after the link is used in the real browser. Only if the menu stays open in a way that looks wrong, add a one-line `click` listener in `static/studio/shell.js` that calls `closeMenus()` (architecture D12); otherwise leave `shell.js` untouched.
- [x] 4.4 Run the studio-menu case of `tests/test_viewer_page.mjs` and the full `tests/test_xp_ui_lint.mjs`; confirm `tests/test_browser_smoke.mjs` still passes (studio unaffected).

## 5. Docs

- [x] 5.1 Add a short "Model viewer" paragraph to `README.md`: the URL, the keys, that it shows the raw preset not the carve, and that a new scan appears after a reload.
- [x] 5.2 Note in `ios/README.md` (one line) that the Mac's `/viewer.html` can preview a scan after sending; no Swift change.

## 6. Owner Checks (not runnable in the sandbox)

- [x] 6.1 Look at `base_head`, `demo_head` and `head_2` in the viewer and record which face the viewer and which do not (research.md, Unverified assumptions); adjust the default pose if needed. **Owner, 2026-12-10:** "the initial angle is fine cause you can just move the object around. looks good to me." Default pose kept. Per-preset orientation was not reported individually; the review's headless screenshots record `demo_head` as a face relief and `base_head` as a featureless ellipsoid (verification.md).
- [x] 6.2 Open a real scan in the viewer on a desktop browser; record whether it reads as a face and whether it looks mirrored (not a substitute for the sticker test). **Owner, 2026-12-10:** "the scan looks like me in the model viewer. looks great." Mirroring was not assessed separately; the sticker test remains the check.
- [ ] 6.3 Open `/viewer.html` on the phone over the LAN; record touch orbit, pinch and the buttons. **Owner, 2026-12-10:** "the buttons work." Touch orbit and pinch not reported; left open.
- [ ] 6.4 Record whether the studio File menu closes after choosing the link, and whether the stage colour keeps a shallow relief readable. Not reported by the owner. The menu closing is asserted by `tests/test_viewer_states.mjs`; readability is supported only by the owner's "looks great" for the scan.

## 7. Verification & Empirical Audit

- [x] 7.1 Run `scripts/safe-test.sh` (default tier; must pass with `peak_rss_mb <= 1536` and `wall_s <= 600`) and `scripts/safe-test.sh --node`; record verbatim results. Confirm `server.py` is still 699 lines and `git diff main -- server.py` is empty.
- [x] 7.2 Take headless screenshots of the viewer for each bundled preset at the default pose and look at them; record what was seen (this is an eyeball check, not an assertion).
- [x] 7.3 Populate `verification.md`: the Requirement Adherence Audit Matrix covering every scenario in `specs/` (including the **[Manual]** ones, marked pending the owner), resolved assumptions, the glossary and code-symbol audit, execution logs and the 60-second re-verification commands.
- [x] 7.4 Update `patch.md` with any defects found during implementation or review.
- [x] 7.5 (review) Fix the GPU geometry leak in the viewer cache (PATCH-01) with a browser test that failed first (10 live geometries, bound 6).

## 8. Owner Follow-ups (2026-12-10)

- [x] 8.1 Hide `base_head` from `/api/presets` (and so from the studio Presets menu and the viewer), keeping the file for the sculpt sliders and tests; fallback entry to `demo_head`; tests written first (PATCH-04).
- [x] 8.2 Make the viewer browser tests independent of the bundled preset count (`syntheticModels`; harness floor 2) (PATCH-04).
- [x] 8.3 Run node test files serially to stop timing tests failing under parallel browser load (PATCH-05).
- [x] 8.4 Re-run `scripts/safe-test.sh --node` and `scripts/safe-test.sh`; record results in verification.md.

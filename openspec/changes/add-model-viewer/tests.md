## Automated Tests

All runs go through `scripts/safe-test.sh` (foreground, serialised). During implementation run only the files touched; the full node lane runs once before the PR.

### Lane A: pure logic (`tests/test_viewer_core.mjs`, no WebGL)

`scripts/safe-test.sh --node` runs ESLint then `node --test`; while iterating, only this file matters. It verifies, for `static/viewer_core.js`:

- `step(index, delta, count)`: wraps both ways; one model stays put; zero models returns `-1`.
- `initialIndex(presets, requestedId)`: known id wins; unknown id and no id fall to the `default: true` entry; no default falls to 0.
- `keyAction(event)`: the full key map (arrows, Home, End, `r`, `l`, an unmapped key) and that `ctrl`, `meta` and `alt` return `null`; upper and lower case `R` and `L` both map.
- `initialPose(box)`: distance is 1.9 times the largest dimension; the forehead (+Y) is above the chin (-Y) on screen; near and far enclose the box for a 60 mm and a 180 mm model; an empty or zero-size box yields a finite pose, never NaN.
- `refit(direction, box)`: new offset is parallel to the old direction and has length 1.9 times the new largest dimension; target is the new box centre.
- `lightDirection(step)`: elevation is 25 degrees at every step, azimuth advances by 90 degrees, step 4 equals step 0, negative and large steps wrap.
- `LruCache`: capacity 5; the sixth insert disposes the least recently used entry exactly once; a read refreshes recency so the second entry is evicted instead; re-inserting an existing key replaces and disposes the old value once; `clear()` disposes everything once.
- `statusText({...})`: exact string `3 / 4  Head 2  258 faces  63.9 x 55.3 x 77.6 mm`; one decimal place; large counts are not truncated.
- `presetPath(entry)`: accepts `/presets/<name>.stl`, rejects absolute URLs, `..` segments, and paths outside `/presets/`.

### Lane B: static lint (`tests/test_xp_ui_lint.mjs`, extended)

- `index.html` has `#menu-viewer` inside `#menu-file`, as an `<a>` with `href="/viewer.html"`, `target="_blank"`, `rel="noopener"`, `role="menuitem"`, and not inside `#menu-presets`.
- `viewer.html` has the same import map as `index.html`, loads `/xp.css`, and contains `#viewer-stage`, `#viewer-status`, `#viewer-note`, a model select, previous and next buttons, and an `Open Studio` link to `/`.
- The no-emoji guard now includes `static/viewer.html`, `static/viewer.js` and `static/viewer_core.js`.
- `viewer.js` never calls `listenToKeyEvents` (the arrow keys must not pan).
- `server.py` is still 699 lines or fewer and gained no route (`tests/test_module_structure.py` stays green).
- Each new JS file is under the 700-line budget.
- ESLint (part of `npm run test:node`) reports zero errors for the new files.

### Lane C: real browser (`tests/test_viewer_page.mjs` and `tests/test_viewer_states.mjs` on the shared `tests/viewer_harness.mjs`, headless Chromium, real server)

The test spawns the real server on an ephemeral port, as `tests/test_browser_smoke.mjs` does, with `SKIP_BROWSER_TESTS=1` skipping it and a missing Chromium failing loudly with the install command. It uses a temporary presets directory only through the real `/api/presets` of the running server plus `page.route` fulfilment for failure cases; it does not write to the repository `presets/` directory. It verifies:

- The page is served at `/viewer.html`, loads with no console error and no page error, and shows the default preset's label and `n / N`.
- `ArrowRight` and `ArrowLeft` change the status and label; wrap works at both ends; `Home` and `End` jump; `ArrowDown` and `ArrowUp` match next and previous.
- With the dropdown focused, `ArrowDown` moves exactly one entry.
- With a single-model list (route-fulfilled), the arrows do nothing and the camera does not move (proves `listenToKeyEvents` is not attached).
- Three quick `ArrowRight` presses with the STL responses delayed end on the model three steps on, not an intermediate one.
- `?preset=head_2` opens `head_2`; `?preset=nope` opens the default and says it was not found.
- `R` restores the initial camera; a pointer drag moves the camera and keeps the target at the model centre.
- `L` cycles `data-light` through 1, 2, 3, 0, 1.
- Presets API 500: status names the failure, `Retry` is present, retry succeeds once the route is restored, no console error.
- Empty list: status says no models; arrows do nothing.
- One preset's STL 404: its error is shown, `ArrowRight` continues to the next model.
- Cycling through more distinct models than the 5-entry cache keeps `renderer.info.memory.geometries` at 6 or fewer (exposed as `window.__viewer.geometries`).
- Every recorded request is a `GET` to an allowed path; after 5 idle seconds there is no second `/api/presets` request.
- At 375 x 700 there is no horizontal scrollbar and every control is visible; controls are at least 44 px under an emulated coarse pointer.
- The mesh transform is the identity (position, rotation, scale) for every preset shown.
- From the studio page, the `File` menu contains `3D Model Viewer...`; activating it opens a second page at `/viewer.html` while the studio page's DOM is unchanged; the item survives the preset menu rebuild.

The page exposes read-only state for these assertions: `data-index`, `data-count`, `data-light` on `#viewer-stage`, and a read-only `window.__viewer` object with camera position, target and mesh transform. No test reads pixels.

### Commands

- Implementation loop: `scripts/safe-test.sh tests/test_module_structure.py` (budget guard) and the node lane for the one file being edited.
- Before the PR: `scripts/safe-test.sh` (default tier, must pass with `peak_rss_mb <= 1536` and `wall_s <= 600`) and `scripts/safe-test.sh --node` (lint, `node --test`, the browser tests).
- Not needed: the heavy tier (`RUN_HEAVY_TESTS=1 ...`); this change touches no generation code.

## Manual Verification

Owner, on a real desktop browser and a phone. Looking at it is the real acceptance check; nothing here can be settled by a headless run.

- **Bundled presets read correctly**:
  - **WHEN** the viewer is opened and each of `base_head`, `demo_head` and `head_2` is shown from the default angle
  - **THEN** the face looks toward the viewer with the forehead up; note any that do not (research.md, Unverified assumptions) so the default pose or the notes can be adjusted.
- **A real scan**:
  - **WHEN** a scan sent from the phone appears in the list (reload the viewer) and is shown
  - **THEN** it reads as a face, lit from a raking angle, and `L` changes the shading; record whether it looks mirrored. This does not replace the sticker test.
- **Menu link**:
  - **WHEN** the studio is open, `File` is opened and `3D Model Viewer...` is chosen while a generation job runs
  - **THEN** the viewer opens in a new tab and the studio job keeps running; the File menu closes (or does not; record which).
- **Phone**:
  - **WHEN** the viewer is opened on the phone at `http://<mac-ip>:8000/viewer.html`
  - **THEN** one-finger drag orbits, pinch zooms, Previous and Next cycle, and nothing scrolls the page.
- **Contrast**:
  - **WHEN** a shallow relief is viewed on the blue stage
  - **THEN** its silhouette and features are distinguishable; if not, the stage colour is adjusted before merge.
- **Raw-solid note**:
  - **WHEN** a deep scan (for example a 118 mm relief) is shown, then generated in the studio
  - **THEN** the note matches what is seen: the studio carve target is scaled and sliced, the viewer is not.

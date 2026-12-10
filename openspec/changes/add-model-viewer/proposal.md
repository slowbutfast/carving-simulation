## Why

Today there is no way to look at a model before a carve. A scan uploaded from the phone appears in the studio's preset list only after a reload, and selecting it renders nothing: `selectPreset` sets the dropdown and a note, and the first time the face is drawn is the placed `target_mesh` after a full generation job (research.md, Superseded claims). The owner wants to look through the existing models, scans included, and judge them before printing. The face scan pipeline has just landed on `main` (PR #20, #21), so scans now arrive and need a quick way to be looked at.

## What Changes

- Add a standalone **model viewer page** at `/viewer.html` (`static/viewer.html` and `static/viewer.js`). It reads `GET /api/presets`, loads the selected preset's STL, and shows it as a 3D render the user can orbit. **Left and Right arrow keys cycle** through the presets; on-screen previous and next buttons and a dropdown do the same for touch and mouse. A `?preset=<id>` deep link opens a given model.
- Render each model **in the machine frame** (Z up, seen from the cutter's side, with a raking light so a face relief reads as a face), not in the studio's Y-up scene.
- Add a **"3D Model Viewer..." item to the studio's File menu** that opens the viewer in a new tab, so a running generation job is not interrupted.
- **No server change.** The page is a static file served by the existing root `StaticFiles` mount, so `server.py` stays at 699 lines and no route is added (research.md, Verified facts). Presets and scans are already served from `/presets` and listed by `/api/presets`.
- Cover the new page with the UI lint's emoji guard, ESLint, a unit test of its pure logic and a real-browser test.
- **Deliberately not changed:** the viewer shows the **raw preset solid**, not the placed carve target. `place_target` scales and slices the model before carving (35 mm of relief by default), so a deep face is flattened in the real carve and the viewer does not show that. The page says so on screen. Showing the placed target needs a server-side placement preview and is a separate change.
- **Out of scope, recorded for later:** an "open in viewer" button in the iOS result sheet (the `?preset=` deep link is built for it), a server-rendered preview image, an in-app SceneKit viewer, a live depth overlay during capture, polling for new scans.

## Capabilities

### New Capabilities
- `model-viewer-page`: the standalone page: loading the preset list, rendering a model in the machine frame, arrow-key and button cycling, the `?preset=` deep link, orbit controls, lighting, and the error and empty states.
- `model-viewer-navigation`: the studio File-menu entry that opens the page in a new tab, and the cycling order and wrap rules the page follows.

### Modified Capabilities
- `xp-studio-ui`: the requirement "Emoji-free Windows XP Luna desktop shell, menu bar, and responsive tabs" gains a File-menu item, **3D Model Viewer...**, that opens `/viewer.html` in a new tab, and its emoji guard now also covers `static/viewer.html` and `static/viewer.js`. No other requirement in that spec changes; the static-lint requirement already covers `static/**/*.js`.

## Impact

- **New files:** `static/viewer.html`, `static/viewer.js`, a small pure-logic module for cycling and camera framing so it can be unit-tested without WebGL (`static/viewer_core.js`), `tests/test_viewer_core.mjs`, `tests/test_viewer_page.mjs` (real browser).
- **Edited files:** `static/index.html` (one File-menu item), `tests/test_xp_ui_lint.mjs` (the item, and the emoji guard over the new files), `README.md` (a line on the viewer).
- **Not touched:** `server.py`, `static/app.js`, `static/studio/*` (so no studio behaviour can regress), `presets/`, the iOS app, the Mac scan pipeline.
- **Dependencies:** none new. three.js `OrbitControls` and `STLLoader` come from the existing `/vendor` import map.
- **Budgets:** `server.py` stays at 699 of 700 lines; each new JS file stays under the 700-line source budget and each test under 900.
- **Runtime exposure:** read-only. The page only fetches `/api/presets` and `/presets/*.stl`, which are already public on the server.
- **Verification:** the Linux sandbox can run everything (unit tests, lint, and the headless-Chromium browser test), so unlike the iOS change nothing here needs the owner's Mac. Looking at it on the owner's own browser and phone is still the real acceptance check.

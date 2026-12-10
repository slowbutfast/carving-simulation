## Source material

Verbatim, from the repository owner, 2026-12-09, in the conversation that produced this change. It follows the merge of the face-scan work (PR #20 and PR #21) into `main`.

> now can you propose how we can preview the face scans from phone the phone app, either in the phone app or on the web app, so that we can see what it looks like before printing?

> ideally i want to just have a 3d model viewer within the app (either on phone or in the browser, it seems like the browser might be better for this) so that i can preview a model before printing. would it be possible to maybe add a new endpoint that lets you cycle between the existing models just as 3d renders with the arrow keys? then link to it within the studio page as like on of the optionsn in the retro windows menu bar?

Reading used for the design: "preview a model before printing" means seeing the model, not running a carve. "Cycle between the existing models" means the bundled presets listed by `/api/presets`, which includes scan presets after an upload. "A new endpoint" is read as a new page, not an API route (see Verified facts: `server.py` has one line of headroom). "The retro windows menu bar" is the XP-styled `.menu-bar` in `static/index.html`.

### Raised but not acted on

- **An "open in viewer" button in the iOS result sheet** (`/viewer.html?preset=<id>` in Safari). Offered by the assistant, not answered by the owner. Left out of this change; the viewer's `?preset=` deep link is built so the button is a one-line follow-up. It is Swift, so only the owner's Mac can verify it.
- **A server-rendered preview image (PNG) returned with the scan upload.** Option A in the assistant's earlier proposal. Deferred: the owner chose the browser viewer. It would show the *placed* carve target rather than the raw solid, which the viewer does not.
- **Showing the carve itself** (the stock fit and the `z_top - relief_depth_mm` slice). `place_target` scales Z by the XY fit scale and slices at `z_top - 35 mm` by default, so a deep face is flattened in the real carve. The viewer shows the raw preset solid only; showing the placed target needs a server-side placement preview. Recorded as the main limitation so a viewer that looks good is not mistaken for a carve that will.
- **An in-app SceneKit viewer on the phone.** Rejected for this change: Swift-only, verifiable only on the owner's Mac, and the owner prefers the browser.
- **An on-phone pre-send preview.** Not feasible without duplicating the Mac relief pipeline on the phone.
- **A live depth overlay during capture** (a feature of another scanning app the owner showed). A capture-quality aid, not a model preview. Separate change.
- **A "new scan arrived" notice or polling** in the viewer or studio. Not asked for; reload picks up new presets.

## Glossary

| Term | Means | Does NOT mean |
| :--- | :--- | :--- |
| Viewer | The new standalone page `static/viewer.html` that shows one bundled preset at a time as a 3D render and cycles with the arrow keys | The studio (`static/index.html`), its simulation viewport, or any carve simulation |
| Preview | Looking at a preset's mesh before choosing to carve it | A carve simulation, the placed target, or a toolpath preview |
| Preset | A bundled `presets/<id>.stl` listed by `/api/presets`; scan presets (`scan_<UTC>_<sha6>`) are presets | An uploaded user file, or a sidecar JSON |
| Raw solid | The preset STL exactly as stored | The *placed target*, which `place_target` scales, offsets and slices before carving |
| Placed target | The mesh after `place_target`: fit-scaled into the stock, with the lowest part sliced off at `z_top - relief_depth_mm` | What the viewer shows |
| Machine frame | The frame the machine and presets use: +Z up, the cutter approaching from +Z | The studio's Y-up three.js scene |
| Face-up | A relief whose face looks toward +Z with the forehead toward +Y | Face-down, or a full head lying on its side |
| Endpoint | In the owner's wording, a URL they can open | An API route in `server.py` |

## External research

No web lookups were made for this change. Everything below was read from this repository and its installed packages.

| Source | What it establishes | Licence | Accessed |
| :--- | :--- | :--- | :--- |
| `node_modules/three/examples/jsm/controls/OrbitControls.js` (three.js 0.187.0), read locally | `OrbitControls` only responds to the arrow keys after `listenToKeyEvents(domElement)` is called; its default `keys` are the four arrows, which pan | MIT | 2026-12-09 |
| `node_modules/three/examples/jsm/loaders/STLLoader.js` (three.js 0.187.0), read locally | The loader the studio already uses for uploaded STLs | MIT | 2026-12-09 |

## Candidate tech

| Option | Decision | Reason | Date |
| :--- | :--- | :--- | :--- |
| three.js `OrbitControls` + `STLLoader`, from the existing `/vendor` import map | Adopted | Already vendored and served, no new dependency, the same CDN fallback as the studio | 2026-12-09 |
| A new `@app.get` route in `server.py` | Rejected | `server.py` is 699 of 700 lines and `tests/test_module_structure.py` enforces the budget; a static file needs no route | 2026-12-09 |
| A `<model-viewer>` web component | Rejected | New dependency, wants glTF, no gain over three.js already present | 2026-12-09 |
| Reusing the studio's own scene and `previewGroup` | Rejected | The studio scene is Y-up and tied to the simulation rig and its keyboard handlers; a separate page avoids coupling and avoids touching `app.js` | 2026-12-09 |
| SceneKit in the iOS app | Rejected for now | See "Raised but not acted on" | 2026-12-09 |
| Server-rendered preview PNG | Deferred | See "Raised but not acted on" | 2026-12-09 |

## Patterns adopted

- **The studio's STL preview approach** (`static/studio/model_panel.js`): `STLLoader`, `computeVertexNormals`, a `MeshStandardMaterial` coloured `0xe8d595` (wax-like), geometry disposal on swap. The viewer adopts the approach and the material colour, not the code, because that module is wired to studio state (`view`, `dom`, `state`).
- **Import map** copied from `static/index.html` (`three` and `three/addons/` under `/vendor`), so the viewer inherits the vendored-or-CDN behaviour.
- **XP chrome** from `static/xp.css`, the same stylesheet the studio uses.

## Verified facts

| Claim | Value | How verified | Date | Volatility |
| :--- | :--- | :--- | :--- | :--- |
| The root mount serves any file in `static/` | `/xp.css`, `/app.js`, `/studio/api.js` return 200 with the right content types | `fastapi.testclient.TestClient(server.app)` probe against the real app | 2026-12-09 | stable |
| `/viewer.html` does not exist yet | 404 | same probe | 2026-12-09 | decays (this change creates it) |
| A page needs no new route | `server.py` mounts `StaticFiles(directory=STATIC_DIR, html=True)` at `/` last, after `/presets`, `/static`, `/vendor` and the API routes | read `server.py` lines 689-699 | 2026-12-09 | stable |
| `server.py` has no headroom | 699 lines against a 700-line budget; `tests/test_module_structure.py` enforces it and counts only top-level `@app` routes | `wc` via the probe and prior work on this branch | 2026-12-09 | decays |
| `/api/presets` lists every `presets/*.stl`, so scan presets appear in it | entries have `id`, `slug`, `label`, `path` (`/presets/<name>.stl`), `default`; sorted by file name, so `scan_*` sort after the bundled names | read `server.py` lines 169-198; probe output; `tests/test_scan_upload.py::test_a_valid_bundle_is_written_and_listed` | 2026-12-09 | stable |
| The bundled presets today | `base_head` ("Base Head"), `demo_head` ("Demo Head (face-up)", `default: true`), `head_2` ("Head 2") | probe output | 2026-12-09 | decays |
| Preset sizes are small | `base_head` 256,084 B (5,120 faces), `demo_head` 500,084 B (10,000 faces), `head_2` 12,984 B (258 faces); a scan preset is capped at 10,000 faces (about 500 KB) | `ls -la presets`; `trimesh` load in the sandbox venv | 2026-12-09 | decays |
| three.js is served from `/vendor` and its `OrbitControls` and `STLLoader` are present | `/vendor/build/three.module.js` 200 (658,900 B), `/vendor/examples/jsm/controls/OrbitControls.js` 200; version 0.187.0 | probe plus `node_modules/three/package.json` | 2026-12-09 | decays (version) |
| `OrbitControls` does not consume arrow keys unless `listenToKeyEvents` is called | `this.keys` defaults to the arrows; the key handler is attached only by `listenToKeyEvents(domElement)` | read `OrbitControls.js` lines 344, 583 | 2026-12-09 | stable for this version |
| The studio menu items are buttons wired by id in `shell.js` and registered in `context.js` | `menu-upload`, `menu-sculpt`, `menu-play`, ... | read `static/studio/shell.js`, `static/studio/context.js` | 2026-12-09 | decays |
| The Presets menu is rebuilt at load, the File menu is static | `populatePresetMenu()` sets `menu.innerHTML` on `#menu-presets` and appends one button per preset, erasing any static child; `#menu-file` is plain markup | read `static/studio/api.js` lines 62-84 and `static/index.html` lines 32-39 | 2026-12-09 | decays |
| `xp-studio-ui` already specifies the menu bar and the lint | requirement "Emoji-free Windows XP Luna desktop shell, menu bar, and responsive tabs" names the four menus (`File`, `Presets`, `Simulation`, `Help`) and the emoji guard files; "Client modules pass a static correctness lint" lints `static/**/*.js` | read `openspec/specs/xp-studio-ui/spec.md` | 2026-12-09 | decays |
| No test counts menu entries | `tests/test_xp_ui_lint.mjs` checks only that the `menu-bar` class exists and a CSS selector list | grep of `tests/*.mjs` | 2026-12-09 | decays |
| The UI lint's no-emoji guard covers named files only | `static/index.html`, the CSS and the studio JS files; a new page is not covered unless it is added | read `tests/test_xp_ui_lint.mjs` lines 160-175 | 2026-12-09 | decays |
| The studio scene is Y-up and applies no rotation to a previewed STL | `view.camera.up.set(0, 1, 0)` in `scene.js`; `addPreviewGeometry` adds the mesh unrotated | read `static/studio/scene.js`, `static/studio/model_panel.js` | 2026-12-09 | decays |
| Presets live in the machine frame, Z up, with minimum z at or above 0 | `base_head` z 10 to 90, `demo_head` z 0 to 123.2, `head_2` z 10 to 87.6; extents 60x52x80, 154x181x123, 64x55x78 mm | `trimesh` bounds, sandbox | 2026-12-09 | decays |
| The browser smoke test spawns the real server and drives headless Chromium | uses `.venv/bin/python -m uvicorn server:app` on an ephemeral port and `playwright-core`; `SKIP_BROWSER_TESTS=1` skips it | read `tests/test_browser_smoke.mjs` header | 2026-12-09 | decays |

## Unverified assumptions

- **Which bundled presets are face-up.** Only `demo_head` says so in its label. Showing every model in the machine frame (Z up, from the cutter's side) is correct for any of them, but whether the face is toward +Z for `base_head` and `head_2` is unchecked. Checking costs one look in the viewer on a real browser.
- **The default camera pose reads well** (face toward the viewer, forehead up on screen) for scan presets. It follows from the face-up convention in the scan spec but has not been seen. Needs a real render.
- **Headless Chromium (SwiftShader) renders the viewer** well enough for a test to read the canvas. The studio smoke test already relies on this for its own WebGL; assumed to hold for a second page.
- **Arrow keys do not conflict with a focused `<select>` or button.** A native `<select>` consumes the arrows itself, so a window-level handler could double-fire. Needs a handler that ignores events whose target is a form control, and a test.
- **A phone browser (Safari over the LAN) handles a 500 KB STL and touch orbit.** Expected, since the file is small; not tried.
- **Vercel hosting serves `static/viewer.html` and its bundled presets.** The static directory is deployed there, but a hosted `/api/presets` returns only what is committed (scan presets are git-ignored). Not checked on a deployment.
- **`html=True` leaves `/viewer.html` reachable with the extension** (it does for `/app.js`); a bare `/viewer` is not promised and is not used.

## Superseded claims

- **"A new endpoint" means a server route.** The owner's word, and the assistant's first reading. Superseded: a route would exceed the `server.py` line budget, and the root `StaticFiles` mount already serves any file in `static/`, so the viewer is a page. Replaced by: a static page at `/viewer.html`.
- **"The studio can preview a preset when it is selected."** The assistant's own early reading, before checking. Superseded: `selectPreset` only sets the dropdown and a note; the studio previews an uploaded file through the file input, and shows a bundled preset only as the placed `target_mesh` after a generation job. That gap is what this change fills.

## Links out

- `openspec/changes/add-face-scan-relief-pipeline/`: how scan presets are produced and why their orientation is face-up (+Z toward the face, +Y toward the forehead).
- `openspec/changes/add-ios-face-scan-app/`: the phone app that produces the scans the viewer will show.
- `target_placement.py`: `place_target`, the scaling and slicing the viewer deliberately does not apply.
- `static/studio/model_panel.js`, `static/studio/scene.js`: the existing preview approach the viewer mirrors without importing.
- PR #20 and PR #21 on `slowbutfast/carving-simulation`.

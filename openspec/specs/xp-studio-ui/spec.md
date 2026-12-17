# xp-studio-ui Specification

## Purpose
Define the migrated, emoji-free Windows XP Luna Retro Minimalist studio UI for `carving-simulation` (**4-DOF Wax Carver Studio 2001**), integrating `wax-robot`'s 6-layer desktop window chrome, upload/3MF preview utilities, and Three.js gallery viewport with the merged `CadCarverRig`, `VolumetricWaxGrid` Web Worker, `.transport-dock` playback, 5-cell telemetry `.status-bar`, and CAD/carving diagnostics.

## Requirements

### Requirement: Emoji-free Windows XP Luna desktop shell, menu bar, and responsive tabs
The web UI SHALL render inside the 6-layer Windows XP Luna `.desktop` and `.window#studio-window` shell (`static/xp.css`, `static/index.html`) featuring a Luna blue `.titlebar` (`Minimize`, `Maximize`, `Close`), horizontal `.menu-bar` (`File(F)`, `Presets(P)`, `Simulation(S)`, `Help(H)`) with outside-click and `Escape` dismissal, `.mobile-tabs` (`Model`, `Sculpt`, `Sim`) for viewports `< 900px`, a 5-cell `.status-bar`, and an accessible `#help-dialog`. The `File` menu SHALL include a `3D Model Viewer...` item (`#menu-viewer`) that opens `/viewer.html` in a new tab and does not navigate or reload the studio page. All UI labels, titlebar icons, buttons, and transport controls SHALL be strictly emoji-free (plain ASCII text or CSS geometric shapes only), and that guard SHALL also cover `static/viewer.html`, `static/viewer.js` and `static/viewer_core.js`.

#### Scenario: Window chrome, menus, mobile tabs, and emoji-free guard pass
- **WHEN** the user interacts with `.menu-item` dropdowns, toggles window minimize/maximize, opens `#help-dialog`, switches `.mobile-tab` below `900px`, or runs the UI lint check
- **THEN** menus/dialogs/panels update cleanly, dismiss on `Escape` or outside click, and zero Unicode emoji characters appear in `static/index.html`, `static/xp.css`, `static/app.js`, `static/viewer.html`, `static/viewer.js` or `static/viewer_core.js`

#### Scenario: The File menu offers the viewer
- **WHEN** the user opens the `File` menu and chooses `3D Model Viewer...`
- **THEN** `/viewer.html` opens in a new tab, and the studio page keeps its running job, status text and scene

### Requirement: Model preset selection, pre-flight upload validation, and 3MF preview
The UI SHALL reuse `static/upload.js` and `static/threemf.js` to validate `.stl`, `.obj`, and `.3mf` uploads against `GET /api/health` limits (`max_upload_bytes`, `accepted_formats`) before submission, previewing valid custom meshes in the 3D viewport and rejecting oversized or unsupported files with clear status messages.

#### Scenario: Oversized or unsupported upload is rejected client-side
- **WHEN** the user selects a file with an unsupported extension or size exceeding `max_upload_bytes` from `GET /api/health`
- **THEN** `checkUploadAllowed` refuses the upload immediately with a descriptive message in `#model-note` and `#status-text` without sending a network request

### Requirement: Facial sculpt controls, CAD rig controls, transport dock, and 5-cell fault/warning telemetry
The sidebar SHALL provide:
- facial sculpt `.xp-slider` controls (`nose`, `brow`, `cheeks`, `jaw`, `chin`)
- stock and preset inputs:
  - a **Stock shape** `.xp-select` (`Cylinder` / `Box`), defaulting to the configured `stock.shape`
  - `R_stock` (shown only for `Cylinder`), `X_stock` and `Y_stock` (shown only for `Box`), and `H_stock`
  - `demo` / `standard`
  - `Show Target Ghost`
  - `Machine Detail: Full / Tool Only`, defaulting to `Tool Only` below `900px`, with a `>= 44px` touch target
- `Unassigned Parts` and `Provenance` (`step_sha256`) readouts
- the green XP `#simulate-button` (`SCULPT & SIMULATE`)

The client SHALL send only the fields of the selected shape in `stock_cfg`, along with `shape`.

Anchored inside `.inset-well.viewport-well`, `.transport-dock` SHALL provide emoji-free playback controls (`Prev`, `Play`/`Pause`, `Next`, `Carve to End`), the timeline `#sim-scrubber`, `#sim-time`, and `#sim-speed` (`1x`, `5x`, `10x`, `20x`).

`footer.status-bar` SHALL display 5 inset `.status-cell` panes (`#status-text`, `#status-joints`, `#status-tip`, `#status-feed`, `#status-state`).
- Faults (`RAPID_COLLISION`, `SHANK_COLLISION`, `SOFT_LIMIT_EXCEEDED`, `STOCK_BOUNDS_EXCEEDED`) SHALL auto-pause playback and apply `.status-badge-collision` (`#e81123` background, `#ffffff` text).
- Warnings (`SINGULARITY_HIGH_THETA_DOT`, `UNREACHABLE_UNDERCUT_AREA`, `BLADE_BROADSIDE_FEED`, `GLB_LOAD_FAILED`) highlight amber (`#f59e0b`).

#### Scenario: Sculpt & Simulate drives CAD rig playback, scrubbing, and fault auto-pause
- **WHEN** the user clicks `SCULPT & SIMULATE`, presses `Play`, scrubs `#sim-scrubber`, toggles `Machine Detail`, or encounters a collision/limit diagnostic
- **THEN** `static/app.js` decodes the columnar `POST /api/sculpt-and-sim` payload, animates `CadCarverRig` and `VolumetricWaxGrid` via `THREE.Clock`, updates all 5 `.status-cell` panes without wrapping/overflow, and auto-pauses with `.status-badge-collision` on collision/limit errors

#### Scenario: Stock shape selector shows per-shape inputs and sends a consistent override
- **WHEN** the user selects `Box`, enters X 100, Y 120, H 56, and clicks `SCULPT & SIMULATE`
- **THEN** the `R_stock` row is hidden, the `X_stock`/`Y_stock` rows are visible, and the request's `stock_cfg` is `{shape: "box", X_stock_mm: 100, Y_stock_mm: 120, H_stock_mm: 56}` with no `R_stock_mm`

### Requirement: Gallery Three.js viewport with ResizeObserver, +Y-up root group, and zero JS trig
`static/app.js` SHALL import Three.js `0.187.0` from `/vendor/build/three.module.js`, initialize the `#f0ede0` gallery Three.js viewport (`SRGBColorSpace`, `ACESFilmicToneMapping`, `RoomEnvironment`, `OrbitControls` with damping, 3-point lighting), observe `#viewport` via `ResizeObserver`, keep default `+Y` up (`camera.up.set(0, 1, 0)`), and host `CadCarverRig` (`static/cad_rig.js`) and `VolumetricWaxGrid` inside a `-90°` X-rotated root group with zero kinematic trigonometry in JavaScript.

#### Scenario: Viewport resizes and renders CAD rig and wax stock with zero JS trig
- **WHEN** `static/app.js` and `static/cad_rig.js` are inspected or `#viewport` resizes
- **THEN** `ResizeObserver` updates `camera.aspect` and `renderer.setSize`, `camera.up` remains `(0, 1, 0)` with a `-90°` X-rotated machine root group, and neither file contains `Math.sin` or `Math.cos` kinematic pose calculations

### Requirement: Client modules pass a static correctness lint
`eslint.config.js` SHALL lint `static/**/*.js`, `tests/**/*.mjs` and `scripts/**/*.mjs`
with correctness rules only, at least `no-undef`, `no-redeclare`, `no-const-assign`,
`no-dupe-keys` and `no-unreachable`, all at error level. Each file group SHALL declare
its runtime globals: browser for `static/`, worker for `static/wax_worker.js`, Node for
tests and scripts. `npm run test:node` SHALL run the lint first and fail on any error,
so `scripts/safe-test.sh --node` fails too.

#### Scenario: An undeclared identifier fails the node lane
- **WHEN** a module under `static/` references an identifier declared nowhere in its scope (for example `for (const id of sliderIds)` with only `SLIDER_IDS` declared)
- **THEN** `npm run test:node` exits non-zero and the ESLint report names the file, the line and `no-undef`

#### Scenario: The current sources are clean
- **WHEN** `npm run test:node` runs on this change's final code
- **THEN** ESLint reports zero errors

### Requirement: A generated toolpath loads in a headless browser
`tests/test_browser_smoke.mjs` SHALL start `uvicorn server:app` from the repository's `.venv` on an ephemeral `127.0.0.1` port. It SHALL drive `/` in headless Chromium through `playwright-core` (pinned to the cached browser revision), with WebGL enabled.

It SHALL first assert that the page sends no generation request while idle: it waits for `#preset-select` to be populated, then for at least 2 more seconds. It SHALL then click `#simulate-button`, which generates the selected preset (the server's configured default target, preset `demo`). It SHALL read the real `/result` payload and SHALL assert all of the following:
- `#sculpt-hint` reports a positive frame count equal to the payload's `frame_count`;
- `#status-text` reads `Ready · <N> frames` when the payload has no warning or fault diagnostic, or the code of the payload's first warning/fault diagnostic otherwise, with `#status-state` reflecting `READY`, `WARNING` or `ERROR` accordingly;
- `#sim-scrubber` and the transport buttons are enabled;
- no `pageerror` event and no `console.error` occurred.

When the committed default target is an expected-warning baseline, the real run exercises the warning branch. The test SHALL then load that same real payload a second time with `sliders_enabled` inverted and its diagnostics cleared, and SHALL assert `#status-text` reads `Ready · <N> frames`. It does this by intercepting the job endpoints (`POST /api/sculpt-and-sim/jobs`, the job status and `/result`) in the browser, and triggering the second load with a second click, so both slider branches run without a second backend generation.

The test SHALL stop the server and the browser on every exit path. If the pinned Chromium is absent, it SHALL fail with installation instructions, unless `SKIP_BROWSER_TESTS=1` is set, in which case it SHALL report itself as skipped with that reason.

#### Scenario: The default model loads end to end after a click
- **WHEN** the node lane runs with the pinned Chromium installed
- **THEN** no generation request precedes the click, the default target's toolpath loads from the real server after the click, the four assertions hold, and the test passes within 120 s

#### Scenario: A client load regression is caught
- **WHEN** `loadSimulation` throws (for example the original `sliderIds` defect is reintroduced)
- **THEN** the browser smoke test fails, naming the thrown error

#### Scenario: Missing browser is loud, not silent
- **WHEN** the pinned Chromium revision is not installed and `SKIP_BROWSER_TESTS` is unset
- **THEN** the test fails with the command that installs it

#### Scenario: Auto-start regression is caught
- **WHEN** `start()` is changed back to call `sculptAndSimulate()`
- **THEN** the smoke test fails on the idle assertion, naming the unexpected request

### Requirement: Client load failures are reported apart from job failures
`static/app.js` SHALL report an exception thrown while loading a finished job's payload
(`loadSimulation` and everything it calls) differently from job and network failures:
- under the diagnostic code `CLIENT_ERROR` (job, network and validation failures keep
  `API_ERROR`);
- with the status text `The viewer could not load the toolpath: <message>`;
- with `console.error` carrying the original error and its stack;
- re-thrown after the generation state is cleaned up (`state.generating`, the processing
  overlay and the simulate button restored), so that it reaches the page's error handlers.

#### Scenario: A load exception surfaces as a client error
- **WHEN** `loadSimulation` throws `ReferenceError: x is not defined`
- **THEN** the status shows `ERROR` with `The viewer could not load the toolpath: x is not defined`, the diagnostics list gains `CLIENT_ERROR`, the console logs the error, a `pageerror` (unhandled rejection) is raised, and the simulate button is enabled again

#### Scenario: A server failure stays an API error
- **WHEN** the job ends in `failed`
- **THEN** the diagnostics list gains `API_ERROR`, and no `CLIENT_ERROR` is recorded

### Requirement: Failed jobs report every diagnostic with its context
When a generation job ends in `error`, the client SHALL:
- keep the status text as the first diagnostic's message, as today
- append **every** diagnostic in `detail.diagnostics` to the diagnostics list, not only the first, each under its own code and severity
- render a diagnostic's `context` (when present) as a second line in the row: the stage, the joint range, and the worst pose as `r … θ … h … φ …`
- append an `API_ERROR` row reading `<type>: <message>` when `detail.exception` is present, followed by one row holding the `detail.traceback` lines in a monospace block
- `console.error` the whole error body under the prefix `[carver] generation failed`

Rows SHALL be built from DOM nodes and `textContent`. Backend strings SHALL NOT be assigned to `innerHTML`.

#### Scenario: Every soft-limit diagnostic is listed with context
- **WHEN** a job fails with two diagnostics (`SOFT_LIMIT_EXCEEDED` on `h` and on `r`), each with `context`
- **THEN** the diagnostics list shows both, each with a context line containing its stage and joint range

#### Scenario: An internal error shows the exception and traceback
- **WHEN** a job fails with `detail.exception = {type: "ValueError", message: "boom"}` and a three-line `traceback`
- **THEN** the diagnostics list shows a row containing `ValueError: boom` and a row containing all three traceback lines

#### Scenario: Markup in a backend message is shown as text
- **WHEN** a diagnostic message contains `<b>x</b>`
- **THEN** the row's text contains the literal `<b>x</b>`, and no `b` element is created

### Requirement: Playback-fault rows carry pose context
A worker SDF collision row (`RAPID_COLLISION`, `SHANK_COLLISION`) SHALL include the frame index, the body name, the frame's stage (decoded from the payload's `stage` column; the status-bar stage reading SHALL use it too, in place of the `rapid`/`cut` guess), joints (`r`, `θ`, `h`, `φ` in mm and degrees), and the SDF depth when the worker reports one.

#### Scenario: A shank collision row names stage and tilt
- **WHEN** the worker reports `SHANK_COLLISION` at frame 70,000 with body `shaft` and `sdf` −0.8
- **THEN** the appended row's text contains `frame 70000`, `shaft`, the stage of frame 70,000, a `φ` value in degrees, and `-0.80`

### Requirement: Facial slider availability follows the payload
On loading a payload, `applySlidersEnabled()` SHALL disable (`enabled = false`) or enable
every slider in `SLIDER_IDS` with its `-value` output and `.slider-row`, according to
`sliders_enabled`. It SHALL set `#sliderNote.hidden = enabled`, so the note shows exactly
when the sliders are disabled.

#### Scenario: A target without landmarks disables the sliders
- **WHEN** a payload with `sliders_enabled: false` loads (the real `head_2` generation in the browser smoke test)
- **THEN** every facial slider is disabled and `#sliderNote` is visible

#### Scenario: A target with landmarks keeps the sliders
- **WHEN** a payload with `sliders_enabled: true` loads (the replayed payload in the browser smoke test)
- **THEN** every facial slider is enabled and `#sliderNote` is hidden

### Requirement: Generation starts only on user request
Loading the studio SHALL NOT start a toolpath generation. Until the user starts one:
- no `POST /api/sculpt-and-sim/jobs` or `POST /api/sculpt-and-sim` request SHALL be sent
- `#status-state` SHALL show `READY`, and `#status-text` SHALL read `Select a model and click SCULPT & SIMULATE`
- `#sculpt-hint` SHALL read `no toolpath yet`
- `#playBtn`, `#nextBtn`, `#prevBtn`, `#endBtn` and `#sim-scrubber` SHALL be disabled
- `#simulate-button` SHALL be enabled

A generation SHALL start only from `#simulate-button` or the `Sculpt & Simulate` menu item. Activating Play (button, menu or keyboard) while no toolpath is loaded SHALL do nothing.

#### Scenario: Opening the studio sends no generation request
- **WHEN** the studio is loaded and left idle for 5 seconds
- **THEN** no request to `/api/sculpt-and-sim/jobs` or `/api/sculpt-and-sim` has been made, and the idle copy and control states above hold

#### Scenario: The button starts the first generation
- **WHEN** the user clicks `#simulate-button` on the idle studio
- **THEN** exactly one job is started, for the selected preset, and on completion the transport controls are enabled

#### Scenario: Play does not generate
- **WHEN** Play is triggered through the menu or keyboard on the idle studio
- **THEN** no generation request is sent, and the status copy is unchanged

### Requirement: Preset selection drives the generated target
`#preset-select` SHALL be populated from `GET /api/presets`, selecting the entry marked `default: true` (or the first entry when none is marked). Every generation request SHALL include `mesh_path: "<selected id>.stl"` when a preset is selected. Changing the selection SHALL NOT start a generation by itself.

Until `GET /api/presets` settles, no generation SHALL start from any trigger (`#simulate-button`, the `Sculpt & Simulate` menu item, or a direct call). Before the presets load, and after the presets API fails, `#preset-select` SHALL hold a single `Configured default` option with an empty value, and a generation request SHALL omit `mesh_path` so the server's configured `target_mesh.path` applies.

#### Scenario: Default selection is sent
- **WHEN** the presets API marks `demo_head` as the default and the user clicks `#simulate-button` without touching the select
- **THEN** `#preset-select` shows `demo_head`, and the job request body contains `mesh_path: "demo_head.stl"`

#### Scenario: Another preset is generated on request
- **WHEN** the user selects `head_2` and clicks `#simulate-button`
- **THEN** the request body contains `mesh_path: "head_2.stl"`, and selecting it alone sent no request

#### Scenario: The menu cannot generate before the presets settle
- **WHEN** the `Sculpt & Simulate` menu item is activated while `GET /api/presets` is still pending
- **THEN** no generation request is sent, and a later activation after the presets settle sends exactly one request carrying the selected preset

#### Scenario: A failed presets API falls back to the server default
- **WHEN** `GET /api/presets` fails and the user starts a generation
- **THEN** `#preset-select` holds only the empty-value `Configured default` option, and the job request body has no `mesh_path`

### Requirement: Presets API marks the configured target as default
`GET /api/presets` SHALL mark the entry whose stem equals the stem of the configured `target_mesh.path` with `default: true`, and every other entry with `default: false`; with no configured target, no entry is marked.

#### Scenario: demo_head is marked as the default
- **WHEN** `/api/presets` is requested with the default configuration
- **THEN** exactly one entry has `default: true`, and its id is `demo_head`, with the label `Demo Head (face-up)`

### Requirement: The sculpt base mesh is not listed as a preset
`GET /api/presets` SHALL omit every preset whose stem is in `server.HIDDEN_PRESETS`, which is `{"base_head"}`: the ellipsoid the facial sculpt sliders deform, which `face_sculpt.load_base_head` still loads from `presets/base_head.stl`. The file SHALL stay on disk. Hidden presets SHALL NOT be marked `default`, even when the configured `target_mesh.path` names one. When no visible preset exists, the single fallback entry SHALL be `demo_head`, not a hidden preset. Because the studio Presets menu and the model viewer both read this list, neither offers `base_head`.

#### Scenario: base_head is not listed
- **WHEN** `/api/presets` is requested with the bundled presets
- **THEN** `demo_head` and `head_2` are listed, `base_head` is not, and `presets/base_head.stl` still exists

#### Scenario: A hidden configured target marks no default
- **WHEN** `target_mesh.path` is `presets/base_head.stl`
- **THEN** no entry has `default: true` and `base_head` is not listed

#### Scenario: The empty-list fallback is demo_head
- **WHEN** the presets directory has no visible preset
- **THEN** the list is exactly one entry, `demo_head`, marked default

### Requirement: Auto-Carve controls and viewport status badge in the XP Luna shell
`static/index.html` and `static/xp.css` SHALL provide:
- An opt-in `#autoCarve` checkbox (`Auto-carve incoming scans`) and `#auto-carve-note` helper copy in the Simulation panel.
- A checkable `#menu-auto-carve` (`role="menuitemcheckbox"`) item in the `Simulation` dropdown menu synchronized with `#autoCarve`.
- A hidden-by-default `#auto-carve-badge` pill in `.viewport-toolbar` using a pure CSS `.auto-carve-dot` indicator (zero Unicode emojis) displaying `AUTO-CARVE: LISTENING | GENERATING | CARVING`.

The footer `.status-bar` SHALL keep strictly five `.status-cell` elements, and the `generate-on-demand` idle-on-load invariant SHALL remain unchanged.

#### Scenario: XP shell lint guards stay green
- **WHEN** `tests/test_xp_ui_lint.mjs` runs
- **THEN** the footer has exactly 5 status cells, all HTML/CSS/JS sources are free of Unicode emojis, and `#auto-carve-badge` toggles visibility via `[hidden]`

### Requirement: Uncluttered grouped model selector and Model Manager entry point
In the `Model Source` panel of `static/index.html`, `#preset-select` SHALL render flat `<option>` entries when only a single category is present and `<optgroup>` sections (`Bundled Presets`, `Face Scans`, `Imported Models`) when user scans or imports exist, `#menu-presets` SHALL mirror those three groups, and `#menu-viewer` (in `#menu-file`, labeled `Model Manager...`) plus `#open-model-manager` SHALL link to `/viewer.html` for full Model Library management without crowding the Studio sidebar. Dropping a file in `#upload-zone` SHALL preview it locally and persist it via `POST /api/models` when `models_writable` is true, and opening `/?preset=<id>` SHALL pre-select that model. The retired `Facial Sculpt` slider panel (`#nose`, `#brow`, `#cheeks`, `#jaw`, `#chin`) and `#sliderNote` SHALL be omitted from the Studio sidebar, and `sculptAndSimulate` SHALL submit `sliders: {}`.

#### Scenario: Studio groups multi-category library cleanly in preset-select
- **WHEN** `applyPresetsList` receives bundled presets, face scans, and imported models
- **THEN** `#preset-select` renders `Bundled Presets`, `Face Scans`, and `Imported Models` `<optgroup>` sections, `#menu-presets` mirrors those groups, and selecting any entry sets `#preset-select.value` for `sculptAndSimulate`

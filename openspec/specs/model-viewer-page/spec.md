# model-viewer-page Specification

## Purpose
Define the standalone 3D model viewer page at `/viewer.html`: loading the preset list, rendering a raw preset in the machine frame, arrow-key and button cycling, the `?preset=` deep link, orbit controls, lighting, the raw-solid note, and the error, empty and phone-width states.

## Requirements

Scenarios tagged **[Unit]** test pure logic in `static/viewer_core.js` under `node --test` with no WebGL. Scenarios tagged **[Browser]** run the real page in headless Chromium against the real server. Scenarios tagged **[Manual]** need a person looking at a real browser or phone.

### Requirement: The viewer is a static page, not a server route
The viewer SHALL be the files `static/viewer.html` and `static/viewer.js`, served at `/viewer.html` by the existing root `StaticFiles` mount. The change SHALL NOT add a route, a decorator or a line to `server.py`. The page SHALL declare the same import map as `static/index.html` (`three` to `/vendor/build/three.module.js`, `three/addons/` to `/vendor/examples/jsm/`) and SHALL load `static/xp.css`.

#### Scenario: The page is served **[Browser]**
- **WHEN** the real server is running and `GET /viewer.html` is requested
- **THEN** the response is 200 with an HTML content type and the page contains the import map entries for `three` and `three/addons/`

#### Scenario: The server gains no route **[Unit]**
- **WHEN** `server.py` is compared to its state on `main`
- **THEN** it has no new route or decorator, `wc -l` still reports 699, and its only edits are the in-place `HIDDEN_PRESETS` lines required by `xp-studio-ui` ("The sculpt base mesh is not listed as a preset")

### Requirement: The model list comes from the presets API
On load the page SHALL fetch `GET /api/presets` and use its `presets` array, in the order returned, as the cycling list. It SHALL load a model by fetching the entry's `path` and parsing it with `STLLoader`. The initial model SHALL be the entry whose `id` equals the `?preset=` query value when one is given and known; otherwise the entry with `default: true`; otherwise the first entry.

#### Scenario: Default model **[Browser]**
- **WHEN** the page is opened with no query and `demo_head` is the default preset
- **THEN** the status shows `demo_head`'s label and the position `n / N` where `n` is its index plus one

#### Scenario: Deep link **[Browser]**
- **WHEN** the page is opened as `/viewer.html?preset=head_2`
- **THEN** `head_2` is shown first

#### Scenario: Unknown deep link **[Browser]**
- **WHEN** the page is opened as `/viewer.html?preset=nope`
- **THEN** the default model is shown and the status area says the requested model was not found

#### Scenario: Initial selection rule **[Unit]**
- **WHEN** `initialIndex(presets, requestedId)` is called with a known id, an unknown id, no id, and a list with no `default` entry
- **THEN** it returns that entry's index, the default's index, the default's index, and `0` respectively

### Requirement: Models are shown in the machine frame
The viewer SHALL treat the STL coordinates as the machine frame: `camera.up` SHALL be `+Z`, the model SHALL NOT be rotated or recentred in the scene, and the orbit target SHALL be the centre of the model's bounding box. The initial camera SHALL lie on the `-Y` side of the model, elevated toward `+Z`, at a distance of 1.9 times the largest bounding-box dimension, looking at the target. For a face-up relief (face toward `+Z`, forehead toward `+Y`) the forehead SHALL therefore appear above the chin on screen.

#### Scenario: Forehead appears above the chin **[Unit]**
- **WHEN** `initialPose(box)` is computed for a box 60 x 52 x 80 mm and the screen-up direction at that pose is taken against the `+Y` axis
- **THEN** a point at `(0, +20, z)` has a larger screen-up coordinate than a point at `(0, -20, z)`

#### Scenario: Distance scales with the model **[Unit]**
- **WHEN** `initialPose` is computed for boxes with largest dimension 60 and 180
- **THEN** the camera distances are `114` and `342` (1.9 times each), and the near and far planes enclose the whole box in both

#### Scenario: Degenerate box **[Unit]**
- **WHEN** `initialPose` is given an empty or zero-size box
- **THEN** it returns a finite pose (distance at least 1 times 1.9) and never NaN

#### Scenario: The model is not moved **[Browser]**
- **WHEN** any preset is shown
- **THEN** the mesh's position, rotation and scale are the identity

### Requirement: Cycling keeps the viewing angle and refits the distance
Moving to another model SHALL keep the camera's current viewing direction (the unit vector from target to camera) and SHALL set the orbit target to the new model's bounding-box centre and the distance to 1.9 times its largest dimension. Pressing `R` SHALL restore the initial pose of the current model.

#### Scenario: Direction is preserved across models **[Unit]**
- **WHEN** `refit(currentDirection, newBox)` is called after the user has orbited
- **THEN** the returned position minus the returned target is parallel to `currentDirection`, with length `1.9 * max(newBox dimensions)`

#### Scenario: Reset **[Browser]**
- **WHEN** the user orbits away and presses `R`
- **THEN** the camera returns to the initial pose for the current model

### Requirement: Lighting makes relief readable
The scene SHALL contain a hemisphere fill light and one directional key light whose elevation above the model's horizontal plane is 25 degrees, so surfaces are raked. The model SHALL use a `MeshStandardMaterial` of colour `0xe8d595`. Pressing `L` SHALL rotate the key light's azimuth by 90 degrees through four positions and SHALL expose the current position as `data-light` (0 to 3) on `#viewer-stage`.

#### Scenario: Light cycles **[Browser]**
- **WHEN** `L` is pressed five times
- **THEN** `data-light` on `#viewer-stage` reads `1`, `2`, `3`, `0`, `1`

#### Scenario: Azimuth maths **[Unit]**
- **WHEN** `lightDirection(step)` is evaluated for steps 0 to 4
- **THEN** each has elevation 25 degrees, successive steps differ by 90 degrees of azimuth, and step 4 equals step 0

### Requirement: Orbit controls, with the arrow keys left free
The page SHALL use `OrbitControls` for mouse and touch orbit, pan and zoom, with damping. It SHALL NOT call `listenToKeyEvents`, so the arrow keys never pan or rotate the camera.

#### Scenario: Arrow keys do not move the camera **[Browser]**
- **WHEN** `ArrowRight` is pressed and the model does not change (a single-model list)
- **THEN** the camera position is unchanged

#### Scenario: Drag orbits **[Browser]**
- **WHEN** the pointer is dragged across the stage
- **THEN** the camera position changes while the target stays at the model centre

### Requirement: Keyboard cycling
`ArrowRight` and `ArrowDown` SHALL select the next model, `ArrowLeft` and `ArrowUp` the previous, `Home` the first and `End` the last. The handler SHALL call `preventDefault` on the keys it handles, SHALL ignore events carrying `ctrl`, `meta` or `alt`, and SHALL ignore events whose target is an `input`, `select`, `textarea` or contenteditable element, so a focused control keeps its native arrow behaviour and nothing fires twice.

#### Scenario: Arrow keys cycle **[Browser]**
- **WHEN** `ArrowRight` is pressed with the stage focused
- **THEN** the status position advances by one and the displayed label changes to the next preset's label

#### Scenario: Focused dropdown is left alone **[Browser]**
- **WHEN** the model dropdown has focus and `ArrowDown` is pressed
- **THEN** the selection moves exactly one entry, not two

#### Scenario: Modified keys are ignored **[Unit]**
- **WHEN** `keyAction({ key: 'ArrowRight', ctrlKey: true })` is evaluated
- **THEN** it returns `null`, and plain `ArrowRight` returns `next`

#### Scenario: Key map **[Unit]**
- **WHEN** `keyAction` is evaluated for `ArrowRight`, `ArrowDown`, `ArrowLeft`, `ArrowUp`, `Home`, `End`, `r`, `l` and `x`
- **THEN** it returns `next`, `next`, `prev`, `prev`, `first`, `last`, `reset`, `light` and `null`

### Requirement: Wrapping and index arithmetic
Cycling SHALL wrap: next from the last model selects the first, previous from the first selects the last. With one model cycling SHALL leave the selection unchanged, and with none it SHALL do nothing.

#### Scenario: Wrap **[Unit]**
- **WHEN** `step(index, delta, count)` is evaluated for `(2, +1, 3)`, `(0, -1, 3)`, `(0, +1, 1)` and `(0, +1, 0)`
- **THEN** it returns `0`, `2`, `0` and `-1` respectively

### Requirement: Only the latest request wins, and geometry is bounded
When the selection changes while an earlier model is still loading, the page SHALL discard the earlier response so the displayed model always matches the selection. It SHALL keep at most 5 parsed geometries in a least-recently-used cache, SHALL dispose a geometry when it is evicted, and SHALL start loading the next and previous models after showing the current one.

#### Scenario: Rapid presses end on the right model **[Browser]**
- **WHEN** `ArrowRight` is pressed three times in quick succession with the network slowed
- **THEN** the displayed label and the position are those of the model three steps on, never an intermediate one after the last response arrives

#### Scenario: LRU eviction disposes **[Unit]**
- **WHEN** six distinct geometries are put into a cache of capacity 5, each with a `dispose` counter
- **THEN** the least recently used one has been disposed exactly once and the other five have not

#### Scenario: Recently used entries survive **[Unit]**
- **WHEN** the first entry is read after five are stored and a sixth is added
- **THEN** the second entry is the one evicted

### Requirement: The page says what it is showing, and what it is not
The page SHALL show a title bar reading `3D Model Viewer`, a status line (`#viewer-status`, `aria-live="polite"`) reading `<n> / <N>  <label>  <faces> faces  <W> x <D> x <H> mm`, and a persistent note stating that the model is the raw preset and that the carve scales and slices it to the stock, with the placed target visible in the studio. The size SHALL be the model's bounding box in millimetres, one decimal place.

#### Scenario: Status text **[Unit]**
- **WHEN** `statusText({index: 2, count: 4, label: 'Head 2', faces: 258, size: [63.9, 55.3, 77.6]})` is evaluated
- **THEN** it equals `3 / 4  Head 2  258 faces  63.9 x 55.3 x 77.6 mm`

#### Scenario: The note is present **[Browser]**
- **WHEN** the page has loaded
- **THEN** an element with id `viewer-note` is visible and mentions that the carve scales and slices the model

### Requirement: Errors leave the page usable
When `GET /api/presets` fails the page SHALL show the error in `#viewer-status` and offer a retry. When the list is empty it SHALL say there are no models. When one STL fails to load or contains no triangles the page SHALL show that model's error, leave the previous model out of the scene, and let the arrow keys continue to the neighbours.

#### Scenario: Presets API down **[Browser]**
- **WHEN** `GET /api/presets` returns 500
- **THEN** `#viewer-status` names the failure, a retry button is present, and no console error or page error is raised

#### Scenario: Empty list **[Browser]**
- **WHEN** `GET /api/presets` returns `{"presets": []}`
- **THEN** the status says there are no models and the arrow keys do nothing

#### Scenario: One bad model **[Browser]**
- **WHEN** one preset's STL returns 404
- **THEN** that model's error is shown and `ArrowRight` moves on to the next model, which loads normally

### Requirement: Usable by touch and keyboard, at phone width
The page SHALL provide previous and next buttons and a model dropdown with accessible names, at least 44 by 44 CSS pixels on coarse-pointer devices, and SHALL keep the whole interface usable at a 375 px viewport width with no horizontal scroll. The canvas SHALL follow its container size through a `ResizeObserver`.

#### Scenario: Buttons cycle **[Browser]**
- **WHEN** the next button is clicked
- **THEN** the selection advances exactly as `ArrowRight` does

#### Scenario: Phone width **[Browser]**
- **WHEN** the viewport is 375 by 700
- **THEN** the page has no horizontal scrollbar and the controls are all visible

#### Scenario: Touch orbit on a phone **[Manual]**
- **WHEN** the page is opened in a phone browser over the LAN and a scan preset is shown
- **THEN** one-finger drag orbits, pinch zooms, and the buttons cycle models

### Requirement: Read-only, emoji-free and lint-clean
The page SHALL make no request other than `GET /api/presets`, `GET` of the presets' `path`s, and its own static and `/vendor` assets. It SHALL contain no emoji (the UI lint's emoji guard covers `static/viewer.html`, `static/viewer.js` and `static/viewer_core.js`) and SHALL pass the repository's ESLint correctness rules.

#### Scenario: No writes **[Browser]**
- **WHEN** the page is loaded and cycled through every preset while requests are recorded
- **THEN** every recorded request is a `GET` to `/viewer.html`, `/viewer.js`, `/viewer_core.js`, `/xp.css`, `/vendor/...`, `/api/presets` or `/presets/...`

#### Scenario: Emoji guard and lint **[Unit]**
- **WHEN** `npm run test:node` runs the lint and the UI lint tests
- **THEN** ESLint reports zero errors for the viewer files and the emoji guard finds none in them

### Requirement: Model Manager page with separated categories and CRUD controls
`static/viewer.html` SHALL be titled **Model Manager** (preserving the `/viewer.html` URL, `#viewer-stage` 3D preview, toolbar controls, phone responsive layout, and zero-polling passive GET behavior) and SHALL include `#manager-pane` powered by `static/viewer_manager.js` that:
- Separates **Bundled Presets** (read-only `Built-in` badge, no Rename/Delete buttons) from **Face Scans** and **Imported Models** (with inline Rename, Delete with confirmation, and `Carve` deep links `/?preset=<id>`).
- Provides on-demand `Import...` (`POST /api/models`) and `Refresh` (`GET /api/presets`) controls, evicting deleted models from the 3D geometry LRU cache.
- Groups `#viewer-select` options into `<optgroup>` elements (`Bundled Presets`, `Face Scans`, `Imported Models`) when multiple categories exist and renders flat `<option>` elements otherwise.
- Disables `Import...`, `Rename`, and `Delete` with a read-only notice when `GET /api/presets` reports `models_writable: false`.

#### Scenario: Model Manager previews, renames, imports, deletes, and respects read-only mode
- **WHEN** a user opens `/viewer.html` with bundled presets, face scans, and imported models
- **THEN** `#manager-list` renders `Bundled Presets`, `Face Scans`, and `Imported Models` sections, bundled presets omit Rename/Delete buttons, inline rename updates the model without triggering viewer keyboard shortcuts, import uploads via `POST /api/models`, delete confirms and removes the model, and `models_writable: false` disables mutating controls

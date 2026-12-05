## ADDED Requirements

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

## MODIFIED Requirements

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

### Requirement: Presets API marks the configured target as default
`GET /api/presets` SHALL mark the entry whose stem equals the stem of the configured `target_mesh.path` with `default: true`, and every other entry with `default: false`; with no configured target, no entry is marked.

#### Scenario: head_2 is marked under the current default configuration
- **WHEN** `/api/presets` is requested with the default configuration
- **THEN** exactly one entry has `default: true`, and its id is `head_2`

## ADDED Requirements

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
`tests/test_browser_smoke.mjs` SHALL start `uvicorn server:app` from the repository's
`.venv` on an ephemeral `127.0.0.1` port. It SHALL drive `/` in headless Chromium through
`playwright-core` (pinned to the cached browser revision), with WebGL enabled. It SHALL wait
for the generation the page starts on load (`start()` calls `sculptAndSimulate()`), which
carves the server's configured default target (`machine_config.json` `target_mesh`,
currently `presets/head_2.stl`; preset `demo`). It SHALL read the real `/result` payload
and SHALL assert all of the following:
- `#sculpt-hint` reports a positive frame count equal to the payload's `frame_count`;
- `#status-text` reads `Ready · <N> frames` when the payload has no warning or fault
  diagnostic, or the code of the payload's first warning/fault diagnostic otherwise, with
  `#status-state` reflecting `READY`, `WARNING` or `ERROR` accordingly;
- `#sim-scrubber` and the transport buttons are enabled;
- no `pageerror` event and no `console.error` occurred.

Because the committed default target (`head_2`) is an expected-warning baseline, the real
run exercises the warning branch. It SHALL then load that same real payload a second time
with `sliders_enabled` inverted and its diagnostics cleared, and SHALL assert
`#status-text` reads `Ready · <N> frames`.
It does this by intercepting the job endpoints (`POST /api/sculpt-and-sim/jobs`, the job
status and `/result`) in the browser, so both slider branches run without a second
backend generation. The test SHALL stop the server and the browser on every exit path. If the pinned
Chromium is absent, it SHALL fail with installation instructions, unless
`SKIP_BROWSER_TESTS=1` is set, in which case it SHALL report itself as skipped with that
reason.

#### Scenario: The default model loads end to end
- **WHEN** the node lane runs with the pinned Chromium installed
- **THEN** the default target's toolpath loads from the real server, the four assertions hold, and the test passes within 120 s

#### Scenario: A client load regression is caught
- **WHEN** `loadSimulation` throws (for example the original `sliderIds` defect is reintroduced)
- **THEN** the browser smoke test fails, naming the thrown error

#### Scenario: Missing browser is loud, not silent
- **WHEN** the pinned Chromium revision is not installed and `SKIP_BROWSER_TESTS` is unset
- **THEN** the test fails with the command that installs it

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

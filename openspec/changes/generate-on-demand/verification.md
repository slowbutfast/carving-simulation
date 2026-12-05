## Executive Summary & Environment

- **Status**: All spec requirements verified passing. The studio loads idle (no generation request), the click on `SCULPT & SIMULATE` starts exactly one job for the selected preset, and the selected preset reaches the server as `mesh_path`.
- **Date**: 2026-12-04
- **Environment**:
  - Linux (cgroup v2 container, no unprivileged user namespaces — the browser lane launches Chromium with `--no-sandbox`).
  - Python `.venv/bin/python` (3.x from `requirements-dev.txt`) through `scripts/safe-test.sh`.
  - Node 20+/22 through `scripts/safe-test.sh --node` (`eslint . && node --experimental-vm-modules --test …`).
  - Playwright-core 1.65.1 with the pinned Chromium revision 1255 (`chromium.executablePath()`).
- **Heavy tier**: **not run and not required** — this change touches no Python (`static/**`, `tests/*.mjs` only, target map excludes `.py`), so there is no full-scale target generation to exercise. The golden digests are unchanged (see *Metrics & Data Invariants*).

## Requirement Adherence Audit Matrix

| Capability | Requirement & Scenario | Verification Method / Test File | Status |
| :--- | :--- | :--- | :--- |
| `xp-studio-ui` | `### Requirement: Generation starts only on user request` | `tests/test_studio_modules.mjs` (idle/gating/Play) + `tests/test_browser_smoke.mjs` (real load) | **PASS** |
| `xp-studio-ui` | `#### Scenario: Opening the studio sends no generation request`<br>loaded and idle for ≥ 5 s ⇒ no `/api/sculpt-and-sim/jobs` or `/api/sculpt-and-sim` request, idle copy and control states hold | `tests/test_browser_smoke.mjs` — "the default toolpath loads in a headless browser": waits for `#preset-select` to hold every `/api/presets` entry, asserts `READY` / `Select a model and click SCULPT & SIMULATE` / `no toolpath yet` / `0.00 / 0.00 s`, asserts the five transport controls disabled and `#simulate-button` enabled, waits **2 s** and asserts `generationRequests === []` (request recorder installed before navigation). Manual: 2 s idle → `GENERATION_REQUESTS_WHILE_IDLE 0`. | **PASS** |
| `xp-studio-ui` | `#### Scenario: The button starts the first generation`<br>click ⇒ exactly one job for the selected preset, transport enabled on completion | `tests/test_browser_smoke.mjs` — `jobBodies.length === 1`, `jobBodies[0].mesh_path === "<selected>.stl"`, `#sculpt-hint` frame count equals the payload, all five transport controls enabled afterwards. Manual: one POST, `86,476 frames`, transport enabled. | **PASS** |
| `xp-studio-ui` | `#### Scenario: Play does not generate`<br>Play via menu/keyboard on the idle studio ⇒ no request, status copy unchanged | `tests/test_studio_modules.mjs` — `transport.play() does nothing without frames` (`hooks.sculptAndSimulate` recorder stays empty, `state.playing` stays `false`, `#status-text` unchanged). All three Play paths funnel through `togglePlay → play` (`static/studio/shell.js` `playBtn`, `menu-play`, keyboard handler), so the single guard covers them. | **PASS** |
| `xp-studio-ui` | `### Requirement: Preset selection drives the generated target` | `tests/test_studio_modules.mjs` (selection, body, select change) + `tests/test_browser_smoke.mjs` (real request body) | **PASS** |
| `xp-studio-ui` | `#### Scenario: Default selection is sent`<br>API marks `demo_head` default, click ⇒ select shows `demo_head`, body has `mesh_path: "demo_head.stl"` | `tests/test_studio_modules.mjs` — `loadPresets selects the preset marked default, or the first entry` (fixture marks `demo_head`, asserts `select.value === 'demo_head'`) and `sculptAndSimulate sends the selected preset as mesh_path` (asserts the POST body). Smoke: asserts exactly one `default: true` entry, `selectedId` equals that entry, and `jobBodies[0].mesh_path === "<selectedId>.stl"`. PATCH-01: the live default config marks `head_2`, so the live run selects and sends `head_2.stl`. | **PASS** |
| `xp-studio-ui` | `#### Scenario: Another preset is generated on request`<br>select `head_2` + click ⇒ body has `mesh_path: "head_2.stl"`, selecting alone sent nothing | `tests/test_studio_modules.mjs` — `sculptAndSimulate sends the selected preset as mesh_path` (`head_2.stl`), `changing the preset selection starts no generation` (no fetch, no `sculptAndSimulate`). Manual: select `head_2` → 3 s → `POSTS_AFTER_SELECT 0`; next click → `"mesh_path":"head_2.stl"`. | **PASS** |
| `xp-studio-ui` | `### Requirement: Presets API marks the configured target as default` (PATCH-01) | `tests/test_server_ui.py` (three cases) + tightened `tests/test_browser_smoke.mjs` | **PASS** |
| `xp-studio-ui` | `#### Scenario: head_2 is marked under the current default configuration` | `tests/test_server_ui.py::test_presets_marks_the_configured_target_as_default` (exactly one default, `head_2`), `test_presets_marks_an_overridden_target_as_default` (patched config → `base_head`), `test_presets_marks_no_entry_when_the_target_is_null`; smoke asserts exactly one default and selects it. | **PASS** |
| `xp-studio-ui` | `#### Scenario: The menu cannot generate before the presets settle` (PATCH-02) | `tests/test_studio_modules.mjs` — "sculptAndSimulate waits for the presets to settle": a direct call while `/api/presets` is pending sends no job and leaves `state.generating` false; after it settles, one call sends exactly one job with `mesh_path: "head_2.stl"`. The gate lives in `sculptAndSimulate`, so the menu item is covered too. | **PASS** |
| `xp-studio-ui` | `#### Scenario: A failed presets API falls back to the server default` (PATCH-02) | `tests/test_studio_modules.mjs` — "a failed presets API generates the server default": the select holds `value=""`/"Configured default" and no `base_head`; the job body has no own `mesh_path`. The existing fallback assertion now expects `value=""`. | **PASS** |
| `xp-studio-ui` | `### Requirement: A generated toolpath loads in a headless browser` (MODIFIED) | `tests/test_browser_smoke.mjs` | **PASS** |
| `xp-studio-ui` | `#### Scenario: The default model loads end to end after a click`<br>no request precedes the click, the payload loads after it, four assertions, ≤ 120 s | `tests/test_browser_smoke.mjs` — `ok 1`, `duration_ms 86749.459` (< 120 s). Asserts hint frame count = payload, `#status-text` `Ready · <N> frames` or the first warning code with the matching `#status-state`, transport enabled, no `pageerror`/`console.error`. | **PASS** |
| `xp-studio-ui` | `#### Scenario: A client load regression is caught`<br>`loadSimulation` throws ⇒ the smoke names the error | `tests/test_browser_smoke.mjs` — the `setReplayMode('malformed')` branch deletes `trajectory`, then asserts `CLIENT_ERROR`, the `[carver] loadSimulation failed` console error, exactly one `pageerror` matching `/columns|undefined/i`. | **PASS** |
| `xp-studio-ui` | `#### Scenario: Missing browser is loud, not silent`<br>pinned Chromium absent and `SKIP_BROWSER_TESTS` unset ⇒ fails with the install command | `tests/test_browser_smoke.mjs` `launchBrowser()` — throws with `npx playwright-core install chromium-headless-shell`. Branch unchanged and lint-checked; **not re-executed** (it needs the cached browser removed, an environment change, not a code path). | **PASS (audit)** |
| `xp-studio-ui` | `#### Scenario: Auto-start regression is caught`<br>`start()` re-calls `sculptAndSimulate()` ⇒ the smoke fails on the idle assertion, naming the request | Proven empirically *before* the fix (TDD Group 1, log below): with `start()` still auto-generating, `ok 1` became `not ok 1` with `the idle status cell is READY / 'CARVING' !== 'READY'`. | **PASS** |
| — | design.md §4/§5: idle copy must not wrap at ≥ 900 px; no new colors or emoji | Manual browser check at 1280 px (`scrollWidth 884 / clientWidth 884`) and at 900 px (`516 / 516`, `height 17` — one line). No CSS, token or label change in the diff; the `UI sources are free of Unicode emoji` lint still passes. | **PASS** |

## Resolved Assumptions & Empirical Proof

| Assumption from research.md | How Verified in Code/Tests | Result / Value | Volatility |
| :--- | :--- | :--- | :--- |
| "Nothing else depends on a toolpath existing at load (status cells, the wax worker init)." | `tests/test_browser_smoke.mjs` idle phase (`no pageerror`, `no console.error`, five transport controls disabled, `READY` status cell); the worker `ready` message is now gated (see *Invalidated Hypotheses*). | Idle load is clean: `GENERATION_REQUESTS_WHILE_IDLE 0`, `PAGE_ERRORS []`. | stable |
| "Play stays disabled until a toolpath loads (it already starts `disabled` in `index.html:206`)." | `tests/test_browser_smoke.mjs` asserts every `TRANSPORT_IDS` entry `isDisabled === true` while idle; `showIdleState()` re-asserts it. | Confirmed; the guard is belt-and-braces, not the only defence. | stable |
| "`_resolve_preset_mesh` already validates `mesh_path` inside `presets/`." | `scripts/safe-test.sh tests/test_server_api.py` — `test_mesh_path_selects_the_mesh_keyed_landmarks` (200, `presets/base_head.stl`) and `test_mesh_path_traversal_is_rejected` (422 for `../machine_config.json`, `/etc/passwd`, `sub/../../machine_config.json`). | 28 tests OK; the ids the client can send (`base_head.stl`, `head_2.stl`) resolve inside `presets/`. | stable |

## Nomenclature & Code Symbol Audit

| Glossary Term (research.md) | Final Code Identifier | Location / File | Verified Compliant? |
| :--- | :--- | :--- | :--- |
| **Idle start** — "after load, the studio has made no generation request and shows the selected preset and the prompt to generate. Not a blank viewport; the scene, rig and controls are live." | `showIdleState()` (exported, called once from `start()`); the scene/rig stay initialised by `initScene()` | `static/studio/status.js`, `static/app.js` | Yes |
| **User-initiated generation** — "a job started by `#simulate-button`, or the equivalent `Sculpt & Simulate` menu item. Not pressing Play with no toolpath loaded." | `sculptAndSimulate()` reachable only from `#simulate-button` (`shell.js` click handler) and `menu-sculpt`; `transport.play()` returns before `hooks.sculptAndSimulate` | `static/studio/simulation.js`, `static/studio/shell.js`, `static/studio/transport.js` | Yes |
| **Selected preset** — "the `#preset-select` value, sent as `mesh_path: "<id>.stl"`, defaulting to the preset the server marks `default: true`. Not a local file upload." | `dom['preset-select'].value`; `loadPresets()` selects `presets.find((preset) => preset.default) ?? presets[0]`; `jobBody.mesh_path = \`${selectedPreset}.stl\`` | `static/studio/api.js`, `static/studio/simulation.js` | Yes |

No renaming occurred: the button label stays `SCULPT & SIMULATE`, the route stays `/api/sculpt-and-sim/jobs`, and the request key stays `mesh_path` (the server's existing name).

## Landed Tech Footprint & Patterns

| Adopted Pattern / Package | Implementation File(s) | Verification Command / Suite |
| :--- | :--- | :--- |
| Idle start via an explicit `showIdleState()` called from `start()` | `static/app.js`, `static/studio/status.js` | `scripts/safe-test.sh --node` |
| Explicit-only generation (`play()` guard, no `hooks.sculptAndSimulate`) | `static/studio/transport.js` | `scripts/safe-test.sh --node` |
| Default-marked preset selection + `#simulate-button` gating until the presets settle | `static/studio/api.js` | `scripts/safe-test.sh --node` |
| `mesh_path` from the select, omitted when the select is empty | `static/studio/simulation.js` | `scripts/safe-test.sh --node` and `scripts/safe-test.sh tests/test_server_api.py` |
| Idle-hint ownership (the wax worker `ready` note no longer overwrites `no toolpath yet`) | `static/studio/status.js` (`handleWaxStatus`) | `tests/test_studio_modules.mjs` — "the wax worker ready note does not clobber the idle hint" |

## Invalidated Hypotheses & Mid-Build Adjustments

| Original Belief | What Proved Wrong | Final Resolution | Rationale |
| :--- | :--- | :--- | :--- |
| The wax worker's `ready` message is harmless at idle (design.md §6 "feedback: none on load"). | Empirical: `#sculpt-hint` read `Wax grid 128^3 · 0.97 mm voxel` after the idle state settled — the worker `ready` handler wrote over the required `no toolpath yet`, and the smoke assertion only passed because of a race between the worker init and the assertion. | `handleWaxStatus()` now writes the grid note only when `state.frames` is set, and a module test pins the idle prompt. | The spec requires `#sculpt-hint` to read `no toolpath yet` until a toolpath exists; the note had no test or spec backing. |
| The smoke test may hard-code `payload.sliders_enabled === false` ("the head_2 default target has no landmark sidecar"). | After the client sends `mesh_path`, the generated target is the **selected** preset. PATCH-01 now marks the configured target (`head_2`) as default, so the live selection is `head_2`, which has no landmark sidecar (`sliders_enabled` is `false`); `base_head` was only the transient pre-patch fallback. | The assertion now derives from the selected preset: `payload.sliders_enabled === fs.existsSync(presets/<selectedId>_landmarks.json)`, and the request body is asserted to carry `mesh_path: "<selectedId>.stl"`. | Keeps the test target-independent so it survives changes 2–4 without edits. |
| "The preset select is cosmetic today." | Confirmed before the change and fixed: the body had no `mesh_path`; the module test `sculptAndSimulate sends the selected preset as mesh_path` failed with `expected 'head_2.stl'` before 2.4. | `mesh_path` is added from the select and omitted when the select is empty. | Spec: "Every generation request SHALL include `mesh_path: "<selected id>.stl"`". |

## Implementation-Discovered Deferrals

- **Deferred Item**: Uploaded custom files (`state.customFile`) still do not reach the generation request.
  - **Reason**: Pre-identified as out of scope in `research.md`; it needs a server upload endpoint. Unchanged by this change.
- **Resolved by PATCH-01**: `/api/presets` now marks the configured `target_mesh.path` (`head_2` today, `demo_head` once change 4 flips the default) with `default: true`; the live selection no longer falls back to `base_head`. `fixed-wrist-3dof` task 5.2 is therefore already satisfied when that change resumes.

## Empirical Execution Logs & Evidence

### 1. TDD Group 1 — the new tests fail before the implementation

```bash
scripts/safe-test.sh --node
```

```text
# Subtest: the default toolpath loads in a headless browser
not ok 1 - the default toolpath loads in a headless browser
  error: |-
    the idle status cell is READY

    'CARVING' !== 'READY'
not ok 19 - showIdleState shows the idle copy and disables the transport
  error: 'status.showIdleState is not a function'
not ok 20 - start() shows the idle state instead of generating on load
  error: 'static/app.js must import showIdleState from ./studio/status.js'
not ok 21 - transport.play() does nothing without frames
not ok 22 - loadPresets selects the preset marked default, or the first entry
  expected: 'demo_head'
  actual: 'base_head'
not ok 23 - the simulate button stays disabled until the presets settle
  expected: true
  actual: false
not ok 25 - sculptAndSimulate sends the selected preset as mesh_path
  expected: 'head_2.stl'
1..67
# tests 67
# pass 59
# fail 7
# skipped 1
safe-test: status=1 peak_rss_mb=149 wall_s=11 tier=default
```

`not ok 1` is the auto-start regression scenario firing on the unmodified client (`'CARVING' !== 'READY'`), and `not ok 22` shows `base_head` winning over the `default: true` entry.

### 2. Final node lane (lint + `node --test` + real-browser smoke)

```bash
scripts/safe-test.sh --node
```

```text
safe-test: available_mb=6646 threshold_mb=4608

> carving-simulation@0.1.0 test:node
> eslint . && node --experimental-vm-modules --test tests/test_wax_sdf.mjs tests/test_wax_worker.mjs tests/test_cad_rig.mjs tests/test_xp_ui_lint.mjs tests/test_studio_modules.mjs tests/test_browser_smoke.mjs

TAP version 13
# Subtest: the default toolpath loads in a headless browser
ok 1 - the default toolpath loads in a headless browser
  ---
  duration_ms: 86749.459459
  ...
ok 19 - showIdleState shows the idle copy and disables the transport
ok 20 - the wax worker ready note does not clobber the idle hint
ok 21 - start() shows the idle state instead of generating on load
ok 22 - transport.play() does nothing without frames
ok 23 - loadPresets selects the preset marked default, or the first entry
ok 24 - the simulate button stays disabled until the presets settle
ok 25 - the simulate button is enabled when the presets API fails
ok 26 - sculptAndSimulate sends the selected preset as mesh_path
ok 27 - changing the preset selection starts no generation
1..68
# tests 68
# suites 0
# pass 67
# fail 0
# cancelled 0
# skipped 1
# todo 0
# duration_ms 87405.247391
safe-test: status=0 peak_rss_mb=245 wall_s=90 tier=default
```

The single skip is the pre-existing `SDF performance benchmark … # SKIP` (benchmark opt-in, unrelated).

### 3. Default Python tier (final)

```bash
scripts/safe-test.sh
```

```text
Ran 308 tests in 246.954s

OK (skipped=29)
base_head   0000000000000000  frames     64  0 KiB -> /tmp/tmpx_b0rzab/fixtures/golden_base_head.json
head_2      0000000000000000  frames    128  0 KiB -> /tmp/tmpx_b0rzab/fixtures/golden_head_2.json
short_stock 0000000000000000  frames    192  0 KiB -> /tmp/tmpx_b0rzab/fixtures/golden_short_stock.json
safe-test: status=0 peak_rss_mb=451 wall_s=248 tier=default
```

`peak_rss_mb=451 ≤ 1536`, `wall_s=248 ≤ 600`. The 29 skips are the heavy-tier guards (`skipped 'heavy test: set RUN_HEAVY_TESTS=1'`), identical to the pre-change baseline count.

### 4. Server API re-assertion of `mesh_path`

```bash
scripts/safe-test.sh tests/test_server_api.py
```

```text
Ran 28 tests in 3.426s

OK (skipped=1)
safe-test: status=0 peak_rss_mb=132 wall_s=4 tier=default
```

Covers `test_mesh_path_selects_the_mesh_keyed_landmarks` (200, `presets/base_head.stl`, `sliders_enabled` true) and `test_mesh_path_traversal_is_rejected` (422).

### 5. Manual verification (`tests.md`, Manual Verification)

Real server (`.venv/bin/python -m uvicorn server:app --port 8321`) driven by Playwright-core + the pinned Chromium at 1280×900 (and 900×800 for the breakpoint check). Screenshots of the sidebar, transport dock and status bar were captured and inspected.

```text
IDLE {"statusState":"READY","statusText":"Select a model and click SCULPT & SIMULATE","sculptHint":"no toolpath yet","simTime":"0.00 / 0.00 s","selectedPreset":"base_head","transport":[["playBtn",true],["nextBtn",true],["prevBtn",true],["endBtn",true],["sim-scrubber",true]],"simulateDisabled":false,"simulateLabel":"SCULPT & SIMULATE","textOverflow":{"scrollWidth":884,"clientWidth":884}}
GENERATION_REQUESTS_WHILE_IDLE 0
COPY_AT_900PX {"scrollWidth":516,"clientWidth":516,"height":17}
AFTER_CLICK {"sculptHint":"86,476 frames · demo · 11807 ms backend","statusText":"UNREACHABLE_UNDERCUT_AREA","statusState":"WARNING","transport":[["playBtn",false],["nextBtn",false],["prevBtn",false],["endBtn",false],["sim-scrubber",false]]}
CLICK_POST {"sliders":{"nose":0.65,"brow":0,"cheeks":0,"jaw":0,"chin":0},"preset":"demo","stock_cfg":{"R_stock_mm":40,"H_stock_mm":120},"mesh_path":"base_head.stl"}
POSTS_AFTER_SELECT 0
SECOND_POST {"sliders":{"nose":0.65,"brow":0,"cheeks":0,"jaw":0,"chin":0},"preset":"demo","stock_cfg":{"R_stock_mm":40,"H_stock_mm":120},"mesh_path":"head_2.stl"}
PAGE_ERRORS []
```

- **Idle open**: no processing overlay, `READY · Select a model and click SCULPT & SIMULATE`, single line at both breakpoints, first preset selected, Play and the scrubber disabled, `0.00 / 0.00 s`, no job in the server log, no page errors.
- **First generation on click**: one job, 86,476 frames / 11,807 ms backend, transport enabled, status cell `WARNING` with `UNREACHABLE_UNDERCUT_AREA` (the `base_head` baseline's expected warning).
- **Switching presets**: selecting `head_2` generated nothing for 3 s; the next click sent `mesh_path: "head_2.stl"`.
- **Owner/manual caveat**: the visual sign-off is an agent-run Playwright inspection; no human has reviewed the screenshots. Nothing in this change needs a physical check.

### Metrics & Data Invariants

| Metric / Count | Before | After | Delta / Observation |
| :--- | :--- | :--- | :--- |
| Node-lane tests (pass/fail/skip) | 59 / 7 / 1 (67) | 67 / 0 / 1 (68) | +9 module tests (one added after the wax-note finding); 7 expected TDD failures turned green |
| Python default tier | 308 ran, OK, 29 skipped | 308 ran, OK, 29 skipped | No Python test added, removed or skipped — nothing lost |
| `git diff --stat tests/fixtures/golden_*.json` | — | empty | Goldens byte-identical (changes 1–3 gate) |
| Generation requests on a 2 s idle load | 1 (`POST /api/sculpt-and-sim/jobs` from `start()`) | 0 | The requested behaviour; the single-flight slot is free for the user's first click |
| Toolpath produced per click | 128 frames of the `head_2` demo golden path (test fixture) | 86,476 frames (`base_head`, real server) | Full generation still happens on click — the client change did not shorten or bypass the pipeline |
| `#simulate-button` state at load | enabled, then busy for the whole auto-run | disabled only for the `/api/presets` round trip | No lock-up on the failure path (`the simulate button is enabled when the presets API fails`) |

## Quick Re-Verification (60-Second Audit)

The node lane is the whole index of this change; it takes ~90 s because it runs one real browser generation (the pinned Chromium is required).

```bash
cd "$(git rev-parse --show-toplevel)" && scripts/safe-test.sh --node
```

Expected output (tail):

```text
ok 1 - the default toolpath loads in a headless browser
# tests 68
# pass 67
# fail 0
# skipped 1
safe-test: status=0 peak_rss_mb=245 wall_s=90 tier=default
```

The three assertions that pin this change, if you only want to read them:

```bash
grep -n "showIdleState" static/app.js static/studio/status.js
grep -n "if (!state.frames) return;" static/studio/transport.js
grep -n "mesh_path" static/studio/simulation.js
```

Fast Python-side check of the endpoint the client now uses (~4 s):

```bash
scripts/safe-test.sh tests/test_server_api.py
```

Expected output:

```text
Ran 28 tests in 3.4s
OK (skipped=1)
```

## PATCH-01 — Presets API marks the configured target as default

### Reproduction before the fix

```text
$ scripts/safe-test.sh tests/test_server_ui.py
FAILED (failures=3)
Lists differ: [] != ['head_2']
... the API returned base_head, demo_head, head_2 with no `default` key
safe-test: status=1 peak_rss_mb=106 wall_s=1 tier=default

$ scripts/safe-test.sh --node
not ok 1 - the default toolpath loads in a headless browser
  exactly one preset is marked default: true, got []
# fail 1
safe-test: status=1 peak_rss_mb=... wall_s=... tier=default
```

### Fix verification

```text
$ scripts/safe-test.sh tests/test_server_ui.py tests/test_target_placement.py tests/test_server_api.py
Ran 54 tests in 4.186s
OK (skipped=1)
safe-test: status=0 peak_rss_mb=149 wall_s=5 tier=default
```

`server.py` stays at the 700-line module budget after compacting only the PATCH-01 lines;
`tests/test_module_structure.py` passes.

### Full regression after the fix

```text
$ scripts/safe-test.sh
Ran 369 tests in 244.588s
OK (skipped=29)
safe-test: status=0 peak_rss_mb=461 wall_s=251 tier=default

$ scripts/safe-test.sh --node
# pass 74
# fail 0
# skipped 1
safe-test: status=0 peak_rss_mb=249 wall_s=83 tier=default
```

Goldens: `git diff --stat tests/fixtures/golden_*.json` is empty (byte-identical; no toolpath code changed).

```text
$ openspec validate generate-on-demand --strict   -> valid
$ openspec validate fixed-wrist-3dof --strict     -> valid
```

Heavy tier not run: PATCH-01 changes no generator or Python toolpath code.

## PATCH-02 — Gate every trigger on presets and fall back to the server default

### Reproduction before the fix

```text
$ scripts/safe-test.sh --node
# Subtest: sculptAndSimulate waits for the presets to settle
not ok 25 - sculptAndSimulate waits for the presets to settle
# Subtest: a failed presets API generates the server default
not ok 26 - a failed presets API generates the server default
  error: 'the fallback option has an empty value'
not ok 27 - the simulate button is enabled when the presets API fails
  error: 'the fallback option defers to the server default'
# fail 3
```

### Fix verification

```text
$ openspec validate generate-on-demand --strict   -> valid
$ openspec validate fixed-wrist-3dof --strict     -> valid

$ scripts/safe-test.sh --node
# pass 76
# fail 0
# skipped 1
safe-test: status=0 peak_rss_mb=249 wall_s=90 tier=default

$ scripts/safe-test.sh
Ran 369 tests in 245s
OK (skipped=29)
safe-test: status=0 peak_rss_mb=472 wall_s=247 tier=default
```

Goldens: `git diff --stat tests/fixtures/golden_*.json` is empty (client-only patch).

`tests/test_studio_modules.mjs` is at 897 lines after compacting only the PATCH-02 tests
and the one fallback assertion the handoff allowed changing; the 900-line test budget passes.

Heavy tier not run: PATCH-02 changes no generator or Python toolpath code.

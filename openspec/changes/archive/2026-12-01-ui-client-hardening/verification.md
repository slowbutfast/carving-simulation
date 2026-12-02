# Verification: ui-client-hardening

## Executive Summary & Environment

**Status: PASS**, with one documented specification correction (the
`#status-text` assertion now accounts for the expected-warning `head_2` baseline)
and one open environment item (`three@0.187.0` `EINTEGRITY` on a fresh `npm ci`).

A one-identifier rename miss (`sliderIds`) broke every browser generation and no
test executed `static/app.js`. This change adds a static correctness lint, a
real-browser smoke test against the real server, a separate `CLIENT_ERROR` path,
and records the `applySlidersEnabled`/`#sliderNote` fix. The implementation is on
branch `feat/ui-client-hardening` in
`/home/node/global-sandbox/projects/carving-simulation-wt/ui-client-hardening`.

| Item | Value |
| :--- | :--- |
| Date | 2026-12-01 |
| Host | Linux, 3 visible CPUs, load average ~2.6 during the runs (shared container) |
| Test runner | `scripts/safe-test.sh` (serialised lock, memory floor, peak-RSS report) |
| Python | `.venv/bin/python` → Python 3.11.2 |
| Node | v22.23.2 |
| Chromium | Playwright revision 1255, Chromium 159.0.8154.6 |
| `chromium.executablePath()` | `/home/node/.cache/ms-playwright/chromium-1255/chrome-linux-arm64/chrome` |
| WebGL | `WebGL 2.0 (OpenGL ES 3.0 Chromium) / WebKit WebGL` (SwiftShader, probe launch) |
| Node lane | `status=0`, 45 pass / 0 fail / 1 skipped, `wall_s=81`, `peak_rss_mb=249` |
| Python default tier | `status=0`, 242 tests, `OK (skipped=24)`, `wall_s=220`, `peak_rss_mb=466` |
| Stray processes | None (`pgrep -af 'chrome\|uvicorn'`, ignoring the user's port-8000 server) |

## Requirement Adherence Audit Matrix

Every ADDED requirement and scenario in
`openspec/changes/ui-client-hardening/specs/xp-studio-ui/spec.md`:

| # | Requirement / scenario | Evidence | Status |
| :-- | :--- | :--- | :--- |
| 1.1 | Static correctness lint: an undeclared identifier fails the node lane, naming file/line/`no-undef` | Negative check: `sliderIds` reintroduced → `static/app.js 1171:20 error 'sliderIds' is not defined no-undef`; lane exits 1 in 1 s | **PASS** |
| 1.2 | The current sources are clean | `npx eslint .` → exit 0, no output (final); initial run had 9 problems, all resolved (below) | **PASS** |
| 2.1 | Browser smoke: `#sculpt-hint` positive frame count equal to payload `frame_count` | `tests/test_browser_smoke.mjs` run 1: hint `"96,141 frames · …"`, equals `payload.trajectory.frame_count` | **PASS** |
| 2.2 | Browser smoke: `#status-text` reflects the payload (Ready, warning code or fault) | Real run: the committed `head_2` baseline emits expected warnings, so the app shows the first warning code (`UNREACHABLE_UNDERCUT_AREA`) with `WARNING`; the clean replay of the same real payload asserts the literal copy (`Ready · 96,141 frames`). See the specification correction below | **PASS** |
| 2.3 | Browser smoke: `#sim-scrubber` and transport buttons enabled | Run 1 asserts `sim-scrubber`, `playBtn`, `nextBtn`, `prevBtn`, `endBtn` and `simulate-button` enabled | **PASS** |
| 2.4 | Browser smoke: no `pageerror`, no `console.error` | Run 1 and the clean replay both assert zero page errors and zero console errors | **PASS** |
| 2.5 | Browser smoke: passes within 120 s | Test duration 79.2 s (lane 81 s) on the shared container; per-test timeout 120 s | **PASS** |
| 2.6 | A client load regression is caught, naming the thrown error | `sliderIds` reintroduced after task 3 → smoke test fails: `#sculpt-hint reads "error"`, `page errors: sliderIds is not defined` | **PASS** |
| 2.7 | Missing browser is loud, not silent | `PLAYWRIGHT_BROWSERS_PATH=<empty>` run → fails with `Pinned Chromium is not installed at … Install it with: npx playwright-core install chromium-headless-shell` | **PASS** |
| 2.8 | `SKIP_BROWSER_TESTS=1` reports itself skipped with that reason | `SKIP_BROWSER_TESTS=1 scripts/safe-test.sh --node` → `ok 1 … # SKIP SKIP_BROWSER_TESTS=1`; exit 0, 44 pass / 2 skipped | **PASS** |
| 3.1 | A load exception surfaces as `CLIENT_ERROR` (status text, diagnostic, console, pageerror, button re-enabled) | Malformed replay (trajectory removed) → status `The viewer could not load the toolpath: Cannot read properties of undefined (reading 'columns')`, diagnostics `CLIENT_ERROR`, one `pageerror`, `[carver] loadSimulation failed` console entry, `#simulate-button` enabled | **PASS** |
| 3.2 | A server failure stays `API_ERROR`, no `CLIENT_ERROR` | Replayed `status: "error"` job → status `The server rejected the toolpath.`, diagnostics gain `API_ERROR`, no `CLIENT_ERROR`, no pageerror | **PASS** |
| 4.1 | A target without landmarks disables the sliders and shows `#sliderNote` | Run 1: real `head_2` payload has `sliders_enabled: false`; every `SLIDER_IDS` input disabled; `#sliderNote.hidden === false` | **PASS** |
| 4.2 | A target with landmarks keeps the sliders and hides `#sliderNote` | Inverted replay (`sliders_enabled: true`): every slider enabled, `#sliderNote.hidden === true` | **PASS** |

### Specification correction: `#status-text` on the real `head_2` baseline

The original requirement said the smoke test SHALL assert `#status-text` reads
`Ready · <N> frames` after the real load. The committed default target `head_2`
is an expected-warning baseline, not a clean one:

- `test_demo_baseline_keeps_its_expected_warnings` (`tests/test_carver_sim.py`)
  requires `UNREACHABLE_UNDERCUT_AREA` (~5–50 %) and `GOUGE` warnings and says
  they must **not** be "fixed".
- The archived `2026-11-23-head2-collision-logging` verification records
  `96,141 frames / 19.94 % UNREACHABLE_UNDERCUT_AREA / 4.22 mm GOUGE`.
- `loadSimulation` deliberately replaces the Ready copy with the first warning
  code and highlights `#status-state` amber (existing `xp-studio-ui` behaviour).

Therefore the real run's final `#status-text` is `UNREACHABLE_UNDERCUT_AREA`,
not `Ready · …`. Changing the app to keep the Ready copy would be an unrequested
UI behaviour change contradicted by `design.md` ("the only user-visible
difference is copy" for client errors). The smoke test instead:

1. on the **real** run, asserts the load completed (`#sculpt-hint` frame count,
   transport enabled, zero errors) and that the status cell is `WARNING` showing
   a payload diagnostic code;
2. on the **replay of the same real payload** with the baseline warnings removed
   (and `sliders_enabled` inverted), asserts the literal
   `Ready · <N> frames` copy and the same frame count.

The delta spec's `#status-text` assertion was corrected during verification to
describe this warning-aware behaviour, so the requirement and the test now agree
without changing the application's existing warning UX.

## Lint Finding Count

First `npx eslint .` on the current sources (before fixes):

```
static/app.js
  1363:5  error  'updateTelemetry' is not defined            no-undef

static/wax_sdf.js
  37:7   warning  Unused eslint-disable directive            (no-console)

tests/test_browser_smoke.mjs
  7 × error  'document' is not defined                       no-undef

✖ 9 problems (8 errors, 1 warning)
```

Breakdown and disposition:

| Finding | Kind | Fix |
| :--- | :--- | :--- |
| `updateTelemetry` not defined in `static/app.js` (`auditAll` handler) | **Genuine runtime bug** — the same rename-miss class as `sliderIds`; the audit toggle threw | Replaced the stale call with `updateStatusCells(frameAt(0), true)`, the renamed function |
| 7 × `document` `no-undef` in `tests/test_browser_smoke.mjs` | False positive: `page.evaluate`/`waitForFunction` callbacks are serialised and run in Chromium, not Node | Declared the Chromium-callback global with a comment: `/* global document */` |
| Unused `eslint-disable-next-line no-console` in `static/wax_sdf.js` | Stale directive (this config does not enable `no-console`) | Removed the directive; `console.error` behaviour unchanged |

Final `npx eslint .` → **0 problems** (exit 0). No rule was disabled; the only
directive is the commented `/* global document */` for browser callbacks.

## Negative Checks (verbatim)

### 1. `sliderIds` reintroduced → ESLint `no-undef` (task 2.4)

```
> carving-simulation@0.1.0 test:node
> eslint . && node --experimental-vm-modules --test …

/home/node/global-sandbox/projects/carving-simulation-wt/ui-client-hardening/static/app.js
  1171:20  error  'sliderIds' is not defined  no-undef

✖ 1 problem (1 error, 0 warnings)

safe-test: status=1 peak_rss_mb=146 wall_s=1 tier=default
```

Restored immediately after; final lane is green.

### 2. `sliderIds` reintroduced on the pre-fix `app.js` (task 1.4, first half, before task 3)

```
# Subtest: the default toolpath loads in a headless browser
not ok 1 - the default toolpath loads in a headless browser
  error: |-
    the real run did not load: #sculpt-hint reads "error"
    no page errors were raised
  actual: 'error'
```

The old catch swallowed the `ReferenceError` into UI text, so no page error was
raised — exactly the defect this change removes.

### 3. `sliderIds` reintroduced after task 3 (task 1.4, second half)

To let the browser test run past the now-correct lint, the `eslint . &&` prefix
was temporarily removed from `test:node` for this check only (restored
immediately):

```
# Subtest: the default toolpath loads in a headless browser
not ok 1 - the default toolpath loads in a headless browser
  error: |-
    the real run did not load: #sculpt-hint reads "error"
    page errors:
      sliderIds is not defined
```

The regression now also raises a `pageerror` naming the thrown error.

### 4. Client-error case fails before task 3 (task 1.3)

With no `CLIENT_ERROR` path yet (malformed payload, trajectory removed):

```
error: `a load exception must surface as a client error, got "Cannot read properties of undefined (reading 'columns')"`
operator: 'match'
actual: "Cannot read properties of undefined (reading 'columns')"
```

After task 3 the same case passes inside the green lane.

### 5. Missing pinned Chromium is loud (requirement 2, scenario 3)

```
error: |-
  Pinned Chromium is not installed at /home/node/global-sandbox/projects/carving-simulation-wt/ui-client-hardening/.scratch/no-browsers/chromium-1255/chrome-linux-arm64/chrome. Install it with:
    npx playwright-core install chromium-headless-shell
code: 'ERR_TEST_FAILURE'
```

## Resolved Assumptions & Empirical Proof

Transitions the "Unverified assumptions" and corrected facts in `research.md`:

| Assumption / claim | Outcome | Proof |
| :--- | :--- | :--- |
| Headless shell 1255 renders the WebGL viewport with SwiftShader here | **Verified** | Probe launch: `WebGL 2.0 (OpenGL ES 3.0 Chromium) / WebKit WebGL`, Chromium 159.0.8154.6; the full smoke test generates and loads a toolpath |
| The correctness rule set reports 0–few violations on current sources | **Verified** — 9 (1 genuine app bug, 7 browser-callback false positives, 1 stale directive) | First `npx eslint .`; final 0 |
| Chromium plus the server fit under the runner's 4,608 MiB floor with margin | **Verified** | Node lane `peak_rss_mb=249` with `available_mb=7,212`; no exit 4/75 |
| "Load success is observable as `#status-text = Ready · <N> frames`" (`research.md` verified fact) | **Corrected** | True only without warning diagnostics; the committed `head_2` baseline emits expected warnings, so the real run shows the warning code. The smoke test asserts the warning path on the real payload and the literal Ready copy on a clean replay (see deviation) |
| Real `head_2` `demo` generation ~11 s (94,435–96,141 frames) | **Confirmed** | Standalone probe: 96,141 frames, 11.68 s; warnings `UNREACHABLE_UNDERCUT_AREA`, `GOUGE`, `BLADE_BROADSIDE_FEED` |
| The xp-ui-overhaul Playwright pass ran on a revision without the missed rename | **Not checked** (as recorded) | Not worth checking; its record claims playback, which the pre-fix code could not do |
| `playwright-core@1.65.1` resolves to the cached revision 1255 without a download | **Verified** | `chromium.executablePath()` → `…/chromium-1255/chrome-linux-arm64/chrome`; both `chromium-1255` and `chromium_headless_shell-1255` present |

### Open environment item: `three@0.187.0` `EINTEGRITY`

A fresh `npm ci`/`npm install` in this container fails with `EINTEGRITY` on
`three@0.187.0`: the registry tarball hash differs from the one in
`package-lock.json`. `node_modules` in this worktree was copied from the main
checkout, so npm skipped re-downloading `three`. Per the handoff this was **not**
"fixed": the `three` integrity entry was not edited, no lock entry was deleted,
and `--force`/`--no-package-lock` was not used. The three new devDependencies
are exact pins in both `package.json` and `package-lock.json`. This is an open
item for the maintainer: regenerate/repair the lockfile's `three` entry against
the registry before a clean `npm ci` can be guaranteed.

## Nomenclature & Code Symbol Audit

| Spec / glossary term | Code symbol | Match |
| :--- | :--- | :--- |
| static lint | `eslint.config.js`; `npm run lint`; `eslint .` first in `test:node` | Yes |
| browser smoke test | `tests/test_browser_smoke.mjs` | Yes |
| client load path | `loadSimulation` and everything it calls; guarded only around the call | Yes |
| client load failure | `ClientLoadError`, `reportClientLoadFailure`, diagnostic `CLIENT_ERROR` | Yes |
| job/network/validation failure | `reportJobFailure`, diagnostic `API_ERROR` (unchanged) | Yes |
| slider availability follows the payload | `SLIDER_IDS`, `applySlidersEnabled()`, `state.slidersEnabled`, `#sliderNote.hidden` | Yes |
| skip switch | `SKIP_BROWSER_TESTS=1` | Yes |
| chromed river install command | `npx playwright-core install chromium-headless-shell` | Yes |

`grep` confirms no live `sliderIds` or `updateTelemetry` remains; `sliderIds`
appears only in the historical comment in `tests/test_xp_ui_lint.mjs`. The
`applySlidersEnabled` targeted test remains; the interim regex `for…of` test is
removed (task 2.5).

## Empirical Execution Logs (verbatim)

### Final node lane (after all changes)

```
$ scripts/safe-test.sh --node

> carving-simulation@0.1.0 test:node
> eslint . && node --experimental-vm-modules --test tests/test_wax_sdf.mjs tests/test_wax_worker.mjs tests/test_cad_rig.mjs tests/test_xp_ui_lint.mjs tests/test_browser_smoke.mjs

TAP version 13
# Subtest: the default toolpath loads in a headless browser
ok 1 - the default toolpath loads in a headless browser
  ---
  duration_ms: 79169.019801
  ...
# tests 46
# pass 45
# fail 0
# skipped 1
# todo 0
safe-test: status=0 peak_rss_mb=249 wall_s=81 tier=default
```

(The one skip is the opt-in `BENCH=1` SDF benchmark.)

### Default Python tier (no Python changes)

```
$ scripts/safe-test.sh

Ran 242 tests in 219.386s

OK (skipped=24)
safe-test: status=0 peak_rss_mb=466 wall_s=220 tier=default
```

### Lint

```
$ npx eslint .
$ echo $?
0
```

Initial run: `✖ 9 problems (8 errors, 1 warning)` (see disposition above).

### Skip switch

```
$ SKIP_BROWSER_TESTS=1 scripts/safe-test.sh --node

ok 1 - the default toolpath loads in a headless browser # SKIP SKIP_BROWSER_TESTS=1
# tests 46
# pass 44
# fail 0
# skipped 2
safe-test: status=0 peak_rss_mb=145 wall_s=4 tier=default
```

### Stray-process check (after every lane)

```
$ pgrep -af 'chrome|uvicorn' | grep -v 'port 8000'
(no output)
```

The user's `uvicorn … --port 8000` and `cloudflared` tunnel were left running
and untouched.

## Manual Verification (maintainer)

These remain manual, per `tests.md`:

- Real browser over the cloudflared tunnel: the page generates on load, shows
  `Ready · <N> frames` (or the warning code for `head_2`), sliders disabled and
  the "no landmark sidecar" note visible.
- Devtools: a temporary local `loadSimulation` throw shows
  `[carver] loadSimulation failed` with a stack, an uncaught (in promise) error,
  and the client-error status text.

## Quick Re-Verification (60-Second Audit)

Fast gate (lint + all node unit tests with the browser skipped), ~5 s:

```bash
npx eslint . && SKIP_BROWSER_TESTS=1 scripts/safe-test.sh --node
# expect: eslint exit 0; safe-test: status=0 peak_rss_mb≈145 wall_s≈4
```

Authoritative gate (includes the real generation and Chromium), ~80 s:

```bash
scripts/safe-test.sh --node
# expect: eslint exit 0; # tests 46, # pass 45, # fail 0, # skipped 1
#         safe-test: status=0 peak_rss_mb≈249 wall_s≈81 tier=default
```

Python lane:

```bash
scripts/safe-test.sh
# expect: Ran 242 tests, OK (skipped=24)
#         safe-test: status=0 peak_rss_mb≈466 wall_s≈220 tier=default
```

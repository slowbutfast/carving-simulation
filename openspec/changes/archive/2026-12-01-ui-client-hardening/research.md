## Source material

### 2026-12-01 — Developer report

"can you debug why i'm getting a toolpath `sliderIds is not defined` error when generating
a toolpath for the default model?"

Earlier the same session: "i don't see the tool in the model preview" (served from merged
`main` through a cloudflared quick tunnel).

### 2026-12-01 — Root cause (debugging session)

- `static/app.js:1171`: `applySlidersEnabled()` iterated `sliderIds`, but the constant is
  `SLIDER_IDS` (line 77). Commit `202c0fb` (`feat(xp-ui): migrate the XP Luna studio
  shell`) renamed the declaration and two of its three uses and missed the third
  (`git log -S` plus per-commit counts: before `202c0fb` there were 3 uses of `sliderIds`; at
  `202c0fb` and after, 1 use and no declaration).
- `loadSimulation()` calls `applySlidersEnabled()` before `rig.configure`, trajectory
  decoding and the target mesh. So every successful generation failed while loading the
  result in the browser, whatever the model.
- Second defect in the same function: `dom.sliderNote.classList.toggle('hidden', …)`.
  `#sliderNote` is hidden by the `hidden` *attribute* (`static/index.html:78`), and
  `static/xp.css` has no `.hidden` class rule (every other note uses `[hidden]`), so the
  "no landmark sidecar" note could never be shown.
- Both were fixed in the working tree (uncommitted on `main`, carried onto
  `feat/ui-client-hardening`). Two regex tests were added to `tests/test_xp_ui_lint.mjs`
  and confirmed to fail on the original file and pass on the fix.

### 2026-12-01 — Developer decision

"can you add that" (the three recommendations: a static undefined-identifier check in
`npm run test:node`, a headless browser smoke test, separating the `catch`), then "write
the two openspec changes first". This change records the first; `decompose-monoliths` is
the follow-up.

### Raised but not acted on

| Item | Why not here |
| :--- | :--- |
| `tsc --noEmit --checkJs` instead of ESLint | Needs JSDoc types to be useful beyond undefined names, and reports many type complaints on untyped DOM code. ESLint `no-undef` is the precise check for this failure class |
| ESLint `recommended` in full (style and `no-unused-vars`) | Unknown violation count on untouched files; this change adds only correctness rules. Widening is a follow-up once the baseline is clean |
| A mocked-endpoint browser test with a captured payload | Real `base_head` `demo` now generates in ~9 s; a captured multi-MB payload would drift from the server. The real server is the better oracle |
| The missing tool in the model preview | Most likely a symptom of the same crash (the rig is never configured and no frames load). Re-check once this change lands; a separate change if it persists |
| Splitting `app.js` into modules | Follow-up change `decompose-monoliths`, which depends on this change's lint and browser test as its safety net |
| **The model panel never reaches the server** | Found while designing the smoke test. The generation request (`app.js:887`) sends only `sliders`, `preset` (stock) and `stock_cfg`. `#preset-select` and an uploaded custom file (`state.customFile`) are previewed only, and `SimulationRequest.mesh_path` is never sent, so every UI generation carves `machine_config.json`'s `target_mesh` (`head_2`) whatever the panel shows. A behaviour change to the API contract and the UI belongs in its own change; flagged to the developer |

## Glossary

| Term | Means | Does NOT mean |
| :--- | :--- | :--- |
| client load path | Everything `static/app.js` does with a finished job's payload: `loadSimulation`, rig configuration, trajectory decoding, target mesh, wax grid, transport enablement | The HTTP job API (covered by Python tests) |
| browser smoke test | A Node test that starts the real server, drives the studio in headless Chromium, generates the default model and asserts the result loaded | A visual or screenshot test; a mocked-API test |
| client load failure | An exception thrown inside the client load path | A job that failed or was refused on the server (`API_ERROR`) |
| static lint | ESLint with correctness rules only, over shipped and test JavaScript | Formatting or style enforcement |

## External research

| Source | What it establishes | Licence | Accessed |
| :--- | :--- | :--- | :--- |
| `npm view eslint version` | 10.16.0 current | MIT | 2026-12-01 |
| `npm view globals version` | 17.15.0 current (browser/worker/node global sets for ESLint flat config) | MIT | 2026-12-01 |
| `npm view playwright-core version`; `/tmp/dl/node_modules/playwright-core/browsers.json` | 1.65.1 current; it expects `chromium` / `chromium-headless-shell` revision **1255** (Chromium 159.0.8154.6) | Apache-2.0 | 2026-12-01 |
| `archive/2026-11-23-xp-ui-overhaul/verification.md` | The bundled MCP browser could not launch here (`No usable sandbox!`); installed Chromium through `playwright-core` with `--no-sandbox --enable-unsafe-swiftshader` worked | — | 2026-12-01 |

## Candidate tech

| Option | Decision | Reason | Date |
| :--- | :--- | :--- | :--- |
| `eslint@10.16.0` + `globals@17.15.0`, flat config, correctness rules only | **Adopted** | `no-undef` flags this bug class without running anything; flat config needs no plugins | 2026-12-01 |
| `playwright-core@1.65.1` (pinned exactly) | **Adopted** | No browser download: matches the cached Chromium 1255 in `~/.cache/ms-playwright`. `playwright` (non-core) would download browsers on install | 2026-12-01 |
| TypeScript `--checkJs` | Rejected for now | See Raised but not acted on | 2026-12-01 |
| jsdom + importing `app.js` in Node | Rejected | `app.js` needs WebGL, three.js add-ons and import maps; faking them tests the fakes | 2026-12-01 |
| Puppeteer | Rejected | Playwright is already proven in this container (xp-ui-overhaul verification) | 2026-12-01 |

## Patterns adopted

- **Distinguish programming errors from operational failures:** wrap only the client load
  path, report it under its own diagnostic code, log it with its stack, and re-throw so it
  reaches the page's error handlers.
- **Smoke test against the real backend:** spawn `uvicorn` on an ephemeral port and drive
  the UI as a user would.

## Verified facts

| Claim | Value | How verified | Date | Volatility |
| :--- | :--- | :--- | :--- | :--- |
| No test executes `static/app.js` | Node tests import `wax_sdf_core`, `cad_rig`, `upload`; `test_xp_ui_lint.mjs` and `tests/test_server_ui.py` only read it as text or test HTTP | `grep` of `tests/` imports | 2026-12-01 | decays |
| The catch at `app.js:929` sends every error, including `ReferenceError`s from `loadSimulation`, to `reportJobFailure` (diagnostic `API_ERROR`) | — | Read `static/app.js:867-943`, `749-759` | 2026-12-01 | decays |
| So a browser check watching console and page errors sees nothing | — | Follows from the above; consistent with xp-ui-overhaul's "Console errors 0" | 2026-12-01 | stable |
| Load success is observable in the DOM | `#sculpt-hint` = `"<N> frames · <preset> · <ms> ms backend"`; `#status-text` = `"Ready · <N> frames"`; scrubber and transport enabled | Read `static/app.js:985-998` | 2026-12-01 | decays |
| Load failure is observable in the DOM | `#sculpt-hint` = `error`; status state `ERROR` | Read `static/app.js:749-752` | 2026-12-01 | decays |
| `scripts/safe-test.sh --node` runs `npm run test:node` under the lock and memory floor, without `ulimit -v` | — | `test-resource-budget` spec item 5; runner source | 2026-12-01 | stable |
| Node `node_modules` holds only `three`; no eslint/tsc/playwright | — | `ls node_modules`, `command -v` | 2026-12-01 | decays |
| Cached browsers present | `chromium-1255`, `chromium_headless_shell-1255` (linux-arm64) | `ls ~/.cache/ms-playwright` | 2026-12-01 | decays |
| Real `base_head` `demo` generation time | ~9.3 s | PR #7 `verification.md` | 2026-12-01 | decays |
| The server's default target is `head_2`, which has no landmark sidecar | `machine_config.json` `target_mesh.path = presets/head_2.stl`; `face_sculpt.sliders_enabled` checks `presets/head_2_landmarks.json`, which does not exist | Read the config, `face_sculpt.py:143-156`, `ls presets/` | 2026-12-01 | decays |
| Real `head_2` `demo` generation time | ~11 s (94,435–96,141 frames) | PR #7 `verification.md` | 2026-12-01 | decays |
| The UI never sends a mesh choice | Request body = `sliders`, `preset`, `stock_cfg`; `mesh_path` is unused by the client | Read `static/app.js:887-895`, `selectPreset`, `server.py:90-95, 338-339` | 2026-12-01 | decays |
| No `static/*.js` uses `Math.sin`/`Math.cos` except `wax_sdf_core.js` (1 use) | — | `grep -c` | 2026-12-01 | decays |

## Unverified assumptions

| Assumption | Cost to check |
| :--- | :--- |
| Headless shell 1255 renders the WebGL viewport with SwiftShader here | One launch in task 1.x |
| The correctness rule set reports 0–few violations on the current `static/`, `tests/*.mjs`, `scripts/*.mjs` | First `npx eslint` run |
| Chromium plus the server fit under the runner's 4,608 MiB floor with margin | Peak RSS of the first `--node` run |
| The xp-ui-overhaul Playwright pass ran on a revision without the missed rename | Not worth checking; its record claims playback, which the committed code could not do |

## Superseded claims

| Belief | Why wrong | Replaced by |
| :--- | :--- | :--- |
| "Console errors: 0" in a browser pass means the client is healthy (xp-ui-overhaul verification) | The catch converted the `ReferenceError` into UI text | Client load failures are reported separately and re-thrown |
| End to end over HTTP covers the studio (PR #7 deferral) | It stops at the server; the client load path never ran | The browser smoke test |

## Links out

- `openspec/specs/xp-studio-ui/spec.md`
- `openspec/specs/test-resource-budget/spec.md` (node lane)
- `openspec/changes/archive/2026-11-23-xp-ui-overhaul/verification.md`
- `openspec/changes/decompose-monoliths/` (the follow-up that depends on this change)

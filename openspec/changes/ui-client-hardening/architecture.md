> [!NOTE]
> This document specifies **technical system architecture only** (data flow, storage, APIs, concurrency, state synchronization, and security).
> All visual, aesthetic, and UI design decisions (colors, typography, component styling, responsive layout) must be defined in `design.md`.

## Context

The studio client (`static/app.js`, 1,607 lines, 72 top-level functions) is the only
consumer of the toolpath job API, and no test executes it. A one-identifier rename miss
broke every generation in the browser, and three things hid it:
- static-text lint tests;
- server-only end-to-end checks;
- a `catch` that turned the `ReferenceError` into a job-failure message.

Constraints:
- every test run goes through `scripts/safe-test.sh`, which runs the node lane via
  `npm run test:node` under one lock and memory floor (AGENTS.md);
- the container cannot launch Playwright's sandboxed browser, but Chromium 1255 launches
  with `--no-sandbox`;
- the node lane has no `ulimit -v`, because V8 cannot start under it.

## System Architecture Diagram

```mermaid
flowchart LR
    subgraph lane["scripts/safe-test.sh --node (lock + memory floor)"]
        NPM["npm run test:node"] --> LINT["eslint . (correctness rules)"]
        LINT -->|0 errors| NODE["node --test …"]
        NODE --> UNIT["existing unit / lint tests"]
        NODE --> SMOKE["tests/test_browser_smoke.mjs"]
    end
    SMOKE -->|spawn, ephemeral port| UV["uvicorn server:app (.venv)"]
    SMOKE -->|launch headless_shell 1255<br/>--no-sandbox --enable-unsafe-swiftshader| CR["Chromium"]
    CR -->|GET / , /api/health, /api/presets| UV
    CR -->|run 1: real POST job → poll → /result| UV
    CR -.->|run 2: page.route replays the captured /result<br/>with sliders_enabled inverted| CR
    subgraph client["static/app.js"]
        GEN["sculptAndSimulate"] --> POLL["pollJob"] --> LOAD["loadSimulation (guarded)"]
        LOAD -->|throws| CE["reportClientLoadFailure<br/>CLIENT_ERROR + console.error"] --> RT["re-throw after cleanup"]
        POLL -->|job / network failure| AE["reportJobFailure (API_ERROR)"]
    end
    SMOKE -.observes.-> PE["pageerror + console.error listeners,<br/>#sculpt-hint, #status-text, sliders"]
```

## Goals / Non-Goals

**Goals:**
- Catch undefined identifiers and similar errors statically, in every JS file the
  project ships or runs.
- Execute the real client load path against the real server on every node-lane run.
- Make client load failures loud: their own diagnostic code, a console stack, and a page
  error.

**Non-Goals:**
- Style linting, formatting, or TypeScript.
- Splitting `app.js` into modules (that is `decompose-monoliths`, which builds on this
  change).
- Sending the model selection or custom uploads to the server (research.md, Raised but
  not acted on).
- Screenshot or visual regression testing.

## Technical Decisions

### D1. ESLint 10 flat config, correctness rules only
`eslint.config.js` at the repository root, with three file groups:
- `static/**/*.js`: `sourceType: module`, `globals.browser`;
- `static/wax_worker.js`: `globals.worker`;
- `tests/**/*.mjs` and `scripts/**/*.mjs`: `globals.node`.

Rules at error level:
- `no-undef`, `no-redeclare`, `no-const-assign`, `no-dupe-keys`, `no-unreachable`;
- `no-dupe-args`, `no-func-assign`, `no-import-assign`, `no-self-assign`, `no-unsafe-negation`.

Ignored: `node_modules/`, `static/vendor/` (three.js, if vendored) and `openspec/`.

Bare-module imports (`three`, `three/addons/...`) resolve through the import map at run
time. ESLint's `no-undef` does not resolve imports, so it needs no resolver.

*Alternatives:* `eslint:recommended` in full (unknown style churn; a follow-up);
`tsc --checkJs` (type noise without JSDoc).

### D2. `npm run test:node` = `eslint . && node --test …`
The runner contract (`test-resource-budget` item 5) stays unchanged, and lint failures
fail the node lane. Also add `"lint": "eslint ."` for running it alone.

### D3. Browser smoke test harness (`tests/test_browser_smoke.mjs`)
- **Server.** Spawn `.venv/bin/python -m uvicorn server:app --host 127.0.0.1 --port 0
  --workers 1` with `cwd` = repository root. Parse the bound port from uvicorn's `Uvicorn
  running on http://127.0.0.1:<port>` line, with a 30 s deadline. Never reuse a
  developer's running server.
- **Browser.** Use `playwright-core`'s `chromium.launch({ args: ['--no-sandbox',
  '--enable-unsafe-swiftshader'] })`. Before launching, resolve the executable with
  `chromium.executablePath()` and check it exists. If it's missing, fail with
  `npx playwright-core install chromium-headless-shell`, or skip when
  `SKIP_BROWSER_TESTS=1`.
- **Observation.**
  - Collect `page.on('pageerror')` and `console` messages of type `error` from the first
    navigation.
  - Run 1: the page generates on load (`start()` calls `sculptAndSimulate()`, and clicks
    during a run are ignored by the `state.generating` guard), so register
    `waitForResponse` on `/result` *before* `page.goto('/')` and keep its JSON.
    `#simulate-button` is clicked only for the replay runs, after run 1 has finished.
    Wait for `#sculpt-hint` to match `/^[\d,]+ frames ·/` or equal `error`, 60 s deadline.
  - Assert the DOM against the payload (`trajectory.frame_count`, `sliders_enabled`).
- **Replay (run 2).** `page.route` intercepts `POST /api/sculpt-and-sim/jobs` (returns
  `{job_id: "replay"}`), `GET …/jobs/replay` (`status: done`), `GET …/jobs/replay/result`
  (the captured JSON with `sliders_enabled` inverted) and `DELETE …/jobs/replay`. The
  test then clicks again and asserts the inverted slider state. The captured payload stays
  in memory and is never written to disk.
- **Cleanup.** A `finally` closes the browser and sends SIGTERM to the server, then
  SIGKILL after 5 s. A `process.on('exit')` guard covers aborts. Per-test `timeout:
  120_000`.
- **Status shapes.** The status and result JSON shapes are taken from `server.py`
  (`sculpt_and_sim_job_status`, `_result`), so the replay matches what `pollJob` expects.
  The test asserts the real status response had those keys before replaying them.

*Alternatives:* a mocked first run with a committed fixture (drifts from the server, MBs
in git); `base_head` via `mesh_path` (the UI cannot send it, see Non-Goals).

### D4. Splitting the `catch` in `sculptAndSimulate`
Wrap only `loadSimulation(payload)`. On a throw:
1. `console.error('[carver] loadSimulation failed', error)`.
2. Wrap the error in a module-local `ClientLoadError` (keeping `cause`).
3. The outer `catch` dispatches on `instanceof ClientLoadError`. Client load errors go to
   `reportClientLoadFailure(error.cause)`, which writes the status text and a `CLIENT_ERROR`
   diagnostic. Everything else goes to `reportJobFailure` (`API_ERROR`) as today.
4. The `finally` restores the generating state as today.
5. After the `finally`, re-throw the original error. `sculptAndSimulate` is invoked
   without `await` from the click handler, so the rejection is unhandled and the browser
   raises it as an unhandled rejection, which Playwright sees as `pageerror`.

`acknowledgeJob(job.id)` stays on the success path only (unchanged).

*Alternatives:* `window.reportError(error)` without re-throw. That's cleaner in browsers,
but needs Chromium ≥ 95 semantics and is less familiar. Re-throwing keeps one mechanism.

### D5. Dependency pins
`devDependencies`: `eslint@10.16.0`, `globals@17.15.0`, `playwright-core@1.65.1`, all
exact. `playwright-core` must stay locked to the browser revision cached on the machine.
A bump means installing the matching Chromium first. `package-lock.json` is committed.

## Risks / Trade-offs

- **[The browser test adds ~20–25 s and ~0.5–1 GiB transient memory to the node lane]**
  → It runs under the runner's lock and floor. Measure peak RSS in verification; if it is
  marginal, keep the test but document it.
- **[SwiftShader WebGL may fail in some headless setups]** → The flags are proven in this
  container (xp-ui-overhaul verification). A launch failure fails loudly, never as a skip.
- **[The replay depends on the job-status JSON shape]** → It asserts the shape on the
  real run first, so a server change fails clearly.
- **[ESLint flags existing problems in untouched files]** → They're fixed in this change
  if genuine. Rule-level disables are allowed only with a comment saying why.
- **[`SKIP_BROWSER_TESTS=1` becomes a habit]** → AGENTS.md documents it as being for
  machines without the cached browser only. Verification records that the test ran.

## Migration & Rollback Plan

1. Commit the `app.js` fixes plus the targeted lint test (already in the working tree).
2. Add the dependencies, `eslint.config.js` and the script change. Fix any lint findings.
3. Split the `catch` (D4).
4. Add the browser smoke test and verify it fails on the pre-fix `app.js`.
5. Retire the interim regex `for…of` test.

Rollback is per step. Reverting the `package.json` script line removes lint and the
browser test from the lane without touching application code.

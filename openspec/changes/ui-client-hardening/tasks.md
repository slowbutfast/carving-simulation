## 1. Test Scaffolding (TDD)

- [x] 1.1 Commit the existing working-tree fix of `applySlidersEnabled` (`SLIDER_IDS`, `#sliderNote.hidden`) with its targeted `tests/test_xp_ui_lint.mjs` test (it already fails on the pre-fix file and passes now)
- [x] 1.2 Add `devDependencies` `eslint@10.16.0`, `globals@17.15.0`, `playwright-core@1.65.1` (exact) and commit `package-lock.json`; confirm `chromium.executablePath()` resolves to the cached revision 1255 without downloading
- [x] 1.3 Write `tests/test_browser_smoke.mjs` (server spawn on an ephemeral port, browser launch with `--no-sandbox --enable-unsafe-swiftshader`, `pageerror`/console capture, the real run, the replay with `sliders_enabled` inverted, the malformed-payload client-error case, cleanup on every path, missing-browser failure and `SKIP_BROWSER_TESTS`); confirm the client-error case fails before task 3 (no `CLIENT_ERROR` yet)
- [x] 1.4 Confirm the smoke test fails against the pre-fix `app.js` (the `sliderIds` line reintroduced temporarily) on its load assertions (status `ERROR`, not `Ready`), then restore; after task 3, repeat and confirm it also raises a `pageerror` naming the `ReferenceError`

## 2. Static Lint

- [x] 2.1 Add `eslint.config.js` (flat config: three file groups with browser / worker / node globals; the correctness rules of architecture D1; ignores for `node_modules/`, vendored three.js and `openspec/`)
- [x] 2.2 Set `test:node` to `eslint . && node --experimental-vm-modules --test …` (adding `tests/test_browser_smoke.mjs`) and add `"lint": "eslint ."`
- [x] 2.3 Run the lint on the current sources and fix every genuine finding; any rule disable carries a comment saying why. Record the finding count in verification.md
- [x] 2.4 Confirm the negative check: reintroducing `sliderIds` fails the lane with `no-undef`, then restore
- [x] 2.5 Remove the interim regex `for…of` declaration test from `tests/test_xp_ui_lint.mjs` (ESLint now covers it)

## 3. Client Load Failure Path

- [x] 3.1 In `static/app.js`, wrap only `loadSimulation(payload)`: `console.error('[carver] loadSimulation failed', error)`, then throw a module-local `ClientLoadError` keeping `cause`
- [x] 3.2 Add `reportClientLoadFailure(error)`: status `ERROR`, text `The viewer could not load the toolpath: <message>`, diagnostic `CLIENT_ERROR`; dispatch on `ClientLoadError` in the outer `catch`, keeping `reportJobFailure` (`API_ERROR`) for everything else
- [x] 3.3 Re-throw the original error after the `finally` cleanup; keep `acknowledgeJob` on the success path only
- [x] 3.4 Run `scripts/safe-test.sh --node`: lint clean, smoke test (including the client-error case) and all existing node tests pass

## 4. Documentation

- [x] 4.1 AGENTS.md: the node lane now includes lint and the browser smoke test (needs `npm ci` and the cached Chromium 1255; `SKIP_BROWSER_TESTS=1` is for machines without it only)

## 5. Verification & Empirical Audit

- [x] 5.1 Run `scripts/safe-test.sh --node` and the default Python tier once (`scripts/safe-test.sh`); record pass counts, the node lane's wall time and `peak_rss_mb`, and that no stray `uvicorn`/Chromium remains
- [x] 5.2 Populate verification.md with the Requirement Adherence Matrix (every `xp-studio-ui` ADDED requirement and scenario → evidence), the lint finding count, both negative checks, resolved assumptions and verbatim execution logs

## Why

Every toolpath generation failed in the browser with `sliderIds is not defined`. A rename
in `202c0fb` missed one use, and the **client load path** threw before loading anything.
No test caught it, for three reasons (research.md, Verified facts):

- nothing executes `static/app.js`;
- the `catch` around generation reported the `ReferenceError` as an ordinary job failure,
  so no console or page error appeared;
- recent end-to-end checks stopped at the HTTP boundary.

The same function also hid the "no landmark sidecar" note forever, because it toggled a
CSS class that does not exist.

## What Changes

- **Fix** `applySlidersEnabled()`: iterate `SLIDER_IDS`, and drive `#sliderNote` with its
  `hidden` attribute.
- **Static lint:** ESLint 10 flat config, correctness rules only (`no-undef` and a few
  more). It covers `static/**/*.js`, `tests/**/*.mjs` and `scripts/**/*.mjs`, runs as part
  of `npm run test:node` (and therefore of `scripts/safe-test.sh --node`), and fixes any
  violations it finds.
- **Browser smoke test:**
  - a Node test starts the real server on an ephemeral port and drives the studio in
    headless Chromium (`playwright-core@1.65.1`, the cached revision 1255);
  - it generates the configured default target (`head_2`) and asserts the result loaded
    with no page or console errors;
  - it replays the same real payload with `sliders_enabled` inverted, through route
    interception, so both slider branches run without a second backend generation.
- **Separate client load failures:** errors thrown while loading a finished job's payload
  are reported under a new `CLIENT_ERROR` diagnostic, logged with their stack, and
  re-thrown so they reach the page's error handlers. Job and network failures keep
  `API_ERROR`.
- **Retire** the interim regex `for…of` declaration test in favour of ESLint. Keep the
  targeted `applySlidersEnabled` test.
- **Dependencies:** `devDependencies` gains `eslint`, `globals` and `playwright-core`
  (exact pins). No runtime dependency changes.

## Capabilities

### New Capabilities
- None.

### Modified Capabilities
- `xp-studio-ui`: adds four requirements:
  - client modules pass a static correctness lint;
  - a generated toolpath loads in a headless browser;
  - client load failures are reported apart from job failures;
  - slider availability follows `sliders_enabled`.

## Impact

- **Code:** `static/app.js` (fix and `catch` split), new `eslint.config.js`, `package.json`
  (`devDependencies`, `test:node` script), `package-lock.json`.
- **Tests:** new `tests/test_browser_smoke.mjs`; `tests/test_xp_ui_lint.mjs` keeps the
  targeted test and drops the interim regex test.
- **Test lane:** `scripts/safe-test.sh --node` gains about 20–25 s: one real `head_2`
  generation (~11 s), a browser launch, a replayed load and the lint. A missing Chromium 1255 fails
  the lane with install instructions, unless `SKIP_BROWSER_TESTS=1` is set explicitly.
- **Unblocks:** `decompose-monoliths`, which needs the lint and the browser test as its
  safety net for moving code out of `app.js`.

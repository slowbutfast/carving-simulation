## Automated Tests

All runs go through `scripts/safe-test.sh` (AGENTS.md). The node lane is `--node`.

- `scripts/safe-test.sh --node` runs `npm run test:node`, which is `eslint .` followed by
  `node --test`:
  - **Lint.** ESLint reports 0 errors on `static/**/*.js`, `tests/**/*.mjs` and
    `scripts/**/*.mjs`. **Negative check (verification only):** reintroducing
    `for (const id of sliderIds)` makes the lane fail with `no-undef` at that line.
  - **`tests/test_xp_ui_lint.mjs`.** The targeted test still passes:
    `applySlidersEnabled` iterates `SLIDER_IDS` and sets `#sliderNote.hidden`, and the
    element starts `hidden`. The interim regex `for…of` test is removed.
  - **`tests/test_browser_smoke.mjs`:**
    - The real server starts on an ephemeral port and the real `head_2` `demo` generation
      loads. `#sculpt-hint` frame count equals the payload's `trajectory.frame_count`,
      `#status-text` is `Ready · <N> frames`, and the scrubber and transport are enabled.
    - Sliders are disabled and `#sliderNote` is visible (`sliders_enabled: false`).
    - The replayed payload with `sliders_enabled: true` enables every slider and hides the
      note.
    - There are zero `pageerror` events and zero `console.error` messages across both
      loads.
    - Server and browser exit on pass, on failure and on timeout: no stray `uvicorn` or
      Chromium processes after the lane.
  - **Client-error test** (in the smoke file, using the replay route): a replayed payload
    whose `trajectory` is malformed (columns missing) makes `loadSimulation` throw. The
    test asserts status `ERROR`, the text
    `The viewer could not load the toolpath: …`, a `CLIENT_ERROR` diagnostic, exactly one
    `pageerror`, and `#simulate-button` enabled again.
  - **Regression proof (verification only):** with the pre-fix `app.js` (`git show
    202c0fb:static/app.js` semantics, or the `sliderIds` line reintroduced), the smoke test
    fails on the real run's load assertions: the status is `ERROR`, not `Ready · <N>
    frames`. Without the catch split the `ReferenceError` is swallowed into UI text, so no
    `pageerror` occurs. With the catch split in place (task 3), the same regression also
    raises a `pageerror` naming the `ReferenceError`.
- `scripts/safe-test.sh` (default Python tier, once before the PR): unchanged, passes.
  No Python code changes.

## Manual Verification

- **Real browser, load on startup:**
  - **WHEN** generating through the studio (for example over the cloudflared tunnel) with
    the final code (the page generates on load)
  - **THEN** the toolpath loads, `Ready · <N> frames` shows, and the sliders are disabled
    with the "no landmark sidecar" note visible (`head_2` target)
- **Devtools visibility:**
  - **WHEN** `loadSimulation` is made to throw (temporary local edit)
  - **THEN** devtools shows `[carver] loadSimulation failed` with a stack and an uncaught
    (in promise) error, and the status bar shows the client-error text

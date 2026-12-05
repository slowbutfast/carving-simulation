## Why

Opening the studio immediately starts a full generation of the default model (`static/app.js:73`). On the new face-up default that is a long, CPU-heavy job the owner didn't ask for. It also holds the single-flight generation slot, so any setting changed meanwhile waits on it.

The owner wants the demo model selected by default, with generation starting only when the button is clicked. Today the preset dropdown doesn't even reach the request, so "selected" has no effect on what gets generated (research.md, Verified facts).

## What Changes

- **No auto-start.** `start()` no longer calls `sculptAndSimulate()`, so nothing is requested on load.
- **Idle state on load:**
  - `#status-state` shows `READY`, and `#status-text` reads `Select a model and click SCULPT & SIMULATE`
  - `#sculpt-hint` reads `no toolpath yet`
  - transport controls stay disabled
  - `#simulate-button` is enabled
- **Explicit triggers only.** Generation starts only from `#simulate-button` or the `Sculpt & Simulate` menu item. Pressing Play with no toolpath loaded no longer starts a generation.
- **The preset select drives the target.**
  - The job request sends `mesh_path: "<selected id>.stl"`.
  - The select defaults to the preset that `/api/presets` marks `default: true`, falling back to the first entry.
  - Changing the selection after a run does not regenerate; it waits for the next click.
- **Browser smoke test.** It asserts that no job request happens before the click, then clicks `#simulate-button` and runs the existing assertions on the configured default target.

## Capabilities

### New Capabilities
- None.

### Modified Capabilities
- `xp-studio-ui`:
  - adds idle start and explicit-only generation
  - the preset selection now drives the generated target
  - the headless-browser smoke requirement switches from "waits for the load-time generation" to "clicks generate"

## Impact

- **Client:** `static/app.js`, `static/studio/transport.js`, `static/studio/simulation.js`, `static/studio/api.js`.
- **Tests:** `tests/test_browser_smoke.mjs`, `tests/test_studio_modules.mjs`.
- **Server and API:** no changes (`mesh_path` already exists).
- **Goldens:** unaffected.
- **Order:** independent of the other three changes, so it can land first. With `fixed-wrist-3dof` in place, the preselected preset is `demo_head`; before that it is whichever preset the server marks, otherwise the first entry.

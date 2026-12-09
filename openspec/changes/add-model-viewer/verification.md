## Executive Summary & Environment

- **Status**: NOT YET VERIFIED. Planning artifacts only; no implementation exists. Sections below are filled during tasks.md group 7.
- **Date**: 2026-12-09 (planning)
- **Environment**: Linux aarch64 sandbox; Node and `.venv/bin/python` from the repository; `scripts/safe-test.sh` as the only runner.

## Requirement Adherence Audit Matrix

Every scenario in `specs/` is listed with its planned verifier (tests.md). Status stays PENDING until the test exists and passes.

| Capability | Requirement & Scenario | Verification Method / Test File | Status |
| :--- | :--- | :--- | :--- |
| `model-viewer-page` | The viewer is a static page / The page is served | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-page` | The viewer is a static page / The server is unchanged | `git diff main -- server.py`; `tests/test_module_structure.py` | PENDING |
| `model-viewer-page` | Model list from the presets API / Default model | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-page` | Model list from the presets API / Deep link | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-page` | Model list from the presets API / Unknown deep link | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-page` | Model list from the presets API / Initial selection rule | `tests/test_viewer_core.mjs` | PENDING |
| `model-viewer-page` | Machine frame / Forehead appears above the chin | `tests/test_viewer_core.mjs` | PENDING |
| `model-viewer-page` | Machine frame / Distance scales with the model | `tests/test_viewer_core.mjs` | PENDING |
| `model-viewer-page` | Machine frame / Degenerate box | `tests/test_viewer_core.mjs` | PENDING |
| `model-viewer-page` | Machine frame / The model is not moved | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-page` | Cycling keeps direction / Direction is preserved across models | `tests/test_viewer_core.mjs` | PENDING |
| `model-viewer-page` | Cycling keeps direction / Reset | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-page` | Lighting / Light cycles | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-page` | Lighting / Azimuth maths | `tests/test_viewer_core.mjs` | PENDING |
| `model-viewer-page` | Orbit controls / Arrow keys do not move the camera | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-page` | Orbit controls / Drag orbits | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-page` | Keyboard cycling / Arrow keys cycle | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-page` | Keyboard cycling / Focused dropdown is left alone | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-page` | Keyboard cycling / Modified keys are ignored | `tests/test_viewer_core.mjs` | PENDING |
| `model-viewer-page` | Keyboard cycling / Key map | `tests/test_viewer_core.mjs` | PENDING |
| `model-viewer-page` | Wrapping and index arithmetic / Wrap | `tests/test_viewer_core.mjs` | PENDING |
| `model-viewer-page` | Latest request wins / Rapid presses end on the right model | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-page` | Latest request wins / LRU eviction disposes | `tests/test_viewer_core.mjs` | PENDING |
| `model-viewer-page` | Latest request wins / Recently used entries survive | `tests/test_viewer_core.mjs` | PENDING |
| `model-viewer-page` | Says what it shows / Status text | `tests/test_viewer_core.mjs` | PENDING |
| `model-viewer-page` | Says what it shows / The note is present | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-page` | Errors leave the page usable / Presets API down | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-page` | Errors leave the page usable / Empty list | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-page` | Errors leave the page usable / One bad model | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-page` | Touch and keyboard at phone width / Buttons cycle | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-page` | Touch and keyboard at phone width / Phone width | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-page` | Touch and keyboard at phone width / Touch orbit on a phone | Owner, tasks.md 6.3 (manual) | PENDING (owner) |
| `model-viewer-page` | Read-only, emoji-free, lint-clean / No writes | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-page` | Read-only, emoji-free, lint-clean / Emoji guard and lint | `tests/test_xp_ui_lint.mjs`; `npm run test:node` lint | PENDING |
| `model-viewer-navigation` | File menu links to the viewer / The item exists and opens a new tab | `tests/test_xp_ui_lint.mjs` | PENDING |
| `model-viewer-navigation` | File menu links to the viewer / Opening it keeps a running job alive | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-navigation` | File menu links to the viewer / The item survives a preset reload | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-navigation` | File menu links to the viewer / Menu dismissal still works | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-navigation` | The viewer links back to the studio / Back link | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-navigation` | Cycling order follows the presets API / Scans follow bundled presets | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-navigation` | Cycling order follows the presets API / A new scan appears after reload | `tests/test_viewer_page.mjs` | PENDING |
| `model-viewer-navigation` | Cycling order follows the presets API / No polling | `tests/test_viewer_page.mjs` | PENDING |
| `xp-studio-ui` | Emoji-free XP shell, menu bar / Window chrome, menus, mobile tabs, emoji-free guard | `tests/test_xp_ui_lint.mjs`; `tests/test_browser_smoke.mjs` | PENDING |
| `xp-studio-ui` | Emoji-free XP shell, menu bar / The File menu offers the viewer | `tests/test_viewer_page.mjs` | PENDING |

## Resolved Assumptions & Empirical Proof

To be filled. Carried over from research.md, Unverified assumptions:

| Assumption from research.md | How Verified in Code/Tests | Result / Value | Volatility |
| :--- | :--- | :--- | :--- |
| Which bundled presets are face-up | Owner look, tasks.md 6.1 | PENDING | decays |
| Default camera pose reads well for scans | Owner look, tasks.md 6.2 | PENDING | decays |
| Headless Chromium renders the viewer | `tests/test_viewer_page.mjs` | PENDING | decays |
| Arrow keys do not double-fire on a focused select | `tests/test_viewer_page.mjs` | PENDING | stable |
| Phone Safari handles touch orbit | Owner, tasks.md 6.3 | PENDING | decays |

## Nomenclature & Code Symbol Audit

To be filled after implementation. Terms to audit: Viewer (`static/viewer.html`, `viewer.js`, `viewer_core.js`), Raw solid versus Placed target (note text in `#viewer-note`), Machine frame (`camera.up = (0,0,1)`), Preset (ids from `/api/presets`).

## Landed Tech Footprint & Patterns

To be filled. Expected: `OrbitControls` and `STLLoader` from the `/vendor` import map in `static/viewer.js`; LRU cache in `static/viewer_core.js`.

## Invalidated Hypotheses & Mid-Build Adjustments

None yet.

## Implementation-Discovered Deferrals

None yet. Known deferrals from planning: placed-target preview, iOS "open in viewer" button, polling for new scans.

## Empirical Execution Logs & Evidence

None yet.

## Quick Re-Verification (60-Second Audit)

To be filled after implementation. Expected shape:

```bash
scripts/safe-test.sh --node
```

## Source material

**2026-12-04, owner:**

> "Can you make it so that the demo object in toolpath doesn't generate automatically, but rather that it's default selected and when you first open the app or website, it generates once you click on the generate toolpath button?"

"The generate toolpath button" is the existing `#simulate-button`, labelled `SCULPT & SIMULATE` (`static/index.html:158`).

### Raised but not acted on

- **Renaming the button to "Generate Toolpath".** The owner's wording describes its function; it wasn't a rename request. The label stays.
- **Uploaded custom files driving generation.** `model_panel.js:76` stores `state.customFile`, but the request never sends it. That's a separate gap (uploads would need a server endpoint), so it is out of scope here.

## Glossary

| Term | Means | Does NOT mean |
| :--- | :--- | :--- |
| Idle start | After load, the studio has made no generation request and shows the selected preset and the prompt to generate. | A blank or broken viewport. The scene, rig and controls are live. |
| User-initiated generation | A job started by `#simulate-button`, or the equivalent `Sculpt & Simulate` menu item. | Pressing Play with no toolpath loaded. That no longer generates. |
| Selected preset | The `#preset-select` value. It is sent as `mesh_path: "<id>.stl"` and defaults to the preset the server marks `default: true`. | A local file upload. |

## External research

None.

## Candidate tech

| Option | Decision | Reason | Date |
| :--- | :--- | :--- | :--- |
| Remove the `sculptAndSimulate()` call from `start()` | Adopted | It's the single auto-start site (`static/app.js:73`). | 2026-12-04 |
| Keep Play-with-no-toolpath generating (`transport.js:51`) | Rejected | It's a second implicit trigger; the owner wants generation only on the button. Play stays disabled until a toolpath loads (it already starts `disabled` in `index.html:206`). | 2026-12-04 |
| Send `mesh_path` from the preset select | Adopted | Otherwise the default selection is cosmetic. `server._resolve_preset_mesh` already validates `mesh_path` inside `presets/`. | 2026-12-04 |

## Patterns adopted

- Explicit job start through the existing `sculptAndSimulate` / job-polling flow. Nothing new.

## Verified facts

| Claim | Value | How verified | Date | Volatility |
| :--- | :--- | :--- | :--- | :--- |
| The studio auto-generates on load | `start()` ends with `sculptAndSimulate()` | `static/app.js:63-74` | 2026-12-04 | stable |
| Play generates when nothing is loaded | `play()`: `if (!state.frames) { if (!state.generating) hooks.sculptAndSimulate(); }` | `static/studio/transport.js:49-52` | 2026-12-04 | stable |
| The preset select doesn't reach the request | The job body is `{sliders, preset, stock_cfg}`, with no `mesh_path` | `static/studio/simulation.js:96-103` | 2026-12-04 | stable |
| The server accepts and validates `mesh_path` | `_resolve_preset_mesh` returns 422 outside `presets/` | `server.py:127-158`, `face-sculpt-sim` spec | 2026-12-04 | stable |
| The browser smoke depends on auto-start | The spec waits for "the generation the page starts on load" | `openspec/specs/xp-studio-ui/spec.md:52-89` | 2026-12-04 | stable |
| The preset list defaults to the first alphabetical entry today | `loadPresets` sets `state.presets[0].id` | `static/studio/api.js:98` | 2026-12-04 | stable (changed by `fixed-wrist-3dof` 5.2) |

## Unverified assumptions

- **Nothing else depends on a toolpath existing at load** (status cells, the wax worker init). Checked by the browser smoke and by the module tests asserting the idle state.

## Superseded claims

None.

## Links out

- `openspec/changes/fixed-wrist-3dof/` (the default preset marking, `/api/presets` `default: true`). This change consumes it when present and falls back to the first entry otherwise.

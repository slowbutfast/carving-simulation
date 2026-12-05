# Patches: generate-on-demand

### [PATCH-01] Presets API marks the configured target as default
- **Date**: 2026-12-05 13:17:02 UTC
- **Feedback Source**: Code Review (PR #13, `openspec-pr-review`)
- **Feedback Summary**:
  - **Overview**: `generate-on-demand` made the client select `default: true ?? presets[0]` and always send `mesh_path`. The server-side `default: true` marking was assigned to `fixed-wrist-3dof` (task 5.2), and that change is BLOCKED and uncommitted. On the PR #13 head, `/api/presets` returns `base_head`, `demo_head`, `head_2` (sorted) with no default, so the first click generates **base_head**. Before this batch, a request with no `mesh_path` generated the configured `target_mesh.path`, which is `presets/head_2.stl`.
  - **Itemized breakdown**:
    1. **Regression (Important):** the default generated target silently changes from head_2 to base_head. `sliders_enabled` also flips to true, because base_head has a landmark sidecar.
    2. **Test gap (Important):** `tests/test_browser_smoke.mjs` accepts "default or first entry", so it passes when no entry is marked. No Python test asserts that the presets API carries a default.
    3. **Spec ownership (Minor):** the server half of the contract lives in `fixed-wrist-3dof/specs/xp-studio-ui` as an ADDED requirement. Once it lands here, that delta has to become MODIFIED, which changes the scenario to `demo_head`.
  - **Category / Severity**: Regression, Important.
  - **Suspected targets**: `server.py` `presets()` (L174-203); `tests/test_server_ui.py`; `tests/test_browser_smoke.mjs` (L284-289); `openspec/changes/generate-on-demand/specs/xp-studio-ui/spec.md`; `openspec/specs/xp-studio-ui/spec.md`; `openspec/changes/fixed-wrist-3dof/specs/xp-studio-ui/spec.md`.
- **Reported Issue / Raw Trace**:
  ```
  static/studio/api.js:103, server.py:/api/presets: the default generated target silently
  changes from head_2 to base_head. loadPresets picks presets.find(p => p.default) ?? presets[0],
  but the server-side default: true marking was assigned to change 4 (task 5.2), which is
  blocked. On this PR /api/presets returns base_head, demo_head, head_2 (sorted) with no
  default flag, so the select lands on base_head and the first click carves base_head. Before
  this PR, a request without mesh_path used target_mesh.path = presets/head_2.stl. The browser
  smoke test doesn't catch it: it asserts "default or first" against the live list.
  ```
  `verification.md` (Invalidated Hypotheses) already records this as a known transient: "Until `fixed-wrist-3dof` marks `demo_head` default, the selection is the first entry (`base_head`)." With change 4 blocked, that transient state would ship.
- **Root Cause**: The client half and the server half of the default-target contract were split across two changes. The server half was put in the last change of the batch, so landing changes 1–3 without change 4 leaves the client falling back to alphabetical order.
- **Target Files**: `server.py`, `tests/test_server_ui.py`, `tests/test_browser_smoke.mjs`, `openspec/changes/generate-on-demand/specs/xp-studio-ui/spec.md`, `openspec/specs/xp-studio-ui/spec.md`, `openspec/changes/fixed-wrist-3dof/specs/xp-studio-ui/spec.md`, `openspec/changes/generate-on-demand/{tasks,verification,patch}.md`
- **Resolution Strategy**: Mark the entry whose stem matches the stem of the configured `target_mesh.path` with `default: true`, and give every other entry `default: false`. It is config-driven, so it marks head_2 today and demo_head automatically once change 4 flips the config, with no extra code in change 4. Add a Python test. Make the smoke test require exactly one marked entry. Move the requirement into this change's delta and into the synced main spec, and turn change 4's delta into MODIFIED.
- **Status**: RESOLVED
- **Commit**: `720c9cc`

### [PATCH-02] The static base_head fallback still leaks the wrong default target
- **Date**: 2026-12-05 14:03:49 UTC
- **Feedback Source**: Code Review (PR #13, second `openspec-pr-review` round)
- **Feedback Summary**:
  - **Overview**: PATCH-01 made `/api/presets` mark `head_2` (the configured target) as the default. But `#preset-select` still ships with a hard-coded `<option value="base_head" selected>`, and `loadPresets`'s failure path re-inserts the same option. Any generation that reads the select before the presets API has filled it, or after the API fails, sends `mesh_path: "base_head.stl"`. That is the head_2 → base_head regression PATCH-01 fixed, still reachable through two narrower paths.
  - **Itemized breakdown**:
    1. **Gate bypass (Important):** `loadPresets` disables only `#simulate-button` while `/api/presets` is in flight. The `Sculpt & Simulate` menu item (`static/studio/shell.js` L192-195) calls `hooks.sculptAndSimulate()` directly, so a menu click in that window generates base_head.
    2. **Failure fallback (Important):** on a failed `/api/presets`, `loadPresets` (`static/studio/api.js` L108-110) writes `<option value="base_head">Base Head</option>`. The comment in `sculptAndSimulate` (`static/studio/simulation.js` L136-138) says an empty select omits `mesh_path`, but the select is never empty, so we send `base_head.stl` instead of letting the server use `target_mesh.path`. `sliders_enabled` also flips to true, because base_head has a landmark sidecar.
    3. **Test asserting the defect (Minor):** `tests/test_studio_modules.mjs` "the simulate button is enabled when the presets API fails" (L658-684) asserts `value="base_head"` stays in the select, which pins the wrong behaviour.
    4. **Spec gap (Minor):** "Preset selection drives the generated target" says every request SHALL include `mesh_path`, and says nothing about the failure path or about triggers other than the button during the presets round trip.
  - **Category / Severity**: Regression and spec mismatch, Important.
  - **Suspected targets & blast radius**: `static/index.html` L76, `static/studio/api.js` L86-118, `static/studio/simulation.js` L118-145, `static/studio/context.js` (state, L95-110), `tests/test_studio_modules.mjs` L630-725, the change's `xp-studio-ui` delta and the synced `openspec/specs/xp-studio-ui/spec.md`. Client only; there is no Python change and no golden impact.
- **Reported Issue / Raw Trace**:
  ```
  static/index.html:76 and static/studio/simulation.js:136-145: the hard-coded base_head option
  still leaks the wrong default. (1) The Sculpt & Simulate menu item gets around the gate:
  loadPresets disables #simulate-button during /api/presets, but menu-sculpt (shell.js:192-195)
  calls hooks.sculptAndSimulate() directly, so a menu click in that window sends
  mesh_path: "base_head.stl". (2) When the presets API fails, the comment in sculptAndSimulate is
  wrong: the catch in loadPresets never clears the select, the static option is still selected,
  so we send base_head.stl instead of letting the server use target_mesh.path.
  Fix: value="" fallback option, gate inside sculptAndSimulate, two module tests.
  ```
- **Root Cause**: The "presets have settled" condition was put on one trigger (the button's `disabled` flag), not on the function every trigger calls. And the static fallback option has a real preset id, not "no choice", so "the API never answered" can't be told apart from "the user picked base_head".
- **Target Files**: `static/index.html`, `static/studio/context.js`, `static/studio/api.js`, `static/studio/simulation.js`, `tests/test_studio_modules.mjs`, `openspec/changes/generate-on-demand/specs/xp-studio-ui/spec.md`, `openspec/specs/xp-studio-ui/spec.md`, `openspec/changes/generate-on-demand/{tasks,verification,patch}.md`
- **Resolution Strategy**:
  1. Make the fallback option mean "server default". In `static/index.html` and in the `loadPresets` catch, the option becomes `<option value="" selected>Configured default</option>`. The existing `if (selectedPreset)` branch then omits `mesh_path`, and the server uses `target_mesh.path`.
  2. Move the gate into `sculptAndSimulate`. Add `presetsReady: true` to `state` in `context.js`. `loadPresets` sets it to `false` before the fetch and to `true` in its `finally`, next to the button. `sculptAndSimulate` returns early, sending no request and leaving the status untouched, when `!state.presetsReady`. It defaults to `true` so harnesses that never call `loadPresets` keep working. `start()` calls `loadPresets()` synchronously, so no event can fire before the flag drops.
  3. Fix the comment in `simulation.js` to describe the empty-value fallback option.
  4. Tests: a menu or direct `sculptAndSimulate()` call while `loadPresets` is pending sends no request; after the API fails, the select holds exactly one option with `value=""` and the request omits `mesh_path`. Update the L658-684 assertion, which pins the defect.
  5. Spec: amend "Preset selection drives the generated target" (delta and synced main spec) with the settle gate for every trigger and the failure fallback, plus two scenarios. `openspec validate --strict generate-on-demand`.
- **Status**: RESOLVED
- **Commit**: `a2e8ac7`

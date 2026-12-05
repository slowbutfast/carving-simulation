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

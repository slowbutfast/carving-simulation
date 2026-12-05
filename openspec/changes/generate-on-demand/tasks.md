## 1. Test Scaffolding (TDD)

- [x] 1.1 Write failing tests in `tests/test_studio_modules.mjs` for "Generation starts only on user request" (idle state, Play does not generate, button gating until presets settle)
- [x] 1.2 Write failing tests in `tests/test_studio_modules.mjs` for "Preset selection drives the generated target" (default selection, `mesh_path` in the body, no request on select change)
- [x] 1.3 Update `tests/test_browser_smoke.mjs` per the modified "A generated toolpath loads in a headless browser" requirement (idle assertion, click, second-click replay); confirm it fails before 2.1

## 2. Client

- [x] 2.1 Remove `sculptAndSimulate()` from `start()` in `static/app.js`; add and call `showIdleState()` in `static/studio/status.js`
- [x] 2.2 Make `transport.play()` a no-op without frames
- [x] 2.3 `api.loadPresets`: select `default: true` (or the first entry); keep `#simulate-button` disabled until presets settle
- [x] 2.4 `simulation.sculptAndSimulate`: send `mesh_path` from `#preset-select`, omitting it when empty

## 3. Verification & Empirical Audit

- [x] 3.1 Run `scripts/safe-test.sh --node` and `scripts/safe-test.sh` (default tier, `peak_rss_mb ≤ 1536`, `wall_s ≤ 600`)
- [x] 3.2 Do the manual verification in tests.md
- [x] 3.3 Populate verification.md with the Requirement Adherence Matrix, resolved assumptions, and verbatim execution logs

## Patch 01: Presets API marks the configured target as default

- [x] P01.1 Add a failing `tests/test_server_ui.py` test (exactly one `default: true` entry, and it is the stem of the configured `target_mesh.path`: `head_2` under the default config; a patched `load_config` pointing at `presets/base_head.stl` moves the flag; `target_mesh.path: null` marks none). Tighten `tests/test_browser_smoke.mjs` to require exactly one marked entry. Confirm both fail.
- [x] P01.2 Apply the minimal fix in `server.py` `presets()` (L174-203)
- [x] P01.3 Add the requirement to this change's `xp-studio-ui` delta and the synced `openspec/specs/xp-studio-ui/spec.md`; change `fixed-wrist-3dof`'s delta to MODIFIED (the demo_head scenario); `openspec validate --strict` both changes
- [x] P01.4 Verify the reproduction tests pass, run the full regression suite, update verification.md, and mark PATCH-01 resolved in patch.md

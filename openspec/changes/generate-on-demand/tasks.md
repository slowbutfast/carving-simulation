## 1. Test Scaffolding (TDD)

- [ ] 1.1 Write failing tests in `tests/test_studio_modules.mjs` for "Generation starts only on user request" (idle state, Play does not generate, button gating until presets settle)
- [ ] 1.2 Write failing tests in `tests/test_studio_modules.mjs` for "Preset selection drives the generated target" (default selection, `mesh_path` in the body, no request on select change)
- [ ] 1.3 Update `tests/test_browser_smoke.mjs` per the modified "A generated toolpath loads in a headless browser" requirement (idle assertion, click, second-click replay); confirm it fails before 2.1

## 2. Client

- [ ] 2.1 Remove `sculptAndSimulate()` from `start()` in `static/app.js`; add and call `showIdleState()` in `static/studio/status.js`
- [ ] 2.2 Make `transport.play()` a no-op without frames
- [ ] 2.3 `api.loadPresets`: select `default: true` (or the first entry); keep `#simulate-button` disabled until presets settle
- [ ] 2.4 `simulation.sculptAndSimulate`: send `mesh_path` from `#preset-select`, omitting it when empty

## 3. Verification & Empirical Audit

- [ ] 3.1 Run `scripts/safe-test.sh --node` and `scripts/safe-test.sh` (default tier, `peak_rss_mb ≤ 1536`, `wall_s ≤ 600`)
- [ ] 3.2 Do the manual verification in tests.md
- [ ] 3.3 Populate verification.md with the Requirement Adherence Matrix, resolved assumptions, and verbatim execution logs

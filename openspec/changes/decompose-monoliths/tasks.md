## 1. Test Scaffolding (TDD)

Prerequisite: `ui-client-hardening` is merged (ESLint `no-undef` and the browser smoke test are in the node lane).

- [x] 1.1 Record the pre-change base SHA, test counts per tier and the three golden digests in verification.md
- [x] 1.2 Generate the `toolpath_sim` and `kinematics` name inventories (every name imported by `server.py`, `scripts/`, `tests/` and the `tests/_*.py` tools) into `tests/fixtures/facade_inventory.json`
- [x] 1.3 Write `scripts/check_moves.py` (AST comparison by qualified name against `--base`; allowed differences: module-qualified names and the D3 `view.` rewrites)
- [x] 1.4 Write `tests/test_module_structure.py` (facade inventory and no definitions, isolated imports, size budget with exemptions, patching rule, server placement); it fails today on size and facade
- [x] 1.5 Write `tests/test_studio_modules.mjs` (acyclic relative-import graph over `static/app.js` + `static/studio/*.js`, `decode.js` and `jobs.js` unit tests); it fails today because `static/studio/` is missing

## 2. Phase 1: toolpath package

- [x] 2.1 Create `toolpath/` with the D1 modules, moving definitions verbatim in dependency order (errors/progress/results → collision_log → joints → resample/sections/placement → gouges/roughing/finishing → pipeline)
- [x] 2.2 Reduce `toolpath_sim.py` to the facade (D2) with `__all__` from the inventory
- [x] 2.3 Run `check_moves.py`, the default tier and the heavy tier: AST report clean, all three goldens match

## 3. Phase 2: test split

- [x] 3.1 Split `tests/test_carver_sim.py` per D6, moving shared preamble helpers to `tests/_fixtures.py`; keep class names
- [x] 3.2 Move the three tunable patches to their defining modules (`toolpath.gouges`, `toolpath.resample`) — landed with phase 1 so that commit is green (a facade patch became a silent no-op)
- [x] 3.3 Update `TestTiers` imports and AGENTS.md's targeted-run example (`tests/test_carver_sim.py` → a new area file)
- [x] 3.4 Run the default and heavy tiers: identical test counts, all pass, goldens match

## 4. Phase 3: studio client

- [x] 4.1 Create `static/studio/context.js` (`state`, `dom`, constants, `view`, `hooks`) and rewrite `let renderer/scene/camera/controls/rig/wax` uses to `view.*` (the only non-import edit)
- [x] 4.2 Move the D3 sections into `scene`, `decode`, `api`, `model_panel`, `jobs`, `simulation`, `transport`, `status` and `shell`; register upward callbacks in `app.js`
- [x] 4.3 Widen the emoji, zero-trig and `+Y`-up guards in `tests/test_xp_ui_lint.mjs` to every studio module
- [x] 4.4 Run `scripts/safe-test.sh --node`: ESLint clean, browser smoke test, studio module tests and all UI lint tests pass

## 5. Phase 4: kinematics and server helpers

- [x] 5.1 Move config loading and validation to `machine_config.py` and diagnostics to `diagnostics.py`; `kinematics` re-exports them
- [x] 5.2 Move the request models, encoding and collision-report helpers to `server_support/`; keep the guard, job store, worker and endpoints in `server.py`
- [x] 5.3 Run `check_moves.py`, the default tier and the heavy tier: clean, goldens match

## 6. Phase 5: guards

- [ ] 6.1 Run `tests/test_module_structure.py` and `tests/test_studio_modules.mjs` on the final tree (they pass now); confirm each guard's negative case (over-budget file, facade patch, injected cycle) fails as specified

## 7. Verification & Empirical Audit

- [ ] 7.1 Run the default tier, `--node` and the heavy tier once on the final code; record test counts (equal to the base plus the new structure tests), goldens, `peak_rss_mb` and `wall_s`
- [ ] 7.2 Populate verification.md: the Requirement Adherence Matrix (`module-structure`), the per-phase `check_moves.py` reports, a line-count table before and after, resolved assumptions and verbatim execution logs

# OpenCode Orchestration Handoff: OpenSpec Change 'decompose-monoliths'

You are the orchestration agent for OpenSpec change 'decompose-monoliths' running in OpenCode.
Your primary directive is to execute this change using the **`openspec-apply-sub`** skill, which delegates task implementation to the `spec-coder-sub` subagent.

Run it **in a dedicated worktree** (`/home/node/global-sandbox/projects/carving-simulation-wt/decompose-monoliths`, branch `feat/decompose-monoliths`).

## 0. HARD PREREQUISITE: `ui-client-hardening` must be merged first
`tasks.md` states it: ESLint `no-undef` and `tests/test_browser_smoke.mjs` are this change's client-side safety net, and phase 3 cannot be verified without them.
Before any task:
1. `git fetch origin` and check `origin/main` contains the `ui-client-hardening` merge (`eslint.config.js`, `tests/test_browser_smoke.mjs` exist; `package.json` has `eslint`).
2. If it is merged: `git rebase origin/main` (the branch holds only the planning commit; resolve nothing else).
3. If it is NOT merged: **HALT** and tell the user. Do not stack this branch on the unmerged PR and do not reimplement the lint or the smoke test here.
4. Record the pre-change base SHA (`git rev-parse HEAD` after the rebase, before task 1) for `check_moves.py --base` and verification.md.

## 1. Orchestration Directive
- **Change Name**: decompose-monoliths
- **Target Skill**: `openspec-apply-sub` (or `/opsx:apply-sub decompose-monoliths`)
- **Architecture Paradigm**: Vertical Slice Architecture (VSA) and **move-only**. Layered, acyclic dependencies (diagram in `architecture.md`); shared helpers move down, never up. No behaviour changes, bug fixes, public renames or performance work.
- **Phasing**: five phases, **one commit per phase**, each independently revertible. Run the verification for a phase before starting the next.

## 2. Target Context Map
| File Path (relative to repo root) | Target Lines | Modification Summary |
|---|---|---|
| `toolpath/__init__.py` | [NEW] | stays empty (not a second facade) |
| `toolpath/{errors,progress,results,collision_log,joints,resample,sections,placement,gouges,roughing,finishing,pipeline}.py` | [NEW] | definitions moved **verbatim** from `toolpath_sim.py` per architecture D1 (dependency order: errors/progress/results → collision_log → joints → resample/sections/placement → gouges/roughing/finishing → pipeline) |
| `toolpath_sim.py` | whole file (2,759 lines) | becomes a facade: docstring, explicit `from toolpath.x import …`, `__all__` from the inventory; defines nothing |
| `tests/fixtures/facade_inventory.json` | [NEW] | every name imported from `toolpath_sim`/`kinematics` by `server.py`, `scripts/`, `tests/`, `tests/_*.py` |
| `scripts/check_moves.py` | [NEW] | AST comparison by qualified name vs `--base`; allowed diffs: module-qualified names and the D3 `view.` rewrites |
| `tests/test_module_structure.py` | [NEW] | facade inventory + no definitions, isolated `python -I` imports, size budget (≤700 source / ≤900 test, `static/wax_sdf_core.js` exempt with reason), patching rule, server placement |
| `tests/test_studio_modules.mjs` | [NEW] | acyclic relative-import graph over `static/app.js` + `static/studio/*.js`; `decode.js` and `jobs.js` unit tests |
| `tests/test_carver_sim.py` (3,066 lines) | whole file | split per D6 into `test_kinematics`, `test_face_sculpt`, `test_toolpath_pipeline`, `test_head2`, `test_collision_log`, `test_resample`, `test_gouges`, `test_finishing`, `test_server_api`, `test_tiers`; class names unchanged; shared preamble → `tests/_fixtures.py` |
| `tests/_fixtures.py` | [NEW] | shared helpers from the old preamble |
| tests that patch tunables | 3 known patches | patch on the defining module (`toolpath.gouges`, `toolpath.resample`), never the facade |
| `AGENTS.md` | targeted-run example | `tests/test_carver_sim.py` → a new area file |
| `static/studio/{context,scene,decode,api,model_panel,jobs,simulation,transport,status,shell}.js` | [NEW] | moved from `static/app.js` per D3 line ranges (scene 190–358, decode 359–413, api 414–525, model_panel 526–616, jobs 626–866, transport 1024–1142, status 1143–1349, shell 1350–1581); `context.js` holds `state`, `dom`, constants, `view`, `hooks` |
| `static/app.js` | whole file | small entry: imports, `hooks` registration, `start()`, WebGL-error fallback; **only non-import edit**: `let renderer/scene/camera/controls/rig/wax` uses → `view.*` |
| `tests/test_xp_ui_lint.mjs` | emoji / zero-trig / `+Y`-up guards | iterate `static/app.js` and every `static/studio/*.js` |
| `machine_config.py` | [NEW] | `ConfigError`, `_read_json`, `_merge_limits`, `merge_geometry`, `validate_config`, `load_config` |
| `diagnostics.py` | [NEW] | `Diagnostic`, `DiagnosticCollector` |
| `kinematics.py` | config + diagnostics sections | re-exports the moved names; keeps FK/IK, timing, `build_trajectory`; `tool_model.load_config`'s lazy `import kinematics` unchanged |
| `server_support/{models,encoding,collision_report}.py` | [NEW] | request models; `_column`, `_encode_trajectory`, `_encode_mesh`; `_collision_log_target`, `_collision_report`, `_write_collision_log` |
| `server.py` | helper sections | keeps the app, endpoints, `_GEN_SEMAPHORE`, job store, worker, guard |
| `openspec/changes/decompose-monoliths/verification.md` | [NEW] | see section 7 |

## 3. Technical & Architectural Boundaries
- **In-scope**: architecture D1–D8 and the five-phase plan in `architecture.md`. Facades keep every import path (`toolpath_sim`, `kinematics`, `server:app`), the `/app.js` URL, the HTTP API and byte-identical outputs.
- **Hard exclusions / No-Go**:
  - Do NOT modify `.env`, `.env.*`, or credential files.
  - Do NOT introduce dependencies.
  - Do NOT edit logic in any moved definition. If a move needs more than imports, qualified names or the `view.` rewrite, stop and report; the AST check must not need a new allowed difference.
  - Do NOT touch `static/wax_sdf_core.js` or `scripts/extract_machine.py` (out of scope).
  - Do NOT drop or rename a test; counts must stay identical (plus only the new structure tests).
  - Do NOT patch a facade attribute in tests.
  - Do NOT update the golden digests. A digest mismatch means the move changed behaviour: fix the move, never the golden. (Goldens are aarch64-specific, see `tests/_golden.py`.)
  - Do NOT run tests any way except `scripts/safe-test.sh` (no raw `unittest`, no `npm run test:node`, no background/nohup runs).
  - Do NOT touch the user's running uvicorn on port 8000 or the cloudflared tunnel.

## 4. Visual & UI Design Specifications & Vision Verification
- **Status: Non-visual / Backend change.** No user-facing components, layout, or styling affected. Do NOT generate UI components or CSS rules. (Phase 3 moves client code without changing behaviour; the studio sanity check in `tests.md` stays a manual maintainer item.)

## 5. Test Scaffolding & Verification Commands
- **Python, targeted (during tasks)**: `scripts/safe-test.sh tests/test_module_structure.py`, `scripts/safe-test.sh tests/test_resample.py` (the file you touched).
- **Default tier (end of every phase)**: `scripts/safe-test.sh` (must stay `peak_rss_mb <= 1536`, `wall_s <= 600`).
- **Node lane**: `scripts/safe-test.sh --node` (ESLint, smoke test, studio module tests, UI lint).
- **Heavy tier (end of phases 1, 2, 4 and once at 7.1)**: the AGENTS.md command (`RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=8388608 SAFE_TEST_MIN_AVAIL_MB=9216 SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh`) is refused in this container (about 8.1 GiB available vs the 9,216 MiB floor). Use `RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=6291456 scripts/safe-test.sh` as the previous change did, and record that. Never lower the floor below `max(MIN_AVAIL_MB, AS_KB/1024 + 512)`. Exit `75` = come back later, exit `4` = peak-RSS budget exceeded.
- **Move proof**: `.venv/bin/python scripts/check_moves.py --base <pre-change sha>` after each Python phase; paste each report into verification.md.
- **TDD requirement**: group 1 scaffolds the tools and guards first. Confirm `tests/test_module_structure.py` fails (size and facade) and `tests/test_studio_modules.mjs` fails (`static/studio/` missing) before phase 1 starts. Task 1.1 records the base SHA, test counts per tier and the three golden digests.
- **Test-count invariant**: default and heavy tiers report the same number of tests as before phase 2, plus only the new structure tests.
- The venv is shared (`.venv` symlink to the main checkout); `node_modules` needs the lockfile install from `origin/main` after the rebase (note: a fresh `npm ci` can fail with `EINTEGRITY` on `three@0.187.0`; if so, copy `node_modules` from the main checkout, never edit the lock hash, and report it).

## 6. Implementation Task Checklist
`tasks.md` is the source of truth (tick boxes there):

- [ ] 1.1 Record the pre-change base SHA, test counts per tier and the three golden digests in verification.md
- [ ] 1.2 Generate the `toolpath_sim` and `kinematics` name inventories into `tests/fixtures/facade_inventory.json`
- [ ] 1.3 Write `scripts/check_moves.py`
- [ ] 1.4 Write `tests/test_module_structure.py` (fails today on size and facade)
- [ ] 1.5 Write `tests/test_studio_modules.mjs` (fails today: `static/studio/` missing)
- [ ] 2.1 Create `toolpath/` with the D1 modules, moving definitions verbatim in dependency order
- [ ] 2.2 Reduce `toolpath_sim.py` to the facade with `__all__` from the inventory
- [ ] 2.3 Run `check_moves.py`, default tier and heavy tier: AST report clean, all three goldens match **(commit phase 1)**
- [ ] 3.1 Split `tests/test_carver_sim.py` per D6; shared helpers to `tests/_fixtures.py`; keep class names
- [ ] 3.2 Move the three tunable patches to their defining modules
- [ ] 3.3 Update `TestTiers` imports and AGENTS.md's targeted-run example
- [ ] 3.4 Run default and heavy tiers: identical test counts, all pass, goldens match **(commit phase 2)**
- [ ] 4.1 Create `static/studio/context.js` and rewrite the six `let` uses to `view.*`
- [ ] 4.2 Move the D3 sections into the nine other studio modules; register upward callbacks in `app.js`
- [ ] 4.3 Widen the emoji, zero-trig and `+Y`-up guards in `tests/test_xp_ui_lint.mjs`
- [ ] 4.4 `scripts/safe-test.sh --node`: ESLint clean, smoke test, studio module tests, UI lint pass **(commit phase 3)**
- [ ] 5.1 Move config loading/validation to `machine_config.py` and diagnostics to `diagnostics.py`; `kinematics` re-exports
- [ ] 5.2 Move request models, encoding and collision-report helpers to `server_support/`
- [ ] 5.3 Run `check_moves.py`, default and heavy tier: clean, goldens match **(commit phase 4)**
- [ ] 6.1 Run both structure guards on the final tree; confirm each negative case (over-budget file, facade patch, injected cycle) fails as specified **(commit phase 5)**
- [ ] 7.1 Run default, `--node` and heavy tiers once on the final code; record test counts, goldens, `peak_rss_mb`, `wall_s`
- [ ] 7.2 Populate verification.md: Requirement Adherence Matrix (`module-structure`), per-phase `check_moves.py` reports, before/after line-count table, resolved assumptions, verbatim logs

## 7. Post-Implementation & Verification Obligations
When `spec-coder-sub` finishes:
1. Verify every checkbox in `tasks.md` is `- [x]`, ticked only for runs that genuinely passed.
2. Confirm test-count equality (before vs after, per tier) and golden equality; confirm no source module over 700 lines, no test file over 900.
3. Ensure `openspec/changes/decompose-monoliths/verification.md` contains: Executive Summary & Environment; Requirement Adherence Audit Matrix (every `module-structure` scenario → test or report); Resolved Assumptions & Empirical Proof; Nomenclature & Code Symbol Audit; Verbatim Execution Logs.
4. Run `openspec-verify-change`.
5. Leave the manual "Studio sanity" check in `tests.md` for the maintainer.

## 8. Verification Review & Single-Pass Automated Repair (Max Retries = 1)
- **Verification succeeds with zero critical issues**:
  1. Sync delta specs with `openspec-sync-specs` for `decompose-monoliths`.
  2. Stage and commit all implementation and the change directory (`git add openspec/changes/decompose-monoliths openspec/specs <implementation-files>`; never `assets/head_2.zip`), `git push -u origin HEAD`.
  3. `gh pr create --base main` with a concise title and a body summarizing `proposal.md` and `verification.md` (include the per-phase `check_moves.py` result and the line-count table); report the PR URL.
- **Critical issues or failed tests on the first pass**:
  1. Announce: "Verification failed on initial pass. Attempting a single bounded repair pass via subagent..."
  2. Delegate one repair task to `spec-coder-sub` ("Fix the specific verification failures and test errors reported for change 'decompose-monoliths'. Make minimal targeted patches, run verification commands, update tasks.md."). A repair must never edit logic or a golden to make a check pass.
  3. Re-run `openspec-verify-change`; on success sync specs, commit, push, open the PR.
  4. If it STILL fails: **HALT**. Do not loop. Present the report and blockers to the user.

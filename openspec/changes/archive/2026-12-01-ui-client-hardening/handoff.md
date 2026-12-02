# OpenCode Orchestration Handoff: OpenSpec Change 'ui-client-hardening'

You are the orchestration agent for OpenSpec change 'ui-client-hardening' running in OpenCode.
Your primary directive is to execute this change using the **`openspec-apply-sub`** skill, which delegates task implementation to the `spec-coder-sub` subagent.

Run it **in this worktree** (`/home/node/global-sandbox/projects/carving-simulation-wt/ui-client-hardening`, branch `feat/ui-client-hardening`, based on `main` @ `19e772e`). Do not touch the main checkout.

## 1. Orchestration Directive
- **Change Name**: ui-client-hardening
- **Target Skill**: `openspec-apply-sub` (or `/opsx:apply-sub ui-client-hardening`)
- **Architecture Paradigm**: Vertical Slice Architecture (VSA). Keep changes inside the studio client and the node test lane; no horizontal abstractions.
- **Why**: a one-identifier rename miss (`sliderIds` → `SLIDER_IDS`) broke every generation in the browser and nothing executed `static/app.js`. This change adds static lint, a real-browser smoke test, and a loud `CLIENT_ERROR` path.
- **Followed by**: `decompose-monoliths` depends on this change being merged (its ESLint `no-undef` and smoke test are that change's safety net).

## 2. Current State (already done in this worktree, do not redo)
- **Task 1.1 is DONE and committed** (`fix(studio): applySlidersEnabled iterates SLIDER_IDS…`, with its targeted tests in `tests/test_xp_ui_lint.mjs`). Tick it in `tasks.md`.
- **Task 1.2 is half done, uncommitted**: `npm install --save-dev --save-exact eslint@10.16.0 globals@17.15.0 playwright-core@1.65.1` already ran; `package.json` and `package-lock.json` have uncommitted changes. `chromium.executablePath()` resolves to `~/.cache/ms-playwright/chromium-1255/chrome-linux-arm64/chrome` (cached, no download). Review the diff, confirm it only adds those three exact pins, commit it, and tick 1.2.
- **Known environment quirk, do NOT "fix" it**: a fresh `npm ci`/`npm install` fails with `EINTEGRITY` on `three@0.187.0` (the registry tarball hash differs from the one in `package-lock.json`). `node_modules` in this worktree was copied from the main checkout so npm skipped re-downloading `three`. Do not edit the `three` integrity entry, delete the lock entry, or pass `--force`/`--no-package-lock`; report the mismatch in `verification.md` as an open item for the maintainer.
- `.venv` is a symlink to the main checkout's virtualenv. `assets/head_2.zip` is an unrelated untracked file in the main checkout; never commit it.

## 3. Target Context Map
| File Path (relative to repo root) | Target Lines | Modification Summary |
|---|---|---|
| `package.json` | scripts / devDependencies | exact pins (done, uncommitted); `test:node` becomes `eslint . && node --experimental-vm-modules --test … tests/test_browser_smoke.mjs`; add `"lint": "eslint ."` |
| `package-lock.json` | [generated] | committed with the pins; never hand-edited |
| `eslint.config.js` | [NEW] | flat config, 3 file groups (`static/**/*.js` browser+module, `static/wax_worker.js` worker, `tests|scripts/**/*.mjs` node); error-level rules `no-undef`, `no-redeclare`, `no-const-assign`, `no-dupe-keys`, `no-unreachable`, `no-dupe-args`, `no-func-assign`, `no-import-assign`, `no-self-assign`, `no-unsafe-negation`; ignores `node_modules/`, `static/vendor/`, `openspec/` |
| `tests/test_browser_smoke.mjs` | [NEW] | spawn uvicorn on port 0, launch Chromium with `--no-sandbox --enable-unsafe-swiftshader`, real run, replay with `sliders_enabled` inverted, malformed-payload client-error case, cleanup on every path, `SKIP_BROWSER_TESTS=1` |
| `static/app.js` | around `sculptAndSimulate` (~L867-945) | wrap only `loadSimulation(payload)`; `ClientLoadError` (keeps `cause`), `reportClientLoadFailure`, `CLIENT_ERROR` diagnostic, re-throw after `finally`; `acknowledgeJob` stays on the success path |
| `tests/test_xp_ui_lint.mjs` | the interim `for…of` regex test (~L284-310) | remove it once ESLint covers it (task 2.5); keep the `applySlidersEnabled` test |
| `static/**/*.js`, `tests/**/*.mjs`, `scripts/**/*.mjs` | wherever lint reports | fix genuine findings only; any rule disable carries a comment saying why |
| `AGENTS.md` | node-lane paragraph | the lane now includes lint and the browser smoke test (needs `npm ci` and cached Chromium 1255; `SKIP_BROWSER_TESTS=1` only for machines without it) |
| `openspec/changes/ui-client-hardening/verification.md` | [NEW] | see section 7 |

## 4. Technical & Architectural Boundaries
- **In-scope decisions** (architecture.md D1–D5): ESLint 10 flat config with correctness rules only; `npm run test:node` = `eslint . && node --test …`; the smoke test never reuses a developer's server; the captured payload stays in memory; exact dependency pins, `playwright-core` locked to the cached browser revision.
- **Status/result JSON shapes** for the replay come from `server.py` (`sculpt_and_sim_job_status`, `_result`); the test asserts the real response had those keys before replaying.
- **Hard exclusions / No-Go**:
  - Do NOT modify `.env`, `.env.*`, or credential files.
  - Do NOT add dependencies beyond `eslint`, `globals`, `playwright-core` (exact pins).
  - Do NOT split `static/app.js` into modules (that is `decompose-monoliths`), add style linting, TypeScript, or screenshot tests.
  - Do NOT change Python code or server behaviour.
  - Do NOT run `npm run test:node` raw, use `unittest`, or background/nohup a test run (AGENTS.md).
  - Do NOT kill the user's running uvicorn (port 8000) or cloudflared tunnel; the smoke test spawns its own server on an ephemeral port.

## 5. Visual & UI Design Specifications & Vision Verification
- **Status: Non-visual / Backend change.** No user-facing components, layout, or styling affected. Do NOT generate UI components or CSS rules.

## 6. Test Scaffolding & Verification Commands
- **Primary test runner**: `scripts/safe-test.sh --node` (lint + `node --test`); default Python tier: `scripts/safe-test.sh` (once, before the PR).
- **TDD requirement**: group 1 scaffolds failing tests first. Confirm the smoke test fails on the pre-fix `app.js` (temporarily reintroduce the `sliderIds` line) with status `ERROR`, not `Ready`; confirm the client-error case fails before task 3 (no `CLIENT_ERROR` yet). Restore after each negative check.
- **Resource rules**: the runner's targeted mode is for Python tests only; the node lane cannot be narrowed through it. Run `scripts/safe-test.sh --node` at tasks 1.3/1.4 (to see the expected failures), 2.4, 3.4 and 5.1, and never invoke `node --test` or `npm run test:node` raw. Exit `75` = lock/memory floor, "come back later"; exit `4` = peak-RSS budget exceeded.
- Verify no stray `uvicorn` or Chromium remains after each lane run (`pgrep -af 'chrome|uvicorn'`, ignoring the user's port-8000 server).

## 7. Implementation Task Checklist
Groups follow `tasks.md` (the source of truth; tick boxes there):

- [x] 1.1 Commit the working-tree fix of `applySlidersEnabled` with its targeted test (already committed)
- [ ] 1.2 `devDependencies` `eslint@10.16.0`, `globals@17.15.0`, `playwright-core@1.65.1` exact + `package-lock.json`; confirm `chromium.executablePath()` resolves to revision 1255 (installed, commit pending)
- [ ] 1.3 Write `tests/test_browser_smoke.mjs`; confirm the client-error case fails before task 3
- [ ] 1.4 Confirm the smoke test fails against the pre-fix `app.js`, then restore; after task 3 repeat and confirm it also raises a `pageerror` naming the `ReferenceError`
- [ ] 2.1 `eslint.config.js`
- [ ] 2.2 `test:node` = `eslint . && node --experimental-vm-modules --test …` (+ smoke test) and `"lint": "eslint ."`
- [ ] 2.3 Run lint on current sources, fix genuine findings, record the count in verification.md
- [ ] 2.4 Negative check: reintroduced `sliderIds` fails the lane with `no-undef`, then restore
- [ ] 2.5 Remove the interim regex `for…of` test from `tests/test_xp_ui_lint.mjs`
- [ ] 3.1 Wrap only `loadSimulation(payload)`: `console.error('[carver] loadSimulation failed', error)`, throw module-local `ClientLoadError` keeping `cause`
- [ ] 3.2 `reportClientLoadFailure(error)`: status `ERROR`, text `The viewer could not load the toolpath: <message>`, diagnostic `CLIENT_ERROR`; dispatch on `ClientLoadError`; keep `reportJobFailure` (`API_ERROR`) for everything else
- [ ] 3.3 Re-throw the original error after the `finally` cleanup; `acknowledgeJob` on the success path only
- [ ] 3.4 `scripts/safe-test.sh --node`: lint clean, smoke test (incl. client-error case) and all existing node tests pass
- [ ] 4.1 AGENTS.md node-lane note
- [ ] 5.1 Run `scripts/safe-test.sh --node` and `scripts/safe-test.sh` once; record pass counts, node-lane wall time, `peak_rss_mb`, no stray processes
- [ ] 5.2 Populate verification.md (Requirement Adherence Matrix for every `xp-studio-ui` ADDED requirement/scenario, lint finding count, both negative checks, resolved assumptions, verbatim logs)

## 8. Post-Implementation & Verification Obligations
When `spec-coder-sub` finishes:
1. Verify all checkboxes in `tasks.md` are `- [x]`. Only tick what genuinely ran and passed.
2. Ensure `openspec/changes/ui-client-hardening/verification.md` contains: Executive Summary & Environment; Requirement Adherence Audit Matrix; Resolved Assumptions & Empirical Proof (include the `three` EINTEGRITY note); Nomenclature & Code Symbol Audit; Verbatim Execution Logs.
3. Run `openspec-verify-change`.
4. Manual items in `tests.md` (real browser over the tunnel, devtools visibility) stay marked for maintainer review.

## 9. Verification Review & Single-Pass Automated Repair (Max Retries = 1)
- **Verification succeeds with zero critical issues**:
  1. Sync delta specs with `openspec-sync-specs` for `ui-client-hardening`.
  2. Stage and commit implementation plus the change directory (`git add openspec/changes/ui-client-hardening openspec/specs <implementation-files>`; never `assets/head_2.zip`), then `git push -u origin HEAD`.
  3. `gh pr create --base main` with a concise title and a body summarizing `proposal.md` and `verification.md`; report the PR URL.
- **Critical issues or failed tests on the first pass**:
  1. Announce: "Verification failed on initial pass. Attempting a single bounded repair pass via subagent..."
  2. Delegate one repair task to `spec-coder-sub` with the failure context ("Fix the specific verification failures and test errors reported for change 'ui-client-hardening'. Make minimal targeted patches, run verification commands, update tasks.md.").
  3. Re-run `openspec-verify-change`; on success sync specs, commit, push, open the PR as above.
  4. If it STILL fails: **HALT**. Do not loop. Present the report and blockers to the user.

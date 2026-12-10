# OpenCode Orchestration Handoff: OpenSpec Change 'add-model-viewer'

You are the orchestration agent for OpenSpec change 'add-model-viewer' running in OpenCode.
Your primary directive is to execute this change using the **`openspec-apply-sub`** skill, which delegates task implementation to the `spec-coder-sub` subagent.

Read first, in this order: `openspec/changes/add-model-viewer/` `research.md`, `proposal.md`, `specs/**`, `architecture.md`, `design.md`, `tests.md`, `tasks.md`. Re-read from disk; do not rely on this summary for requirement text.

## 1. Orchestration Directive
- **Change Name**: add-model-viewer
- **Target Skill**: `openspec-apply-sub` (or `/opsx:apply-sub add-model-viewer`)
- **Branch**: `feat/add-model-viewer` (already created from merged `main`). Work in the current worktree only; do not create or enter another one.
- **Architecture Paradigm**: Vertical Slice Architecture. The viewer is its own slice (`static/viewer*.js|html`); do not couple it to the studio modules.
- **What it is**: a static page `/viewer.html` that lists `GET /api/presets`, shows one preset STL at a time in three.js (machine frame, Z up), cycles with the arrow keys, and is linked from the studio File menu. No server change.

## 2. Target Context Map
| File Path (relative to repo root) | Target Lines | Modification Summary |
|---|---|---|
| `tests/test_viewer_core.mjs` | [NEW] | Lane A unit tests for `static/viewer_core.js` (write first, must fail) |
| `tests/test_viewer_page.mjs` | [NEW] | Lane C real-browser tests, modelled on `tests/test_browser_smoke.mjs` |
| `tests/test_xp_ui_lint.mjs` | ~L160-175 plus new tests | `#menu-viewer` assertions, viewer.html structure, emoji guard over the 3 new files, no `listenToKeyEvents`, 700-line budget |
| `package.json` | L11 (`test:node`) | Add the two new test files to the explicit list; unlisted files never run |
| `static/viewer_core.js` | [NEW] | Pure logic, no imports: `step`, `initialIndex`, `keyAction`, `presetPath`, `statusText`, `initialPose`, `refit`, `lightDirection`, `LruCache`, `FIT = 1.9` |
| `static/viewer.js` | [NEW] | three scene, OrbitControls, fetch/cache/latest-wins, key handler, test state |
| `static/viewer.html` | [NEW] | Import map (copy of `static/index.html` L8-15), `/xp.css`, window structure, inline scoped `<style>` |
| `static/index.html` | L31-40 (`#menu-file`) | Add separator plus `#menu-viewer` anchor after `Sculpt & Simulate` |
| `static/xp.css` | near L245 (`.menu-option`) | One scoped `a.menu-option` rule only |
| `static/studio/shell.js` | ~L192 | ONLY if task 4.3 proves it necessary: one `closeMenus()` click listener. Otherwise untouched |
| `README.md` | [EDIT] | "Model viewer" paragraph |
| `ios/README.md` | [EDIT] | One line noting `/viewer.html` previews a sent scan |
| `openspec/changes/add-model-viewer/{tasks,verification,patch}.md` | [EDIT] | Tick tasks that truly passed; fill verification and patch |

Read-only references: `static/studio/model_panel.js` (preview approach, material), `static/studio/scene.js`, `static/studio/api.js` (`populatePresetMenu` rebuilds `#menu-presets`), `tests/test_browser_smoke.mjs` (server spawn pattern), `tests/test_module_structure.py`.

## 3. Technical & Architectural Boundaries
- **In-Scope Decisions** (architecture.md): static page not a route (D1); separate page and new tab (D2); `camera.up = (0,0,1)` with the mesh untouched (D3); pure core module (D4); one window `keydown` handler ignoring ctrl/meta/alt and input/select/textarea/contenteditable targets, never `listenToKeyEvents` (D5); request ids plus `AbortController`, latest wins (D6); `LruCache(5)` with exactly-once `dispose()` and neighbour prefetch (D7); distance `1.9 * max dim`, forehead above chin (D8); hemisphere plus 25 degree key light, `L` steps azimuth 90 degrees, `data-light` (D9); render on demand (D10); `ResizeObserver` (D11); plain anchor menu item in the static File menu, never in Presets (D12); errors are states, no `console.error` for expected failures (D13); read-only GETs and `presetPath` validation (D14); `STLLoader.parse`, reject zero triangles (D15).
- **Hard Exclusions / No-Go**:
  - Do NOT modify `server.py` (699 of 700 lines; `git diff main -- server.py` must be empty), `static/app.js`, any other `static/studio/*` file (except the conditional `shell.js` line), `presets/`, `ios/` Swift, or the Mac scan pipeline.
  - Do NOT modify `.env`, `.env.*`, or credential files.
  - Do NOT add dependencies; use the existing `/vendor` import map (three 0.187.0).
  - Do NOT show or compute the placed/sliced carve target; the page shows the raw preset and says so in `#viewer-note`.
  - Do NOT add emoji anywhere (the lint guard covers the new files).
  - Do NOT write presets into the repository `presets/` directory from tests.
  - Do NOT touch the repository test policy or lower `SAFE_TEST_MIN_AVAIL_MB`.

## 4. Visual & UI Design Specifications & Vision Verification
- **Theme**: Windows XP Luna Retro Minimalist (viewer variant); reuse `static/xp.css` tokens and classes.
- **Key Tokens**: Primary `#0058ee` | Stage background `#3a6ea5` (`--desktop`) | Surface `#ece9d8` | Text primary `#222222`, muted `#555555` | Model `#e8d595`.
- **Contrast decisions (computed)**: model on stage 3.64:1 (pass); model on the studio viewport `#f0ede0` 1.24:1 (fail, so do not use); white on green `#3e8e18` 4.13:1 (fails AA, so prev/next use grey buttons, not the green style).
- **Component Anatomy & States**: window with titlebar `3D Model Viewer`; toolbar (Previous, model select named "Model", Next, Reset view, Light, `Open Studio` link to `/`); stage `#viewer-stage` (`tabindex=0`, `touch-action: none`); `#viewer-note`; `#viewer-status` (`aria-live=polite`, mono). Focus ring 2 px `#0058ee`; Previous/Next disabled with fewer than 2 models; `Loading <label>...` keeps the previous model visible; errors are words in the status line, `Retry` only for a list failure.
- **Responsive Layout**: `< 600px` toolbar wraps to two rows, no horizontal scroll at 375 px; `@media (pointer: coarse)` gives every control at least 44 x 44 px.
- **Reduced motion**: damping off under `prefers-reduced-motion`.
- **Multi-Modal Vision Verification**: capture screenshots with Playwright (the cached Chromium revision 1255 via `chromium.executablePath()`), e.g. the viewer at 1280 x 800 and 375 x 700 for each bundled preset, and inspect the images directly. Record what is seen in `verification.md` (tasks 7.2). Subjective checks (is a real scan readable, does it look mirrored, phone touch feel) are owner-only: leave tasks 6.1 to 6.4 unticked and marked for manual review.

## 5. Test Scaffolding & Verification Commands
- **Primary Test Runner**: `scripts/safe-test.sh` only. Node lane: `scripts/safe-test.sh --node` (ESLint, then `node --experimental-vm-modules --test` over the files listed in `package.json`, including the real-browser tests). Python tests: `scripts/safe-test.sh tests/<file>.py` (uses `.venv/bin/python`).
- **TDD Requirement**: Task group 1 MUST land first. Write `tests/test_viewer_core.mjs`, the lint additions and `tests/test_viewer_page.mjs`; add them to `package.json`; run and confirm they fail for the right reason (missing module, 404 for `/viewer.html`, missing menu item) before writing any implementation. Say in the commit message that they failed first.
- **Resource & Concurrency Rules** (AGENTS.md, binding):
  - Every test run goes through `scripts/safe-test.sh`, in the foreground. NEVER raw `node --test`, `npm run test:node`, `python -m unittest`, `nohup`, `setsid`, or `&`.
  - During implementation run only the files you touched (`scripts/safe-test.sh tests/test_module_structure.py` for the budget guard); the whole node lane once before the PR.
  - Before the PR run the default tier once (`scripts/safe-test.sh`, must pass with `peak_rss_mb <= 1536` and `wall_s <= 600`) and `scripts/safe-test.sh --node`.
  - Exit status 75 means come back later (lock or memory floor), not a test failure; exit 4 means the RSS budget was exceeded.
  - The heavy tier is NOT required for this change.
  - `SKIP_BROWSER_TESTS=1` is only for machines without the cached Chromium; if you use it, say so in `verification.md` and leave the browser scenarios PENDING, never PASS.
- **Known repo facts**: `tests/test_browser_smoke.mjs` spawns `.venv/bin/python -m uvicorn server:app` on an ephemeral port and drives headless Chromium (SwiftShader); follow it. Do not assert on pixels; assert on `data-index`, `data-count`, `data-light` and read-only `window.__viewer` state.

## 6. Implementation Task Checklist
Copy of `tasks.md` (the file is authoritative; tick only what genuinely ran and passed):

- [ ] 1.1 Write `tests/test_viewer_core.mjs` (Lane A) against a not-yet-existing `static/viewer_core.js`; confirm it fails because the module is missing.
- [ ] 1.2 Extend `tests/test_xp_ui_lint.mjs` (Lane B); confirm the new assertions fail.
- [ ] 1.3 Write `tests/test_viewer_page.mjs` (Lane C); confirm it fails (404 for `/viewer.html`).
- [ ] 1.4 Add the two new test files to the `test:node` list in `package.json`; confirm `scripts/safe-test.sh --node` picks them up.
- [ ] 1.5 Record in the commit message that tasks 1.1 to 1.3 failed first, and why.
- [ ] 2.1 Create `static/viewer_core.js` (no imports): `step`, `initialIndex`, `keyAction`, `presetPath`, `statusText`.
- [ ] 2.2 Add `initialPose`, `refit`, `FIT = 1.9`; finite for a degenerate box; forehead above chin.
- [ ] 2.3 Add `lightDirection(step)` and `LruCache` (exactly-once disposal).
- [ ] 2.4 `tests/test_viewer_core.mjs` green via `scripts/safe-test.sh --node`; ESLint clean.
- [ ] 3.1 Create `static/viewer.html` (import map, `/xp.css`, structure, scoped inline style, ASCII only).
- [ ] 3.2 Create `static/viewer.js`: renderer, scene, `up = (0,0,1)`, lights, `OrbitControls` (never `listenToKeyEvents`), `ResizeObserver`, render-on-demand.
- [ ] 3.3 Load the list once, resolve the initial model (`?preset=`), say so when the id is unknown; validate each `path` with `presetPath`.
- [ ] 3.4 Load and show a model (parse, zero-triangle check, normals, bbox, `0xe8d595` standard material, identity transform, dispose via cache, `Loading <label>...`).
- [ ] 3.5 Cycling: `keyAction` window handler with the ignore rules; buttons and dropdown share the path; `R` resets; `L` steps the light and sets `data-light`.
- [ ] 3.6 Latest-wins loading (`AbortController`, request ids), neighbour prefetch, failure states, no `console.error` on expected failures.
- [ ] 3.7 Expose `data-index`, `data-count`, `data-light` and read-only `window.__viewer`.
- [ ] 3.8 `tests/test_viewer_page.mjs` green except the studio-menu case.
- [ ] 4.1 `static/index.html`: separator and `#menu-viewer` anchor at the end of `#menu-file`; not in `#menu-presets`.
- [ ] 4.2 One scoped `a.menu-option` rule in `static/xp.css`, nothing else.
- [ ] 4.3 Check File-menu behaviour after the link in the real browser; add the one-line `closeMenus()` listener in `shell.js` only if needed.
- [ ] 4.4 Studio-menu case plus full `tests/test_xp_ui_lint.mjs` green; `tests/test_browser_smoke.mjs` still passes.
- [ ] 5.1 README "Model viewer" paragraph.
- [ ] 5.2 One line in `ios/README.md`.
- [ ] 6.1 OWNER: look at `base_head`, `demo_head`, `head_2`; record orientation. (Leave unticked.)
- [ ] 6.2 OWNER: open a real scan; readable? mirrored? (Leave unticked.)
- [ ] 6.3 OWNER: phone over the LAN. (Leave unticked.)
- [ ] 6.4 OWNER: File menu close behaviour, stage-colour readability. (Leave unticked.)
- [ ] 7.1 Default tier and `--node` lane, verbatim results; `server.py` still 699 lines and `git diff main -- server.py` empty.
- [ ] 7.2 Headless screenshots of each bundled preset at the default pose; inspect and record what is seen.
- [ ] 7.3 Populate `verification.md` (matrix for every scenario incl. **[Manual]** as pending-owner, assumptions, symbol audit, logs, 60-second re-verification).
- [ ] 7.4 Update `patch.md` with any defects found.

## 7. Post-Implementation & Verification Obligations
When `spec-coder-sub` finishes:
1. Verify every checkbox in `tasks.md` is `- [x]` EXCEPT 6.1 to 6.4, which stay open for the owner. Only tick what genuinely ran and passed.
2. No data models are touched; instead confirm `git diff main --stat` lists only the files in the Target Context Map, and `git diff main -- server.py` is empty.
3. Ensure `openspec/changes/add-model-viewer/verification.md` has: Executive Summary & Environment; the Requirement Adherence Audit Matrix covering every scenario in `specs/`; Resolved Assumptions & Empirical Proof; Nomenclature & Code Symbol Audit; Verbatim Execution Logs; the 60-second re-verification. Be honest about anything not run.
4. Run verification via `openspec-verify-change`.

## 8. Verification Review & Single-Pass Automated Repair (Max Retries = 1)
- **If verification succeeds with zero critical issues**:
  1. Sync delta specs via `openspec-sync-specs` for `add-model-viewer`.
  2. Work on branch `feat/add-model-viewer`. Stage and commit implementation plus every artifact in the change directory (`git add openspec/changes/add-model-viewer openspec/specs <implementation-files>`). Commit messages end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
  3. **Do NOT push and do NOT open a pull request.** Pushing needs explicit owner approval each time in this repository. Stop after the local commits and report the branch and commit list.
- **If CRITICAL issues or failed test verification are detected on the first pass**:
  1. Announce: "Verification failed on initial pass. Attempting a single bounded repair pass via subagent..."
  2. Delegate one repair task to `spec-coder-sub`: "Fix the specific verification failures and test errors reported for change 'add-model-viewer'. Refer to the error log, make minimal targeted patches, run verification commands, and update tasks.md."
  3. Re-run `openspec-verify-change`. If it passes, sync specs and commit locally as above.
  4. **If it STILL fails**: HALT. Do not loop. Present the report and blockers.
- Record every defect found and fixed in `patch.md` (PATCH-NN with verbatim error and root cause).

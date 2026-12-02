## Why

Four files hold most of the code and change most often: `toolpath_sim.py` (2,759 lines),
`tests/test_carver_sim.py` (3,066), `static/app.js` (1,607) and `kinematics.py` (837).
`app.js` shares six module-level variables across 72 functions, and the `sliderIds`
defect was a rename that missed one of three uses in it. Reviewing and changing these
files is slow and error-prone. Their sections already exist as banner comments
(research.md, Verified facts), so the seams are known.

## What Changes

All changes are **move-only**: no behaviour change, verified mechanically.

- **`toolpath/` package.** Twelve modules (`errors`, `progress`, `results`, `collision_log`,
  `joints`, `resample`, `sections`, `placement`, `gouges`, `roughing`, `finishing`,
  `pipeline`). `toolpath_sim.py` becomes a **facade** re-exporting every name importers
  use today.
- **Studio client.** `static/app.js` becomes a small entry that imports `static/studio/`
  modules: `context`, `scene`, `decode`, `api`, `model_panel`, `jobs`, `simulation`,
  `transport`, `status`, `shell`. `index.html` and the `/app.js` URL are unchanged.
- **`kinematics.py`.** Config loading and validation move to `machine_config.py`, and
  `Diagnostic`/`DiagnosticCollector` to `diagnostics.py`. `kinematics` re-exports them.
- **`server.py`.** Pure helpers (request models, payload encoding, the collision-log
  writer) move to `server_support/`. The app, endpoints, single-flight guard and job store
  stay in `server.py`.
- **Tests.** `tests/test_carver_sim.py` splits by area into about nine files. Tests patch
  tunables on their **defining module**, never on a facade.
- **Guards that keep it this way:**
  - a size budget test (≤ 700 lines per source module, ≤ 900 per test file, named
    exemptions);
  - acyclic-import tests (Python and studio JS);
  - an AST move-only check used during verification.
- No **BREAKING** changes: import paths, URLs, the HTTP API and outputs are unchanged.

## Capabilities

### New Capabilities
- `module-structure`:
  - the module layout and facades;
  - how spec statements that name a file apply after the move;
  - the move-only guarantee;
  - the size budget;
  - the acyclic import graphs;
  - the test-patching rule.

### Modified Capabilities
- None. Existing statements naming `toolpath_sim.py`, `static/app.js` or `server.py` stay
  true through the facade and entry modules, and `module-structure` states how they apply
  to the moved code. The job store and `_GEN_SEMAPHORE` stay in `server.py`, as
  `toolpath-loading-bar` requires.

## Impact

- **Depends on:** `ui-client-hardening` merged first. Its ESLint `no-undef` and browser
  smoke test are the client-side safety net; the Python goldens (`toolpath-memory`) are
  the server-side one.
- **Code:** new `toolpath/`, `static/studio/`, `machine_config.py`, `diagnostics.py` and
  `server_support/`; `toolpath_sim.py`, `kinematics.py`, `server.py` and `static/app.js`
  shrink to facades and entry modules.
- **Tests:** about nine new test files replacing `tests/test_carver_sim.py`; new
  `tests/test_module_structure.py` and `tests/test_studio_modules.mjs`; AGENTS.md's
  example target updated.
- **Out of scope:** `static/wax_sdf_core.js` (exempt, with reason), behaviour fixes found
  on the way, and any redesign of client state.

## Source material

### 2026-12-01 — Developer request

"can you add that, and then as a follow-up change, refactoring app.js/the codebase in
general to decompose the massive monolith files?" Then: "write the first implementation
change, then investigate the decomposition (if you haven't already), then write the
second change."

### 2026-12-01 — Context

The `sliderIds` defect (see `ui-client-hardening/research.md`) was a rename that missed one
of three uses in a 1,607-line file with 72 top-level functions and about 300 references
to six shared module-level variables. Large files with implicit shared state make that
kind of miss easy and hard to review.

### Raised but not acted on

| Item | Why not |
| :--- | :--- |
| Splitting `static/wax_sdf_core.js` (1,014 lines) | One cohesive algorithm (voxel SDF plus marching tetrahedra), pinned by `tests/fixtures/heated_sdf_parity.json` and the `volumetric-wax-viewer` spec; splitting adds cross-module hot-loop calls for no review benefit. Exempt from the size budget, with a reason |
| Splitting `scripts/extract_machine.py` (787 lines) | Dev-only CAD extraction (needs `cadquery-ocp`), rarely edited; under the budget |
| Moving the job store and `_GEN_SEMAPHORE` out of `server.py` | `toolpath-loading-bar` says "`server.py` SHALL guard … with a shared `_GEN_SEMAPHORE`"; moving them makes that false. Only pure helpers leave `server.py` |
| Rewriting the client as classes, a framework or a bundler | Out of scope: this is a move-only decomposition. ES modules load natively through the existing import map |
| Behaviour fixes found on the way (for example the model panel never sending `mesh_path`) | Separate changes; a move-only refactor must not change behaviour |
| `eslint-plugin-import` for `import/no-cycle` | A new plugin dependency; a ~30-line Node test over the module graph does the same job |

## Glossary

| Term | Means | Does NOT mean |
| :--- | :--- | :--- |
| move-only | Code relocated between modules with only import, export and qualified-name edits; every moved function's body is AST-identical before and after | A cleanup, rename or "while I'm here" fix |
| facade | A module kept at its old import path that re-exports names now defined elsewhere (`toolpath_sim`, `kinematics`) | A wrapper adding behaviour |
| defining module | The module whose top level binds a name; the one tests must patch | The facade that re-exports it |
| studio client | `static/app.js` (entry) plus `static/studio/*.js` | `cad_rig.js`, `wax_sdf*.js`, `threemf.js`, `upload.js` (already separate modules) |
| size budget | The maximum line count per source or test file, enforced by a test, with named exemptions | A style preference |

## External research

None required: the refactor uses Python packages and native ES modules, both already in
use in this repository.

## Candidate tech

| Option | Decision | Reason | Date |
| :--- | :--- | :--- | :--- |
| Python sub-package `toolpath/` behind a `toolpath_sim` facade | **Adopted** | `server.py`, `scripts/sweep_path.py` and five `tests/_*.py` tools import `toolpath_sim`; specs name `toolpath_sim.py`. The facade keeps every import path and spec reference working | 2026-12-01 |
| Rename `toolpath_sim` to the package, no facade | Rejected | Churns seven importers and two specs for no behavioural gain | 2026-12-01 |
| `static/studio/*.js` native ES modules with a shared `context.js` | **Adopted** | No bundler; the import map already resolves `three`; live `export const` objects keep today's shared-state semantics | 2026-12-01 |
| Classes or dependency injection for client state | Rejected | A redesign, not a move; it would invalidate the browser smoke test as a behaviour oracle | 2026-12-01 |
| AST-equality check of moved functions | **Adopted** | Proves move-only mechanically, cheaply, and independent of the goldens | 2026-12-01 |

## Patterns adopted

- **Strangler facade:** keep `toolpath_sim` and `kinematics` as stable public modules that
  re-export from the new modules.
- **Layered modules with an acyclic import graph,** checked by a test (Python: import each
  module in isolation; JS: a regex graph over `static/studio/*.js`).
- **Size budget as a test,** so the files do not regrow.

## Verified facts

| Claim | Value | How verified | Date | Volatility |
| :--- | :--- | :--- | :--- | :--- |
| Largest files | `toolpath_sim.py` 2,759; `tests/test_carver_sim.py` 3,066; `static/app.js` 1,607; `static/wax_sdf_core.js` 1,014; `kinematics.py` 837; `server.py` 755; `inside_test.py` 559 lines | `wc -l` | 2026-12-01 | decays |
| `toolpath_sim.py` sections and seams | Errors/progress/results 46–150; collision log 150–338; joint helpers 343–507; resampling 507–755; surface sampling and sections 756–1161; placement 1162–1249; gouges 1250–1698; roughing 1699–1970; finishing 1971–2520; pipeline 2521–2759 | `grep` of section banners and `def`/`class` lines | 2026-12-01 | decays |
| `toolpath_sim` importers | `server.py`, `scripts/sweep_path.py`, `tests/_reference.py`, `_profile_probe.py`, `_probe_shim.py`, `_phase_probe.py`, `test_carver_sim.py` | `grep -l` | 2026-12-01 | decays |
| Tests use private `toolpath_sim` names | `_pose_for_axis`, `_heated_gouge_samples`, `_subdivide_segment`, `_frame_pose`, `_shrink_samples`, `_gouge_pose_samples`, `_gouge_local_table`, `_gouge_at_pose` | `grep -o "toolpath_sim\._…"` | 2026-12-01 | decays |
| Tests patch module tunables by attribute | `patch.object(toolpath_sim, "GOUGE_CHUNK_POSES")` ×2, `"RESAMPLE_CHUNK_SEGMENTS"` ×1, `patch.object(inside_test, "ENGINE")` ×5 | `grep` | 2026-12-01 | decays |
| A patch on a facade attribute does not affect the defining module | Python name binding: the defining module reads its own global | Language semantics | 2026-12-01 | stable |
| `app.js` shared state | `state` (118 refs), `dom` (147), `rig` (17), `wax` (10), `activeJob` (11), `renderer`/`scene`/`camera`/`controls` (24) | `grep -c` | 2026-12-01 | decays |
| `app.js` sections | Scene 190–358; decoding 359–413; API 414–525; upload/preview 526–616; simulation and jobs 617–1023; transport 1024–1142; diagnostics and status 1143–1349; XP shell 1350–1581; startup 1582–1607 | Section banners | 2026-12-01 | decays |
| `index.html` loads one module | `<script type="module" src="/app.js">` with an import map for `three` | Read `static/index.html` | 2026-12-01 | stable |
| Page load starts a generation | `start()` calls `sculptAndSimulate()` | Read `static/app.js` | 2026-12-01 | decays |
| `kinematics.py` holds two concerns | Config loading/validation and diagnostics (59–330); FK/IK, timing and trajectory (331–837) | `def`/`class` lines | 2026-12-01 | decays |
| `tests/test_carver_sim.py` has 26 classes across about 8 areas | Kinematics; sculpt; synthetic toolpaths and progress; head_2; collision log and soft limits; resample; gouges; finishing helpers; API and jobs; tiers | `grep "^class Test"` | 2026-12-01 | decays |
| `TestTiers` loads default-tier classes by object | `TestSyntheticToolpaths`, `TestHead2Target`, `TestSimulationAPI`, `TestPatch10APIRegressions` | Read `test_carver_sim.py:1100-1115` | 2026-12-01 | decays |
| Spec statements tied to files | `toolpath_sim.py` (face-sculpt-sim :91, toolpath-loading-bar :9); `server.py` (face-sculpt-sim :51, :93; toolpath-loading-bar :10, :17, :30); `static/app.js` (xp-studio-ui :13, :27, :30, :33; toolpath-loading-bar :77) | `grep` of `openspec/specs` | 2026-12-01 | decays |
| Pinned runner examples | AGENTS.md names `tests/test_carver_sim.py` and `tests/test_tool_model.py` as targeted-run examples | Read AGENTS.md | 2026-12-01 | stable |

## Unverified assumptions

| Assumption | Cost to check |
| :--- | :--- |
| No moved toolpath function relies on `toolpath_sim`'s module globals beyond the listed constants | The isolated-import test plus the AST check, during phase 1 |
| Splitting `app.js` needs no circular imports once callbacks are registered by the entry | Building the graph during phase 3 |
| Heavy goldens still match after every phase (expected, because move-only) | One heavy-tier run per phase |
| ESLint `no-undef` from `ui-client-hardening` catches every missed client import | Covered by the browser smoke test as a second net |

## Superseded claims

None yet.

## Links out

- `openspec/changes/ui-client-hardening/` (prerequisite: lint and browser smoke test)
- `openspec/changes/toolpath-memory/` (goldens, digest tooling)
- `openspec/specs/xp-studio-ui/spec.md`, `toolpath-loading-bar/spec.md`, `face-sculpt-sim/spec.md`

> [!NOTE]
> This document specifies **technical system architecture only** (data flow, storage, APIs, concurrency, state synchronization, and security).
> All visual, aesthetic, and UI design decisions (colors, typography, component styling, responsive layout) must be defined in `design.md`.

## Context

The four largest files mix several concerns each (research.md, Verified facts). This
change relocates code along the seams their banner comments already mark, and keeps every
external contract intact:
- import paths (`toolpath_sim`, `kinematics`, `server:app`);
- the `/app.js` URL;
- the HTTP API;
- byte-identical toolpath output.

Safety nets:
- **Python:** golden digests (default-tier short-stock; heavy `base_head` and `head_2`)
  and the full test tiers.
- **Client:** `ui-client-hardening`'s ESLint `no-undef`, which catches a missed import,
  and its browser smoke test, which catches a broken load path.
- **Both:** a mechanical AST check that moved definitions did not change.

## System Architecture Diagram

```mermaid
flowchart TB
    subgraph py["Python (dependency direction: down)"]
        SRV["server.py<br/>app · endpoints · _GEN_SEMAPHORE · job store"] --> SS["server_support/<br/>models · encoding · collision_report"]
        SRV --> TS["toolpath_sim.py (facade)"]
        TS --> PIPE["toolpath/pipeline.py<br/>generate_synthetic_carve_path"]
        PIPE --> FIN["finishing.py"] & ROUGH["roughing.py"] & GOU["gouges.py"] & RES["resample.py"]
        FIN --> PLACE["placement.py"] & SEC["sections.py"]
        ROUGH --> SEC
        GOU --> PLACE
        PLACE & SEC & RES & FIN --> JNT["joints.py"]
        PIPE --> CL["collision_log.py"]
        JNT & CL --> BASE["errors.py · progress.py · results.py"]
        TS -.re-export.-> BASE
        KIN["kinematics.py<br/>FK/IK · timing · trajectory"] --> MC["machine_config.py"] & DG["diagnostics.py"]
        JNT & RES & PIPE --> KIN
        FIN & GOU & PLACE --> TM["tool_model.py"] --> IT["inside_test.py"]
    end
    subgraph js["Studio client (static/)"]
        APP["app.js (entry: wiring + start)"] --> SHELL["studio/shell.js"] & SIM["studio/simulation.js"] & MP["studio/model_panel.js"] & TR["studio/transport.js"] & SCN["studio/scene.js"]
        SIM --> JOBS["studio/jobs.js"] & DEC["studio/decode.js"] & STAT["studio/status.js"]
        JOBS --> API["studio/api.js"]
        MP --> API
        TR & STAT & SCN & SIM & MP & SHELL --> CTX["studio/context.js<br/>state · dom · view · constants"]
        SCN --> RIG["cad_rig.js"] & WAX["wax_sdf.js"]
    end
```

## Goals / Non-Goals

**Goals:**
- No source module over 700 lines (except one exemption with a reason); no test file over
  900.
- One concern per module, an acyclic import graph, and stable public import paths.
- A mechanical proof that the move changed nothing.

**Non-Goals:**
- Behaviour changes, bug fixes, renames of public names, performance work.
- A redesign of client state (classes, a store or a framework) or a bundler.
- `static/wax_sdf_core.js` and `scripts/extract_machine.py`.

## Technical Decisions

### D1. `toolpath/` module map (by current line ranges in `toolpath_sim.py`)

| Module | Contents | ~Lines |
| :--- | :--- | ---: |
| `errors.py` | `FrameCapExceededError`, `JobCancelled` | 45 |
| `progress.py` | `_local_reporter`, `_PHASE_WEIGHTS` | 60 |
| `results.py` | `ToolpathResult`, `GougeReport` | 45 |
| `collision_log.py` | `CollisionEventLog`, `MAX_EVENTS_PER_CODE`, `_joints_of`, `_pose_of`, `_max_events_per_code`, `_collision_log_header`, `_unreachable_event`, `_degrees_wrapped`, `soft_limit_runs` | 200 |
| `joints.py` | `TAU`, `EPS`, `_wrap_angle`, `_reachable_floor`, `_theta_grid`, `_azimuth_passes`, `_joint`, `validate_joint`, `_fk_frame`, `_frame_pose`, `_tip_joint`, `_joint_body` | 190 |
| `resample.py` | `max_engaged_displacement`, `sweep_length`, `RESAMPLE_*`, `_FrontierTooLarge`, `_joint_corners`, `_bisect_segments`, `_bisect_range`, `resample_path` | 250 |
| `sections.py` | `radial_profiles`, `shadow_radius`, `_vkey`, `_chain_loops`, `_clip_band`, `_split_closed_loop`, `_resample`, `section_polylines`, `section_contour` | 410 |
| `placement.py` | `finishing_phi`, `_melt_kerf`, `cutter_location`, `_pose_for_axis`, `tool_body_penetrates` | 90 |
| `gouges.py` | `GOUGE_*`, `_heated_gouge_samples`, `gouge_sample_poses`, `_gouge_at_pose`, the batched helpers, `_scan_gouges`, `_gouge_diagnostic`, `detect_gouges`, `detect_gouges_detailed` | 450 |
| `roughing.py` | `build_roughing` | 275 |
| `finishing.py` | `_safe_radius`, `_tool_body_clearance`, `_body_clear`, `_sample_poses`, `_clear_line`, `exit_moves`, `entry_moves`, `build_finishing` | 560 |
| `pipeline.py` | `generate_synthetic_carve_path` | 245 |

Exact placement follows the call graph. A helper used by only one module moves with it;
shared helpers go to the lowest layer that needs them. `toolpath/__init__.py` stays empty,
so the package is not a second facade.

### D2. `toolpath_sim.py` facade
It holds explicit `from toolpath.x import a, b` lines and an `__all__` listing every name
importers use today, including the private helpers the tests use. The name inventory is
generated at the start of phase 1 with a script over the importers. Mutable tunables
(`GOUGE_CHUNK_POSES`, `RESAMPLE_CHUNK_SEGMENTS`, `RESAMPLE_MAX_FRONTIER`) are re-exported
for reading only. Tests that patch them move to the defining module (D7).

### D3. Studio client module map

| Module | From `app.js` | Notes |
| :--- | :--- | :--- |
| `studio/context.js` | `state`, `dom` (and its id list), constants (`SLIDER_IDS`, code sets, `DEFAULT_CONFIG`, `JOB_*`), and a `view` object holding `renderer`, `scene`, `camera`, `controls`, `rig`, `wax` and `clock` | Exported `const` objects keep live shared state. The reassigned `let renderer` etc. become `view.renderer` etc. (the only expression edit allowed besides imports; listed in the AST report) |
| `studio/scene.js` | 190–358 | init, resize, render loop |
| `studio/decode.js` | 359–413 | pure: `decodeBase64`, `decodeColumns`; gains Node unit tests |
| `studio/api.js` | 414–525 | `requestJson`, health and presets loaders |
| `studio/model_panel.js` | 526–616 | presets, upload and preview |
| `studio/jobs.js` | 626–866 (job helpers) | `activeJob` moves to `context.view` or the module's own state; polling, acknowledge, failure text |
| `studio/simulation.js` | `sculptAndSimulate`, `loadSimulation`, `ClientLoadError` (from `ui-client-hardening`) | |
| `studio/transport.js` | 1024–1142 | |
| `studio/status.js` | 1143–1349 | status cells, faults, diagnostics, collision log |
| `studio/shell.js` | 1350–1581 | menus, tabs, dialogs, event wiring |
| `app.js` | 1582–1607 plus wiring | imports, callback registration, `start()`, the WebGL-error fallback |

Upward calls are injected by `app.js` at start-up through `context.hooks` (for example,
`status.showFault` needing `transport.pause`), which keeps the graph acyclic.

### D4. `kinematics.py` split
`machine_config.py` takes `ConfigError`, `_read_json`, `_merge_limits`, `merge_geometry`,
`validate_config` and `load_config`. `diagnostics.py` takes `Diagnostic` and
`DiagnosticCollector`. `kinematics.py` keeps FK/IK, joint validation, timing and
`build_trajectory`, and re-exports the moved names. `tool_model.load_config`'s lazy
`import kinematics` stays as it is.

### D5. `server.py` helpers
`server_support/models.py` takes the pydantic request models. `encoding.py` takes
`_column`, `_encode_trajectory` and `_encode_mesh`. `collision_report.py` takes
`_collision_log_target`, `_collision_report` and `_write_collision_log`. The guard, the
job store, the worker and the endpoints stay in `server.py`, because `toolpath-loading-bar`
places them there.

### D6. Test split (`tests/test_carver_sim.py` → by area)

| New file | Classes |
| :--- | :--- |
| `test_kinematics.py` | ConfigAndForwardKinematics, InverseKinematicsAndLimits, TipSpeedTimingAndSingularity, BatchedKinematics |
| `test_face_sculpt.py` | FacialSculpting, SignedDistanceConvention |
| `test_toolpath_pipeline.py` | SyntheticToolpaths, SyntheticToolpathsFullTarget, ProgressWeights, FinishingMemoryBudget |
| `test_head2.py` | Head2Target, Head2ToolpathBaseline |
| `test_collision_log.py` | CollisionEventLog, SoftLimitPostPass |
| `test_resample.py` | ResampleFrameCap, ResampleEquivalence |
| `test_gouges.py` | SampledGougeRuns, BatchedGougeEquivalence |
| `test_finishing.py` | FinishingHelpers, Patch10ToolpathRegressions |
| `test_server_api.py` | SimulationAPI, SimulationJobs, Patch10APIRegressions, CollisionLogAPI |
| `test_tiers.py` | Tiers, FixtureRelease (imports the default-tier classes from their new modules) |

Class names are unchanged: `face-sculpt-sim` names `TestSimulationAPI` and
`TestPatch10APIRegressions`. Shared helpers in the old file's preamble move to
`tests/_fixtures.py`. If one area file exceeds 900 lines, it splits by class.

### D7. Patching rule
Tests patch tunables on the defining module, for example
`patch.object(toolpath.gouges, "GOUGE_CHUNK_POSES", …)`. `tests/test_module_structure.py`
greps `tests/` for facade patches and fails on any.

### D8. Verification tooling
- **`scripts/check_moves.py`** (dev-only, committed). It parses the pre-change files from
  a given git revision and the new modules, matches definitions by qualified name, and
  compares `ast.dump(node, include_attributes=False)`. Differences limited to
  module-qualified names and the D3 `view.` rewrites are reported as allowed; anything else
  fails.
- **`tests/test_module_structure.py`.** Imports each `toolpath` module in a fresh
  subprocess (isolation), checks that the `toolpath_sim` facade exports the inventory and
  defines nothing, enforces the size budget, and applies the patching rule.
- **`tests/test_studio_modules.mjs`.** Builds the relative-import graph of
  `static/studio/*.js` and `static/app.js`, asserts it is acyclic, and unit-tests
  `decode.js`. Spec-scoped guards in `test_xp_ui_lint.mjs` are widened to iterate over
  every studio module.

## Risks / Trade-offs

- **[A test patches a facade attribute and silently becomes a no-op]** → D7's structure
  test, plus moving the three known patches in phase 2.
- **[A missed client import]** → ESLint `no-undef` fails the node lane, and the browser
  smoke test is the second net.
- **[Import cycles in Python]** (for example `gouges` ↔ `placement`) → layered placement
  (diagram) and the isolated-import test. Shared helpers move down, never up.
- **[`let` reassignments in `app.js` cannot be shared through ES `import` bindings]** →
  the `view` object (D3). It's the only non-import edit, and it's listed by the AST check.
- **[A large diff that is hard to review]** → five phases, each its own commit, with
  goldens, tiers and the AST report per phase. Reviewers read the AST report, not the move
  diff.
- **[Line numbers in archived OpenSpec docs go stale]** → Accepted. Archives are
  historical.

## Migration & Rollback Plan

The prerequisite is that `ui-client-hardening` is merged. The phases are:
1. `toolpath/` package plus the facade;
2. the test split and the patching rule;
3. the studio client split;
4. the `kinematics` and `server` helper extraction;
5. the size-budget and acyclic-graph tests.

Each phase is one commit and is independently revertible. Facades mean no importer
changes in phases 1 and 4, so reverting a phase is a clean `git revert`.

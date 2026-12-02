# Verification: decompose-monoliths

## 1. Executive Summary & Environment

| Item | Value |
| :--- | :--- |
| Change | `decompose-monoliths` (move-only decomposition of `toolpath_sim.py`, `tests/test_carver_sim.py`, `static/app.js`, `kinematics.py`, `server.py`) |
| Pre-change base | `406fc3248f9e3acad8e854ea5539433a19c44be9` (planning/handoff commit on top of `9ed23ad`, the merged `ui-client-hardening` PR #9) |
| Branch | `feat/decompose-monoliths` |
| Date | 2026-12-01 |
| Platform | Linux 5.15 aarch64 (goldens are aarch64-specific, `tests/_golden.py`) |
| Python | `.venv/bin/python` (shared virtualenv, NumPy 2.4 / trimesh 5.2) |
| Node | `node` + `npm run test:node` through `scripts/safe-test.sh --node` |
| Test runner | `scripts/safe-test.sh` only (AGENTS.md). Exit `75` = lock/memory floor, exit `4` = peak-RSS budget. |
| Heavy tier | `RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=6291456 scripts/safe-test.sh` (the AGENTS.md 8 GiB / 9,216 MiB floor is refused in this container; the 6 GiB cap keeps the floor at `max(4608, 6144+512) = 6656` MiB) |

Status: **complete** — all seven phases implemented, five commits, every tier green.

## 2. Baseline recorded before any change (task 1.1)

### Test counts per tier

| Tier | Command | Tests | Skipped | Result | peak_rss_mb | wall_s |
| :--- | :--- | ---: | ---: | :--- | ---: | ---: |
| default | `scripts/safe-test.sh` | 242 | 24 | `OK` | 479 | 218 |
| heavy | `RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=6291456 scripts/safe-test.sh` | 242 | 6 | `OK` | 478 | 267 |
| node | `scripts/safe-test.sh --node` | 46 | 1 | 45 pass / 0 fail | 249 | 79 |

Verbatim tails:

```
----------------------------------------------------------------------
Ran 242 tests in 217.276s

OK (skipped=24)
safe-test: status=0 peak_rss_mb=479 wall_s=218 tier=default
```

```
----------------------------------------------------------------------
Ran 242 tests in 266.541s

OK (skipped=6)
safe-test: status=0 peak_rss_mb=478 wall_s=267 tier=heavy
```

```
1..46
# tests 46
# suites 0
# pass 45
# fail 0
# cancelled 0
# skipped 1
# todo 0
safe-test: status=0 peak_rss_mb=249 wall_s=79 tier=default
```

### Golden digests (unchanged by this change)

| Golden | `sha256` | frames |
| :--- | :--- | ---: |
| `tests/fixtures/golden_short_stock.json` (default tier) | `0f4e51b0b2a84704326558ddd04847592e93aa0fda525fd5cb11baeceea686c0` | 36,415 |
| `tests/fixtures/golden_base_head.json` (heavy tier) | `5c461c67a16585217961a42a0c07c3dad739ff575f1ed482478ab1c2f8f1c7a1` | 85,004 |
| `tests/fixtures/golden_head_2.json` (heavy tier) | `15ea9d91234a93b696e7401f04970a8d7f5a8ed23a35b94200c978ce77e63935` | 94,435 |

### Test-count invariant

`242` tests in both the default and the heavy tier before the change. Phase 2 moves
tests between files and must keep the total; the only additions allowed afterwards are the
new structure tests (`tests/test_module_structure.py`, and `tests/test_studio_modules.mjs`
in the node lane).

## 3. Phase 1 — `toolpath/` package and the `toolpath_sim` facade (tasks 1.x, 2.1–2.3)

Commit: `27294a5`.

### What moved

`toolpath_sim.py` (2,759 lines, 151 definitions) became `toolpath/` with twelve
single-concern modules plus a 91-line facade. Every definition was copied by exact source
span (the lines from the end of the previous definition to the end of this one), so leading
comments and docstrings moved with their definition. Nothing was retyped.

| New module | Contents (moved verbatim) | Lines |
| :--- | :--- | ---: |
| `toolpath/__init__.py` | docstring only — deliberately not a second facade | 1 |
| `toolpath/errors.py` | `FrameCapExceededError`, `JobCancelled` | 29 |
| `toolpath/progress.py` | `_PHASE_WEIGHTS`, `_local_reporter` | 46 |
| `toolpath/results.py` | `ToolpathResult`, `GougeReport` | 30 |
| `toolpath/collision_log.py` | `MAX_EVENTS_PER_CODE`, `CollisionEventLog`, the log helpers, `soft_limit_runs` | 204 |
| `toolpath/joints.py` | `TAU`, `EPS`, joint/angle helpers, `validate_joint`, `_fk_frame`, `_frame_pose`, `_tip_joint`, `_joint_body` | 209 |
| `toolpath/resample.py` | displacement/sweep helpers, `RESAMPLE_*`, `RESAMPLE_STATS`, `_FrontierTooLarge`, bisection, `resample_path` | 276 |
| `toolpath/sections.py` | `radial_profiles`, `shadow_radius`, loop helpers, `section_polylines`, `section_contour` | 423 |
| `toolpath/placement.py` | `finishing_phi`, `_melt_kerf`, `cutter_location`, `_pose_for_axis`, `tool_body_penetrates` | 99 |
| `toolpath/gouges.py` | `GOUGE_*`, sampled poses, batched helpers, `detect_gouges`, `detect_gouges_detailed` | 471 |
| `toolpath/roughing.py` | `build_roughing` | 287 |
| `toolpath/finishing.py` | `_safe_radius` … `build_finishing` | 527 |
| `toolpath/pipeline.py` | `generate_synthetic_carve_path` | 267 |
| `toolpath_sim.py` (facade) | docstring, `from toolpath.x import …`, `__all__` (36 names) | 91 |

`toolpath_sim.__all__` is the inventory in `tests/fixtures/facade_inventory.json`: every
name `server.py`, `scripts/sweep_path.py`, `tests/test_carver_sim.py` and the five
`tests/_*.py` tools reach — including the private helpers the tests use
(`_frame_pose`, `_gouge_at_pose`, `_gouge_diagnostic`, `_gouge_local_table`,
`_gouge_pose_samples`, `_heated_gouge_samples`, `_local_reporter`, `_pose_for_axis`,
`_pose_of`, `_shrink_samples`) and the mutable tunables re-exported for reading
(`GOUGE_CHUNK_POSES`, `GOUGE_STRIDE_BY_STAGE`, `RESAMPLE_CHUNK_SEGMENTS`,
`RESAMPLE_MAX_FRONTIER`, `RESAMPLE_STATS`).

Two names the static scan found were dropped from the inventory because they do not exist
today either: `toolpath_sim.__file__` (a module attribute, not an export) and
`toolpath_sim._subdivide_segment` (only reached from the dead branch of
`tests/_probe_shim.install()`, which `hasattr(toolpath_sim, "RESAMPLE_STATS")` always
skips). Five names that the tests reach through `getattr(toolpath_sim, name)` in
`TestFinishingHelpers.helper(...)` (`cutter_location`, `exit_moves`, `section_polylines`,
`tool_body_penetrates`) were added by scanning the `helper("…")` call sites.

### One allowed difference (module-qualified names only)

`generate_synthetic_carve_path` is the only definition whose AST changed, and only where
it calls a phase function: `build_roughing` → `roughing.build_roughing`,
`build_finishing` → `finishing.build_finishing`, `resample_path` → `resample.resample_path`,
`detect_gouges_detailed` → `gouges.detect_gouges_detailed`,
`soft_limit_runs` → `collision_log_module.soft_limit_runs`. Without the qualification a
test that patches the defining module (`toolpath.roughing.build_roughing`) would be a
silent no-op — exactly the failure mode D7 exists to prevent. `check_moves.py` reports it
as `allowed … (qualified names only)`; every other definition is byte-identical.

### `check_moves.py` report (phase 1)

```
allowed    generate_synthetic_carve_path: toolpath_sim.py -> toolpath/pipeline.py (qualified names only)
check-moves: unchanged=224 allowed=1 mismatched=0 missing=0 added=0 duplicated=0
check-moves: OK
```

(The full report lists all 225 definitions; 224 are `unchanged` and the one `allowed` line
is the pipeline above. `mismatched=0 missing=0 added=0`. The complete output is in
Appendix A.1.)

### Test runs (phase 1)

```
scripts/safe-test.sh
Ran 252 tests in 223.490s
FAILED (failures=2, skipped=24)
safe-test: status=1 peak_rss_mb=479 wall_s=224 tier=default
```
The two failures are the expected red guards: `test_no_module_or_test_file_is_over_budget`
(phase 2–4 files still over budget) and, at that point, the patch-rule test (fixed in the
same commit by moving the patches to the defining modules).

```
RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=6291456 scripts/safe-test.sh
test_output_matches_the_golden_digest (test_carver_sim.TestHead2ToolpathBaseline…) ... ok
test_output_matches_the_golden_digest (test_carver_sim.TestSyntheticToolpaths…) ... ok
test_output_matches_the_golden_digest (test_carver_sim.TestSyntheticToolpathsFullTarget…) ... ok
Ran 252 tests in 271.272s
FAILED (failures=1, skipped=6)
safe-test: status=1 peak_rss_mb=479 wall_s=272 tier=heavy
```
All three goldens match; the only failure is the size budget (unchanged by this phase).

## Appendix A — verbatim `check_moves.py` reports

### A.1 Phase 1

```
unchanged  CollisionEventLog: toolpath_sim.py -> toolpath/collision_log.py
unchanged  CollisionEventLog.__init__: toolpath_sim.py -> toolpath/collision_log.py
unchanged  CollisionEventLog.add_run: toolpath_sim.py -> toolpath/collision_log.py
unchanged  CollisionEventLog.as_dict: toolpath_sim.py -> toolpath/collision_log.py
unchanged  ConfigError: kinematics.py -> kinematics.py
unchanged  Diagnostic: kinematics.py -> kinematics.py
unchanged  Diagnostic.as_dict: kinematics.py -> kinematics.py
unchanged  DiagnosticCollector: kinematics.py -> kinematics.py
unchanged  DiagnosticCollector.__init__: kinematics.py -> kinematics.py
unchanged  DiagnosticCollector.add: kinematics.py -> kinematics.py
unchanged  DiagnosticCollector.as_list: kinematics.py -> kinematics.py
unchanged  DiagnosticCollector.extend: kinematics.py -> kinematics.py
unchanged  DiagnosticCollector.has: kinematics.py -> kinematics.py
unchanged  DiagnosticCollector.has_error: kinematics.py -> kinematics.py
unchanged  ForwardKinematics: kinematics.py -> kinematics.py
unchanged  ForwardKinematicsBatch: kinematics.py -> kinematics.py
unchanged  FrameCapExceededError: toolpath_sim.py -> toolpath/errors.py
unchanged  FrameCapExceededError.__init__: toolpath_sim.py -> toolpath/errors.py
unchanged  FrameCapExceededError.diagnostic: toolpath_sim.py -> toolpath/errors.py
unchanged  GougeReport: toolpath_sim.py -> toolpath/results.py
unchanged  InverseKinematics: kinematics.py -> kinematics.py
unchanged  InverseKinematics.ok: kinematics.py -> kinematics.py
unchanged  JobCancelled: toolpath_sim.py -> toolpath/errors.py
unchanged  SimulationRequest: server.py -> server.py
unchanged  StockCfg: server.py -> server.py
unchanged  ToolCfg: server.py -> server.py
unchanged  ToolpathResult: toolpath_sim.py -> toolpath/results.py
unchanged  _FrontierTooLarge: toolpath_sim.py -> toolpath/resample.py
unchanged  _azimuth_passes: toolpath_sim.py -> toolpath/joints.py
unchanged  _bisect_range: toolpath_sim.py -> toolpath/resample.py
unchanged  _bisect_segments: toolpath_sim.py -> toolpath/resample.py
unchanged  _body_clear: toolpath_sim.py -> toolpath/finishing.py
unchanged  _chain_loops: toolpath_sim.py -> toolpath/sections.py
unchanged  _chain_loops.walk: toolpath_sim.py -> toolpath/sections.py
unchanged  _clear_line: toolpath_sim.py -> toolpath/finishing.py
unchanged  _clip_band: toolpath_sim.py -> toolpath/sections.py
unchanged  _clip_band.close: toolpath_sim.py -> toolpath/sections.py
unchanged  _clip_band.crossing_parameters: toolpath_sim.py -> toolpath/sections.py
unchanged  _clip_band.inside: toolpath_sim.py -> toolpath/sections.py
unchanged  _clip_band.mix_normal: toolpath_sim.py -> toolpath/sections.py
unchanged  _clip_band.push: toolpath_sim.py -> toolpath/sections.py
unchanged  _collision_log_header: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _collision_log_target: server.py -> server.py
unchanged  _collision_report: server.py -> server.py
unchanged  _column: server.py -> server.py
unchanged  _deep_merge: server.py -> server.py
unchanged  _degrees_wrapped: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _encode_mesh: server.py -> server.py
unchanged  _encode_trajectory: server.py -> server.py
unchanged  _encode_trajectory.scalar: server.py -> server.py
unchanged  _encode_trajectory.vectors: server.py -> server.py
unchanged  _error_detail: server.py -> server.py
unchanged  _finish_job: server.py -> server.py
unchanged  _finite: kinematics.py -> kinematics.py
unchanged  _fk_frame: toolpath_sim.py -> toolpath/joints.py
unchanged  _frame_fk: kinematics.py -> kinematics.py
unchanged  _frame_pose: toolpath_sim.py -> toolpath/joints.py
unchanged  _gouge_at_pose: toolpath_sim.py -> toolpath/gouges.py
unchanged  _gouge_candidates: toolpath_sim.py -> toolpath/gouges.py
unchanged  _gouge_depth: toolpath_sim.py -> toolpath/gouges.py
unchanged  _gouge_diagnostic: toolpath_sim.py -> toolpath/gouges.py
unchanged  _gouge_local_table: toolpath_sim.py -> toolpath/gouges.py
unchanged  _gouge_pose_samples: toolpath_sim.py -> toolpath/gouges.py
unchanged  _heated_gouge_samples: toolpath_sim.py -> toolpath/gouges.py
unchanged  _heated_gouge_samples.point: toolpath_sim.py -> toolpath/gouges.py
unchanged  _job_progress: server.py -> server.py
unchanged  _job_progress.on_progress: server.py -> server.py
unchanged  _joint: toolpath_sim.py -> toolpath/joints.py
unchanged  _joint_body: toolpath_sim.py -> toolpath/joints.py
unchanged  _joint_corners: toolpath_sim.py -> toolpath/resample.py
unchanged  _joints_of: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _local_reporter: toolpath_sim.py -> toolpath/progress.py
unchanged  _local_reporter.report: toolpath_sim.py -> toolpath/progress.py
unchanged  _max_events_per_code: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _melt_kerf: toolpath_sim.py -> toolpath/placement.py
unchanged  _merge_limits: kinematics.py -> kinematics.py
unchanged  _monotonic: server.py -> server.py
unchanged  _new_job: server.py -> server.py
unchanged  _overrides: server.py -> server.py
unchanged  _pose_for_axis: toolpath_sim.py -> toolpath/placement.py
unchanged  _pose_of: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _preflight: server.py -> server.py
unchanged  _project_normal: kinematics.py -> kinematics.py
unchanged  _prune_jobs: server.py -> server.py
unchanged  _reachable_floor: toolpath_sim.py -> toolpath/joints.py
unchanged  _read_json: kinematics.py -> kinematics.py
unchanged  _resample: toolpath_sim.py -> toolpath/sections.py
unchanged  _resample.sample: toolpath_sim.py -> toolpath/sections.py
unchanged  _resolve_preset_mesh: server.py -> server.py
unchanged  _run_job: server.py -> server.py
unchanged  _run_sculpt_and_sim: server.py -> server.py
unchanged  _run_sculpt_and_sim.emit: server.py -> server.py
unchanged  _safe_radius: toolpath_sim.py -> toolpath/finishing.py
unchanged  _sample_poses: toolpath_sim.py -> toolpath/finishing.py
unchanged  _scan_gouges: toolpath_sim.py -> toolpath/gouges.py
unchanged  _shrink_samples: toolpath_sim.py -> toolpath/gouges.py
unchanged  _split_closed_loop: toolpath_sim.py -> toolpath/sections.py
unchanged  _split_closed_loop.arc: toolpath_sim.py -> toolpath/sections.py
unchanged  _split_closed_loop.descents: toolpath_sim.py -> toolpath/sections.py
unchanged  _start_job_worker: server.py -> server.py
unchanged  _theta_grid: toolpath_sim.py -> toolpath/joints.py
unchanged  _tip_joint: toolpath_sim.py -> toolpath/joints.py
unchanged  _tool_body_clearance: toolpath_sim.py -> toolpath/finishing.py
unchanged  _unreachable_event: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _unreachable_event.span: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _validation_error: server.py -> server.py
unchanged  _vkey: toolpath_sim.py -> toolpath/sections.py
unchanged  _wrap_angle: toolpath_sim.py -> toolpath/joints.py
unchanged  _wrap_deg: kinematics.py -> kinematics.py
unchanged  _write_collision_log: server.py -> server.py
unchanged  build_finishing: toolpath_sim.py -> toolpath/finishing.py
unchanged  build_finishing.link: toolpath_sim.py -> toolpath/finishing.py
unchanged  build_roughing: toolpath_sim.py -> toolpath/roughing.py
unchanged  build_trajectory: kinematics.py -> kinematics.py
unchanged  cutter_location: toolpath_sim.py -> toolpath/placement.py
unchanged  detect_gouges: toolpath_sim.py -> toolpath/gouges.py
unchanged  detect_gouges_detailed: toolpath_sim.py -> toolpath/gouges.py
unchanged  entry_moves: toolpath_sim.py -> toolpath/finishing.py
unchanged  exit_moves: toolpath_sim.py -> toolpath/finishing.py
unchanged  finishing_phi: toolpath_sim.py -> toolpath/placement.py
unchanged  forward_kinematics: kinematics.py -> kinematics.py
unchanged  forward_kinematics_batch: kinematics.py -> kinematics.py
unchanged  generate_synthetic_carve_path.close_broadside_run: toolpath_sim.py -> toolpath/pipeline.py
unchanged  generate_synthetic_carve_path.phase_sink: toolpath_sim.py -> toolpath/pipeline.py
unchanged  generate_synthetic_carve_path.phase_sink.report: toolpath_sim.py -> toolpath/pipeline.py
unchanged  gouge_sample_poses: toolpath_sim.py -> toolpath/gouges.py
unchanged  health: server.py -> server.py
unchanged  inverse_kinematics_with_policy: kinematics.py -> kinematics.py
unchanged  load_config: kinematics.py -> kinematics.py
unchanged  max_engaged_displacement: toolpath_sim.py -> toolpath/resample.py
unchanged  merge_geometry: kinematics.py -> kinematics.py
unchanged  phi_selection_policy: kinematics.py -> kinematics.py
unchanged  presets: server.py -> server.py
unchanged  radial_profiles: toolpath_sim.py -> toolpath/sections.py
unchanged  resample_path: toolpath_sim.py -> toolpath/resample.py
unchanged  sculpt_and_sim: server.py -> server.py
unchanged  sculpt_and_sim_job: server.py -> server.py
unchanged  sculpt_and_sim_job_cancel: server.py -> server.py
unchanged  sculpt_and_sim_job_result: server.py -> server.py
unchanged  sculpt_and_sim_job_status: server.py -> server.py
unchanged  section_contour: toolpath_sim.py -> toolpath/sections.py
unchanged  section_polylines: toolpath_sim.py -> toolpath/sections.py
unchanged  segment_timing: kinematics.py -> kinematics.py
unchanged  shadow_radius: toolpath_sim.py -> toolpath/sections.py
unchanged  soft_limit_runs: toolpath_sim.py -> toolpath/collision_log.py
unchanged  sweep_length: toolpath_sim.py -> toolpath/resample.py
unchanged  tool_body_penetrates: toolpath_sim.py -> toolpath/placement.py
unchanged  validate_config: kinematics.py -> kinematics.py
unchanged  validate_joint: toolpath_sim.py -> toolpath/joints.py
unchanged  validate_joints: kinematics.py -> kinematics.py
unchanged  ClientLoadError: static/app.js -> static/app.js
unchanged  acknowledgeJob: static/app.js -> static/app.js
unchanged  addPreviewGeometry: static/app.js -> static/app.js
unchanged  anyMenuOpen: static/app.js -> static/app.js
unchanged  appendDiagnostic: static/app.js -> static/app.js
unchanged  applyMachineDetail: static/app.js -> static/app.js
unchanged  applySlidersEnabled: static/app.js -> static/app.js
unchanged  applyUploadLimits: static/app.js -> static/app.js
unchanged  attachPageHide: static/app.js -> static/app.js
unchanged  carveToEnd: static/app.js -> static/app.js
unchanged  clearPreview: static/app.js -> static/app.js
unchanged  closeHelpDialog: static/app.js -> static/app.js
unchanged  closeMenus: static/app.js -> static/app.js
unchanged  collisionReport: static/app.js -> static/app.js
unchanged  copyCollisionJson: static/app.js -> static/app.js
unchanged  decodeBase64: static/app.js -> static/app.js
unchanged  decodeColumns: static/app.js -> static/app.js
unchanged  detachPageHide: static/app.js -> static/app.js
unchanged  downloadCollisionJson: static/app.js -> static/app.js
unchanged  enrichCollisionRun: static/app.js -> static/app.js
unchanged  fetchJobResult: static/app.js -> static/app.js
unchanged  frameAt: static/app.js -> static/app.js
unchanged  framePreview: static/app.js -> static/app.js
unchanged  handleCollision: static/app.js -> static/app.js
unchanged  handleCustomFile: static/app.js -> static/app.js
unchanged  handleRigEvent: static/app.js -> static/app.js
unchanged  handleWaxStatus: static/app.js -> static/app.js
unchanged  hideProcessingOverlay: static/app.js -> static/app.js
unchanged  initScene: static/app.js -> static/app.js
unchanged  jobErrorText: static/app.js -> static/app.js
unchanged  jobFailureMessage: static/app.js -> static/app.js
unchanged  jobRequest: static/app.js -> static/app.js
unchanged  loadLimits: static/app.js -> static/app.js
unchanged  loadPresets: static/app.js -> static/app.js
unchanged  loadSimulation: static/app.js -> static/app.js
unchanged  openHelpDialog: static/app.js -> static/app.js
unchanged  openMenu: static/app.js -> static/app.js
unchanged  pause: static/app.js -> static/app.js
unchanged  phaseLabel: static/app.js -> static/app.js
unchanged  play: static/app.js -> static/app.js
unchanged  pollJob: static/app.js -> static/app.js
unchanged  populatePresetMenu: static/app.js -> static/app.js
unchanged  previewThreeMf: static/app.js -> static/app.js
unchanged  renderCollisionLog: static/app.js -> static/app.js
unchanged  renderDiagnostics: static/app.js -> static/app.js
unchanged  reportClientLoadFailure: static/app.js -> static/app.js
unchanged  reportJobFailure: static/app.js -> static/app.js
unchanged  requestJson: static/app.js -> static/app.js
unchanged  resetProgress: static/app.js -> static/app.js
unchanged  resize: static/app.js -> static/app.js
unchanged  scrubTo: static/app.js -> static/app.js
unchanged  sculptAndSimulate: static/app.js -> static/app.js
unchanged  selectPreset: static/app.js -> static/app.js
unchanged  setProgressLabel: static/app.js -> static/app.js
unchanged  setStatusState: static/app.js -> static/app.js
unchanged  setStatusText: static/app.js -> static/app.js
unchanged  showFault: static/app.js -> static/app.js
unchanged  showProcessingOverlay: static/app.js -> static/app.js
unchanged  start: static/app.js -> static/app.js
unchanged  stepBy: static/app.js -> static/app.js
unchanged  stockPresetValue: static/app.js -> static/app.js
unchanged  switchMobileTab: static/app.js -> static/app.js
unchanged  syncSliderOutputs: static/app.js -> static/app.js
unchanged  tick: static/app.js -> static/app.js
unchanged  togglePlay: static/app.js -> static/app.js
unchanged  updateProgress: static/app.js -> static/app.js
unchanged  updateProgressElapsed: static/app.js -> static/app.js
unchanged  updateProvenance: static/app.js -> static/app.js
unchanged  updateRigAt: static/app.js -> static/app.js
unchanged  updateStatusCells: static/app.js -> static/app.js
unchanged  updateUnassignedNote: static/app.js -> static/app.js
unchanged  waitForNextPoll: static/app.js -> static/app.js
unchanged  wakeActiveJob: static/app.js -> static/app.js
unchanged  wireEvents: static/app.js -> static/app.js
allowed    generate_synthetic_carve_path: toolpath_sim.py -> toolpath/pipeline.py (qualified names only)
check-moves: unchanged=224 allowed=1 mismatched=0 missing=0 added=0 duplicated=0
check-moves: OK
```

## 4. Phase 2 — test split (tasks 3.1–3.4)

Commit: `2fafafb`.

`tests/test_carver_sim.py` (3,066 lines, 27 classes, 131 `test_*` methods) became ten area
files. Class names, method names and bodies are unchanged; the file was split by class,
with each class's source text copied whole.

| New test file | Classes | Tests | Lines |
| :--- | :--- | ---: | ---: |
| `tests/test_kinematics.py` | TestConfigAndForwardKinematics, TestInverseKinematicsAndLimits, TestTipSpeedTimingAndSingularity, TestBatchedKinematics | 25 | 462 |
| `tests/test_face_sculpt.py` | TestFacialSculpting, TestSignedDistanceConvention | 6 | 108 |
| `tests/test_toolpath_pipeline.py` | TestSyntheticToolpaths, TestSyntheticToolpathsFullTarget, TestProgressWeights, TestFinishingMemoryBudget | 32 | 553 |
| `tests/test_head2.py` | TestHead2Target, TestHead2ToolpathBaseline | 9 | 237 |
| `tests/test_collision_log.py` | TestCollisionEventLog, TestSoftLimitPostPass | 6 | 109 |
| `tests/test_resample.py` | TestResampleFrameCap, TestResampleEquivalence | 10 | 174 |
| `tests/test_gouges.py` | TestSampledGougeRuns, TestBatchedGougeEquivalence | 10 | 228 |
| `tests/test_finishing.py` | TestFinishingHelpers, TestPatch10ToolpathRegressions | 17 | 493 |
| `tests/test_server_api.py` | TestSimulationAPI, TestSimulationJobs, TestPatch10APIRegressions, TestCollisionLogAPI | 25 | 723 |
| `tests/test_tiers.py` | TestTiers, TestFixtureRelease | 4 | 143 |
| **total** | **27 classes (unchanged)** | **144** | |

144 = 131 `test_*` methods + the 13 `TestSyntheticToolpaths` methods that
`TestSyntheticToolpathsFullTarget` inherits, which is exactly the count the old single
file produced. Nothing was dropped, renamed or rewritten.

Shared preamble helpers moved to `tests/_fixtures.py`: `load_config`, `GOLDEN_DIR`,
`_FakeNeedle` (used by two area files), `SLIDERS_DEMO`, `_demo_params`. Area-local helpers
stayed with their file (`fk_frame`, `HW_FIXTURE`, `CONFIG_PATH`,
`engaged_cone_displacement` in `test_kinematics.py`; `_stub_toolpath_result` in
`test_server_api.py`; `_real_target_signatures`, `_is_real_target` in `test_tiers.py`;
`_tool_body_points` in `test_finishing.py`).

`TestTiers` imports the four default-tier classes **through their modules**
(`test_toolpath_pipeline.TestSyntheticToolpaths`, …). Importing the class objects directly
made `unittest` discovery collect them twice — once from the defining file and once as an
attribute of `test_tiers` — which inflated the run to 280 tests. Module-qualified
references keep the run at 252.

`AGENTS.md`'s targeted-run example now names `tests/test_toolpath_pipeline.py` (the
`test_carver_sim.py` file no longer exists).

### Test runs (phase 2)

```
scripts/safe-test.sh
Ran 252 tests in 226.736s
FAILED (failures=1, skipped=24)
safe-test: status=1 peak_rss_mb=458 wall_s=228 tier=default
```

```
RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=6291456 scripts/safe-test.sh
test_output_matches_the_golden_digest (test_head2.TestHead2ToolpathBaseline…) ... ok
test_output_matches_the_golden_digest (test_toolpath_pipeline.TestSyntheticToolpaths…) ... ok
test_output_matches_the_golden_digest (test_toolpath_pipeline.TestSyntheticToolpathsFullTarget…) ... ok
Ran 252 tests in 271.574s
FAILED (failures=1, skipped=6)
safe-test: status=1 peak_rss_mb=506 wall_s=272 tier=heavy
```

252 = 242 (baseline) + 10 new structure tests, in both tiers: the test-count invariant
holds. The single failure in each run is `test_no_module_or_test_file_is_over_budget`,
which stays red until phases 3–4 shrink `app.js`, `kinematics.py` and `server.py`.

### `check_moves.py` (phase 2)

Phase 2 touched only `tests/`; the Python report is byte-identical to phase 1
(`unchanged=224 allowed=1`). Full output in Appendix A.2.

### A.2 Phase 2

```
unchanged  CollisionEventLog: toolpath_sim.py -> toolpath/collision_log.py
unchanged  CollisionEventLog.__init__: toolpath_sim.py -> toolpath/collision_log.py
unchanged  CollisionEventLog.add_run: toolpath_sim.py -> toolpath/collision_log.py
unchanged  CollisionEventLog.as_dict: toolpath_sim.py -> toolpath/collision_log.py
unchanged  ConfigError: kinematics.py -> kinematics.py
unchanged  Diagnostic: kinematics.py -> kinematics.py
unchanged  Diagnostic.as_dict: kinematics.py -> kinematics.py
unchanged  DiagnosticCollector: kinematics.py -> kinematics.py
unchanged  DiagnosticCollector.__init__: kinematics.py -> kinematics.py
unchanged  DiagnosticCollector.add: kinematics.py -> kinematics.py
unchanged  DiagnosticCollector.as_list: kinematics.py -> kinematics.py
unchanged  DiagnosticCollector.extend: kinematics.py -> kinematics.py
unchanged  DiagnosticCollector.has: kinematics.py -> kinematics.py
unchanged  DiagnosticCollector.has_error: kinematics.py -> kinematics.py
unchanged  ForwardKinematics: kinematics.py -> kinematics.py
unchanged  ForwardKinematicsBatch: kinematics.py -> kinematics.py
unchanged  FrameCapExceededError: toolpath_sim.py -> toolpath/errors.py
unchanged  FrameCapExceededError.__init__: toolpath_sim.py -> toolpath/errors.py
unchanged  FrameCapExceededError.diagnostic: toolpath_sim.py -> toolpath/errors.py
unchanged  GougeReport: toolpath_sim.py -> toolpath/results.py
unchanged  InverseKinematics: kinematics.py -> kinematics.py
unchanged  InverseKinematics.ok: kinematics.py -> kinematics.py
unchanged  JobCancelled: toolpath_sim.py -> toolpath/errors.py
unchanged  SimulationRequest: server.py -> server.py
unchanged  StockCfg: server.py -> server.py
unchanged  ToolCfg: server.py -> server.py
unchanged  ToolpathResult: toolpath_sim.py -> toolpath/results.py
unchanged  _FrontierTooLarge: toolpath_sim.py -> toolpath/resample.py
unchanged  _azimuth_passes: toolpath_sim.py -> toolpath/joints.py
unchanged  _bisect_range: toolpath_sim.py -> toolpath/resample.py
unchanged  _bisect_segments: toolpath_sim.py -> toolpath/resample.py
unchanged  _body_clear: toolpath_sim.py -> toolpath/finishing.py
unchanged  _chain_loops: toolpath_sim.py -> toolpath/sections.py
unchanged  _chain_loops.walk: toolpath_sim.py -> toolpath/sections.py
unchanged  _clear_line: toolpath_sim.py -> toolpath/finishing.py
unchanged  _clip_band: toolpath_sim.py -> toolpath/sections.py
unchanged  _clip_band.close: toolpath_sim.py -> toolpath/sections.py
unchanged  _clip_band.crossing_parameters: toolpath_sim.py -> toolpath/sections.py
unchanged  _clip_band.inside: toolpath_sim.py -> toolpath/sections.py
unchanged  _clip_band.mix_normal: toolpath_sim.py -> toolpath/sections.py
unchanged  _clip_band.push: toolpath_sim.py -> toolpath/sections.py
unchanged  _collision_log_header: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _collision_log_target: server.py -> server.py
unchanged  _collision_report: server.py -> server.py
unchanged  _column: server.py -> server.py
unchanged  _deep_merge: server.py -> server.py
unchanged  _degrees_wrapped: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _encode_mesh: server.py -> server.py
unchanged  _encode_trajectory: server.py -> server.py
unchanged  _encode_trajectory.scalar: server.py -> server.py
unchanged  _encode_trajectory.vectors: server.py -> server.py
unchanged  _error_detail: server.py -> server.py
unchanged  _finish_job: server.py -> server.py
unchanged  _finite: kinematics.py -> kinematics.py
unchanged  _fk_frame: toolpath_sim.py -> toolpath/joints.py
unchanged  _frame_fk: kinematics.py -> kinematics.py
unchanged  _frame_pose: toolpath_sim.py -> toolpath/joints.py
unchanged  _gouge_at_pose: toolpath_sim.py -> toolpath/gouges.py
unchanged  _gouge_candidates: toolpath_sim.py -> toolpath/gouges.py
unchanged  _gouge_depth: toolpath_sim.py -> toolpath/gouges.py
unchanged  _gouge_diagnostic: toolpath_sim.py -> toolpath/gouges.py
unchanged  _gouge_local_table: toolpath_sim.py -> toolpath/gouges.py
unchanged  _gouge_pose_samples: toolpath_sim.py -> toolpath/gouges.py
unchanged  _heated_gouge_samples: toolpath_sim.py -> toolpath/gouges.py
unchanged  _heated_gouge_samples.point: toolpath_sim.py -> toolpath/gouges.py
unchanged  _job_progress: server.py -> server.py
unchanged  _job_progress.on_progress: server.py -> server.py
unchanged  _joint: toolpath_sim.py -> toolpath/joints.py
unchanged  _joint_body: toolpath_sim.py -> toolpath/joints.py
unchanged  _joint_corners: toolpath_sim.py -> toolpath/resample.py
unchanged  _joints_of: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _local_reporter: toolpath_sim.py -> toolpath/progress.py
unchanged  _local_reporter.report: toolpath_sim.py -> toolpath/progress.py
unchanged  _max_events_per_code: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _melt_kerf: toolpath_sim.py -> toolpath/placement.py
unchanged  _merge_limits: kinematics.py -> kinematics.py
unchanged  _monotonic: server.py -> server.py
unchanged  _new_job: server.py -> server.py
unchanged  _overrides: server.py -> server.py
unchanged  _pose_for_axis: toolpath_sim.py -> toolpath/placement.py
unchanged  _pose_of: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _preflight: server.py -> server.py
unchanged  _project_normal: kinematics.py -> kinematics.py
unchanged  _prune_jobs: server.py -> server.py
unchanged  _reachable_floor: toolpath_sim.py -> toolpath/joints.py
unchanged  _read_json: kinematics.py -> kinematics.py
unchanged  _resample: toolpath_sim.py -> toolpath/sections.py
unchanged  _resample.sample: toolpath_sim.py -> toolpath/sections.py
unchanged  _resolve_preset_mesh: server.py -> server.py
unchanged  _run_job: server.py -> server.py
unchanged  _run_sculpt_and_sim: server.py -> server.py
unchanged  _run_sculpt_and_sim.emit: server.py -> server.py
unchanged  _safe_radius: toolpath_sim.py -> toolpath/finishing.py
unchanged  _sample_poses: toolpath_sim.py -> toolpath/finishing.py
unchanged  _scan_gouges: toolpath_sim.py -> toolpath/gouges.py
unchanged  _shrink_samples: toolpath_sim.py -> toolpath/gouges.py
unchanged  _split_closed_loop: toolpath_sim.py -> toolpath/sections.py
unchanged  _split_closed_loop.arc: toolpath_sim.py -> toolpath/sections.py
unchanged  _split_closed_loop.descents: toolpath_sim.py -> toolpath/sections.py
unchanged  _start_job_worker: server.py -> server.py
unchanged  _theta_grid: toolpath_sim.py -> toolpath/joints.py
unchanged  _tip_joint: toolpath_sim.py -> toolpath/joints.py
unchanged  _tool_body_clearance: toolpath_sim.py -> toolpath/finishing.py
unchanged  _unreachable_event: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _unreachable_event.span: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _validation_error: server.py -> server.py
unchanged  _vkey: toolpath_sim.py -> toolpath/sections.py
unchanged  _wrap_angle: toolpath_sim.py -> toolpath/joints.py
unchanged  _wrap_deg: kinematics.py -> kinematics.py
unchanged  _write_collision_log: server.py -> server.py
unchanged  build_finishing: toolpath_sim.py -> toolpath/finishing.py
unchanged  build_finishing.link: toolpath_sim.py -> toolpath/finishing.py
unchanged  build_roughing: toolpath_sim.py -> toolpath/roughing.py
unchanged  build_trajectory: kinematics.py -> kinematics.py
unchanged  cutter_location: toolpath_sim.py -> toolpath/placement.py
unchanged  detect_gouges: toolpath_sim.py -> toolpath/gouges.py
unchanged  detect_gouges_detailed: toolpath_sim.py -> toolpath/gouges.py
unchanged  entry_moves: toolpath_sim.py -> toolpath/finishing.py
unchanged  exit_moves: toolpath_sim.py -> toolpath/finishing.py
unchanged  finishing_phi: toolpath_sim.py -> toolpath/placement.py
unchanged  forward_kinematics: kinematics.py -> kinematics.py
unchanged  forward_kinematics_batch: kinematics.py -> kinematics.py
unchanged  generate_synthetic_carve_path.close_broadside_run: toolpath_sim.py -> toolpath/pipeline.py
unchanged  generate_synthetic_carve_path.phase_sink: toolpath_sim.py -> toolpath/pipeline.py
unchanged  generate_synthetic_carve_path.phase_sink.report: toolpath_sim.py -> toolpath/pipeline.py
unchanged  gouge_sample_poses: toolpath_sim.py -> toolpath/gouges.py
unchanged  health: server.py -> server.py
unchanged  inverse_kinematics_with_policy: kinematics.py -> kinematics.py
unchanged  load_config: kinematics.py -> kinematics.py
unchanged  max_engaged_displacement: toolpath_sim.py -> toolpath/resample.py
unchanged  merge_geometry: kinematics.py -> kinematics.py
unchanged  phi_selection_policy: kinematics.py -> kinematics.py
unchanged  presets: server.py -> server.py
unchanged  radial_profiles: toolpath_sim.py -> toolpath/sections.py
unchanged  resample_path: toolpath_sim.py -> toolpath/resample.py
unchanged  sculpt_and_sim: server.py -> server.py
unchanged  sculpt_and_sim_job: server.py -> server.py
unchanged  sculpt_and_sim_job_cancel: server.py -> server.py
unchanged  sculpt_and_sim_job_result: server.py -> server.py
unchanged  sculpt_and_sim_job_status: server.py -> server.py
unchanged  section_contour: toolpath_sim.py -> toolpath/sections.py
unchanged  section_polylines: toolpath_sim.py -> toolpath/sections.py
unchanged  segment_timing: kinematics.py -> kinematics.py
unchanged  shadow_radius: toolpath_sim.py -> toolpath/sections.py
unchanged  soft_limit_runs: toolpath_sim.py -> toolpath/collision_log.py
unchanged  sweep_length: toolpath_sim.py -> toolpath/resample.py
unchanged  tool_body_penetrates: toolpath_sim.py -> toolpath/placement.py
unchanged  validate_config: kinematics.py -> kinematics.py
unchanged  validate_joint: toolpath_sim.py -> toolpath/joints.py
unchanged  validate_joints: kinematics.py -> kinematics.py
unchanged  ClientLoadError: static/app.js -> static/app.js
unchanged  acknowledgeJob: static/app.js -> static/app.js
unchanged  addPreviewGeometry: static/app.js -> static/app.js
unchanged  anyMenuOpen: static/app.js -> static/app.js
unchanged  appendDiagnostic: static/app.js -> static/app.js
unchanged  applyMachineDetail: static/app.js -> static/app.js
unchanged  applySlidersEnabled: static/app.js -> static/app.js
unchanged  applyUploadLimits: static/app.js -> static/app.js
unchanged  attachPageHide: static/app.js -> static/app.js
unchanged  carveToEnd: static/app.js -> static/app.js
unchanged  clearPreview: static/app.js -> static/app.js
unchanged  closeHelpDialog: static/app.js -> static/app.js
unchanged  closeMenus: static/app.js -> static/app.js
unchanged  collisionReport: static/app.js -> static/app.js
unchanged  copyCollisionJson: static/app.js -> static/app.js
unchanged  decodeBase64: static/app.js -> static/app.js
unchanged  decodeColumns: static/app.js -> static/app.js
unchanged  detachPageHide: static/app.js -> static/app.js
unchanged  downloadCollisionJson: static/app.js -> static/app.js
unchanged  enrichCollisionRun: static/app.js -> static/app.js
unchanged  fetchJobResult: static/app.js -> static/app.js
unchanged  frameAt: static/app.js -> static/app.js
unchanged  framePreview: static/app.js -> static/app.js
unchanged  handleCollision: static/app.js -> static/app.js
unchanged  handleCustomFile: static/app.js -> static/app.js
unchanged  handleRigEvent: static/app.js -> static/app.js
unchanged  handleWaxStatus: static/app.js -> static/app.js
unchanged  hideProcessingOverlay: static/app.js -> static/app.js
unchanged  initScene: static/app.js -> static/app.js
unchanged  jobErrorText: static/app.js -> static/app.js
unchanged  jobFailureMessage: static/app.js -> static/app.js
unchanged  jobRequest: static/app.js -> static/app.js
unchanged  loadLimits: static/app.js -> static/app.js
unchanged  loadPresets: static/app.js -> static/app.js
unchanged  loadSimulation: static/app.js -> static/app.js
unchanged  openHelpDialog: static/app.js -> static/app.js
unchanged  openMenu: static/app.js -> static/app.js
unchanged  pause: static/app.js -> static/app.js
unchanged  phaseLabel: static/app.js -> static/app.js
unchanged  play: static/app.js -> static/app.js
unchanged  pollJob: static/app.js -> static/app.js
unchanged  populatePresetMenu: static/app.js -> static/app.js
unchanged  previewThreeMf: static/app.js -> static/app.js
unchanged  renderCollisionLog: static/app.js -> static/app.js
unchanged  renderDiagnostics: static/app.js -> static/app.js
unchanged  reportClientLoadFailure: static/app.js -> static/app.js
unchanged  reportJobFailure: static/app.js -> static/app.js
unchanged  requestJson: static/app.js -> static/app.js
unchanged  resetProgress: static/app.js -> static/app.js
unchanged  resize: static/app.js -> static/app.js
unchanged  scrubTo: static/app.js -> static/app.js
unchanged  sculptAndSimulate: static/app.js -> static/app.js
unchanged  selectPreset: static/app.js -> static/app.js
unchanged  setProgressLabel: static/app.js -> static/app.js
unchanged  setStatusState: static/app.js -> static/app.js
unchanged  setStatusText: static/app.js -> static/app.js
unchanged  showFault: static/app.js -> static/app.js
unchanged  showProcessingOverlay: static/app.js -> static/app.js
unchanged  start: static/app.js -> static/app.js
unchanged  stepBy: static/app.js -> static/app.js
unchanged  stockPresetValue: static/app.js -> static/app.js
unchanged  switchMobileTab: static/app.js -> static/app.js
unchanged  syncSliderOutputs: static/app.js -> static/app.js
unchanged  tick: static/app.js -> static/app.js
unchanged  togglePlay: static/app.js -> static/app.js
unchanged  updateProgress: static/app.js -> static/app.js
unchanged  updateProgressElapsed: static/app.js -> static/app.js
unchanged  updateProvenance: static/app.js -> static/app.js
unchanged  updateRigAt: static/app.js -> static/app.js
unchanged  updateStatusCells: static/app.js -> static/app.js
unchanged  updateUnassignedNote: static/app.js -> static/app.js
unchanged  waitForNextPoll: static/app.js -> static/app.js
unchanged  wakeActiveJob: static/app.js -> static/app.js
unchanged  wireEvents: static/app.js -> static/app.js
allowed    generate_synthetic_carve_path: toolpath_sim.py -> toolpath/pipeline.py (qualified names only)
check-moves: unchanged=224 allowed=1 mismatched=0 missing=0 added=0 duplicated=0
check-moves: OK
```

## 5. Phase 3 — studio client split (tasks 4.1–4.4)

Commit: `073d3c5`.

`static/app.js` (1,645 lines, 74 top-level functions) became a 85-line entry point plus ten
modules in `static/studio/`. The entry keeps the `/app.js` URL, so `static/index.html` is
unchanged.

| New module | Contents (moved verbatim) | Lines |
| :--- | :--- | ---: |
| `static/app.js` (entry) | imports, `Object.assign(hooks, …)`, `start()`, the WebGL-error fallback | 85 |
| `static/studio/context.js` | `state`, `dom` + its id list, `DEFAULT_CONFIG`, `RAD_TO_DEG`, `BASE_FRAMES_PER_SECOND`, `FATAL_CODES`, `WARNING_CODES`, `SLIDER_IDS`, `MOBILE_TABS`, `JOB_*`, `view`, `hooks` | 191 |
| `static/studio/scene.js` | `initScene`, `handleRigEvent`, `applyMachineDetail`, `updateUnassignedNote`, `updateProvenance`, `resize` | 162 |
| `static/studio/decode.js` | `decodeBase64`, `decodeColumns`, `frameAt` | 58 |
| `static/studio/api.js` | `requestJson`, `loadLimits`, `applyUploadLimits`, `populatePresetMenu`, `loadPresets`, `selectPreset` | 120 |
| `static/studio/model_panel.js` | `previewMaterial`, `clearPreview`, `addPreviewGeometry`, `framePreview`, `previewThreeMf`, `handleCustomFile` | 108 |
| `static/studio/jobs.js` | `activeJob` (now `view.activeJob`), progress, `jobRequest`, failure text, poll/ack/pagehide helpers | 239 |
| `static/studio/simulation.js` | `stockPresetValue`, `ClientLoadError`, `reportClientLoadFailure`, `sculptAndSimulate`, `loadSimulation` | 213 |
| `static/studio/transport.js` | `updateRigAt`, `lastTelemetry`, `updateStatusCells`, `play`, `pause`, `togglePlay`, `scrubTo`, `stepBy`, `carveToEnd`, `tick` | 125 |
| `static/studio/status.js` | status cells, `showFault`, `applySlidersEnabled`, collision log, diagnostics | 211 |
| `static/studio/shell.js` | menu/tab/dialog wiring, the audit toggle, `wireEvents` | 243 |

### The only expression edits

1. **`view.`** — ES module bindings cannot be reassigned across modules, so the
   `let renderer/scene/camera/controls/rig/wax/previewGroup/activeJob` declarations and the
   `const clock` became properties of one exported `view` object (D3). Every use reads
   `view.<name>`; nothing else in those expressions changed. `previewGroup` and `activeJob`
   are on `view` too (both are assigned in one module and read in another; D3 names
   `activeJob` as "context.view or the module's own state").
2. **`hooks.`** — the upward calls the entry injects at start-up, so the import graph stays
   acyclic exactly as drawn in `architecture.md`. `status.js` calls `hooks.pause`,
   `hooks.updateRigAt` and `hooks.updateStatusCells` (transport calls back into status for
   `setStatusState`/`showFault`, so this direction must be injected); `transport.play`
   calls `hooks.sculptAndSimulate`; `shell.js` reaches simulation, model panel, api,
   transport, decode and status through hooks. `app.js` registers 16 hooks with one
   `Object.assign`.

### Mechanical proof

`check_moves.py` compares every top-level `function`/`class` body before and after,
normalising whitespace and erasing exactly the `view.`/`hooks.` prefixes:

```
check-moves: unchanged=201 allowed=24 mismatched=0 missing=0 added=0 duplicated=0
check-moves: OK
```

The 24 `allowed` entries are 1 Python definition (the phase-1 pipeline) and 23 studio
functions whose only difference is a `view.`/`hooks.` prefix (`initScene`, `loadSimulation`,
`wireEvents`, `tick`, …). The other 50 studio functions and all 151 Python definitions are
byte-identical. The full report is in Appendix A.3.

The text check only sees function/class bodies, so the top-level statements were compared
separately (whitespace-collapsed, same prefix erasure): all 22 non-function statements of
the old `app.js` (`DEFAULT_CONFIG`, `state`, `dom` + its id loop, the audit toggle listener,
the `try { start() }` fallback, the four `querySelectorAll` collections, …) appear verbatim
in the new tree, and the only additions are `export const view` and `export const hooks`.
The nine shared `let`/`const` declarations are the `view` keys.

### Guards widened to keep covering the moved code

- `tests/test_xp_ui_lint.mjs`: the emoji guard, the zero-`Math.sin`/`Math.cos` guard and the
  `+Y`-up guard now iterate `static/app.js` **and** every `static/studio/*.js`; the
  `ResizeObserver`/rig/API, job-polling and `applySlidersEnabled` tests search the whole
  studio client instead of only `app.js`.
- `tests/test_wax_sdf.mjs` ("CAD rig and the studio contain no kinematic trig") iterates the
  studio modules too.
- `tests/test_kinematics.py::test_toolpath_module_has_no_cone_geometry` now reads every
  `toolpath/*.py` file, not just the facade.
- `tests/test_machine_cad.py::test_static_js_does_not_reference_the_step_file` now also
  scans `static/studio/*.js`.

### Node lane (task 4.4)

```
scripts/safe-test.sh --node
# tests 53
# pass 52
# fail 0
# skipped 1
safe-test: status=0 peak_rss_mb=249 wall_s=79 tier=default
```

53 = 46 baseline + 6 `test_studio_modules.mjs` + 1 new "every studio file keeps +Y up and
zero JavaScript trig". The seven browser smoke tests (tests 1–7, including "the default
toolpath loads in a headless browser" and "GLB load failure falls back…") pass unchanged on
the split client, and `eslint .` reports no errors.

### Default tier

```
scripts/safe-test.sh
Ran 252 tests in 227.142s
FAILED (failures=1, skipped=24)
safe-test: status=1 peak_rss_mb=451 wall_s=228 tier=default
```

Still 252 tests; the only failure is the size budget (`kinematics.py` 837, `server.py` 755
— phase 4).

### A.3 Phase 3

```
unchanged  CollisionEventLog: toolpath_sim.py -> toolpath/collision_log.py
unchanged  CollisionEventLog.__init__: toolpath_sim.py -> toolpath/collision_log.py
unchanged  CollisionEventLog.add_run: toolpath_sim.py -> toolpath/collision_log.py
unchanged  CollisionEventLog.as_dict: toolpath_sim.py -> toolpath/collision_log.py
unchanged  ConfigError: kinematics.py -> kinematics.py
unchanged  Diagnostic: kinematics.py -> kinematics.py
unchanged  Diagnostic.as_dict: kinematics.py -> kinematics.py
unchanged  DiagnosticCollector: kinematics.py -> kinematics.py
unchanged  DiagnosticCollector.__init__: kinematics.py -> kinematics.py
unchanged  DiagnosticCollector.add: kinematics.py -> kinematics.py
unchanged  DiagnosticCollector.as_list: kinematics.py -> kinematics.py
unchanged  DiagnosticCollector.extend: kinematics.py -> kinematics.py
unchanged  DiagnosticCollector.has: kinematics.py -> kinematics.py
unchanged  DiagnosticCollector.has_error: kinematics.py -> kinematics.py
unchanged  ForwardKinematics: kinematics.py -> kinematics.py
unchanged  ForwardKinematicsBatch: kinematics.py -> kinematics.py
unchanged  FrameCapExceededError: toolpath_sim.py -> toolpath/errors.py
unchanged  FrameCapExceededError.__init__: toolpath_sim.py -> toolpath/errors.py
unchanged  FrameCapExceededError.diagnostic: toolpath_sim.py -> toolpath/errors.py
unchanged  GougeReport: toolpath_sim.py -> toolpath/results.py
unchanged  InverseKinematics: kinematics.py -> kinematics.py
unchanged  InverseKinematics.ok: kinematics.py -> kinematics.py
unchanged  JobCancelled: toolpath_sim.py -> toolpath/errors.py
unchanged  SimulationRequest: server.py -> server.py
unchanged  StockCfg: server.py -> server.py
unchanged  ToolCfg: server.py -> server.py
unchanged  ToolpathResult: toolpath_sim.py -> toolpath/results.py
unchanged  _FrontierTooLarge: toolpath_sim.py -> toolpath/resample.py
unchanged  _azimuth_passes: toolpath_sim.py -> toolpath/joints.py
unchanged  _bisect_range: toolpath_sim.py -> toolpath/resample.py
unchanged  _bisect_segments: toolpath_sim.py -> toolpath/resample.py
unchanged  _body_clear: toolpath_sim.py -> toolpath/finishing.py
unchanged  _chain_loops: toolpath_sim.py -> toolpath/sections.py
unchanged  _chain_loops.walk: toolpath_sim.py -> toolpath/sections.py
unchanged  _clear_line: toolpath_sim.py -> toolpath/finishing.py
unchanged  _clip_band: toolpath_sim.py -> toolpath/sections.py
unchanged  _clip_band.close: toolpath_sim.py -> toolpath/sections.py
unchanged  _clip_band.crossing_parameters: toolpath_sim.py -> toolpath/sections.py
unchanged  _clip_band.inside: toolpath_sim.py -> toolpath/sections.py
unchanged  _clip_band.mix_normal: toolpath_sim.py -> toolpath/sections.py
unchanged  _clip_band.push: toolpath_sim.py -> toolpath/sections.py
unchanged  _collision_log_header: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _collision_log_target: server.py -> server.py
unchanged  _collision_report: server.py -> server.py
unchanged  _column: server.py -> server.py
unchanged  _deep_merge: server.py -> server.py
unchanged  _degrees_wrapped: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _encode_mesh: server.py -> server.py
unchanged  _encode_trajectory: server.py -> server.py
unchanged  _encode_trajectory.scalar: server.py -> server.py
unchanged  _encode_trajectory.vectors: server.py -> server.py
unchanged  _error_detail: server.py -> server.py
unchanged  _finish_job: server.py -> server.py
unchanged  _finite: kinematics.py -> kinematics.py
unchanged  _fk_frame: toolpath_sim.py -> toolpath/joints.py
unchanged  _frame_fk: kinematics.py -> kinematics.py
unchanged  _frame_pose: toolpath_sim.py -> toolpath/joints.py
unchanged  _gouge_at_pose: toolpath_sim.py -> toolpath/gouges.py
unchanged  _gouge_candidates: toolpath_sim.py -> toolpath/gouges.py
unchanged  _gouge_depth: toolpath_sim.py -> toolpath/gouges.py
unchanged  _gouge_diagnostic: toolpath_sim.py -> toolpath/gouges.py
unchanged  _gouge_local_table: toolpath_sim.py -> toolpath/gouges.py
unchanged  _gouge_pose_samples: toolpath_sim.py -> toolpath/gouges.py
unchanged  _heated_gouge_samples: toolpath_sim.py -> toolpath/gouges.py
unchanged  _heated_gouge_samples.point: toolpath_sim.py -> toolpath/gouges.py
unchanged  _job_progress: server.py -> server.py
unchanged  _job_progress.on_progress: server.py -> server.py
unchanged  _joint: toolpath_sim.py -> toolpath/joints.py
unchanged  _joint_body: toolpath_sim.py -> toolpath/joints.py
unchanged  _joint_corners: toolpath_sim.py -> toolpath/resample.py
unchanged  _joints_of: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _local_reporter: toolpath_sim.py -> toolpath/progress.py
unchanged  _local_reporter.report: toolpath_sim.py -> toolpath/progress.py
unchanged  _max_events_per_code: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _melt_kerf: toolpath_sim.py -> toolpath/placement.py
unchanged  _merge_limits: kinematics.py -> kinematics.py
unchanged  _monotonic: server.py -> server.py
unchanged  _new_job: server.py -> server.py
unchanged  _overrides: server.py -> server.py
unchanged  _pose_for_axis: toolpath_sim.py -> toolpath/placement.py
unchanged  _pose_of: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _preflight: server.py -> server.py
unchanged  _project_normal: kinematics.py -> kinematics.py
unchanged  _prune_jobs: server.py -> server.py
unchanged  _reachable_floor: toolpath_sim.py -> toolpath/joints.py
unchanged  _read_json: kinematics.py -> kinematics.py
unchanged  _resample: toolpath_sim.py -> toolpath/sections.py
unchanged  _resample.sample: toolpath_sim.py -> toolpath/sections.py
unchanged  _resolve_preset_mesh: server.py -> server.py
unchanged  _run_job: server.py -> server.py
unchanged  _run_sculpt_and_sim: server.py -> server.py
unchanged  _run_sculpt_and_sim.emit: server.py -> server.py
unchanged  _safe_radius: toolpath_sim.py -> toolpath/finishing.py
unchanged  _sample_poses: toolpath_sim.py -> toolpath/finishing.py
unchanged  _scan_gouges: toolpath_sim.py -> toolpath/gouges.py
unchanged  _shrink_samples: toolpath_sim.py -> toolpath/gouges.py
unchanged  _split_closed_loop: toolpath_sim.py -> toolpath/sections.py
unchanged  _split_closed_loop.arc: toolpath_sim.py -> toolpath/sections.py
unchanged  _split_closed_loop.descents: toolpath_sim.py -> toolpath/sections.py
unchanged  _start_job_worker: server.py -> server.py
unchanged  _theta_grid: toolpath_sim.py -> toolpath/joints.py
unchanged  _tip_joint: toolpath_sim.py -> toolpath/joints.py
unchanged  _tool_body_clearance: toolpath_sim.py -> toolpath/finishing.py
unchanged  _unreachable_event: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _unreachable_event.span: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _validation_error: server.py -> server.py
unchanged  _vkey: toolpath_sim.py -> toolpath/sections.py
unchanged  _wrap_angle: toolpath_sim.py -> toolpath/joints.py
unchanged  _wrap_deg: kinematics.py -> kinematics.py
unchanged  _write_collision_log: server.py -> server.py
unchanged  build_finishing: toolpath_sim.py -> toolpath/finishing.py
unchanged  build_finishing.link: toolpath_sim.py -> toolpath/finishing.py
unchanged  build_roughing: toolpath_sim.py -> toolpath/roughing.py
unchanged  build_trajectory: kinematics.py -> kinematics.py
unchanged  cutter_location: toolpath_sim.py -> toolpath/placement.py
unchanged  detect_gouges: toolpath_sim.py -> toolpath/gouges.py
unchanged  detect_gouges_detailed: toolpath_sim.py -> toolpath/gouges.py
unchanged  entry_moves: toolpath_sim.py -> toolpath/finishing.py
unchanged  exit_moves: toolpath_sim.py -> toolpath/finishing.py
unchanged  finishing_phi: toolpath_sim.py -> toolpath/placement.py
unchanged  forward_kinematics: kinematics.py -> kinematics.py
unchanged  forward_kinematics_batch: kinematics.py -> kinematics.py
unchanged  generate_synthetic_carve_path.close_broadside_run: toolpath_sim.py -> toolpath/pipeline.py
unchanged  generate_synthetic_carve_path.phase_sink: toolpath_sim.py -> toolpath/pipeline.py
unchanged  generate_synthetic_carve_path.phase_sink.report: toolpath_sim.py -> toolpath/pipeline.py
unchanged  gouge_sample_poses: toolpath_sim.py -> toolpath/gouges.py
unchanged  health: server.py -> server.py
unchanged  inverse_kinematics_with_policy: kinematics.py -> kinematics.py
unchanged  load_config: kinematics.py -> kinematics.py
unchanged  max_engaged_displacement: toolpath_sim.py -> toolpath/resample.py
unchanged  merge_geometry: kinematics.py -> kinematics.py
unchanged  phi_selection_policy: kinematics.py -> kinematics.py
unchanged  presets: server.py -> server.py
unchanged  radial_profiles: toolpath_sim.py -> toolpath/sections.py
unchanged  resample_path: toolpath_sim.py -> toolpath/resample.py
unchanged  sculpt_and_sim: server.py -> server.py
unchanged  sculpt_and_sim_job: server.py -> server.py
unchanged  sculpt_and_sim_job_cancel: server.py -> server.py
unchanged  sculpt_and_sim_job_result: server.py -> server.py
unchanged  sculpt_and_sim_job_status: server.py -> server.py
unchanged  section_contour: toolpath_sim.py -> toolpath/sections.py
unchanged  section_polylines: toolpath_sim.py -> toolpath/sections.py
unchanged  segment_timing: kinematics.py -> kinematics.py
unchanged  shadow_radius: toolpath_sim.py -> toolpath/sections.py
unchanged  soft_limit_runs: toolpath_sim.py -> toolpath/collision_log.py
unchanged  sweep_length: toolpath_sim.py -> toolpath/resample.py
unchanged  tool_body_penetrates: toolpath_sim.py -> toolpath/placement.py
unchanged  validate_config: kinematics.py -> kinematics.py
unchanged  validate_joint: toolpath_sim.py -> toolpath/joints.py
unchanged  validate_joints: kinematics.py -> kinematics.py
unchanged  ClientLoadError: static/app.js -> static/studio/simulation.js
unchanged  acknowledgeJob: static/app.js -> static/studio/jobs.js
unchanged  anyMenuOpen: static/app.js -> static/studio/shell.js
unchanged  appendDiagnostic: static/app.js -> static/studio/status.js
unchanged  applySlidersEnabled: static/app.js -> static/studio/status.js
unchanged  applyUploadLimits: static/app.js -> static/studio/api.js
unchanged  attachPageHide: static/app.js -> static/studio/jobs.js
unchanged  closeHelpDialog: static/app.js -> static/studio/shell.js
unchanged  closeMenus: static/app.js -> static/studio/shell.js
unchanged  collisionReport: static/app.js -> static/studio/status.js
unchanged  copyCollisionJson: static/app.js -> static/studio/status.js
unchanged  decodeBase64: static/app.js -> static/studio/decode.js
unchanged  decodeColumns: static/app.js -> static/studio/decode.js
unchanged  detachPageHide: static/app.js -> static/studio/jobs.js
unchanged  downloadCollisionJson: static/app.js -> static/studio/status.js
unchanged  enrichCollisionRun: static/app.js -> static/studio/status.js
unchanged  fetchJobResult: static/app.js -> static/studio/jobs.js
unchanged  frameAt: static/app.js -> static/studio/decode.js
unchanged  handleRigEvent: static/app.js -> static/studio/scene.js
unchanged  hideProcessingOverlay: static/app.js -> static/studio/jobs.js
unchanged  jobErrorText: static/app.js -> static/studio/jobs.js
unchanged  jobFailureMessage: static/app.js -> static/studio/jobs.js
unchanged  jobRequest: static/app.js -> static/studio/jobs.js
unchanged  loadLimits: static/app.js -> static/studio/api.js
unchanged  loadPresets: static/app.js -> static/studio/api.js
unchanged  openHelpDialog: static/app.js -> static/studio/shell.js
unchanged  openMenu: static/app.js -> static/studio/shell.js
unchanged  pause: static/app.js -> static/studio/transport.js
unchanged  phaseLabel: static/app.js -> static/studio/jobs.js
unchanged  pollJob: static/app.js -> static/studio/jobs.js
unchanged  populatePresetMenu: static/app.js -> static/studio/api.js
unchanged  previewThreeMf: static/app.js -> static/studio/model_panel.js
unchanged  renderCollisionLog: static/app.js -> static/studio/status.js
unchanged  renderDiagnostics: static/app.js -> static/studio/status.js
unchanged  reportClientLoadFailure: static/app.js -> static/studio/simulation.js
unchanged  reportJobFailure: static/app.js -> static/studio/jobs.js
unchanged  requestJson: static/app.js -> static/studio/api.js
unchanged  resetProgress: static/app.js -> static/studio/jobs.js
unchanged  selectPreset: static/app.js -> static/studio/api.js
unchanged  setProgressLabel: static/app.js -> static/studio/jobs.js
unchanged  setStatusState: static/app.js -> static/studio/status.js
unchanged  setStatusText: static/app.js -> static/studio/status.js
unchanged  showProcessingOverlay: static/app.js -> static/studio/jobs.js
unchanged  start: static/app.js -> static/app.js
unchanged  stepBy: static/app.js -> static/studio/transport.js
unchanged  stockPresetValue: static/app.js -> static/studio/simulation.js
unchanged  syncSliderOutputs: static/app.js -> static/studio/shell.js
unchanged  togglePlay: static/app.js -> static/studio/transport.js
unchanged  updateProgress: static/app.js -> static/studio/jobs.js
unchanged  updateStatusCells: static/app.js -> static/studio/transport.js
unchanged  waitForNextPoll: static/app.js -> static/studio/jobs.js
allowed    generate_synthetic_carve_path: toolpath_sim.py -> toolpath/pipeline.py (qualified names only)
allowed    addPreviewGeometry: static/app.js -> static/studio/model_panel.js (view./hooks. rewrite only)
allowed    applyMachineDetail: static/app.js -> static/studio/scene.js (view./hooks. rewrite only)
allowed    carveToEnd: static/app.js -> static/studio/transport.js (view./hooks. rewrite only)
allowed    clearPreview: static/app.js -> static/studio/model_panel.js (view./hooks. rewrite only)
allowed    framePreview: static/app.js -> static/studio/model_panel.js (view./hooks. rewrite only)
allowed    handleCollision: static/app.js -> static/studio/status.js (view./hooks. rewrite only)
allowed    handleCustomFile: static/app.js -> static/studio/model_panel.js (view./hooks. rewrite only)
allowed    handleWaxStatus: static/app.js -> static/studio/status.js (view./hooks. rewrite only)
allowed    initScene: static/app.js -> static/studio/scene.js (view./hooks. rewrite only)
allowed    loadSimulation: static/app.js -> static/studio/simulation.js (view./hooks. rewrite only)
allowed    play: static/app.js -> static/studio/transport.js (view./hooks. rewrite only)
allowed    resize: static/app.js -> static/studio/scene.js (view./hooks. rewrite only)
allowed    scrubTo: static/app.js -> static/studio/transport.js (view./hooks. rewrite only)
allowed    sculptAndSimulate: static/app.js -> static/studio/simulation.js (view./hooks. rewrite only)
allowed    showFault: static/app.js -> static/studio/status.js (view./hooks. rewrite only)
allowed    switchMobileTab: static/app.js -> static/studio/shell.js (view./hooks. rewrite only)
allowed    tick: static/app.js -> static/studio/transport.js (view./hooks. rewrite only)
allowed    updateProgressElapsed: static/app.js -> static/studio/jobs.js (view./hooks. rewrite only)
allowed    updateProvenance: static/app.js -> static/studio/scene.js (view./hooks. rewrite only)
allowed    updateRigAt: static/app.js -> static/studio/transport.js (view./hooks. rewrite only)
allowed    updateUnassignedNote: static/app.js -> static/studio/scene.js (view./hooks. rewrite only)
allowed    wakeActiveJob: static/app.js -> static/studio/jobs.js (view./hooks. rewrite only)
allowed    wireEvents: static/app.js -> static/studio/shell.js (view./hooks. rewrite only)
check-moves: unchanged=201 allowed=24 mismatched=0 missing=0 added=0 duplicated=0
check-moves: OK
```

## 6. Phase 4 — `kinematics` and `server` helpers (tasks 5.1–5.3)

Commit: `78519aa`.

### `kinematics.py` → `machine_config.py` + `diagnostics.py`

| New module | Contents (moved verbatim) | Lines |
| :--- | :--- | ---: |
| `machine_config.py` | `CONFIG_PATH`, `GEOMETRY_PATH`, `REMOVED_TOOL_KEYS`, `GEOMETRY_TOOL_KEYS`, `ConfigError`, `_read_json`, `_merge_limits`, `merge_geometry`, `validate_config`, `load_config` | 199 |
| `diagnostics.py` | `Diagnostic`, `DiagnosticCollector` | 99 |
| `kinematics.py` | keeps `MM`, `DEG2RAD`, `RAD2DEG`, `_finite`, FK/IK, joint validation, timing and `build_trajectory`; re-exports every moved name | 577 |

`tool_model.load_config`'s lazy `import kinematics` is untouched, and `kinematics.load_config`
still resolves through the re-export, so `kinematics.py` keeps its whole public surface.

### `server.py` → `server_support/`

| New module | Contents (moved verbatim) | Lines |
| :--- | :--- | ---: |
| `server_support/models.py` | `StockCfg`, `ToolCfg`, `SimulationRequest` | 37 |
| `server_support/encoding.py` | `_column`, `_encode_trajectory`, `_encode_mesh` | 63 |
| `server_support/collision_report.py` | `_collision_log_target`, `_collision_report`, `_write_collision_log` | 63 |
| `server_support/__init__.py` | `ROOT`, `SERVICE_NAME`, `VERSION` — the three constants `server.py` and `collision_report.py` both need, kept in the lower layer so neither imports the other | 13 |
| `server.py` | keeps the app, all seven `@app` routes, `_GEN_SEMAPHORE`, `_JOBS`/`_JOBS_LOCK`, the worker, the guard and the static mounts | 655 |

The `__init__.py` constants are the one addition the Target Context Map did not list:
`_collision_report` reads `SERVICE_NAME`/`VERSION` and `_collision_log_target` reads `ROOT`,
so those names have to live below `server.py`; the values are unchanged
(`"carver-sim"`, `"0.1.0"`, and `Path(__file__).resolve().parents[1]`, which is the same
directory as `server.py`'s `.parent`).

### Top-level statements were checked separately

`check_moves.py` compares function and class bodies, so the module-level statements of the
two split files were compared by `ast.dump` as well:

- `kinematics.py`: the four moved assignments (`CONFIG_PATH`, `GEOMETRY_PATH`,
  `REMOVED_TOOL_KEYS`, `GEOMETRY_TOOL_KEYS`) are byte-identical in `machine_config.py`;
  the seven retained assignments are unchanged.
- `server.py`: all 24 non-import top-level statements are identical before and after. The
  first attempt dropped the four `if …: app.mount(…)` blocks at the end of the file (a
  statement-only tail that the first splitter ignored); `test_server_ui` caught it
  (`/` and `/xp.css` returned 404) and the blocks were restored verbatim.

### Test runs (phase 4)

```
scripts/safe-test.sh
Ran 252 tests in 226.338s
OK (skipped=24)
safe-test: status=0 peak_rss_mb=456 wall_s=227 tier=default
```

```
RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=6291456 scripts/safe-test.sh
test_output_matches_the_golden_digest (test_head2.TestHead2ToolpathBaseline…) ... ok
test_output_matches_the_golden_digest (test_toolpath_pipeline.TestSyntheticToolpaths…) ... ok
test_output_matches_the_golden_digest (test_toolpath_pipeline.TestSyntheticToolpathsFullTarget…) ... ok
Ran 252 tests in 272.443s
OK (skipped=6)
safe-test: status=0 peak_rss_mb=508 wall_s=273 tier=heavy
```

The size budget is green for the first time: every source module is ≤ 700 lines and every
test file ≤ 900 (`static/wax_sdf_core.js` stays exempt, with its reason).

### `check_moves.py` (phase 4)

```
check-moves: unchanged=201 allowed=24 mismatched=0 missing=0 added=0 duplicated=0
check-moves: OK
```

Full output in Appendix A.4.

### A.4 Phase 4

```
unchanged  CollisionEventLog: toolpath_sim.py -> toolpath/collision_log.py
unchanged  CollisionEventLog.__init__: toolpath_sim.py -> toolpath/collision_log.py
unchanged  CollisionEventLog.add_run: toolpath_sim.py -> toolpath/collision_log.py
unchanged  CollisionEventLog.as_dict: toolpath_sim.py -> toolpath/collision_log.py
unchanged  ConfigError: kinematics.py -> machine_config.py
unchanged  Diagnostic: kinematics.py -> diagnostics.py
unchanged  Diagnostic.as_dict: kinematics.py -> diagnostics.py
unchanged  DiagnosticCollector: kinematics.py -> diagnostics.py
unchanged  DiagnosticCollector.__init__: kinematics.py -> diagnostics.py
unchanged  DiagnosticCollector.add: kinematics.py -> diagnostics.py
unchanged  DiagnosticCollector.as_list: kinematics.py -> diagnostics.py
unchanged  DiagnosticCollector.extend: kinematics.py -> diagnostics.py
unchanged  DiagnosticCollector.has: kinematics.py -> diagnostics.py
unchanged  DiagnosticCollector.has_error: kinematics.py -> diagnostics.py
unchanged  ForwardKinematics: kinematics.py -> kinematics.py
unchanged  ForwardKinematicsBatch: kinematics.py -> kinematics.py
unchanged  FrameCapExceededError: toolpath_sim.py -> toolpath/errors.py
unchanged  FrameCapExceededError.__init__: toolpath_sim.py -> toolpath/errors.py
unchanged  FrameCapExceededError.diagnostic: toolpath_sim.py -> toolpath/errors.py
unchanged  GougeReport: toolpath_sim.py -> toolpath/results.py
unchanged  InverseKinematics: kinematics.py -> kinematics.py
unchanged  InverseKinematics.ok: kinematics.py -> kinematics.py
unchanged  JobCancelled: toolpath_sim.py -> toolpath/errors.py
unchanged  SimulationRequest: server.py -> server_support/models.py
unchanged  StockCfg: server.py -> server_support/models.py
unchanged  ToolCfg: server.py -> server_support/models.py
unchanged  ToolpathResult: toolpath_sim.py -> toolpath/results.py
unchanged  _FrontierTooLarge: toolpath_sim.py -> toolpath/resample.py
unchanged  _azimuth_passes: toolpath_sim.py -> toolpath/joints.py
unchanged  _bisect_range: toolpath_sim.py -> toolpath/resample.py
unchanged  _bisect_segments: toolpath_sim.py -> toolpath/resample.py
unchanged  _body_clear: toolpath_sim.py -> toolpath/finishing.py
unchanged  _chain_loops: toolpath_sim.py -> toolpath/sections.py
unchanged  _chain_loops.walk: toolpath_sim.py -> toolpath/sections.py
unchanged  _clear_line: toolpath_sim.py -> toolpath/finishing.py
unchanged  _clip_band: toolpath_sim.py -> toolpath/sections.py
unchanged  _clip_band.close: toolpath_sim.py -> toolpath/sections.py
unchanged  _clip_band.crossing_parameters: toolpath_sim.py -> toolpath/sections.py
unchanged  _clip_band.inside: toolpath_sim.py -> toolpath/sections.py
unchanged  _clip_band.mix_normal: toolpath_sim.py -> toolpath/sections.py
unchanged  _clip_band.push: toolpath_sim.py -> toolpath/sections.py
unchanged  _collision_log_header: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _collision_log_target: server.py -> server_support/collision_report.py
unchanged  _collision_report: server.py -> server_support/collision_report.py
unchanged  _column: server.py -> server_support/encoding.py
unchanged  _deep_merge: server.py -> server.py
unchanged  _degrees_wrapped: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _encode_mesh: server.py -> server_support/encoding.py
unchanged  _encode_trajectory: server.py -> server_support/encoding.py
unchanged  _encode_trajectory.scalar: server.py -> server_support/encoding.py
unchanged  _encode_trajectory.vectors: server.py -> server_support/encoding.py
unchanged  _error_detail: server.py -> server.py
unchanged  _finish_job: server.py -> server.py
unchanged  _finite: kinematics.py -> kinematics.py
unchanged  _fk_frame: toolpath_sim.py -> toolpath/joints.py
unchanged  _frame_fk: kinematics.py -> kinematics.py
unchanged  _frame_pose: toolpath_sim.py -> toolpath/joints.py
unchanged  _gouge_at_pose: toolpath_sim.py -> toolpath/gouges.py
unchanged  _gouge_candidates: toolpath_sim.py -> toolpath/gouges.py
unchanged  _gouge_depth: toolpath_sim.py -> toolpath/gouges.py
unchanged  _gouge_diagnostic: toolpath_sim.py -> toolpath/gouges.py
unchanged  _gouge_local_table: toolpath_sim.py -> toolpath/gouges.py
unchanged  _gouge_pose_samples: toolpath_sim.py -> toolpath/gouges.py
unchanged  _heated_gouge_samples: toolpath_sim.py -> toolpath/gouges.py
unchanged  _heated_gouge_samples.point: toolpath_sim.py -> toolpath/gouges.py
unchanged  _job_progress: server.py -> server.py
unchanged  _job_progress.on_progress: server.py -> server.py
unchanged  _joint: toolpath_sim.py -> toolpath/joints.py
unchanged  _joint_body: toolpath_sim.py -> toolpath/joints.py
unchanged  _joint_corners: toolpath_sim.py -> toolpath/resample.py
unchanged  _joints_of: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _local_reporter: toolpath_sim.py -> toolpath/progress.py
unchanged  _local_reporter.report: toolpath_sim.py -> toolpath/progress.py
unchanged  _max_events_per_code: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _melt_kerf: toolpath_sim.py -> toolpath/placement.py
unchanged  _merge_limits: kinematics.py -> machine_config.py
unchanged  _monotonic: server.py -> server.py
unchanged  _new_job: server.py -> server.py
unchanged  _overrides: server.py -> server.py
unchanged  _pose_for_axis: toolpath_sim.py -> toolpath/placement.py
unchanged  _pose_of: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _preflight: server.py -> server.py
unchanged  _project_normal: kinematics.py -> kinematics.py
unchanged  _prune_jobs: server.py -> server.py
unchanged  _reachable_floor: toolpath_sim.py -> toolpath/joints.py
unchanged  _read_json: kinematics.py -> machine_config.py
unchanged  _resample: toolpath_sim.py -> toolpath/sections.py
unchanged  _resample.sample: toolpath_sim.py -> toolpath/sections.py
unchanged  _resolve_preset_mesh: server.py -> server.py
unchanged  _run_job: server.py -> server.py
unchanged  _run_sculpt_and_sim: server.py -> server.py
unchanged  _run_sculpt_and_sim.emit: server.py -> server.py
unchanged  _safe_radius: toolpath_sim.py -> toolpath/finishing.py
unchanged  _sample_poses: toolpath_sim.py -> toolpath/finishing.py
unchanged  _scan_gouges: toolpath_sim.py -> toolpath/gouges.py
unchanged  _shrink_samples: toolpath_sim.py -> toolpath/gouges.py
unchanged  _split_closed_loop: toolpath_sim.py -> toolpath/sections.py
unchanged  _split_closed_loop.arc: toolpath_sim.py -> toolpath/sections.py
unchanged  _split_closed_loop.descents: toolpath_sim.py -> toolpath/sections.py
unchanged  _start_job_worker: server.py -> server.py
unchanged  _theta_grid: toolpath_sim.py -> toolpath/joints.py
unchanged  _tip_joint: toolpath_sim.py -> toolpath/joints.py
unchanged  _tool_body_clearance: toolpath_sim.py -> toolpath/finishing.py
unchanged  _unreachable_event: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _unreachable_event.span: toolpath_sim.py -> toolpath/collision_log.py
unchanged  _validation_error: server.py -> server.py
unchanged  _vkey: toolpath_sim.py -> toolpath/sections.py
unchanged  _wrap_angle: toolpath_sim.py -> toolpath/joints.py
unchanged  _wrap_deg: kinematics.py -> kinematics.py
unchanged  _write_collision_log: server.py -> server_support/collision_report.py
unchanged  build_finishing: toolpath_sim.py -> toolpath/finishing.py
unchanged  build_finishing.link: toolpath_sim.py -> toolpath/finishing.py
unchanged  build_roughing: toolpath_sim.py -> toolpath/roughing.py
unchanged  build_trajectory: kinematics.py -> kinematics.py
unchanged  cutter_location: toolpath_sim.py -> toolpath/placement.py
unchanged  detect_gouges: toolpath_sim.py -> toolpath/gouges.py
unchanged  detect_gouges_detailed: toolpath_sim.py -> toolpath/gouges.py
unchanged  entry_moves: toolpath_sim.py -> toolpath/finishing.py
unchanged  exit_moves: toolpath_sim.py -> toolpath/finishing.py
unchanged  finishing_phi: toolpath_sim.py -> toolpath/placement.py
unchanged  forward_kinematics: kinematics.py -> kinematics.py
unchanged  forward_kinematics_batch: kinematics.py -> kinematics.py
unchanged  generate_synthetic_carve_path.close_broadside_run: toolpath_sim.py -> toolpath/pipeline.py
unchanged  generate_synthetic_carve_path.phase_sink: toolpath_sim.py -> toolpath/pipeline.py
unchanged  generate_synthetic_carve_path.phase_sink.report: toolpath_sim.py -> toolpath/pipeline.py
unchanged  gouge_sample_poses: toolpath_sim.py -> toolpath/gouges.py
unchanged  health: server.py -> server.py
unchanged  inverse_kinematics_with_policy: kinematics.py -> kinematics.py
unchanged  load_config: kinematics.py -> machine_config.py
unchanged  max_engaged_displacement: toolpath_sim.py -> toolpath/resample.py
unchanged  merge_geometry: kinematics.py -> machine_config.py
unchanged  phi_selection_policy: kinematics.py -> kinematics.py
unchanged  presets: server.py -> server.py
unchanged  radial_profiles: toolpath_sim.py -> toolpath/sections.py
unchanged  resample_path: toolpath_sim.py -> toolpath/resample.py
unchanged  sculpt_and_sim: server.py -> server.py
unchanged  sculpt_and_sim_job: server.py -> server.py
unchanged  sculpt_and_sim_job_cancel: server.py -> server.py
unchanged  sculpt_and_sim_job_result: server.py -> server.py
unchanged  sculpt_and_sim_job_status: server.py -> server.py
unchanged  section_contour: toolpath_sim.py -> toolpath/sections.py
unchanged  section_polylines: toolpath_sim.py -> toolpath/sections.py
unchanged  segment_timing: kinematics.py -> kinematics.py
unchanged  shadow_radius: toolpath_sim.py -> toolpath/sections.py
unchanged  soft_limit_runs: toolpath_sim.py -> toolpath/collision_log.py
unchanged  sweep_length: toolpath_sim.py -> toolpath/resample.py
unchanged  tool_body_penetrates: toolpath_sim.py -> toolpath/placement.py
unchanged  validate_config: kinematics.py -> machine_config.py
unchanged  validate_joint: toolpath_sim.py -> toolpath/joints.py
unchanged  validate_joints: kinematics.py -> kinematics.py
unchanged  ClientLoadError: static/app.js -> static/studio/simulation.js
unchanged  acknowledgeJob: static/app.js -> static/studio/jobs.js
unchanged  anyMenuOpen: static/app.js -> static/studio/shell.js
unchanged  appendDiagnostic: static/app.js -> static/studio/status.js
unchanged  applySlidersEnabled: static/app.js -> static/studio/status.js
unchanged  applyUploadLimits: static/app.js -> static/studio/api.js
unchanged  attachPageHide: static/app.js -> static/studio/jobs.js
unchanged  closeHelpDialog: static/app.js -> static/studio/shell.js
unchanged  closeMenus: static/app.js -> static/studio/shell.js
unchanged  collisionReport: static/app.js -> static/studio/status.js
unchanged  copyCollisionJson: static/app.js -> static/studio/status.js
unchanged  decodeBase64: static/app.js -> static/studio/decode.js
unchanged  decodeColumns: static/app.js -> static/studio/decode.js
unchanged  detachPageHide: static/app.js -> static/studio/jobs.js
unchanged  downloadCollisionJson: static/app.js -> static/studio/status.js
unchanged  enrichCollisionRun: static/app.js -> static/studio/status.js
unchanged  fetchJobResult: static/app.js -> static/studio/jobs.js
unchanged  frameAt: static/app.js -> static/studio/decode.js
unchanged  handleRigEvent: static/app.js -> static/studio/scene.js
unchanged  hideProcessingOverlay: static/app.js -> static/studio/jobs.js
unchanged  jobErrorText: static/app.js -> static/studio/jobs.js
unchanged  jobFailureMessage: static/app.js -> static/studio/jobs.js
unchanged  jobRequest: static/app.js -> static/studio/jobs.js
unchanged  loadLimits: static/app.js -> static/studio/api.js
unchanged  loadPresets: static/app.js -> static/studio/api.js
unchanged  openHelpDialog: static/app.js -> static/studio/shell.js
unchanged  openMenu: static/app.js -> static/studio/shell.js
unchanged  pause: static/app.js -> static/studio/transport.js
unchanged  phaseLabel: static/app.js -> static/studio/jobs.js
unchanged  pollJob: static/app.js -> static/studio/jobs.js
unchanged  populatePresetMenu: static/app.js -> static/studio/api.js
unchanged  previewThreeMf: static/app.js -> static/studio/model_panel.js
unchanged  renderCollisionLog: static/app.js -> static/studio/status.js
unchanged  renderDiagnostics: static/app.js -> static/studio/status.js
unchanged  reportClientLoadFailure: static/app.js -> static/studio/simulation.js
unchanged  reportJobFailure: static/app.js -> static/studio/jobs.js
unchanged  requestJson: static/app.js -> static/studio/api.js
unchanged  resetProgress: static/app.js -> static/studio/jobs.js
unchanged  selectPreset: static/app.js -> static/studio/api.js
unchanged  setProgressLabel: static/app.js -> static/studio/jobs.js
unchanged  setStatusState: static/app.js -> static/studio/status.js
unchanged  setStatusText: static/app.js -> static/studio/status.js
unchanged  showProcessingOverlay: static/app.js -> static/studio/jobs.js
unchanged  start: static/app.js -> static/app.js
unchanged  stepBy: static/app.js -> static/studio/transport.js
unchanged  stockPresetValue: static/app.js -> static/studio/simulation.js
unchanged  syncSliderOutputs: static/app.js -> static/studio/shell.js
unchanged  togglePlay: static/app.js -> static/studio/transport.js
unchanged  updateProgress: static/app.js -> static/studio/jobs.js
unchanged  updateStatusCells: static/app.js -> static/studio/transport.js
unchanged  waitForNextPoll: static/app.js -> static/studio/jobs.js
allowed    generate_synthetic_carve_path: toolpath_sim.py -> toolpath/pipeline.py (qualified names only)
allowed    addPreviewGeometry: static/app.js -> static/studio/model_panel.js (view./hooks. rewrite only)
allowed    applyMachineDetail: static/app.js -> static/studio/scene.js (view./hooks. rewrite only)
allowed    carveToEnd: static/app.js -> static/studio/transport.js (view./hooks. rewrite only)
allowed    clearPreview: static/app.js -> static/studio/model_panel.js (view./hooks. rewrite only)
allowed    framePreview: static/app.js -> static/studio/model_panel.js (view./hooks. rewrite only)
allowed    handleCollision: static/app.js -> static/studio/status.js (view./hooks. rewrite only)
allowed    handleCustomFile: static/app.js -> static/studio/model_panel.js (view./hooks. rewrite only)
allowed    handleWaxStatus: static/app.js -> static/studio/status.js (view./hooks. rewrite only)
allowed    initScene: static/app.js -> static/studio/scene.js (view./hooks. rewrite only)
allowed    loadSimulation: static/app.js -> static/studio/simulation.js (view./hooks. rewrite only)
allowed    play: static/app.js -> static/studio/transport.js (view./hooks. rewrite only)
allowed    resize: static/app.js -> static/studio/scene.js (view./hooks. rewrite only)
allowed    scrubTo: static/app.js -> static/studio/transport.js (view./hooks. rewrite only)
allowed    sculptAndSimulate: static/app.js -> static/studio/simulation.js (view./hooks. rewrite only)
allowed    showFault: static/app.js -> static/studio/status.js (view./hooks. rewrite only)
allowed    switchMobileTab: static/app.js -> static/studio/shell.js (view./hooks. rewrite only)
allowed    tick: static/app.js -> static/studio/transport.js (view./hooks. rewrite only)
allowed    updateProgressElapsed: static/app.js -> static/studio/jobs.js (view./hooks. rewrite only)
allowed    updateProvenance: static/app.js -> static/studio/scene.js (view./hooks. rewrite only)
allowed    updateRigAt: static/app.js -> static/studio/transport.js (view./hooks. rewrite only)
allowed    updateUnassignedNote: static/app.js -> static/studio/scene.js (view./hooks. rewrite only)
allowed    wakeActiveJob: static/app.js -> static/studio/jobs.js (view./hooks. rewrite only)
allowed    wireEvents: static/app.js -> static/studio/shell.js (view./hooks. rewrite only)
check-moves: unchanged=201 allowed=24 mismatched=0 missing=0 added=0 duplicated=0
check-moves: OK
```

## 7. Phase 5 — the guards, and their negative cases (task 6.1)

Commit: `b1fd69a`.

Both structure guards run green on the final tree:

```
scripts/safe-test.sh tests/test_module_structure.py
Ran 10 tests in 6.946s
OK
safe-test: status=0 peak_rss_mb=88 wall_s=7 tier=default
```

```
scripts/safe-test.sh --node
# tests 53
# pass 52
# fail 0
# skipped 1
```

Each negative case was then demonstrated on the real tree (probe files created, the guard
run, the probe deleted):

| Negative case | Probe | Guard output |
| :--- | :--- | :--- |
| Over-budget file | `static/studio/zz_oversize_probe.js` with 702 lines | `FAIL: test_no_module_or_test_file_is_over_budget` → `'static/studio/zz_oversize_probe.js: 702 lines (source budget 700)'` |
| Facade patch | `tests/test_zz_probe_facade_patch.py` with `patch.object(toolpath_sim, 'GOUGE_CHUNK_POSES', 7)` | `FAIL: test_tests_patch_defining_modules` → `'tests/test_zz_probe_facade_patch.py:8 patches a toolpath_sim attribute; patch the defining module (toolpath.gouges, toolpath.resample)'` |
| Injected cycle | `static/studio/zz_cycle_a.js` ⇄ `zz_cycle_b.js` | `not ok 10 - the studio import graph is acyclic` → `['static/studio/zz_cycle_a.js', 'static/studio/zz_cycle_b.js', 'static/studio/zz_cycle_a.js']` |

After deleting the probes both guards are green again (`Ran 10 tests … OK`, `# fail 0`).

The suite also carries the same three negative cases as permanent tests
(`test_an_over_budget_file_is_named_with_its_line_count`,
`test_a_facade_patch_is_rejected`, `an injected cycle is reported`), so a regression in the
detector itself fails the tier.

## 8. Final verification on the finished tree (task 7.1)

All three tiers were run once more on the final commit (`b1fd69a`), after the phase-5
guard proof.

```
scripts/safe-test.sh
Ran 252 tests in 225.066s
OK (skipped=24)
safe-test: status=0 peak_rss_mb=455 wall_s=226 tier=default
```

```
scripts/safe-test.sh --node
1..53
# tests 53
# suites 0
# pass 52
# fail 0
# cancelled 0
# skipped 1
# todo 0
safe-test: status=0 peak_rss_mb=249 wall_s=83 tier=default
```

```
RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=6291456 scripts/safe-test.sh
Ran 252 tests in 271.723s
OK (skipped=6)
safe-test: status=0 peak_rss_mb=507 wall_s=272 tier=heavy
```

The three golden digests were also re-run on their own:

```
RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=6291456 scripts/safe-test.sh \
  tests.test_toolpath_pipeline.TestSyntheticToolpaths.test_output_matches_the_golden_digest \
  tests.test_toolpath_pipeline.TestSyntheticToolpathsFullTarget.test_output_matches_the_golden_digest \
  tests.test_head2.TestHead2ToolpathBaseline.test_output_matches_the_golden_digest
test_output_matches_the_golden_digest (tests.test_toolpath_pipeline.TestSyntheticToolpathsFullTarget…) ... ok
test_output_matches_the_golden_digest (tests.test_head2.TestHead2ToolpathBaseline…) ... ok
Ran 3 tests in 32.366s
OK
safe-test: status=0 peak_rss_mb=238 wall_s=33 tier=heavy
```

No commit on this branch touches `tests/fixtures/golden_*.json`
(`git log 406fc32..HEAD -- tests/fixtures/golden_*.json` is empty).

| Tier | Tests | Skipped | Result | peak_rss_mb | wall_s | Budget |
| :--- | ---: | ---: | :--- | ---: | ---: | :--- |
| default | 252 | 24 | `OK` | 455 | 226 | ≤ 1536 MB, ≤ 600 s |
| node | 53 | 1 | 52 pass | 249 | 83 | — |
| heavy | 252 | 6 | `OK` | 507 | 272 | ≤ 1536 MB, ≤ 600 s |

## 9. Requirement Adherence Audit Matrix (`module-structure`)

| Requirement | Scenario | Verifying evidence | Status |
| :--- | :--- | :--- | :--- |
| Toolpath package behind the `toolpath_sim` facade | Existing importers are untouched | `tests/test_module_structure.py::FacadeTest::test_facade_defines_nothing_and_exports_the_inventory` (all 36 inventory names resolve); `tests._reference`, `_profile_probe`, `_probe_shim`, `_phase_probe` and `scripts/sweep_path` import cleanly; the full default tier runs them | PASS |
| | The facade defines nothing | `FacadeTest::test_facade_defines_nothing_and_exports_the_inventory` (AST: docstring + imports + `__all__` only; `toolpath/__init__.py` has no statements); negative case `test_a_facade_definition_is_rejected` | PASS |
| Studio client split behind the `app.js` entry | Guards cover the new modules | `tests/test_xp_ui_lint.mjs` (emoji, zero-trig, `+Y`-up over `app.js` + every `static/studio/*.js`), `tests/test_wax_sdf.mjs` zero-trig; planted `Math.sin` in `decode.js` → `'static/studio/decode.js must contain zero Math.sin'`; planted emoji in `api.js` → `static/studio/api.js contains emoji "😀"` | PASS |
| | The studio still loads end to end | browser smoke tests 1–7 on the split client, unchanged (default toolpath load, 20-frame tip tracking, orbit/phi, tool-only detail, GLB fallback, wax colours) | PASS |
| Kinematics and server keep their public modules | Spec-pinned server state stays in `server.py` | `tests/test_module_structure.py::ServerPlacementTest` (`_GEN_SEMAPHORE`, `_JOBS`, `_JOBS_LOCK`, 7 `@app` routes; no route or store in `server_support/`); `test_server_api` exercises every endpoint | PASS |
| | `kinematics` keeps its public names | `FacadeTest::test_kinematics_keeps_its_public_names` (all 10 inventory names); `test_kinematics` and `test_tool_model` run against the re-exports | PASS |
| The decomposition is move-only | Mechanical proof of move-only | `scripts/check_moves.py --base 406fc324…`: `unchanged=201 allowed=24 mismatched=0 missing=0 added=0` (the 24 allowed are 1 Python definition and 23 studio functions differing only by a `view.`/`hooks.` prefix); top-level statements compared separately (all 22 `app.js` statements, all 24 `server.py` statements, and all 7 `kinematics.py` module-level assignments — 4 moved byte-identically to `machine_config.py`, 3 retained) | PASS |
| | Goldens unchanged | `test_output_matches_the_golden_digest` ×3 (short-stock in the default tier; `base_head` and `head_2` in the heavy tier) after every phase; golden files untouched | PASS |
| Size budget | A regrown file fails | `tests/test_module_structure.py::SizeBudgetTest`; live probe: a 702-line `static/studio/zz_oversize_probe.js` → `'static/studio/zz_oversize_probe.js: 702 lines (source budget 700)'` | PASS |
| Acyclic module graphs | A cycle is rejected | `tests/test_studio_modules.mjs` (`findCycles`), live probe: `zz_cycle_a.js` ⇄ `zz_cycle_b.js` → `not ok 10 - the studio import graph is acyclic` naming the cycle; Python side: `IsolationTest::test_every_module_imports_alone` imports every `toolpath.*`, `machine_config`, `diagnostics` and `server_support.*` module alone in a fresh `python -I`, then all of them together | PASS |
| Tests patch defining modules | A facade patch is rejected | `tests/test_module_structure.py::PatchRuleTest`; live probe `tests/test_zz_probe_facade_patch.py` → `'…:8 patches a toolpath_sim attribute; patch the defining module (toolpath.gouges, toolpath.resample)'`; the three tunable patches now patch `toolpath.gouges` / `toolpath.resample` | PASS |

### Non-normative checks

| Check | Evidence | Status |
| :--- | :--- | :--- |
| No source module > 700 lines, no test file > 900 | `size_violations(ROOT) == []` (largest source `server.py` 655; largest test `tests/test_server_api.py` 723) | PASS |
| Test-count invariant | 242 before → 252 after in both default and heavy tiers (the +10 is `tests/test_module_structure.py`); node 46 → 53 (+6 studio, +1 studio-wide trig guard) | PASS |
| ESLint clean | `npm run test:node` runs `eslint .` first; no errors | PASS |
| Manual "Studio sanity" check (`tests.md`) | Left to the maintainer — it needs a real browser over the tunnel | DEFERRED |

## 10. Line-count table (before → after)

| File | Before | After | Budget |
| :--- | ---: | ---: | ---: |
| `toolpath_sim.py` | 2,759 | 100 (facade) | 700 |
| `toolpath/` (13 files) | — | 2,867 (largest `finishing.py` 527) | 700 each |
| `tests/test_carver_sim.py` | 3,066 | — (split into 10 files) | 900 |
| `tests/test_*.py` area files (10) | — | 3,246 (largest `test_server_api.py` 723) | 900 each |
| `static/app.js` | 1,645 | 85 (entry) | 700 |
| `static/studio/` (10 files) | — | 1,670 (largest `shell.js` 243) | 700 each |
| `kinematics.py` | 837 | 577 | 700 |
| `machine_config.py` | — | 199 | 700 |
| `diagnostics.py` | — | 99 | 700 |
| `server.py` | 755 | 655 | 700 |
| `server_support/` (4 files) | — | 176 (largest 63) | 700 each |
| `static/wax_sdf_core.js` | 1,014 | 1,014 | exempt (reason in the test) |
| `tests/test_module_structure.py` | — | 386 | 900 |
| `tests/test_studio_modules.mjs` | — | 241 | 900 |
| `scripts/check_moves.py` | — | 288 (dev-only tool) | — |

No file grew: every original monolith is under its budget and the new modules are all far
below it. `toolpath_sim.py`'s 100 lines are the docstring, 36 re-exported names and
`__all__`.

## 11. Resolved assumptions & empirical proof

| Assumption (research.md) | Outcome | Evidence |
| :--- | :--- | :--- |
| No moved toolpath function relies on `toolpath_sim`'s module globals beyond the listed constants | **Confirmed.** Each `toolpath.*` module imports on its own in a fresh `python -I`, and the AST check found no name changes. The only shared mutable object, `RESAMPLE_STATS`, is mutated in place by `toolpath.resample`, so the facade re-export is the same dict (`tests/_probe_shim` reads it) | `IsolationTest`, `check_moves.py` |
| Splitting `app.js` needs no circular imports once callbacks are registered by the entry | **Confirmed with two seams beyond the D3 example.** `status` ⇄ `transport` and `transport` ⇄ `simulation` are the real cycles; both are cut by `context.hooks` (`hooks.pause`/`hooks.updateRigAt`/`hooks.updateStatusCells` and `hooks.sculptAndSimulate`). `shell` reaches everything upward through hooks as well | `tests/test_studio_modules.mjs` (acyclic), browser smoke tests |
| Heavy goldens still match after every phase | **Confirmed** after phases 1, 2 and 4 and on the final tree | the three golden tests in each heavy run |
| ESLint `no-undef` from `ui-client-hardening` catches every missed client import | **Confirmed — it caught four.** The first generated split missed `listFormats` (a template-literal expression the identifier scan had stripped), a spread (`...previewGroup` read as a property access), `RAD_TO_DEG` inside a template literal, and `DEFAULT_LIMITS` in a spread | `npx eslint .` output during phase 3 |
| (new) A facade patch in the tests would silently no-op | **Confirmed.** `patch.multiple(toolpath_sim, build_roughing=…)` stopped affecting the pipeline the moment `generate_synthetic_carve_path` imported the name directly, and three tunable patches stopped applying. Fixed by qualifying the calls in `toolpath.pipeline` and moving the patches to the defining modules | `check_moves.py` (`allowed` line), `TestProgressWeights` |
| (new) `check_moves.py`'s body comparison is enough | **Refuted for statements.** It compares function/class bodies only; it missed a dropped `for`-loop body in `context.js` (ESLint caught it) and four dropped `app.mount(...)` blocks in `server.py` (the server UI tests caught them). Both were restored verbatim, and the statement-level comparison is now part of the per-phase evidence | §5, §6 |

## 12. Nomenclature & code symbol audit

| Glossary term (research.md) | Where it appears in the code | Match |
| :--- | :--- | :--- |
| move-only | `scripts/check_moves.py` (docstring, report), this file | yes |
| facade | `toolpath_sim.py` (docstring: "re-export"), `kinematics.py` (`# Re-exported so every existing ``kinematics`` importer keeps working (D4).`) | yes |
| defining module | `tests/test_module_structure.py` (`patch the defining module (toolpath.gouges, toolpath.resample)`) | yes |
| studio client | `static/app.js` docstring ("the studio client in `./studio/`"), `tests/test_studio_modules.mjs`, `tests/test_xp_ui_lint.mjs` (`studioSources`) | yes |
| size budget | `tests/test_module_structure.py` (`SOURCE_BUDGET`, `TEST_BUDGET`, `EXEMPTIONS`) | yes |

Public names: every function, class and constant kept its name. The only new names are the
modules themselves (`toolpath.*`, `machine_config`, `diagnostics`, `server_support.*`,
`static/studio/*.js`), the two new objects `context.view` and `context.hooks`, and
`scripts/check_moves.py`. No test was renamed; the ten area files keep their class names.

## 13. Open items for the maintainer

1. **`npm ci` fails `EINTEGRITY` on `three@0.187.0`** in this container: the registry
   tarball hash differs from `package-lock.json`. `node_modules` was copied from the merged
   `ui-client-hardening` worktree, so the node lane runs against the same tree as
   `origin/main`. The lockfile entry was **not** edited and `--force`/`--no-package-lock`
   were not used. A maintainer needs to re-resolve that one entry (or pin the registry)
   before a clean CI install can succeed.
2. **Manual "Studio sanity"** (`tests.md`): open the studio over the tunnel, generate a
   toolpath on load, exercise playback, scrub, menus, tabs, help, upload refusal and the
   collision log; confirm the network panel loads each `static/studio/*.js` once. Not
   performed here (no browser over the tunnel in this session); the automated browser smoke
   test covers load, slider replay and the client-error path.

## 14. Quick re-verification (60-second audit)

```bash
# 1. the move is mechanical (about 2 s)
.venv/bin/python scripts/check_moves.py --base 406fc3248f9e3acad8e854ea5539433a19c44be9

# 2. structure guards: facade, isolation, size, patch rule, server placement (about 7 s)
scripts/safe-test.sh tests/test_module_structure.py

# 3. the node lane: ESLint, studio graph, decode/jobs units, UI guards, browser smoke (about 85 s)
scripts/safe-test.sh --node
```

Expected: `check-moves: OK` with `unchanged=201 allowed=24`, `Ran 10 tests … OK`, and
`# pass 52 / # fail 0` with one skipped benchmark.

## 15. Phase status

| Phase | Commit | Default tier | Heavy tier | Node lane |
| :--- | :--- | :--- | :--- | :--- |
| 1 — `toolpath/` package + facade (+ group-1 scaffolding) | `27294a5` | 252, 2 expected guard failures | 252, goldens ok, size guard red | red (studio missing, by design) |
| 2 — test split | `2fafafb` | 252, size guard only | 252, goldens ok, size guard only | — |
| 3 — studio client | `073d3c5` | 252, size guard only | — | 53, 0 fail |
| 4 — `machine_config`/`diagnostics`/`server_support` | `78519aa` | 252, **OK** | 252, **OK**, goldens ok | — |
| 5 — guard proof | `b1fd69a` | 252, **OK** | 252, **OK** | 53, 0 fail |

## 16. Post-implementation review corrections

The orchestration review found two issues in the split that the full-suite run masked;
both are fixed on the branch and re-verified.

1. **`server.py` duplicated `ROOT`, `SERVICE_NAME` and `VERSION`** (it imported them from
   `server_support` and then re-assigned identical values). The redundant assignments were
   removed; `server.py` now uses the single `server_support` definitions. Values are
   unchanged (`ROOT` is the repo root, `carver-sim`, `0.1.0`), and `from server import app`
   is the only external use.
2. **Five split test files used `unittest.mock` without importing it.** The full suite
   passed only because another file imported `unittest.mock` first, which sets the attribute
   on the `unittest` module. `scripts/safe-test.sh tests/test_server_api.py` alone failed
   with `module 'unittest' has no attribute 'mock'`. Explicit `import unittest.mock` was
   added to `test_gouges.py`, `test_resample.py`, `test_server_api.py`, `test_tiers.py` and
   `test_toolpath_pipeline.py`.
3. **The patching guard was line-based and missed multi-line patches.** It is now `ast`-based:
   it flags `patch.object(<facade>, "<UPPER_CASE>")` and
   `patch("<facade>.<UPPER_CASE>")` for `toolpath_sim` and `kinematics` wherever the line
   breaks fall, while still allowing facade *functions* the server looks up through the
   facade (the six `patch.object(toolpath_sim, "generate_synthetic_carve_path", …)` sites).
   The delta spec and the synced `module-structure` spec were narrowed to match, and the
   negative case now includes a multi-line patch.

Standalone targeted runs after the fix (each file alone):

| File | Tests | Result |
| :--- | ---: | :--- |
| `tests/test_server_api.py` | 25 | `OK (skipped=1)` |
| `tests/test_gouges.py` | 10 | `OK` |
| `tests/test_resample.py` | 10 | `OK` |
| `tests/test_toolpath_pipeline.py` | 32 | `OK (skipped=15)` |
| `tests/test_tiers.py` | 4 | `OK` |
| `tests/test_module_structure.py` | 10 | `OK` |

Final re-verification on the corrected tree:

```
$ scripts/safe-test.sh
Ran 252 tests in 222.798s
OK (skipped=24)
safe-test: status=0 peak_rss_mb=457 wall_s=224 tier=default

$ scripts/safe-test.sh --node
# tests 53
# pass 52
# fail 0
# skipped 1
safe-test: status=0 peak_rss_mb=248 wall_s=80 tier=default

$ RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=6291456 scripts/safe-test.sh
Ran 252 tests in 278.594s
OK (skipped=6)
safe-test: status=0 peak_rss_mb=486 wall_s=279 tier=heavy

$ .venv/bin/python scripts/check_moves.py --base 406fc3248f9e3acad8e854ea5539433a19c44be9
check-moves: unchanged=201 allowed=24 mismatched=0 missing=0 added=0 duplicated=0
check-moves: OK
```

The goldens remain unchanged (`git log … -- tests/fixtures/golden_*.json` is empty; the
heavy tier's golden tests pass).

**Known limitation of `check_moves.py`'s Python rule:** it collapses every `a.b` to `b`
before comparing, so it is broader than the docstring's "module-qualified names only" (it
would also accept `np.sum` → `other.sum`). The 24 allowed differences are listed verbatim in
Appendix A; every one is module qualification or the D3 `view.`/`hooks.` rewrite, but a
reviewer still has to read that list.

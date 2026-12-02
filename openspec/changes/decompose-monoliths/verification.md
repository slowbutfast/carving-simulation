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

Status: **in progress** — see the phase table at the end.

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

Commit: _pending_.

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

Commit: _pending_.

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

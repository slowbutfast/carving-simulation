## ADDED Requirements

### Requirement: Trajectory payload carries per-frame stage
The encoded trajectory SHALL include:
- a `stage` column (`uint8`, one entry per frame)
- a `stage_names` list, where `stage_names[stage[i]]` is the generator stage of frame `i` (for example `roughing`, `roughing_link`, `finishing`, `finishing_link`)

`stage_names` SHALL be in order of first appearance. Existing columns SHALL be unchanged.

#### Scenario: Stage column round-trips
- **WHEN** a `demo` trajectory is encoded and decoded
- **THEN** the `stage` column has `frame_count` entries, and mapping each one through `stage_names` reproduces `frame["stage"]` for every frame

## MODIFIED Requirements

### Requirement: Structured, run-grouped backend `CollisionEventLog`
`toolpath_sim.generate_synthetic_carve_path` SHALL populate `ToolpathResult.collision_events` (default `[]` on early-return paths other than the soft-limit path below) via `CollisionEventLog` without altering `DiagnosticCollector` deduplication or `detect_gouges` return type. Events SHALL be capped per code in **runs** (`max_events_per_code: 200`), keeping the deepest/worst `N` runs and recording `truncated: true, dropped: k` on overflow:
- `GOUGE` events SHALL group consecutive **sampled** frames (accounting for `GOUGE_FINISHING_STRIDE = 4` and `GOUGE_LINK_STRIDE = 50`) and include `frame_range`, `stage`, worst-frame `joints` (`r_mm`, `theta_deg`, `h_mm`, `phi_deg`), `pose` (`tip_xyz_wax`, `tool_axis_wax`), `deepest_sample_xyz_wax`, `surface_point_xyz_wax`, `depth_mm`, and `excess_mm`.
- `BLADE_BROADSIDE_FEED` events SHALL group contiguous broadside cutting frames with `frame_range`, `stage`, and `length_mm`.
- `UNREACHABLE_UNDERCUT_AREA` SHALL emit summary angle/z/theta ranges.
- `SOFT_LIMIT_EXCEEDED` SHALL be collected by two post-passes that share one limit-check implementation:
  - `soft_limit_runs(frames, config)` SHALL keep its existing frame-index semantics and success-path call. It reports contiguous emitted-frame runs with `frame_range`.
  - `soft_limit_joint_runs(joints, stages, config)` SHALL run over the **pre-resample joint list and its stages**, only when the collector holds an error and before the early return. It reports contiguous joint-index runs with `joint_range`.
  - Both SHALL group violations by (axis, stage, side), where `side` is the violated bound (`low` or `high`), and use the same `1e-9` tolerance and θ wrap as `validate_joints`.
  - Each joint-run event SHALL carry `axis`, `stage`, `side`, `joint_range`, `bound`, `limits`, and the worst run member's `value`, `overshoot`, `joints` (`r_mm`, `theta_deg`, `h_mm`, `phi_deg`) and `wax` (`r_s_mm`, `z_s_mm`).

  `frame_range` SHALL be `null` for joint-run events, because no frames exist on that path.

`server.py` SHALL handle the four HTTP `422` paths explicitly:
- Tool/stock config validation, sculpt fatal (`STOCK_BOUNDS_EXCEEDED`), and `FrameCapExceededError` SHALL include `collision_log: null` in `detail`.
- Trajectory errors (`SOFT_LIMIT_EXCEEDED`, etc.) SHALL build `collision_log` before raising `422`, write it atomically (`tempfile` + `os.replace`) to `config["logging"]["collision_log_path"]`, and include `collision_log` in `detail` (just as `200` responses do). `SimulationRequest.mesh_path` SHALL be restricted to `presets/` (returning HTTP `422` on path traversal).

An uncaught exception in a generation job SHALL finish the job with `error_kind: "internal"` and a `detail` that contains:
- `exception: {"type": <class name>, "message": <str(exception)>}`, always
- `traceback`, a list of at most 15 formatted lines from the end of the traceback, only when `config["logging"]["verbose_errors"]` is true (default `true`)

#### Scenario: `collision_log` is written atomically on 200 and trajectory-error 422
- **WHEN** `POST /api/sculpt-and-sim` completes or raises `422` from trajectory errors (with `logging.collision_log_path` overridable to a temp path in tests)
- **THEN** `collision_log` is present in the response/detail and written atomically to the configured path
- **AND** non-trajectory `422` responses return `collision_log: null`

#### Scenario: `mesh_path` rejects path traversal outside `presets/`
- **WHEN** `POST /api/sculpt-and-sim` receives `mesh_path: "../machine_config.json"`
- **THEN** the server rejects the request with HTTP `422`

#### Scenario: Soft-limit error log contains located runs
- **WHEN** generation fails with `SOFT_LIMIT_EXCEEDED`
- **THEN** the written collision log contains at least one `SOFT_LIMIT_EXCEEDED` event with `axis`, `stage`, `side`, `joint_range`, `bound`, `overshoot > 0`, `joints` and `wax`

#### Scenario: Internal error exposes the exception
- **WHEN** generation raises `ValueError("boom")` inside the job worker
- **THEN** the job status is `error` with `error_kind: "internal"`, and `detail.exception` equals `{"type": "ValueError", "message": "boom"}`
- **AND** `detail.traceback` is a non-empty list of at most 15 strings when `logging.verbose_errors` is true, and is absent when it is false

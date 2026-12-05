# Verification — verbose-generation-errors

## Executive Summary & Environment

| Field | Value |
| :--- | :--- |
| Status | **PASS** for implemented scope; 5.2's owner rerun is **PENDING OWNER** |
| Date | 2026-12-03 |
| Commit state | working tree only (no add/commit/stash/checkout) |
| OS | Linux (container) |
| Python | repo virtualenv `.venv/bin/python` (command: `scripts/safe-test.sh`) |
| Node | v22.23.2; `npm ci` was not possible (registry integrity error on `three@0.187.0`), so `node_modules` was restored from the sibling worktree `carving-simulation-wt/decompose-monoliths` (identical pinned versions: three 0.187.0, eslint 10.16.0, globals 17.15.0, playwright-core 1.65.1) |
| Test runner | `scripts/safe-test.sh` for every run (Python lane + node lane) |
| Heavy tier | not run in this pass (the orchestrator runs it during verification) |

Changed implementation files: `diagnostics.py`, `toolpath/collision_log.py`, `toolpath/pipeline.py`, `server.py`,
`server_support/encoding.py`, `machine_config.json`, `machine_config.py`, `scripts/tunnel.sh` (untracked owner
file, edited but not staged), `static/studio/decode.js`, `static/studio/status.js`, `static/studio/jobs.js`,
`static/xp.css`.

Changed tests: `tests/test_collision_log.py`, `tests/test_toolpath_pipeline.py`, `tests/test_server_api.py`,
`tests/test_studio_modules.mjs`, and **one required update outside the handoff's test list**:
`tests/test_head2.py::test_early_return_paths_report_no_collision_events` asserted that a soft-limit early return
has *no* `collision_events`, which this change's delta spec explicitly reverses ("default `[]` on early-return
paths other than the soft-limit path below"). It is now
`test_early_return_paths_report_only_located_soft_limit_runs`. Leaving it untouched would have kept the default
tier red.

## Requirement Adherence Audit Matrix

### `carver-kinematics` — ADDED "Generation-time soft-limit diagnostics carry location context"

| Requirement / clause | Code | Verifying test | Status |
| :--- | :--- | :--- | :--- |
| One top-level `SOFT_LIMIT_EXCEEDED` per violating axis | `toolpath/pipeline.py::_annotate_soft_limit_runs`, `diagnostics.py::DiagnosticCollector.annotate` | `TestSoftLimitDiagnostics.test_generation_returns_no_frames_and_one_diagnostic_per_axis` | PASS |
| Message names axis, worst value, violated bound, stage, joint range, worst pose `(r, θ, h, φ)` | `toolpath/pipeline.py` (`f"{axis} axis ... worst at joint ..."`) | `TestSoftLimitDiagnostics.test_the_diagnostic_names_the_stage_and_the_worst_pose` | PASS |
| `context` carries `stage`, `joint_range`, `runs`, `worst{joint_index,value,bound,overshoot,joints,wax}` | `toolpath/pipeline.py`, `toolpath/collision_log.py::soft_limit_joint_runs` | same test + `test_the_collision_log_carries_the_located_runs` | PASS |
| `count` keeps the total violating-joint meaning | `DiagnosticCollector.annotate` (does not touch `count`) | `TestSoftLimitDiagnostics.test_the_post_pass_agrees_with_validate_joints` | PASS |
| Scenario: h-limit violation names stage and pose (`context.stage` in stages, `i ≤ j`, `overshoot > 0`, `h_mm` below bound, message has `worst at`) | as above | `TestSoftLimitDiagnostics` (4 tests) | PASS |
| Scenario: context absent on a successful generation | `Diagnostic.as_dict` emits `context` only when set; pipeline annotates only on the error branch | `TestSyntheticToolpaths.test_success_path_diagnostics_have_no_context` | PASS |

### `face-sculpt-sim` — ADDED "Trajectory payload carries per-frame stage"

| Requirement / clause | Code | Verifying test | Status |
| :--- | :--- | :--- | :--- |
| `stage` column, `uint8`, one entry per frame | `server_support/encoding.py::_encode_trajectory` | `TestSimulationAPI.test_trajectory_carries_a_stage_column_that_round_trips` | PASS |
| `stage_names` in first-appearance order; `< 256` asserted | `_encode_trajectory` | same test (`["roughing", "finishing"]`) | PASS |
| Existing columns unchanged | `_encode_trajectory` (only adds a column) | `test_sculpt_and_sim_columnar_contract` | PASS (audit) |
| Scenario: stage column round-trips | `_encode_trajectory` + client `decode.js` | server round-trip test; `tests/test_studio_modules.mjs` "decode.js exposes the per-frame stage name" | PASS |

### `face-sculpt-sim` — MODIFIED "Structured, run-grouped backend `CollisionEventLog`"

| Requirement / clause | Code | Verifying test | Status |
| :--- | :--- | :--- | :--- |
| Frame pass `soft_limit_runs(frames, config)` kept, success-path call kept | `toolpath/collision_log.py`, `toolpath/pipeline.py` (~L172) | existing `TestSoftLimitPostPass` tests | PASS |
| New `soft_limit_joint_runs(joints, stages, config)` over pre-resample joints, only when the collector has an error, before the early return | `toolpath/collision_log.py`, `toolpath/pipeline.py` error branch | `TestSoftLimitDiagnostics` (`setUpClass` spies on the call) | PASS |
| Both groups by `(axis, stage, side)`, same `1e-9` tolerance and θ wrap | shared `_violation_runs` / `_limit_columns` / `_degrees_wrapped` | `TestSoftLimitJointRuns.test_groups_by_axis_stage_and_side_with_the_worst_joint`, `.test_theta_is_wrapped_like_validate_joints`, `TestSoftLimitPostPass.test_low_and_high_sides_are_separate_runs` | PASS |
| Joint events carry `axis, stage, side, joint_range, bound, limits, value, overshoot, joints, wax` | `soft_limit_joint_runs` | `TestSoftLimitJointRuns`, `TestSoftLimitDiagnostics.test_the_collision_log_carries_the_located_runs` | PASS |
| `frame_range: null` on joint events | `soft_limit_joint_runs` | same | PASS |
| Cap per code in runs, ranked by worst (here `overshoot`) | `CollisionEventLog.add_run(weight=event["overshoot"])` | `TestSoftLimitJointRuns.test_joint_runs_are_capped_by_overshoot` | PASS |
| Scenario: `collision_log` written atomically on 200 and trajectory-error 422; non-trajectory 422 null | `server_support/collision_report.py`, `server.py` (unchanged paths) | `TestCollisionLogAPI.test_200_returns_and_writes_the_collision_log`, `.test_trajectory_422_returns_and_writes_the_collision_log`, `.test_non_trajectory_422_returns_a_null_collision_log` | PASS |
| Scenario: `mesh_path` rejects traversal | `server.py` (unchanged) | `TestCollisionLogAPI.test_mesh_path_traversal_is_rejected` | PASS |
| Scenario: soft-limit error log contains located runs | `pipeline.py` + `server.py` 422 writer | `TestCollisionLogAPI.test_soft_limit_422_log_contains_located_runs` (real short-stock failure, real file write) | PASS |
| Scenario: internal error exposes `{"type","message"}` always; `traceback` last ≤15 lines only when `logging.verbose_errors` | `server.py::_run_job`, `_traceback_tail`, `_verbose_errors` | `TestSimulationJobs.test_unexpected_error_exposes_the_exception_and_traceback`, `.test_internal_error_without_verbose_errors_omits_the_traceback` | PASS |

### `xp-studio-ui` — ADDED "Failed jobs report every diagnostic with its context"

| Requirement / clause | Code | Verifying test | Status |
| :--- | :--- | :--- | :--- |
| Status text stays the first diagnostic's message | `jobs.js::reportJobFailure` (`text` from `message`/`jobErrorText`) | `test_studio_modules.mjs` "reportJobFailure lists every diagnostic with its context" (asserts `#status-text`) | PASS |
| Every `detail.diagnostics` entry appended with its code/severity | `jobs.js` loop → `status.js::appendDiagnostic` | same | PASS |
| `context` rendered as a second line: stage, joint range, `r … θ … h … φ …` | `status.js::diagnosticContext` | same | PASS |
| `API_ERROR` `<type>: <message>` when `detail.exception`; then the traceback row | `jobs.js` | "reportJobFailure shows the exception and the traceback rows" | PASS |
| `console.error('[carver] generation failed', body)` | `jobs.js` | "reportJobFailure lists every diagnostic with its context" | PASS |
| Rows built from DOM nodes; no backend string into `innerHTML` | `status.js::appendDiagnostic` (`createElement`/`createTextNode`/`textContent`) | "markup in a backend message is shown as literal text" (no `<b>` element) | PASS |
| Scenario: two diagnostics each with a context line | as above | same test (`joints 12–20`, `joints 40–41`, stages present) | PASS |
| Scenario: exception + three-line traceback | as above | exception test | PASS |
| Scenario: `<b>x</b>` literal | as above | markup test | PASS |
| Base requirement "A server failure stays an API error" | `jobs.js` always appends an `API_ERROR` row (exception row or summary) | node "failed jobs" test (3 rows: 2 diagnostics + `API_ERROR`); browser smoke failed-job assertion | PASS |

### `xp-studio-ui` — ADDED "Playback-fault rows carry pose context"

| Requirement / clause | Code | Verifying test | Status |
| :--- | :--- | :--- | :--- |
| Collision row carries frame, body, stage, joints (φ in degrees), SDF depth | `status.js::handleCollision` | `test_studio_modules.mjs` "a playback-fault row names stage, joints and SDF depth" (`frame 70000`, `shaft`, `finishing_link`, `φ 28.65`, `-0.80`) | PASS |
| Real stage replaces the `rapid`/`cut` guess in the status reading | `status.js::enrichCollisionRun` (`frame.stage ?? guess`) | same module test (via `frameAt(...).stage`) | PASS |
| Scenario: shank collision at frame 70,000, body `shaft`, `sdf` −0.8 | as above | same | PASS |

## Resolved / Refined Assumptions

| Assumption (research.md) | Outcome | Evidence |
| :--- | :--- | :--- |
| **The owner's error is a playback fault, not a generation error.** | **Still an assumption — not resolved.** The change ships exactly the surfaces a rerun needs. The default `demo` still generates cleanly on `head_2` (64,220 frames, 5.4 s, no `SOFT_LIMIT_EXCEEDED`), which is consistent with a client-side fault but does not prove it. Recording the actual stage/pose requires the owner's rerun (5.2, PENDING OWNER). | `.scratch` probe (deleted): `head_2` demo, default h limits → frames 64,220, no soft-limit diagnostics |
| "A traceback tail of about 15 lines is enough" | Resolved as implemented: last 15 formatted lines, non-empty, only behind the flag | `test_unexpected_error_exposes_the_exception_and_traceback` (1 ≤ len ≤ 15), flag-off test (key absent) |
| "The post-passes agree with `validate_joint` at a boundary" | Resolved: the joint post-pass count equals the source validator's violating-joint count on a forced failure | `TestSoftLimitDiagnostics.test_the_post_pass_agrees_with_validate_joints` (1,206 violations) |
| "`Diagnostic.context` can be a plain dataclass field without changing goldens" | **Refuted, worked around.** `tests/_golden.py` canonically hashes `dataclasses.asdict(diagnostic)`, so a new field (even `None`) changes the diagnostics section. `context` is therefore set in `__post_init__` as a non-field attribute; `as_dict` still emits it only when set, and the golden digests are unchanged. | `test_output_matches_the_golden_digest` green; `git diff --stat tests/fixtures/golden_*.json` empty |
| "Raising `h_limits_mm[0]` to 120 makes the real `demo` fail" (tests.md manual step) | **Refuted on `head_2`.** The reachable floor tracks `h_min - pivot_to_tip`, so the generator simply cuts higher. Forced failures need the short-stock fixture (stock top below the raised floor), which the automated tests use. | `.scratch` probe: h floor 120 → 64,220 frames, 0 soft-limit diagnostics; 130/140/160/180 → 56,596/52,208/19,769/18,707 frames, still 0 |
| Client keeps one `API_ERROR` row per failed job | Resolved: retained (base `xp-studio-ui` requirement + browser smoke), now *plus* every diagnostic | node test asserts 3 rows; browser smoke green |

## Nomenclature & Code Symbol Audit

Glossary terms from `research.md` are used exactly:

| Glossary term | Code symbol / payload field | Notes |
| :--- | :--- | :--- |
| Generation error | `Diagnostic(severity="error")`, HTTP 422 | unchanged meaning |
| Internal error | `_run_job` `except Exception`, `error_kind="internal"` | unchanged meaning |
| Playback fault | `handleCollision`, `enrichCollisionRun` | unchanged meaning |
| Joint index | `joint_index`, `joint_range` | indices into the pre-resample list, never frames |
| Violation run | `_violation_runs`, `CollisionEventLog` events | maximal same-(axis, stage, side) stretch |
| Side | `event["side"]` ∈ `{"low", "high"}` | the violated bound, not the ±r branch |
| Context | `Diagnostic.context`, `/detail/diagnostics[i]/context` | emitted only when set |
| Worst | `event["overshoot"]` argmax, `context.worst` | largest overshoot, not first joint |
| Stage | `frame["stage"]`, `stage_names[stage[i]]`, `event["stage"]` | same names on both paths |

New identifiers: `soft_limit_joint_runs` (internal to `toolpath.collision_log`), `_limit_columns`, `_group_keys`,
`_split_on_key`, `_violation_runs`, `DiagnosticCollector.annotate`, `_annotate_soft_limit_runs`,
`_verbose_errors`, `_traceback_tail`, `_TRACEBACK_TAIL_LINES`, `.diag-context`, `.diag-trace`.
The `toolpath_sim` facade is unchanged (`soft_limit_runs` still exported; `soft_limit_joint_runs` is not), so
`tests/fixtures/facade_inventory.json` is untouched and `tests/test_module_structure.py` passes.

## Empirical Execution Logs (verbatim)

### Touched files (Python)

```
$ scripts/safe-test.sh tests/test_collision_log.py tests/test_toolpath_pipeline.py tests/test_server_api.py tests/test_head2.py
...
----------------------------------------------------------------------
Ran 87 tests in 26.971s

OK (skipped=20)
safe-test: status=0 peak_rss_mb=253 wall_s=28 tier=default
```

### Default tier

```
$ scripts/safe-test.sh
...
----------------------------------------------------------------------
Ran 267 tests in 226.441s

OK (skipped=25)
safe-test: status=0 peak_rss_mb=451 wall_s=227 tier=default
```

`peak_rss_mb=451 <= 1536` and `wall_s=227 <= 600`.

### Node lane

```
$ scripts/safe-test.sh --node
...
1..58
# tests 58
# suites 0
# pass 57
# fail 0
# cancelled 0
# skipped 1
# todo 0
# duration_ms 80242.739746
safe-test: status=0 peak_rss_mb=248 wall_s=83 tier=default
```

(The single skip is the `BENCH=1`-gated "SDF performance benchmark"; the headless Chromium smoke test
itself ran and passed — it loads the real `head_2` generation.)

### Goldens

```
$ git diff --stat tests/fixtures/golden_*.json
$ echo $?
0
```

The command produced **no output**: the golden digest files are unchanged. This is also asserted by
`TestSyntheticToolpaths.test_output_matches_the_golden_digest` and `tests/test_golden.py`.

### TDD evidence (before production edits)

```
FAILED (errors=5)   # tests/test_collision_log.py: no soft_limit_joint_runs; frame events had no "side"
FAILED (errors=1)   # tests/test_toolpath_pipeline.py: no soft_limit_joint_runs
FAILED (failures=1, errors=3)  # tests/test_server_api.py: no detail.exception, no stage_names, no located runs
not ok 13..17       # tests/test_studio_modules.mjs: stage, diagnostics list, exception rows, literal markup, pose row
```

### Configuration flag audit

```
$ .venv/bin/python - <<'PY'
import kinematics
from machine_config import ConfigError
config = kinematics.load_config()
config["logging"]["verbose_errors"] = "yes"
try:
    kinematics.load_config(config)
except ConfigError as error:
    print("rejected:", error)
print("default:", kinematics.load_config()["logging"]["verbose_errors"])
PY
rejected: config.logging.verbose_errors must be a boolean
default: True
```

### Tunnel warning audit

`scripts/tunnel.sh` prints, when `logging.verbose_errors` is true (verified by sourcing the function against
the real config and against a scratch config with the flag false, where it stays silent):

```
WARNING: logging.verbose_errors is true; failed generations will expose Python tracebacks (server file paths) to anyone with the tunnel URL. Set "verbose_errors": false under "logging" in machine_config.json and restart the server to disable.
```

### UI check (real studio, real `static/xp.css`, API routes intercepted)

A failure body with two `SOFT_LIMIT_EXCEEDED` diagnostics (each with `context`), `exception` and a four-line
`traceback` was served to the real studio in headless Chromium. The rendered panel text was:

```
SOFT_LIMIT_EXCEEDED x21
h axis 90.000 mm violates the low bound 120.000 mm at finishing joints 120-140; worst at joint 130: ...
finishing · joints 120–140 · r 48.50 θ 170.00 h 90.00 φ -12.00
SOFT_LIMIT_EXCEEDED
r axis 150.000 mm violates the high bound 135.000 mm at finishing_link joints 12-12; ...
finishing_link · joints 12–12 · r 150.00 θ 3.00 h 130.00 φ 0.00
API_ERROR
ValueError: boom
TRACEBACK
Traceback (most recent call last):
  File "toolpath/finishing.py", line 812, in build_finishing
    raise ValueError("boom")
ValueError: boom
```

Computed styles matched `design.md`: `.diag-context` → `rgb(85, 85, 85)`, 10px `"Courier New", monospace`,
`overflow-wrap: anywhere`; `.diag-trace` → 9px mono, `white-space: pre-wrap`, `max-height: 120px`,
`overflow: auto`. No emoji or new colors were introduced. The scenario screenshots were scratch artefacts and
were deleted with `.scratch/`.

## Quick Re-Verification (60-Second Audit)

```bash
cd /home/node/global-sandbox/projects/carving-simulation
scripts/safe-test.sh tests/test_collision_log.py tests/test_toolpath_pipeline.py tests/test_server_api.py
# expected: Ran 78 tests ... OK (skipped=17)
#           safe-test: status=0 peak_rss_mb=254 wall_s=25 tier=default

git diff --stat tests/fixtures/golden_*.json
# expected: no output
```

Full gate before a PR:

```bash
scripts/safe-test.sh            # Ran 267 tests ... OK (skipped=25); peak_rss_mb=451 wall_s=227
scripts/safe-test.sh --node     # # tests 58 # pass 57 # fail 0; peak_rss_mb=248 wall_s=83
```

## Notes for the Reviewer

- **Node modules:** `npm ci` fails in this container (npm receives a tarball for `three@0.187.0` that does not
  match the lockfile integrity). `node_modules` was repopulated from the sibling worktree
  `carving-simulation-wt/decompose-monoliths`, whose pinned versions match `package.json` exactly. No
  dependency was added or changed.
- **OpenSpec artifacts:** early in the session the `openspec` CLI left the change's `proposal.md`,
  `research.md`, `architecture.md`, `tests.md`, `specs/face-sculpt-sim/spec.md` and the handoff rewritten to
  the *pre-revision* text (the state `revisions.md` supersedes). They were restored to the committed revision
  with `git show HEAD:<path>`; no `git checkout`/`add`/`commit` was used, and only `tasks.md` (checkboxes plus
  the 5.2 note) and the new `verification.md` differ intentionally in this change directory.
- **Out-of-map test update:** `tests/test_head2.py`'s "early return has no collision events" assertion is
  reversed by the delta spec (see above), so it was updated; without it the default tier cannot pass.

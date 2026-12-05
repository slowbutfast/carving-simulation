## Automated Tests

- `scripts/safe-test.sh tests/test_toolpath_pipeline.py`:
  - A forced h-limit config (raise `h_limits_mm[0]` above the lowest roughing level on the short-stock fixture) fails with one `SOFT_LIMIT_EXCEEDED` per violating axis.
  - Each failing diagnostic has `context.stage` among the generated stage names, a `joint_range [i, j]` with `i ≤ j`, `worst.overshoot > 0`, `worst.joints.h_mm` below the bound, and a message containing the stage and `worst at`.
  - `count` equals the number of per-joint violations that `validate_joint` reports (the post-pass agrees with the source validator).
  - `collision_log.events` has `SOFT_LIMIT_EXCEEDED` runs with `frame_range: null`, `axis`, `stage`, `side`, `joint_range`, `bound`, `overshoot`, `joints` and `wax`.
  - No diagnostic carries `context` on a successful generation.
- `scripts/safe-test.sh tests/test_collision_log.py`:
  - `soft_limit_joint_runs` groups consecutive same-(axis, stage, side) violations, splits runs on a stage change, picks the largest overshoot as worst, and wraps θ the same way `validate_joints` does.
  - A low-side run and a high-side run on the same axis and stage stay separate.
  - The existing `soft_limit_runs(frames, config)` frame tests stay green.
  - The per-code cap and truncation apply to the new events, ranked by `overshoot`.
- `scripts/safe-test.sh tests/test_server_api.py`:
  - A job whose generator raises `ValueError("boom")` ends `error`/`internal` with `detail.exception == {"type": "ValueError", "message": "boom"}`.
  - `detail.traceback` is a list of 1–15 strings when `logging.verbose_errors` is true and absent when it is false.
  - A soft-limit 422 writes a log containing the located runs.
  - The encoded trajectory has a `stage` column of `frame_count` entries, and `stage_names` round-trips `frame["stage"]`.
- `scripts/safe-test.sh tests/test_golden.py` and the default tier: the short-stock golden digest is unchanged.
- `scripts/safe-test.sh --node` (`tests/test_studio_modules.mjs`, browser smoke):
  - `reportJobFailure` with two diagnostics appends both, each with a context line.
  - An `exception` plus `traceback` body appends `ValueError: boom` and a traceback row.
  - A `<b>x</b>` message renders as literal text with no `b` element.
  - `handleCollision` text contains the stage, a φ in degrees, and the SDF depth.
  - `decode` exposes `frame.stage` names.
  - The ESLint lint stays clean.

## Manual Verification

- **Generation error is located**:
  - **WHEN** `h_limits_mm[0]` in `machine_config.json` is temporarily raised to 120 and `demo` is generated
  - **THEN** the diagnostics panel lists `SOFT_LIMIT_EXCEEDED` with a context line `roughing… · joints i–j · r … θ … h … φ …`, and `logs/last_collision_report.json` contains matching events
- **Internal error is shown**:
  - **WHEN** an exception is temporarily injected in `toolpath/finishing.py` and `demo` is generated
  - **THEN** the panel shows `<Type>: <message>` and a scrollable traceback block, and the browser console shows `[carver] generation failed` with the full body
- **Playback fault is located**:
  - **WHEN** a `demo` run is played until a worker collision (if one occurs)
  - **THEN** the collision row names the frame, body, stage, joints with φ in degrees, and SDF depth, and the status-bar stage cell shows real stage names (`roughing`, `finishing_link`, …) during playback
- **Owner rerun**:
  - **WHEN** the owner reruns their failing case
  - **THEN** the reported stage and pose are recorded in this change's `verification.md` and in research.md (Verified facts), for use by the next changes

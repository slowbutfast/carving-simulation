## 1. Test Scaffolding (TDD)

- [x] 1.1 Write failing tests in `tests/test_collision_log.py` for the shared limit-run helper and `soft_limit_joint_runs`: grouping by (axis, stage, side), splitting on a stage change, choosing the worst overshoot, θ wrapping, the per-code cap, `joint_range`, and the wax pose. Keep the existing `soft_limit_runs(frames, config)` tests passing and add the side cases there too.
- [x] 1.2 Write failing tests in `tests/test_toolpath_pipeline.py` for "Generation-time soft-limit diagnostics carry location context": a forced h-limit config on the short-stock fixture, plus `context` absent on success
- [x] 1.3 Write failing tests in `tests/test_server_api.py` for "Internal error exposes the exception" (with the flag on and off), "Soft-limit error log contains located runs", and "Stage column round-trips"
- [x] 1.4 Write failing tests in `tests/test_studio_modules.mjs` for "Failed jobs report every diagnostic with its context" (all three scenarios) and "Playback-fault rows carry pose context"

## 2. Backend diagnostics

- [x] 2.1 Add `context: dict | None = None` to `Diagnostic` (emitted in `as_dict` only when set) and add `DiagnosticCollector.annotate(code, axis, message, context)` in `diagnostics.py`
- [x] 2.2 In `toolpath/collision_log.py`, extract the vectorised mask and contiguous-run grouping into a shared private helper; keep `soft_limit_runs(frames, config)` and its success-path call; add `soft_limit_joint_runs(joints, stages, config)` over the pre-resample joints. Both reuse `_joints_of`-style keys and the `validate_joints` tolerance and θ wrap.
- [x] 2.3 In the error branch of `toolpath/pipeline.py`, run `soft_limit_joint_runs`, add each run to `CollisionEventLog` with `weight=event["overshoot"]`, annotate the top diagnostic per axis, and keep the early return. Leave the success-path `soft_limit_runs(frames, cfg)` call in place.
- [x] 2.4 Keep the `toolpath_sim` facade as is: `soft_limit_runs` remains exported, and `soft_limit_joint_runs` stays internal to `toolpath.collision_log` (the pipeline and tests import it there). Update `tests/fixtures/facade_inventory.json` only if you decide to export the new name.

## 3. Server and payload

- [x] 3.1 Add `logging.verbose_errors` (bool, default `true`) to `machine_config.json` and its validation in `machine_config.py`
- [x] 3.2 In `server._run_job`, catch `Exception as error`; add `detail.exception` always and `detail.traceback` (last 15 lines) when the flag is set; keep `LOGGER.exception`
- [x] 3.3 In `server_support/encoding.py`, add the `stage` `uint8` column and `stage_names` (assert there are fewer than 256)
- [x] 3.4 Make `scripts/tunnel.sh` print the warning text from architecture.md (Risks) when `logging.verbose_errors` is true. The warning must say that tracebacks and server paths will be exposed through the tunnel, and how to disable them.

## 4. Client

- [x] 4.1 In `static/studio/decode.js`, expose `frame.stage` names from the `stage` column and `stage_names`
- [x] 4.2 Rewrite `status.appendDiagnostic` with `createElement` and `textContent`, adding the `.diag-context` line from `context`
- [x] 4.3 Make `jobs.reportJobFailure` take the body: append every `detail.diagnostics` entry, the exception row and a `.diag-trace` row, and `console.error('[carver] generation failed', body)`
- [x] 4.4 Extend `status.handleCollision` and `enrichCollisionRun` with stage, joints (φ in degrees) and `sdf`; use the real stage in the status-bar stage reading (`status.js:81`)
- [x] 4.5 Add the `.diag-context` and `.diag-trace` rules to `static/xp.css` per design.md

## 5. Verification & Empirical Audit

- [x] 5.1 Run the touched files with `scripts/safe-test.sh <files>`, then the default tier `scripts/safe-test.sh` (`peak_rss_mb ≤ 1536`, `wall_s ≤ 600`), then `scripts/safe-test.sh --node`; confirm the golden digests are unchanged
- [x] 5.2 Do the manual verification in tests.md, including the owner's rerun; record the reported failing stage and pose in research.md (Verified facts) — **SUPERSEDED (2026-12-05):** the rerun was to locate the 4-DOF rotation failure; the owner moved to a fixed-wrist 3-DOF model (`fixed-wrist-3dof`), which removes the φ path it would have diagnosed. The located-diagnostics machinery itself is verified in verification.md.
  - **PENDING OWNER**: the owner's rerun has not happened, so the reported failing stage and pose cannot be recorded in `research.md` yet. This item is deliberately left open.
  - Done programmatically: the located generation error is covered by `TestSoftLimitDiagnostics` and `TestCollisionLogAPI.test_soft_limit_422_log_contains_located_runs`; the failure panel (two `SOFT_LIMIT_EXCEEDED` rows with `.diag-context`, `ValueError: boom`, and a four-line `.diag-trace`) was driven in headless Chromium against the real studio and the real `static/xp.css` with the studio API routes intercepted. Measured styles: `.diag-context` 10px `"Courier New", monospace` `rgb(85, 85, 85)` `overflow-wrap: anywhere`; `.diag-trace` 9px mono, `white-space: pre-wrap`, `max-height: 120px`, `overflow: auto`. A `SHANK_COLLISION` row with stage, φ in degrees and SDF depth is unit-tested in `tests/test_studio_modules.mjs`.
  - Empirical note: raising `limits.h_limits_mm[0]` to 120 on the real `head_2` `demo` does **not** fail (5.4 s, 64,220 frames, no `SOFT_LIMIT_EXCEEDED`) because the generator's reachable floor tracks `h_min - pivot_to_tip`. The documented forced failure needs the short-stock fixture (whose stock top is below the raised floor), which is what the tests use.
- [x] 5.3 Populate verification.md with the Requirement Adherence Matrix, resolved assumptions (including "the owner's error is a playback fault"), and verbatim execution logs

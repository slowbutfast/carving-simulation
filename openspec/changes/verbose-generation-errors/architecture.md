> [!NOTE]
> This document specifies **technical system architecture only** (data flow, storage, APIs, concurrency, state synchronization, and security).
> All visual, aesthetic, and UI design decisions (colors, typography, component styling, responsive layout) must be defined in `design.md`.

## Context

There are three failure surfaces, and today each one drops the information needed to find the failure (research.md, Verified facts):

1. **Generation error (422).**
   - `joints.validate_joint` produces a `Diagnostic` with only the axis and value.
   - `DiagnosticCollector` keeps the first message per `code:axis`.
   - `pipeline.generate_synthetic_carve_path` returns early with `frames=[]` and a header-only log.
2. **Internal error.** `server._run_job` catches `Exception` and returns a fixed string.
3. **Playback fault.**
   - `status.handleCollision` shows the frame and body.
   - The payload has no stage column, so the client can only guess `rapid` or `cut`.

This is the first of four changes. Later changes (`toolpath-path-builder`, `tilt-check-sweep`, `tilted-undercut-roughing`) depend on these error surfaces being readable.

## System Architecture Diagram

```mermaid
flowchart LR
  R[roughing.build_roughing] -->|joints, stages| P[pipeline]
  F[finishing.build_finishing] -->|joints, stages| P
  P -->|collector.has_error| SJ[soft_limit_joint_runs post-pass]
  SJ -->|runs| CL[CollisionEventLog]
  SJ -->|context + message| C[DiagnosticCollector top diag per axis]
  P -->|ok| RS[resample → trajectory → frames+stage]
  RS --> SF[soft_limit_runs frame post-pass]
  SF -->|runs| CL
  RS --> ENC[encoding: + stage column, stage_names]
  CL --> SRV[server 422 detail + atomic log]
  EXC[uncaught Exception] --> SRV2[server internal: exception + traceback?]
  SRV --> JS[jobs.reportJobFailure: every diag + context]
  SRV2 --> JS
  ENC --> ST[status: stage cell, collision row with pose]
```

## Goals / Non-Goals

**Goals:**
- Every soft-limit failure is located by stage, joint range and worst pose, both in the 422 body and in `logs/last_collision_report.json`.
- Internal exceptions show their type and message, and a traceback when the flag allows.
- Every frame's stage is available on the client.
- On the success path, generated motion is unchanged: the `ToolpathResult` frames, diagnostics and `collision_log` are byte-identical, and so are the golden digests. The **encoded API payload is not byte-identical**: its schema gains the `stage` column and `stage_names` list (decision 5). Every existing column is unchanged.

**Non-Goals:**
- Threading stage context through each `_joint` call (`toolpath-path-builder` does that).
- Fixing whatever failure the rerun reveals.
- Changing `DiagnosticCollector` dedup semantics for other codes.
- Replacing or removing the existing frame-index soft-limit post-pass.

## Technical Decisions

1. **Re-validate the pre-resample joints in a new post-pass on the error path, and keep the frame post-pass.**
   - `collision_log.soft_limit_runs(frames, config)` keeps its signature and its success-path call. It remains the final emitted-frame check; θ wrapping can slip through resampling.
   - New `collision_log.soft_limit_joint_runs(joints, stages, config) -> list[run]`, over the pre-resample joints. It runs only when the collector has an error, before the early return.
   - Pull the vectorised mask and contiguous-run grouping into a shared private helper in `toolpath/collision_log.py`. Both functions use the same `1e-9` tolerance and `_wrap_deg` as `kinematics.validate_joints`; they differ only in input and index field (`frame_range` vs `joint_range`).
   - Runs are maximal stretches of consecutive indices with the same (axis, stage, side), where `side` is the violated bound (`low`/`high`).
   - Within a run, the worst member has the largest overshoot.
   - *Alternative considered:* record the context inside `validate_joint`. That needs the joint index and stage at ~25 call sites, so it is deferred to change 2.
   - *Why the pre-resample joints:* the early return happens before resampling, and a joint index maps straight back to generator code.
2. **`Diagnostic.context: dict | None = None`.**
   - `as_dict` emits it only when it is not `None`, so success payloads and golden canonicalisation are unchanged.
   - After the joint post-pass, the pipeline replaces each `SOFT_LIMIT_EXCEEDED:<axis>` entry's `message` and `context`, using a new `DiagnosticCollector.annotate(code, axis, message, context)`. `count` is unchanged.
3. **Collision-log events** go through the existing `CollisionEventLog.add_run`, so the per-code cap and truncation behave exactly as they do for `GOUGE`. Joint-run events use `frame_range: null` and are added with `weight=event["overshoot"]`; the existing frame-run path keeps its `value` (already the overshoot).
4. **Internal errors.**
   - `server._run_job`'s `except Exception as error` builds `detail.exception` from `type(error).__name__` and `str(error)`.
   - It adds `detail.traceback = traceback.format_exception(error)[-15:]` (split into lines, last 15) when `config["logging"].get("verbose_errors", True)` is true.
   - `machine_config.py` validation accepts the bool key.
5. **Stage column.**
   - `_encode_trajectory` builds `stage_names` in first-appearance order, plus a `uint8` index column. There are fewer than 256 stages; assert that.
   - `decode.js` exposes `frame.stage` as the name.
   - This is cheap: 1 byte per frame, about 100 KB at 96k frames before base64.
6. **The client builds DOM with `textContent`.** `appendDiagnostic` creates a `code` element and text nodes. That fixes the existing `innerHTML` injection surface while we're in there.

## Risks / Trade-offs

- [A traceback on a public tunnel leaks server paths] → It is behind `logging.verbose_errors`, which defaults to `true` for local debugging. When the flag is true, `scripts/tunnel.sh` prints this warning before starting the tunnel: `WARNING: logging.verbose_errors is true; failed generations will expose Python tracebacks (server file paths) to anyone with the tunnel URL. Set "verbose_errors": false under "logging" in machine_config.json and restart the server to disable.` The exception type and message are still sent without the flag; they carry no paths that the generator code adds itself.
- [The post-passes disagree with `validate_joint` at a boundary] → Both share the same mask helper, `1e-9` tolerance and `_wrap_deg`. A test compares their counts on a forced-failure config.
- [The goldens change by accident] → `context` defaults to `None`, and the stage column is encoding-only. The golden tests (default-tier short-stock) gate this.
- [The diagnostics panel grows long] → It is already scrollable (`max-height: 140px`). See design.md.

## Migration & Rollback Plan

The new fields are optional, so no migration is needed. To roll back, revert the commit. Older clients ignore the new keys.

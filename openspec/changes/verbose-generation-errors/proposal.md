## Why

The owner can't tell why a run stops before the toolpath reaches finishing, where the wrist actually tilts. Every error surface currently throws away the information needed to locate the failure:

- A **generation error** names an axis and one value, with no stage, joint index or pose. The collector keeps only the first message per `code:axis`.
- The collision log written on error has no events. The pipeline returns early with `frames=[]`, before the post-pass the spec relies on.
- An **internal error** reaches the client as "generation failed; see the server log".
- The client shows only the first diagnostic of a failed job, and a **playback fault** row shows only the frame index.

Without these fixes, a rerun can't pinpoint the failure (research.md, Verified facts).

## What Changes

- **Generation errors**
  - When the joint list contains errors, the pipeline re-validates it against the limits and groups violations into **violation runs** by (axis, stage, side), where `side` is the violated bound (`low` or `high`).
  - Each run records the joint index range, the worst value, the violated bound and side, and the worst joint and wax pose.
  - The runs go into the collision log as `SOFT_LIMIT_EXCEEDED` events.
  - The existing frame-index post-pass, `soft_limit_runs(frames, config)`, stays in place on the success path. A new joint-index post-pass, `soft_limit_joint_runs(joints, stages, config)`, covers the error path; both share one limit-check implementation.
  - The top diagnostic per axis gains a `context` object and a message naming the stage and worst pose.
- **`Diagnostic` gains an optional `context`**, serialised only when set. Success-path output stays byte-identical.
- **Internal errors**
  - The job error body always carries `exception: {type, message}`.
  - A `traceback` tail is added when a new config flag, `logging.verbose_errors`, is true. It defaults to `true`; turn it off before tunnelling.
- **Client**
  - A failed job lists **every** diagnostic, plus the exception and traceback rows, and `console.error`s the whole body.
  - Diagnostic rows render `context` as a second line.
  - Playback-fault rows include stage, joints, φ and SDF depth.
  - Rows are built with `textContent`, not `innerHTML`.

## Capabilities

### New Capabilities
- None.

### Modified Capabilities
- `face-sculpt-sim`: the `CollisionEventLog` requirement:
  - `SOFT_LIMIT_EXCEEDED` events are produced from joint-level violation runs on the error path, carrying stage, side, index range and worst pose; the existing frame-level post-pass is retained.
  - Internal job errors carry exception details.
- `carver-kinematics`: the soft-limit requirement. A `SOFT_LIMIT_EXCEEDED` raised during toolpath generation names the stage, the joint index range, and the worst pose as well as the axis and value.
- `xp-studio-ui`: job failure reporting lists every diagnostic with its context, plus exception details. Playback-fault rows carry pose context.

## Impact

- **Python:** `diagnostics.py`, `toolpath/pipeline.py`, `toolpath/collision_log.py`, `server.py`, `server_support/encoding.py` (the `stage` column and `stage_names`), `machine_config.json` and `machine_config.py` (the new key).
- **Client:** `static/studio/decode.js` (decodes `frame.stage`), `static/studio/jobs.js`, `static/studio/status.js`, and `static/xp.css` (`.diag-context`, `.diag-trace`). The existing `.diag` style gets one more line of text.
- **Scripts:** `scripts/tunnel.sh` warns when tracebacks would be exposed.
- **API:** error bodies gain fields, and the trajectory payload gains a `stage` column and a `stage_names` list. Nothing is removed, so it is not **BREAKING**.
- **Goldens:** unchanged. Generated motion and the canonical `ToolpathResult` are unchanged, and `context` is only set on error paths. The `stage` column is added at the encoding layer, which the goldens do not hash.
- **Security:** a traceback in the HTTP body leaks file paths. That is acceptable for the local studio but not on a public tunnel, hence the flag.

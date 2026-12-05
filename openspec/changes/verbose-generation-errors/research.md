## Source material

**2026-12-01, owner (planning session):**

> "the sautering iron/rod is connected and can rotate. can you propose we can add/rig that rotation to generated toolpaths? currently i'm not seeing it rotate, but that could also be because of how far we get into the toolpath that's generated before it hits an error."

**2026-12-01, owner, answering "When you say playback 'hits an error', which one is it?":**

> "can you make the error outputs more verbose? then i can rerun it to pinpoint the actual error"

**2026-12-02, owner:** agreed to the four-change sequence. This is change 1 of 4: `verbose-generation-errors` → `toolpath-path-builder` → `tilt-check-sweep` → `tilted-undercut-roughing`. Owner instruction: "ff all 4 changes".

### Raised but not acted on

- **Making the tool tilt** is out of scope here. It is the subject of `tilt-check-sweep` and `tilted-undercut-roughing`. This change only makes failures readable, so that the rerun shows which failure is actually blocking playback.
- **Fixing the failure itself.** We don't know yet which error the owner hits; the purpose of this change is to find out. Fixing it is left to a later patch or change once the rerun names it.
- **Persisting worker (client) collision runs to disk.** The "Copy collision log" button already exports them. Out of scope.

## Glossary

| Term | Means | Does NOT mean |
| :--- | :--- | :--- |
| Generation error | A `severity: "error"` diagnostic raised while building the trajectory in Python (`SOFT_LIMIT_EXCEEDED`, `FRAME_CAP_EXCEEDED`, `STOCK_BOUNDS_EXCEEDED`). It ends the job with HTTP 422 semantics, and no frames are returned. | A playback fault in the browser. |
| Internal error | An uncaught Python exception in the job worker (`server._run_job` → `except Exception`). It ends the job with `error_kind: "internal"`. | A validation (422) error. |
| Playback fault | A client-side fault raised while frames play: worker SDF `RAPID_COLLISION` / `SHANK_COLLISION`, or a backend `FATAL_CODES` diagnostic shown on load. | Failing to generate. Frames exist. |
| Joint index | The index into the **pre-resample** joint list built by the roughing and finishing stages. | A frame index. Frames are resampled, so one joint maps to many frames. |
| Violation run | A maximal run of consecutive joint indices with the same (axis, stage, side) that violates the same limit. | One diagnostic per joint. |
| Side | The violated bound, `low` or `high`. | The ±r branch. |
| Context | The optional structured `context` object on a diagnostic: stage, index range, worst pose. | Free-text message decoration. |
| Worst | The joint in a run with the largest overshoot beyond the violated bound. | The first joint in the run. |

## External research

None needed. This is internal plumbing.

## Candidate tech

| Option | Decision | Reason | Date |
| :--- | :--- | :--- | :--- |
| Re-validate the assembled joints in an O(N) post-pass when the collector has errors | Adopted | Needs no change to the ~25 `_joint` call sites. Only runs on the failure path, so it costs nothing on success and keeps the goldens byte-identical. | 2026-12-02 |
| Keep the existing frame-index post-pass (`soft_limit_runs`) and add a joint-index post-pass (`soft_limit_joint_runs`) | Adopted | The frame pass is the final emitted-frame check (θ wrapping can slip through resampling); the joint pass covers the pre-resample error path. Both share one mask/grouping helper. | 2026-12-03 |
| Thread the stage through every `_joint` call now | Rejected here | That is the job of `toolpath-path-builder` (change 2). Doing it here means touching every call site twice. | 2026-12-02 |
| Python `traceback.format_exception` in the job error body | Adopted, behind a flag | Uses only the stdlib. A flag is needed because `scripts/tunnel.sh` exposes the server publicly. | 2026-12-02 |

## Patterns adopted

- Run grouping is copied from the existing `CollisionEventLog.add_run` (`toolpath/collision_log.py`), which already groups `GOUGE` and `BLADE_BROADSIDE_FEED` runs and caps them per code.
- `soft_limit_runs(frames, config)` keeps its signature and success-path call. The new `soft_limit_joint_runs(joints, stages, config)` shares its numpy mask/run grouping through a private helper; only the input and index field differ.
- The joint and pose shapes in events reuse `collision_log._joints_of` (`r_mm`, `theta_deg`, `h_mm`, `phi_deg`).

## Verified facts

| Claim | Value | How verified | Date | Volatility |
| :--- | :--- | :--- | :--- | :--- |
| A soft-limit diagnostic has no stage or index | `joints.validate_joint` copies only code, severity, message, axis and value | Read `toolpath/joints.py:128-150` | 2026-12-02 | stable |
| The collector keeps the first message per code:axis | `DiagnosticCollector.add` keys on `f"{code}:{axis}"` and only increments `count` after that | Read `diagnostics.py:48-78` | 2026-12-02 | stable |
| On a generation error the result has no frames and a header-only log | `pipeline.py:92-105` returns `frames=[]` and `_collision_log_header(log, preset, 0)` | Read the code | 2026-12-02 | stable |
| The success path already has a frame-index soft-limit post-pass | `soft_limit_runs(frames, config)` is called at `pipeline.py:132` and exported by `toolpath_sim` | Read the code | 2026-12-03 | stable |
| The base spec collects SOFT_LIMIT runs from a post-pass over `frames`, but the early return produces no frames, so that path emits none | The `face-sculpt-sim` spec says SOFT_LIMIT is "collected via a vectorized post-pass over `frames`"; the early return comes before resampling | Read the spec and `pipeline.py` | 2026-12-02 | stable |
| Internal errors reach the client as a fixed string | `server.py:500-503` returns `{"status":"error","message":"generation failed; see the server log"}` | Read the code | 2026-12-02 | stable |
| The client shows only the first diagnostic of a failed job | `jobs.jobErrorText` returns `diagnostics[0].message`, and `reportJobFailure` appends one `API_ERROR` | Read `static/studio/jobs.js:103-139` | 2026-12-02 | stable |
| The diagnostics panel uses `innerHTML` with backend strings | `status.appendDiagnostic` builds the row with `innerHTML` | Read `static/studio/status.js:210-218` | 2026-12-02 | stable |
| The goldens hash diagnostics and `collision_log` on the success path | The `toolpath-performance` spec lists the canonical sections | Read the spec | 2026-12-02 | stable |
| The last demo run succeeded (96,141 frames, warnings only) | `logs/last_collision_report.json` has `status: "ok"` | Read the file | 2026-12-01 | decays |

## Unverified assumptions

- **The owner's error is a playback fault, not a generation error.** The last logged run is `ok`, which points to a client-side fault (worker SDF collision), but we haven't seen it. Checking costs one rerun, after this change ships.
- **A traceback tail of about 15 lines is enough to locate an internal error.** Cheap to change.

## Superseded claims

None yet.

## Links out

- `openspec/specs/face-sculpt-sim/spec.md`: Requirement "Structured, run-grouped backend `CollisionEventLog`"
- `openspec/specs/xp-studio-ui/spec.md`: Requirement "Client load failures are reported apart from job failures"
- `openspec/specs/toolpath-performance/spec.md`: golden digests
- Plan: `~/.claude/plans/the-sautering-iron-rod-is-rippling-boole-of-36a3a965-1e5b-4a2f-acb4-efe984638dfe.md`

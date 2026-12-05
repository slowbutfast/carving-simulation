### Revision: 2026-12-03 13:01 UTC
- **Feedback Source**: Peer Review (OpenSpec artifact review)
- **Key Changes**:
  - `proposal.md`: Impact now lists `server_support/encoding.py`, `static/studio/decode.js`, `static/xp.css` and `scripts/tunnel.sh`. It states that the payload schema gains a `stage` column while generated motion and goldens are unchanged.
  - `architecture.md`: The goal separates byte-identical `ToolpathResult`/goldens from the encoded payload, which gains `stage`/`stage_names`. The tunnel risk now specifies the exact warning text: tracebacks and server paths are exposed, plus how to disable them.
  - `tasks.md`: 3.4 references the specified warning text.

### Revision: 2026-12-03 18:01 UTC
- **Feedback Source**: Peer Review (follow-up; Change 1 artifact patch)
- **Key Changes**:
  - `proposal.md`, `research.md`, `specs/face-sculpt-sim/spec.md`, `architecture.md`, `tasks.md`, `tests.md`: Keep the existing frame-index `soft_limit_runs(frames, config)` and its success-path call; add `soft_limit_joint_runs(joints, stages, config)` over the pre-resample error path, sharing the mask/grouping helper. Define `side` as the violated bound (`low`/`high`), use `(axis, stage, side)`, and weight the new joint runs by `overshoot`.
  - `handoff`: Change 1's target map now points at the existing frame post-pass (`L138-L200`) and the success-path call (`pipeline.py` `L125-L134`), and specifies the shared-helper split and the facade decision.

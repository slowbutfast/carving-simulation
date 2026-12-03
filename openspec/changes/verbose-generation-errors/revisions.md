### Revision: 2026-12-03 13:01 UTC
- **Feedback Source**: Peer Review (OpenSpec artifact review)
- **Key Changes**:
  - `proposal.md`: Impact now lists `server_support/encoding.py`, `static/studio/decode.js`, `static/xp.css` and `scripts/tunnel.sh`. It states that the payload schema gains a `stage` column while generated motion and goldens are unchanged.
  - `architecture.md`: The goal separates byte-identical `ToolpathResult`/goldens from the encoded payload, which gains `stage`/`stage_names`. The tunnel risk now specifies the exact warning text: tracebacks and server paths are exposed, plus how to disable them.
  - `tasks.md`: 3.4 references the specified warning text.

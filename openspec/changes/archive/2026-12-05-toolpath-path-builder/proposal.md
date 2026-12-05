## Why

The next two changes make the wrist tilt during the generated path: a tilt-check sweep, then tilted undercut roughing. Today, though, every emitted move in roughing is a hand-written triple append with φ hard-coded to `0.0` (11 call sites). The ring-run serpentine is inlined in the vertical loop, and the clearance link moves (`entry_moves` and `exit_moves`) live inside `finishing.py` (research.md, Verified facts). Adding tilt on top of that means copy-pasting those blocks. A small builder refactor, proven byte-identical by the goldens, makes the tilt changes cheap and keeps the code reviewable.

## What Changes

- New `toolpath/path_builder.py`:
  - `PathBuilder` with `move(rs, theta, zs, phi, *, stage, rapid)` and `move_tip(tip, phi, theta, *, stage, rapid)`
  - `extend(other)`, `last_theta` / `last_sign` bookkeeping, and `as_lists()`, which returns today's `(joints, rapid, stages)`
  - validation still goes through the shared `DiagnosticCollector`
- `toolpath/roughing.py`:
  - emits through `PathBuilder`
  - the ring-run serpentine and link block becomes `_emit_ring_runs(builder, …, phi)`
  - the per-level shadow becomes `_level_shadow(...)`
  - φ is a parameter everywhere, passed as `0.0` by the vertical pass
- New `toolpath/links.py`: `entry_moves`, `exit_moves`, `_safe_radius` and their private helpers move here **unchanged** (AST move-only). `finishing` re-exports them, and the `toolpath_sim` facade keeps `exit_moves`.
- `toolpath/finishing.py` emits through `PathBuilder`.
- **No behavior change**: all three golden digests are unchanged, and no config or API changes.

## Capabilities

### New Capabilities
- None.

### Modified Capabilities
- `module-structure`: adds requirements for the path-builder emission API, the `links` module and its re-exports, and the byte-identical gate for this refactor.

## Impact

- **Code:** `toolpath/roughing.py`, `toolpath/finishing.py`, new `toolpath/path_builder.py` and `toolpath/links.py`, plus the `tests/fixtures/facade_inventory.json` update if needed.
- **Tests:** new `tests/test_path_builder.py`. Existing roughing, finishing and pipeline tests stay unchanged and must pass.
- **Runtime and memory:** expected neutral. Measured with `scripts/compare_metrics.py`.
- **Depends on:** `verbose-generation-errors`. Its error-path post-pass reads `stages`, which the builder keeps identical.

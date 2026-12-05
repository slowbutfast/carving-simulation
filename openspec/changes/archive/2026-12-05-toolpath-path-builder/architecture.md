> [!NOTE]
> This document specifies **technical system architecture only** (data flow, storage, APIs, concurrency, state synchronization, and security).
> All visual, aesthetic, and UI design decisions (colors, typography, component styling, responsive layout) must be defined in `design.md`.

## Context

`decompose-monoliths` split `toolpath_sim.py` into `toolpath/` without changing any behavior. Within the stage modules:
- `build_roughing` keeps `joints`, `rapid` and `stages` as local lists. It contains 11 `_joint(..., 0.0, ...)` triple-append blocks, mostly in the ring-run link logic, which handles link out, side change above the stock, and link in.
- `build_finishing` does the same around `entry_moves`/`exit_moves`.

Changes 3 and 4 need to emit moves with φ ≠ 0, from new code paths that reuse the ring-run and link logic.

## System Architecture Diagram

```mermaid
flowchart TD
  subgraph toolpath
    J[joints.py\n_joint, _tip_joint, validate_joint]
    PB[path_builder.py\nPathBuilder]
    L[links.py\nentry_moves, exit_moves, _safe_radius]
    RO[roughing.py\n_level_shadow, _emit_ring_runs, build_roughing]
    FI[finishing.py\nbuild_finishing + re-exports]
    PI[pipeline.py]
  end
  PB --> J
  L --> J
  RO --> PB
  FI --> PB
  FI --> L
  PI --> RO
  PI --> FI
  PI -->|as_lists| RS[resample → trajectory]
```

## Goals / Non-Goals

**Goals:**
- One emission API with φ as a first-class argument.
- Ring-run and link logic that can be reused for any constant-φ pass.
- Link moves in a module that neither stage owns.
- Byte-identical output.

**Non-Goals:**
- New stages, new config, or any φ ≠ 0 in roughing (changes 3 and 4).
- Changing `resample`, `gouges` or `pipeline` interfaces.

## Technical Decisions

1. **`PathBuilder` interface.**
   - Fields: `config`, `collector`, `joints`, `rapid`, `stages`, `last_theta`, `last_sign`.
   - `move(rs, theta, zs, phi, *, stage, rapid) -> dict` calls `_joint(rs, theta, zs, phi, config, collector)`, appends, and returns the joint.
   - `move_tip(tip, phi, theta, *, stage, rapid)` does the same through `_tip_joint`.
   - `extend_joints(list_of_joints, *, stage, rapid)` adds already-built joints, such as those from `entry_moves`. It does **not** re-validate them: the helpers validated them already, and validating twice would double `count` and break the goldens.
   - *Why a class instead of free functions:* the serpentine needs `last_theta`/`last_sign` state that today lives in roughing's local variables.
2. **`_emit_ring_runs(builder, *, radius, ordered, active, level, phi, clearance_radius, height_stock, clearance, stage)`.**
   - Moves roughing's run-building and link block verbatim, with φ as a parameter.
   - The call order of `_joint` must stay exactly the same, because the collector's first-message dedup depends on order.
3. **`_level_shadow(wedge_profile, probe_index, allowance)`.**
   - Returns today's `np.max(wedge_profile[:, probe_index:], axis=1) + allowance + 0.3`.
   - Change 4 extends it with `tan_phi` and `z_probes`. Keeping the signature minimal now avoids speculative parameters.
4. **`links.py` move.**
   - Moves `_safe_radius`, `_tool_body_clearance`, `_body_clear`, `_sample_poses`, `_clear_line`, `exit_moves` and `entry_moves` verbatim.
   - `finishing.py` does `from .links import entry_moves, exit_moves, _safe_radius, ...` so existing imports keep working.
   - The facade imports `exit_moves` from `toolpath.finishing` (unchanged) or `toolpath.links`; either satisfies `facade_inventory.json`.
5. **Verification.** The golden digests plus the `decompose-monoliths` AST compare script, applied to `links.py`.

## Risks / Trade-offs

- [The emission order changes subtly, so goldens or diagnostics differ] → Restructure roughing in two steps (swap appends for `builder.move`, then extract `_emit_ring_runs`), running `scripts/safe-test.sh tests/test_golden.py` after each.
- [Double validation from `extend_joints`] → It is documented and tested not to validate.
- [Heavy-tier goldens are only checked at verification] → Run the heavy tier once before the PR, as `AGENTS.md` requires.

## Migration & Rollback Plan

This is an internal refactor with no data or config migration. Rollback is reverting the commit. Changes 3 and 4 depend on it, so it lands first.

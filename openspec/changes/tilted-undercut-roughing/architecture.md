> [!NOTE]
> This document specifies **technical system architecture only** (data flow, storage, APIs, concurrency, state synchronization, and security).
> All visual, aesthetic, and UI design decisions (colors, typography, component styling, responsive layout) must be defined in `design.md`.

## Context

After changes 1–3:
- `build_roughing` emits through `PathBuilder`, using `_level_shadow` and `_emit_ring_runs(…, phi)`.
- The link moves live in `toolpath.links`.
- Paths open with a `tilt_check` sweep.

Vertical roughing still leaves every undercut to finishing. Hard constraints (research.md, Verified facts):
- `h ≥ 71.0091` caps the tilted reach to z ≥ 55.5 mm at 75° and z ≥ 36.6 mm at 55°.
- The −r branch caps inward tilt at 60°.

## System Architecture Diagram

```mermaid
flowchart TD
  M[target mesh] --> SP[radial_profiles fine θ×z]
  SP --> VR[build_roughing φ=0]
  VR -->|builder| P[pipeline]
  VR -->|stock model S θ,level| TR[roughing_tilt.build_tilted_roughing]
  SP --> TR
  TR -->|per level ↓, per φ in candidates| SH[_level_shadow tan φ, S, p]
  SH --> RES{residual ≥ stepover?}
  RES -->|no| SKIP[next]
  RES -->|yes| HL{h ≥ h_min?}
  HL -->|no| INFO[TILT_ROUGH_H_LIMIT]
  HL -->|yes| BP[tool_body_penetrates batch]
  BP -->|drop hits| WARN[TILT_ROUGH_BODY_CLEARANCE]
  BP --> RR[links.entry_moves → _emit_ring_runs φ → links.exit_moves]
  RR -->|update S| TR
  RR -->|builder| P
  P --> F[finishing] --> RS[resample → trajectory]
```

## Goals / Non-Goals

**Goals:**
- φ ≠ 0 during roughing wherever an undercut residual is reachable.
- Tilted moves that are collision-free by construction against the target, and against a conservative stock model.
- Bounded frame count.

**Non-Goals:**
- Reaching the h-limited chin band.
- Per-point φ optimisation.
- Changing finishing.
- UI changes.

## Technical Decisions

1. **New module `toolpath/roughing_tilt.py`.**
   - `build_tilted_roughing(mesh, config, params, stock_model, shadow_ctx, builder_state, collector, on_progress)` appends to a fresh `PathBuilder` and returns it along with `last_theta`.
   - A separate module keeps `roughing.py` under the 700-line budget, and the import graph stays `roughing_tilt → roughing (helpers), links, path_builder, placement`.
2. **Stock model.**
   - `build_roughing` additionally returns `stock_model: ndarray[levels, shadow_thetas]`, the final cut radius minus `reach(0)`, which is the material boundary the blade left.
   - Within a level band, the boundary is the band's final radius. Heights in `(level, level+stepdown]` map to the band index.
   - This gives a terrace approximation. It is conservative because it never under-estimates the remaining material: the heated blade only removes material inside the band it swept.
   - The model is floored at `profile + allowance`.
3. **Tilted shadow.**
   - `_level_shadow(profile_or_stock, z_probes, probe_index, tan_phi=0.0, p=None, sin_phi=0.0)` is vectorised over θ.
   - The near-body window `[z, z + p·cosφ]` uses `S − (z'−z)·tanφ`. Above the pivot, `S − p·sinφ` stands in for the radial arm, a horizontal member at the pivot height extending outward.
   - With `tan_phi = 0` it falls back to change 2's exact expression, so the goldens' code path is unchanged.
4. **Candidate order and runs.**
   - Levels go top-down, and within a level φ goes in ascending magnitude. Shallow tilts clear the easy material first and lower `S`, so steeper tilts only cut what's left.
   - The active θ set per ring comes from the residual mask. Runs, branch changes and links use `_emit_ring_runs`, with entry and exit through `links.entry_moves`/`exit_moves`, so pitching happens at `_safe_radius` outside the stock.
5. **Body confirmation.**
   - Build all candidate poses for a (level, φ) at once and call `placement.tool_body_penetrates` (vectorised, with the trimesh inside-test engine).
   - Drop the hits before forming runs, so a dropped pose splits a run rather than leaving a gap that the tool traverses.
   - Count the drops into `TILT_ROUGH_BODY_CLEARANCE`.
6. **h-limit.** Before any work for a (level, φ), check `z_level + p·cosφ + h2 ≥ h_min + 1e-6`, and accumulate the skipped z ranges per φ into one info diagnostic. That makes it O(1), and it can never produce `SOFT_LIMIT_EXCEEDED`.
7. **Stage integration.**
   - `pipeline` runs: tilt_check → roughing → roughing_tilt → finishing.
   - `roughing_tilt` is added to the feed-classification cut tuple (`pipeline.py:191`) and to `GOUGE_STRIDE_BY_STAGE` at the finishing stride.
   - Finishing receives the updated `last_theta`.

## Risks / Trade-offs

- [The worker reports `SHANK_COLLISION` on tilted frames because the terrace model misses wax] → Run the worker audit on `demo` during verification. Mitigation knob: an additive `rough_tilt_stock_margin_mm` (default 0, and only added if the audit demands it).
- [Frame growth] → The residual filter plus `stepover` rings. Measured in task 1. `FRAME_CAP_EXCEEDED` still guards the cap.
- [Runtime of body checks] → Batched per (level, φ). Measured with `compare_metrics.py`. Under the test-policy memory caps, the inside-test chunking from `toolpath-memory` applies.
- [Little benefit where it matters most (the chin)] → This is a documented hardware limit (research.md). The nose and brow bands above about 37 mm still benefit.
- [Links pitch through previously cut but narrow pockets] → `entry_moves` pitches at the clearance radius outside the stock *cylinder*, which is always clear.

## Migration & Rollback Plan

`toolpath.rough_tilt: false` disables the stage; the output then equals change 3's output apart from the goldens. A full rollback reverts the commit and the golden fixtures.

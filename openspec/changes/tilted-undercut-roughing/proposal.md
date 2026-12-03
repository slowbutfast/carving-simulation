## Why

Vertical roughing can't reach material under an overhang. Its shadow is the maximum target radius anywhere above, so everything under the nose, brow and chin is left for finishing. Finishing then has to remove a thick layer with a fine pass, or can't reach it at all. The machine has a wrist axis precisely to reach those undercuts, but roughing never uses it: φ = 0 throughout (research.md). Tilted roughing passes put the wrist to work during roughing, where it actually removes material.

## What Changes

- **New stage `roughing_tilt`**, run after vertical roughing and before finishing. For each Z level and each candidate φ in `toolpath.rough_tilt_phis_deg` (default `[30, 55, 75]`, inward-signed per branch and clamped to `phi_limits_deg`):
  - Compute the **tilted shadow** against the **stock model**. The unheated body leaves the tip outward and upward at `tanφ`, and the radial arm sits above the pivot.
  - Cut only the **residual**: places at least `rough_stepover_mm` below the vertical pass's final radius.
  - Cut ring runs at constant φ through `_emit_ring_runs`, entering and leaving each run with `links.entry_moves`/`exit_moves` (pitching outside the stock).
- **h-limited levels** are skipped and reported once as info `TILT_ROUGH_H_LIMIT`, with the z range and φ. Poses that `tool_body_penetrates` rejects are dropped and reported as warning `TILT_ROUGH_BODY_CLEARANCE`, with a count.
- `_level_shadow` gains a `tan_phi` and stock-model form. At φ = 0 it equals today's shadow.
- `roughing_tilt` is classified as a cut for feed-direction diagnostics and gouge checks.
- Config: `toolpath.rough_tilt` (default `true`) and `toolpath.rough_tilt_phis_deg`.
- Golden digests are re-captured (per `tilt-check-sweep`'s procedure).

## Capabilities

### New Capabilities
- None.

### Modified Capabilities
- `face-sculpt-sim`: the roughing and finishing trajectory requirement becomes three stages (vertical roughing, tilted undercut roughing, finishing), with the tilted-shadow rule, branch-signed φ, the h-limit skip, and the body-clearance confirmation.
- `toolpath-performance`: tilted roughing keeps `demo` within `api.max_frames` and the default-tier memory and time budgets.

## Impact

- **Code:**
  - `toolpath/roughing.py` (`_level_shadow`, the stock model)
  - new `toolpath/roughing_tilt.py`, to keep `roughing.py` under the 700-line budget
  - `toolpath/pipeline.py`, `toolpath/gouges.py`
  - `machine_config.json`, `machine_config.py`
- **Output:** more frames (bounded by the residual filter), tilt during roughing, and new goldens.
- **Diagnostics:** the new codes `TILT_ROUGH_H_LIMIT` (info) and `TILT_ROUGH_BODY_CLEARANCE` (warning). `UNREACHABLE_UNDERCUT_AREA` is expected to stay about the same, because the chin band is h-limited (research.md).
- **Client:** none required. New stages show through change 1's stage column. The worker SDF collision checks cover tilted frames as they do finishing.
- **Depends on:** `toolpath-path-builder` and `tilt-check-sweep` (golden procedure, `move_joint`).

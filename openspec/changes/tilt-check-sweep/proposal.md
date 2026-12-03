## Why

The wrist tilt is wired end to end, but roughing holds φ = 0 for roughly the first 70% of a demo run (research.md, Verified facts). So a run that stops early never shows the iron tilting, and the owner can't confirm the rig or the servo direction. A short sweep through the full φ range at the start of every path makes tilt visible within the first seconds of playback. It also gives a safe, open-air motion for checking the physical servo's direction and limits before tilted cutting (change 4) relies on them.

## What Changes

- New `toolpath/tilt_check.py`, `build_tilt_check(config, collector) -> PathBuilder`.
  - At the **sweep pose**, the joints `r, h` are held while φ steps 0 → `phi_lo` → `phi_hi` → 0 in `toolpath.tilt_check_step_deg` steps (default 5°).
  - Stage `tilt_check`, not rapid.
- `pipeline.generate_synthetic_carve_path` prepends it when `toolpath.tilt_check` is true. That is the default, and the `demo`/`standard` presets inherit it.
- `tilt_check` is added to `gouges.GOUGE_STRIDE_BY_STAGE` (link stride) and to the stage vocabularies used by tests.
- Golden digests are **intentionally re-captured** for all three fixtures, using the documented re-capture procedure.

## Capabilities

### New Capabilities
- None.

### Modified Capabilities
- `face-sculpt-sim`: the trajectory now opens with an optional `tilt_check` stage; adds the stage to the stage vocabulary.
- `toolpath-performance`: adds the procedure for intentionally re-capturing golden digests when a change alters output on purpose.

## Impact

- **Code:** new `toolpath/tilt_check.py`; `toolpath/pipeline.py`, `toolpath/gouges.py`, `machine_config.json`, `machine_config.py` (new keys `toolpath.tilt_check`, `toolpath.tilt_check_step_deg`).
- **Output:** a few hundred extra frames at the start of every path, and new golden digests.
- **Client:** none required. The rig and the φ readout already follow `phi`. The stage name appears in the status bar through change 1's stage column.
- **Depends on:** `toolpath-path-builder`.

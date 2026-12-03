## Automated Tests

- `scripts/safe-test.sh tests/test_roughing_tilt.py` (new, synthetic meshes in `tests/_fixtures.py`):
  - **Ledge fixture**: a cylinder of radius 20 mm with a 30 mm annular ledge at z 60–70, inside 40 mm stock.
    - `roughing_tilt` frames exist under the ledge with |φ| > 0.
    - Their tip radius is below the vertical final radius at the same (θ, level).
    - No tilted pose penetrates the target.
    - Every tilted joint passes `validate_joints`.
  - **Plain cylinder**: no `roughing_tilt` frames.
  - **−r branch**: |φ| ≤ |`phi_lo`|.
  - **h-limit**: a level below the reachable floor for 75° is skipped, with a `TILT_ROUGH_H_LIMIT` info diagnostic and no `SOFT_LIMIT_EXCEEDED`.
  - **Body drop**: a pose forced to collide (a patched candidate radius) is dropped and counted in `TILT_ROUGH_BODY_CLEARANCE`, and the run splits around it.
  - **`_level_shadow(tan_phi=0)`** equals the vertical shadow.
  - **Monotonicity**: `_level_shadow` is monotone non-increasing in φ when the stock model is monotone, and the above-pivot arm term is honoured.
  - **Stock model**: never below `profile + allowance`, and lowered by each emitted tilted run.
- `scripts/safe-test.sh tests/test_toolpath_pipeline.py`:
  - Stage order is tilt_check → roughing* → roughing_tilt* → finishing*.
  - `toolpath.rough_tilt: false` yields no `roughing_tilt`.
  - The `roughing_tilt` segments are classified for feed direction.
  - ≥ 90% of roughing plus roughing_tilt cutting length is `slice` on short-stock (this scenario's full-size form is heavy-tier).
- `scripts/safe-test.sh tests/test_gouges.py`: `roughing_tilt` is gouge-checked at the finishing stride, and any `GOUGE` events on it report `stage: "roughing_tilt"`.
- `scripts/safe-test.sh tests/test_module_structure.py`: the size budget (`roughing.py`, `roughing_tilt.py` ≤ 700) and an acyclic import graph.
- `scripts/safe-test.sh` (default tier, within budget), then the heavy tier once:
  - The re-captured goldens match.
  - `base_head` and `head_2` `demo` stay under 250,000 frames.
  - The roughing slice fraction is ≥ 90%.
- `scripts/safe-test.sh --node`:
  - The browser smoke loads the new path.
  - The worker audit (`scripts/audit_collisions.mjs`) on short-stock `demo` reports no `SHANK_COLLISION`/`RAPID_COLLISION` with stage `roughing_tilt` or its links.
- `scripts/compare_metrics.py` before/after on `head_2` `demo`: wall time and peak RSS deltas, recorded in verification.md.

## Manual Verification

- **Tilt during roughing**:
  - **WHEN** `demo` on `head_2` is generated and played (or scrubbed) past vertical roughing
  - **THEN** the status bar stage shows `roughing_tilt`, the iron is visibly pitched inward (φ 30–75°) while orbiting under the nose and brow, and it pitches back to 0 at the clearance radius between runs
- **Material actually removed**:
  - **WHEN** "Carve to End" is run up to the first `finishing` frame, with tilted roughing off and then on
  - **THEN** with it on, visibly less wax remains under the nose and brow overhangs, and the worker's carved-voxel count is higher; record both counts
- **No new faults**:
  - **WHEN** the full `demo` plays to the end
  - **THEN** no `SHANK_COLLISION` or `RAPID_COLLISION` row names a `roughing_tilt` stage (change 1 makes the stage visible in the row)

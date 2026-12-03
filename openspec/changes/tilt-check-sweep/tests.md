## Automated Tests

- `scripts/safe-test.sh tests/test_tilt_check.py` (new):
  - The φ schedule starts and ends at 0, hits `phi_lo` and `phi_hi` exactly, and no step exceeds `tilt_check_step_deg`.
  - `r`, θ and `h` are constant across the sweep.
  - Every sweep joint passes `validate_joints`.
  - No heated or unheated body sample is inside the stock cylinder, and the tip `z_s` stays ≥ `H_stock + retract_clearance_mm`.
  - `PathBuilder.move_joint` validates the raw joint.
- `scripts/safe-test.sh tests/test_toolpath_pipeline.py`:
  - The short-stock `demo` opens with `tilt_check` frames, followed by the roughing home pose.
  - `toolpath.tilt_check: false` yields no `tilt_check` frames.
  - Resampled `tilt_check` frames satisfy the Δs bound.
  - The stage tuple includes `tilt_check`.
- `scripts/safe-test.sh tests/test_gouges.py tests/test_head2.py`: the stage vocabularies accept `tilt_check`, and no `GOUGE` events have stage `tilt_check`.
- `scripts/safe-test.sh tests/test_golden.py`:
  - `extract_golden.py --change` provenance fields are present.
  - With the default and no archived directory, it exits non-zero and names the missing file.
- `scripts/safe-test.sh` (default tier), then the heavy tier once: the new goldens match.
- `scripts/safe-test.sh --node`:
  - The browser smoke still loads a toolpath.
  - `test_cad_rig.mjs` checks that the rig's tilt pivot rotation equals `phi` over the first `tilt_check` frames.
- `node scripts/audit_collisions.mjs` on the short-stock `demo` (run under the safe-test lock via `--node`): no `RAPID_COLLISION` or `SHANK_COLLISION` in `tilt_check` frames.

## Manual Verification

- **Tilt is visible immediately**:
  - **WHEN** `demo` is generated and Play is pressed
  - **THEN** within the first ~3 s the soldering iron pitches outward to −60° and then inward to +75° above the stock before roughing starts, and the status bar shows `φ` sweeping and the stage `tilt_check`
- **Sign check against hardware (when available)**:
  - **WHEN** the physical servo runs the same φ sequence
  - **THEN** the iron first tips its point **outward** (away from the stock centre), matching the sim; record the outcome in research.md

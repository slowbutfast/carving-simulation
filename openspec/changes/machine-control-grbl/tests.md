## Automated Tests

All runs go through `scripts/safe-test.sh` (AGENTS.md). Every `machine` test uses `FakeGrbl` / `FakeTmc2209` and needs neither `pyserial` nor hardware. No test reads trajectory frames from a golden fixture: those hold digests. Post-processor and sender inputs are built in the test from synthetic φ = 0 joints through `kinematics.build_trajectory`.

- **`scripts/safe-test.sh tests/test_machine_transport.py`**: the fakes themselves.
  - `$$` is answered in the alarm state.
  - `$X` is refused after `ALARM:1` until `0x18`.
  - RX-byte accounting trips when more than 127 bytes are unacknowledged.
  - Injected `error:`/`ALARM:` arrive at the configured line, and the byte log is complete.
  - `FakeTmc2209` wraps `IFCNT`, echoes, and drops a write on request.
- **`scripts/safe-test.sh tests/test_machine_drivetrain.py`**:
  - "Machine configuration block with provenance":
    - The committed block validates.
    - Every drivetrain value except `h.lead_mm` is `verified: false` with a source.
    - Homing scalars are shared, and per-axis entries carry only `method`/`direction`.
    - `v_max` has no new keys; the rationale is in `controller.note`.
    - Stall homing without `tmc2209` is rejected, naming `machine.tmc2209`.
    - Bad values are rejected by key path.
  - "Drivetrain-derived steps per unit": r 80.0, h 200.0, θ ≈ 237.33 steps/°; the calibration overlay wins and reports its source.
- **`scripts/safe-test.sh tests/test_machine_settings.py`**: "Generated GRBL settings with step-rate feasibility".
  - Expected lines: `$102=200.000`, `$112=900.000`, `$5=0`, `$20=1`, `$21=1`, `$22=1`, `$32=0`.
  - `$23` bits come from the directions; `$24–$27` from the shared scalars; `$130–$132` from geometry or calibration.
  - Every line has a source comment.
  - h at 60 mm/s and 1/16 fails, naming `h`, 48000 and 30000.
- **`scripts/safe-test.sh tests/test_machine_postprocess.py`**: "G93 joint-space post-processor".
  - Preamble and postamble.
  - Approach: `G0 X Y` at home height, then `G0 Z`, both mapped to frame 0.
  - `Y90.000` for θ = π/2.
  - Per `G1`, `60/F == dt` within 1e-6 s; total time within 0.1 % on the ≥ 2,000-frame synthetic trajectory.
  - Unchanged axis words are omitted. A held frame becomes `G4 P<dt>`, and no `G1` lacks axis words.
  - Refusal with no output for: φ ≠ 0, out-of-travel joints, null `neutral_s`, `dt ≤ 0`, a first frame below the stock top, and a columnar `/result` payload.
  - The line → frame map covers every motion and dwell line.
- **`scripts/safe-test.sh tests/test_machine_tmc2209.py`**: "TMC2209 UART stall-homing configuration".
  - Write and read datagram bytes, with CRC8 checked against a vector derived by hand from the datasheet algorithm.
  - `GCONF` has bit 7 clear and bit 6 set, and `CHOPCONF` is never written.
  - Echo is stripped; `IFCNT` 255 → 0 is accepted; a lost write raises, naming the register.
  - `restore_run_current` works.
- **`scripts/safe-test.sh tests/test_machine_sender.py`**: "Streaming sender with homing, settings check and safe stop".
  - Order, asserted from the byte log: banner → `$$` → unverified check → TMC → `$H` → restore → `G10 L20 P1` with the pull-off signs → heater → stream.
  - A `$102` mismatch, or unverified steps without `--allow-unverified`, refuses with no `$H` and no TMC write.
  - The buffer never holds more than 127 unacknowledged bytes.
  - `ALARM:1` at line 500 → no further lines, then `!` and `0x18`, a non-zero exit, and a report naming the code, line and frame.
  - No `--yes-heater-ready` → exit after homing and before streaming.
  - `method: "switch"` skips the UART.
- **`scripts/safe-test.sh tests/test_machine_calibrate.py`**:
  - "Measured calibration":
    - The fake r alarms at 182.4 mm → recorded within one jog increment, `verified: true`, method `far-end jog`.
    - `ALARM:1` recovery: `0x18` → banner → `$H`.
    - A travel ratio of 0.50 stops calibration, naming ×2.
    - The θ ratio is a 180° move from the stop, refused before θ travel is measured; the new value is `current × 180 / measured`.
    - Servo neutral stepping.
    - An unexpected `ALARM:3` aborts with no file written.
    - No jog step exceeds travel + 5 mm.
  - "Firmware and wiring record":
    - `WIRING.md` names the four switch parts, `DIAG`, `PDN_UART`, 1 kΩ, the spindle PWM pin, and microstepping for r, θ and h.
    - `firmware/README.md` pins a fork URL and commit, names `HOMING_CYCLE_0/1/2`, and states `$32=0`.
- **`scripts/safe-test.sh tests/test_module_structure.py`**: "Machine package structure".
  - Each `machine.*` module imports alone under `python -I` and stays within budget.
  - No module imports `serial` at import time, and no `machine` module imports `toolpath`.
- **`scripts/safe-test.sh tests/test_golden.py tests/test_kinematics.py`**: the re-captured goldens match, and the timing model honours `v_max.h_mm_s = 15`.
- **Before the PR:** `scripts/safe-test.sh` (default tier, `peak_rss_mb ≤ 1536`, `wall_s ≤ 600`) and `scripts/safe-test.sh --node`. The heavy tier runs once, during verification.

## Manual Verification

These need the machine and stay **pending owner** until done. None is required to merge.

- **Settings apply**:
  - **WHEN** `python -m machine.grbl_settings --apply --port <uno>` runs against the flashed Uno
  - **THEN** each `$n` is echoed with its source and confirmed, and `$$` afterwards matches the generated file
- **Wiring check**:
  - **WHEN** each limit switch is pressed by hand with GRBL idle and `?` is polled
  - **THEN** the `Pn:` field shows the right axis letter for every switch (this catches the Z-limit/spindle pin swap)
- **Servo hold**:
  - **WHEN** `M3 S<neutral>` is sent, then a `G0` move and a `G4 P2`
  - **THEN** the servo holds neutral throughout (confirms `$32=0`)
- **Homing**:
  - **WHEN** `$H` runs (h, then r, then θ, as three separate cycles)
  - **THEN** the cutter rises first; r reaches the outer stop switch; θ stops at the stop block by stall (or switch), without audible skipping or part strain; and `?` reports `Idle`
- **Calibration**:
  - **WHEN** `python -m machine.calibrate --port <uno> [--tmc-port <adapter>]` runs
  - **THEN** `machine_calibration.json` records r and h travel (ratio to CAD within 0.9–1.1), θ steps/° from the 180° move, and servo `neutral_s`, each `verified: true`; regenerated `$100–$102` replace the estimates
- **Dry run, then scrap-wax run**:
  - **WHEN** the default demo (after `fixed-wrist-3dof`) is exported, post-processed and sent with `--dry-run`, then for real on scrap wax with the heater confirmed
  - **THEN** the dry run reports the planned time, and the real run completes or stops on an alarm naming a frame. Actual vs planned time is recorded in verification.md.

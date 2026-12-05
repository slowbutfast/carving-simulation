## Automated Tests

All runs go through `scripts/safe-test.sh` (AGENTS.md). Every `machine` test uses `FakeGrbl` / `FakeTmc2209`; none needs `pyserial` or hardware.

- `scripts/safe-test.sh tests/test_machine_drivetrain.py`: "Machine configuration block with provenance" (committed block validates; every drivetrain value except `h.lead_mm` is `verified: false` with a source; stall without `tmc2209` is rejected naming `machine.tmc2209`; non-positive numbers and unknown methods are rejected by key path) and "Drivetrain-derived steps per unit" (r 80.0, h 200.0, θ ≈ 237.33 steps/°; a calibration overlay wins and reports its source).
- `scripts/safe-test.sh tests/test_machine_settings.py`: "Generated GRBL settings with step-rate feasibility" (`$102=200.000`, `$112=900.000`, `$5=0`, `$20=1`, `$21=1`, `$22=1`, `$32=1`, `$23` bits from directions, `$130–$132` from geometry or calibration; every line has a source comment; `h` at 60 mm/s and 1/16 fails naming `h`, 48000, 30000).
- `scripts/safe-test.sh tests/test_machine_postprocess.py`: "G93 joint-space post-processor" (preamble and postamble; `Y90.000` for θ = π/2; per-`G1` `60/F == dt` within 1e-6 s and total time within 0.1 % on the `short_stock` golden; unchanged axis words omitted; refusal with no output for φ ≠ 0, out-of-travel joints, null `neutral_s`, `dt ≤ 0`; line → frame map covers every motion line).
- `scripts/safe-test.sh tests/test_machine_tmc2209.py`: "TMC2209 UART stall-homing configuration" (write/read datagram bytes; CRC8 against a datasheet-derived vector; `configure_for_homing` register set and values; `IFCNT` mismatch raises naming the register; `restore_run_current`).
- `scripts/safe-test.sh tests/test_machine_sender.py`: "Streaming sender with homing, settings check and safe stop" (order banner → TMC → `$H` → restore → `$$` → `G10 L20` → heater → stream; buffer never > 127 unacknowledged bytes; `ALARM:1` at line 500 → no further lines, `!` then `0x18`, non-zero exit, report names code/line/frame; `$102` mismatch refuses naming both values; unverified steps refuse without `--allow-unverified`; no `--yes-heater-ready` → exit before streaming; `method: "switch"` skips UART).
- `scripts/safe-test.sh tests/test_machine_calibrate.py`: "Measured calibration" (fake r alarms at 182.4 mm → recorded within one jog increment, `verified: true`, method `far-end jog`; θ ratio from operator angle; servo neutral stepping; unexpected `ALARM:3` aborts with no file written; jog never exceeds travel + 5 mm per step) and "Firmware and wiring record" (`WIRING.md` names the four switch parts, `DIAG`, `PDN_UART`, 1 kΩ, the spindle PWM pin, and microstepping for r, θ, h; `firmware/README.md` pins a fork URL and commit).
- `scripts/safe-test.sh tests/test_module_structure.py`: "Machine package structure" (each `machine.*` imports alone under `python -I`; budgets; no module imports `serial` at import time; no `machine` module imports `toolpath`).
- `scripts/safe-test.sh tests/test_golden.py tests/test_kinematics.py`: re-captured goldens match; the timing model honours `v_max.h_mm_s = 15`.
- `scripts/safe-test.sh` (default tier, `peak_rss_mb ≤ 1536`, `wall_s ≤ 600`) and `scripts/safe-test.sh --node` before the PR; the heavy tier once during verification.

## Manual Verification

These need the machine and are **pending owner** until done; none is required to merge.

- **Settings apply**:
  - **WHEN** `python -m machine.grbl_settings --apply --port <uno>` runs against the flashed Uno
  - **THEN** each `$n` is echoed with its source and confirmed, and `$$` afterwards matches the generated file
- **Wiring check**:
  - **WHEN** each limit switch is pressed by hand with GRBL idle and `?` is polled
  - **THEN** the `Pn:` field shows the right axis letter for every switch (catches the Z-limit/spindle pin swap)
- **Homing**:
  - **WHEN** `$H` runs (h first, then r and θ)
  - **THEN** the cutter rises first, r reaches the outer stop switch, θ stops at the stop block by stall (or switch) without audible skipping or part strain, and `?` reports `Idle`
- **Calibration**:
  - **WHEN** `python -m machine.calibrate --port <uno> [--tmc-port <adapter>]` runs
  - **THEN** `machine_calibration.json` records r and h travel, θ steps/°, servo `neutral_s`, each `verified: true`; regenerated `$100–$102` replace the estimates
- **Dry run then scrap-wax run**:
  - **WHEN** the default demo is post-processed and sent with `--dry-run`, then for real on scrap wax with the heater confirmed
  - **THEN** the dry run reports planned time; the real run completes or stops on an alarm naming a frame; actual vs planned time is recorded in verification.md

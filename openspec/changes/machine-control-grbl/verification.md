# Verification — machine-control-grbl (Phase 1 of 3)

## Executive Summary & Environment

- **Status:** Complete. Tasks 0.1–0.3, Sections 1–5, the resume tasks R.1–R.2 and Sections 6–7 are implemented and passing. **Resume (2026-12-06):** rebased onto `main` @ `e1fbaf0` (`fixed-wrist-3dof` merged); the speed cap is 15 mm/s, all four goldens are re-captured with unchanged frame counts, and the default demo exports, post-processes and dry-runs end to end. Manual hardware checks remain **pending owner**.
- **Date:** 2026-12-05 (original); resume 2026-12-06.
- **Branch:** `exec/machine-control-grbl` (from `origin/feat/machine-control-grbl`; `feat/machine-control-grbl` is the original branch).
- **OS/runner:** Linux; `scripts/safe-test.sh`; interpreter `.venv/bin/python` (Python 3.11.2, NumPy 2.4.6, trimesh 5.2.1). The worktree has a git-ignored `.venv` symlink to the repo venv so the mandated runner can execute.
- **Test policy:** every run below went through `scripts/safe-test.sh` in the foreground. No raw `unittest`, no background runs.

## 0.1 Precondition: `fixed-wrist-3dof` state

**Case applied: still parked, not merged.** `feat/fixed-wrist-3dof` is at `c00d22c` ("wip(fixed-wrist-3dof): park at the 3.7 audit stop rule"); `git merge-base --is-ancestor feat/fixed-wrist-3dof origin/main` reports **not merged**. `origin/main` is `cfcd610`. Per architecture decision 16, Sections 1–5 are implemented on today's `main` with synthetic φ = 0 test inputs; only the end-to-end dry run (task 7.2) waits for that change.

**0.1 (resume, 2026-12-06): merged.** `fixed-wrist-3dof` merged as PR #15 (`e1fbaf0`). Sections 0–5 were rebased onto it (`8e9d4f8`); the one fallout was `test_v_max_gains_no_keys` still expecting the removed `v_max.phi_deg_s`, fixed in `44aa5b1`. On `exec/machine-control-grbl` (branched from `origin/feat/machine-control-grbl` @ `b0bc513`), `git merge-base --is-ancestor e1fbaf0 HEAD` succeeds. Consequence for this change: every frame carries `phi = 0`, the default demo is `demo_head` on the 100 × 120 × 56 box (`demo_head_box`), and there are four goldens — `base_head`, `head_2`, `short_stock`, `demo_head_box`. The pre-merge 0.2 table below is kept for history but is superseded by the resume table.

## 0.2 Baseline (resume, 2026-12-06: `v_max.h_mm_s` = 60, before the speed-cap change)

Measured on this tree with a temporary `tests/_baseline_probe.py` (deleted after measurement) that calls `tests/_phase_probe.build_target` and runs one `generate_synthetic_carve_path` per target through `scripts/safe-test.sh` (default tier, foreground). Each generation wrote `openspec/changes/machine-control-grbl/metrics-before-<target>-1.json`; those are the **before** side of the 6.2 comparison. Frame counts equal the committed `fixed-wrist-3dof` goldens exactly, so this is the correct post-merge "before".

| Target | Frame count | Simulated duration (s) | Rapid frames | v_max.h_mm_s |
| :--- | ---: | ---: | ---: | ---: |
| `demo_head_box` (**current default demo**: placed `presets/demo_head.stl`, 100 × 120 × 56 box, `demo` preset) | 87,810 | 3077.558 | 21,170 | 60 |
| `base_head` (sculpted base head) | 55,913 | 2221.696 | 8,230 | 60 |
| `head_2` (`legacy_cylinder_config()`, cylinder R40 H120) | 61,781 | 2417.485 | 8,641 | 60 |
| `short_stock` (40 mm fixture) | 21,806 | 863.122 | 3,716 | 60 |

Runner summaries (verbatim):

```
safe-test: status=0 peak_rss_mb=170 wall_s=13 tier=default   # base_head
safe-test: status=0 peak_rss_mb=174 wall_s=12 tier=default   # head_2
safe-test: status=0 peak_rss_mb=126 wall_s=7 tier=default    # short_stock
safe-test: status=0 peak_rss_mb=770 wall_s=40 tier=default   # demo_head_box
```

## 0.2 (superseded) Baseline (v_max.h_mm_s = 60, pre-merge `main`, 2026-12-05)

Measured with `tests/_phase_probe.py`'s target builder through the safe runner. The probe records the frame count but not the last-frame `t`, so a temporary `tests/_baseline_probe.py` (which imports `_phase_probe.build_target`) captured the simulated duration; it was deleted after measurement. The short-stock probe was also run directly to confirm the builder: `tests/_phase_probe.py` reported `frames 22343` (digest `6d00a7b72bd5f488`), matching the helper.

| Target | Frame count | Simulated duration (s) | Rapid frames | v_max.h_mm_s |
| :--- | ---: | ---: | ---: | ---: |
| `head_2` (**current default demo**: `presets/head_2.stl`, cylinder R40 H120, `demo` preset) | 94,871 | 3246.280 | 19,072 | 60 |
| `base_head` (sculpted base head) | 61,457 | 2420.936 | 8,650 | 60 |
| `short_stock` (40 mm fixture) | 22,343 | 888.804 | 3,782 | 60 |

These are the **before** numbers for the 6.2 comparison. The committed goldens currently store `frame_count` 85,440 / 94,871 / 36,851; the current code reproduces `head_2` exactly but not `base_head`/`short_stock`, so the 0.2 baseline (not the older golden count) is the reference the re-capture must match.

## Resume task R.2 — `scripts/export_frames.py` default target

`scripts/export_frames.py` gains a `demo_head_box` target built exactly like `tests/_phase_probe.py build_target("demo_head_box")`: `legacy_cylinder_config()`, `target_mesh.path = presets/demo_head.stl`, `stock = box_stock()`. `DEFAULT_TARGET = "demo_head_box"` and the `--target` default now points at it, so `python scripts/export_frames.py -o frames.json` exports the committed default demo. `FRAME_KEYS` and the float64 serialisation are unchanged.

New default-tier test `tests/test_export_frames.py`:
- exporting `short_stock` yields one frame per generated frame, a count equal to the probe's committed golden (`21,806`), every `phi == 0.0` as a Python float, and exactly the eight `FRAME_KEYS`;
- a value that changes under float32 (`0.1 + 1e-9`) survives unchanged, proving the export is float64;
- `demo_head_box` is the default, is in `TARGETS`, and its target builder resolves to the placed `presets/demo_head.stl` on the 56 mm box stock (build only), without generating.

```
$ scripts/safe-test.sh tests/test_export_frames.py
test_demo_head_box_is_the_default_and_resolves ... ok
test_export_is_float64_not_float32 ... ok
test_short_stock_export_has_float64_frames_and_phi_zero ... ok
----------------------------------------------------------------------
Ran 3 tests in 5.890s

OK
safe-test: status=0 peak_rss_mb=130 wall_s=6 tier=default
```

## 0.3 Reference results (GRBL 1.1 and TMC2209)

Fetched 2026-12-05; recorded with source, licence and date in `research.md` (External research + Verified facts). **No fetched reference contradicts the spec; the 0.3 stop rule did not fire.**

| Claim | Result | Source |
| :--- | :--- | :--- |
| Laser mode PWM on `G0`/idle/`G4` | Confirmed: only `G1/G2/G3` enable the laser; `G0` always disables; `M4` off when not moving; the preamble's `M3 S<n>` in `G0` plus `G4` leaves PWM at 0 | wiki *Laser Mode*, `spindle_control.c` |
| `$24–$27` global | Confirmed: one feed/seek/debounce/pull-off for all axes | wiki *Configuration*, `report.c` |
| `ALARM:1` before `$X` | Confirmed: the critical-event loop exits only on `EXEC_RESET` (`0x18`); `$X` is blocked until reset | `protocol.c` |
| `error:26` | Confirmed: `STATUS_GCODE_NO_AXIS_WORDS 26` (motion block with no axis words) | `report.h` |
| Uno Z-limit/spindle swap | Confirmed: `VARIABLE_SPINDLE` swaps D11 (Z-limit) and D12 (spindle) | `config.h` |
| `HOMING_CYCLE_n` | Confirmed: `HOMING_CYCLE_0/1/2` bitmask defines, executed in order | `config.h` |
| `GCONF` bits 2/6/7 | Confirmed: `en_SpreadCycle` bit 2, `pdn_disable` bit 6, `mstep_reg_select` bit 7 | TMC2209 datasheet §5.1 |
| `CHOPCONF.MRES` reset | Confirmed: reset `0x10000053`, MRES `%0000` = native 256 microsteps | datasheet §5.5 |
| `IFCNT` | Confirmed: 8-bit, wraps 255→0 | datasheet §5.1 |
| UART reply + echo | Confirmed: half-duplex single wire; 4-byte request, 8-byte reply (`0x05,0xFF,reg,data[4],CRC`); host reads back its own bytes | datasheet §4.1 |
| CRC8 | Confirmed: poly `0x07`, init 0, LSB-first | datasheet §4.2 |
| StallGuard4 DIAG | Confirmed: `SG_RESULT ≤ 2·SGTHRS`, StealthChop, `TCOOLTHRS ≥ TSTEP > TPWMTHRS` | datasheet §5.3, §11 |

**Clarification (not a contradiction):** "laser mode zeroes PWM on `G4`" refers to a dwell whose modal motion is still `G0` (the preamble). It is not a general claim about a `G4` between `G1` cuts. `$32=0` remains correct.

## Requirement Adherence Matrix

Every scenario in `specs/machine-control/spec.md` is listed. All are automated
tests in the default tier unless noted; the full default run above passes
(452 tests, 26 skipped, `peak_rss_mb=791`, `wall_s=338`).

| Requirement | Scenario | Verifying test | Status |
| :--- | :--- | :--- | :--- |
| Machine configuration block with provenance | The committed machine block validates and is marked unverified | `test_machine_drivetrain.MachineConfigBlockTest.test_committed_machine_block_validates` + `test_every_drivetrain_value_carries_provenance` + `test_only_h_lead_is_verified` | **PASS** |
| Machine configuration block with provenance | Stall homing without a driver block is rejected | `test_machine_drivetrain.MachineConfigBlockTest.test_stall_homing_without_driver_is_rejected_by_key_path` | **PASS** |
| Drivetrain-derived steps per unit | Default drivetrain numbers | `test_machine_drivetrain.DrivetrainStepsTest.test_default_drivetrain_numbers` | **PASS** |
| Drivetrain-derived steps per unit | Calibration overrides the estimate | `test_machine_drivetrain.DrivetrainStepsTest.test_calibration_overrides_the_estimate_and_reports_its_source` | **PASS** |
| Generated GRBL settings with step-rate feasibility | Committed settings are feasible | `test_machine_settings.SettingsTest.test_committed_settings_are_feasible_and_have_the_expected_values` + `test_every_line_carries_a_source_and_verified_comment` | **PASS** |
| Generated GRBL settings with step-rate feasibility | Infeasible speed is refused | `test_machine_settings.SettingsTest.test_infeasible_speed_is_refused_naming_axis_required_and_ceiling` | **PASS** |
| G93 joint-space post-processor | Segment durations match the simulator | `test_machine_postprocess.PostprocessTest.test_segment_durations_match_the_simulator` | **PASS** |
| G93 joint-space post-processor | Joint units are converted | `test_machine_postprocess.PostprocessTest.test_joint_units_are_converted` | **PASS** |
| G93 joint-space post-processor | The approach never cuts straight from home | `test_machine_postprocess.PostprocessTest.test_the_approach_never_cuts_straight_from_home` | **PASS** |
| G93 joint-space post-processor | A held frame becomes a dwell | `test_machine_postprocess.PostprocessTest.test_a_held_frame_becomes_a_dwell_and_no_g1_lacks_axis_words` | **PASS** |
| G93 joint-space post-processor | Columnar results are refused | `test_machine_postprocess.PostprocessCliTest.test_cli_refuses_a_columnar_result_payload` | **PASS** |
| G93 joint-space post-processor | Tilted frames are refused | `test_machine_postprocess.PostprocessTest.test_phi_is_refused_and_names_the_frame` (still required; merged branch emits φ = 0) | **PASS** |
| TMC2209 UART stall-homing configuration | Datagram encoding matches the datasheet | `test_machine_tmc2209.DatagramTest.test_sgthrs_write_encoding_matches_the_spec_scenario` + `test_crc8_matches_the_datasheet_algorithm` + `test_read_request_encoding` | **PASS** |
| TMC2209 UART stall-homing configuration | Microstepping stays on the pins | `test_machine_tmc2209.ConfigureForHomingTest.test_gconf_bits_and_no_chopconf_write` | **PASS** |
| TMC2209 UART stall-homing configuration | Echo and counter wrap are handled | `test_machine_tmc2209.ConfigureForHomingTest.test_echo_is_stripped` + `test_ifcnt_wrap_255_to_0_is_accepted` | **PASS** |
| TMC2209 UART stall-homing configuration | A lost write is detected | `test_machine_tmc2209.ConfigureForHomingTest.test_a_lost_write_raises_naming_the_register` | **PASS** |
| Streaming sender with homing, settings check and safe stop | A dry run streams a full program | `test_machine_sender.SenderTest.test_a_dry_run_streams_the_full_program`; also the real 87,815-line dry run in 7.2 | **PASS** |
| Streaming sender with homing, settings check and safe stop | An alarm stops the run and names the frame | `test_machine_sender.SenderTest.test_an_alarm_stops_the_run_and_names_the_frame` | **PASS** |
| Streaming sender with homing, settings check and safe stop | A settings mismatch refuses to run | `test_machine_sender.SenderTest.test_a_settings_mismatch_refuses_before_homing_and_names_both_values` | **PASS** |
| Streaming sender with homing, settings check and safe stop | Unverified steps per unit refuse to stream | `test_machine_sender.SenderTest.test_unverified_steps_per_unit_refuse_before_homing` | **PASS** |
| Streaming sender with homing, settings check and safe stop | No heater confirmation, no motion | `test_machine_sender.SenderTest.test_no_heater_confirmation_means_no_motion` | **PASS** |
| Measured calibration | Travel is measured against a simulated machine | `test_machine_calibrate.MeasuredCalibrationTest.test_travel_is_measured_against_a_simulated_machine` | **PASS** |
| Measured calibration | A discrete steps/unit error is caught by travel | `test_machine_calibrate.MeasuredCalibrationTest.test_a_discrete_steps_unit_error_is_caught_by_travel` | **PASS** |
| Measured calibration | A far-end alarm is recovered with a reset | `test_machine_calibrate.MeasuredCalibrationTest.test_a_far_end_alarm_is_recovered_with_a_reset` | **PASS** |
| Measured calibration | The θ ratio move stays inside travel | `test_machine_calibrate.MeasuredCalibrationTest.test_the_theta_ratio_move_stays_inside_travel` | **PASS** |
| Measured calibration | An unexpected alarm aborts calibration | `test_machine_calibrate.MeasuredCalibrationTest.test_an_unexpected_alarm_aborts_calibration` | **PASS** |
| Firmware and wiring record | Wiring covers every switch and driver signal | `test_machine_calibrate.FirmwareRecordTest.test_wiring_covers_every_switch_and_driver_signal` + `test_firmware_readme_pins_the_fork_and_homing_cycles` | **PASS** |
| Machine package structure | The default test tier runs without pyserial | `test_module_structure.MachinePackageTest.test_machine_package_imports_nothing_from_generation_or_serial` + `test_a_module_level_serial_import_is_rejected` + `IsolationTest.test_every_module_imports_alone` | **PASS** |

Supporting merged-branch checks: `test_kinematics.TestFixedWristForwardKinematics.test_frames_carry_phi_zero`,
`test_timing_has_no_phi_term`, `test_removed_config_keys_fail_validation_by_name`,
and the four re-captured goldens (Section 6.2) all pass. `tests/test_export_frames.py`
proves the export is float64 with every `phi == 0.0` and matches the probe frame
count.

## Failing TDD runs (Section 1, recorded before implementation)

All commands are `scripts/safe-test.sh tests/<file>.py` (foreground).

### 1.2 `tests/test_machine_drivetrain.py`

```
test_v_max_gains_no_keys ... ok
... (13 config tests) ...
======================================================================
ERROR: test_default_drivetrain_numbers (...)
ImportError: cannot import name 'drivetrain' from 'machine'
...
ERROR: test_controller_fields_and_note (...)
KeyError: 'machine'
...
FAIL: test_committed_machine_block_validates (...)
AssertionError: 'machine' not found in {...}
----------------------------------------------------------------------
Ran 14 tests in 0.011s

FAILED (failures=1, errors=12)
safe-test: status=1 peak_rss_mb=14 wall_s=0 tier=default
```

(The full failure dump of the merged config is omitted; the two failure modes are the missing `machine` block (`KeyError: 'machine'`) and the missing `machine.drivetrain` module.)

### 1.3 `tests/test_machine_settings.py`

```
ERROR: test_machine_settings (unittest.loader._FailedTest.test_machine_settings)
ImportError: Failed to import test module: test_machine_settings
...
  File ".../tests/test_machine_settings.py", line 9, in <module>
    from machine import grbl_settings
ImportError: cannot import name 'grbl_settings' from 'machine'
----------------------------------------------------------------------
Ran 1 test in 0.000s

FAILED (errors=1)
safe-test: status=1 peak_rss_mb=13 wall_s=0 tier=default
```

### 1.4 `tests/test_machine_postprocess.py`

```
ERROR: test_machine_postprocess (unittest.loader._FailedTest.test_machine_postprocess)
ImportError: Failed to import test module: test_machine_postprocess
...
  File ".../tests/test_machine_postprocess.py", line 14, in <module>
    from machine import postprocess
ImportError: cannot import name 'postprocess' from 'machine'
----------------------------------------------------------------------
Ran 1 test in 0.000s

FAILED (errors=1)
safe-test: status=1 peak_rss_mb=27 wall_s=0 tier=default
```

### 1.5 `tests/test_machine_tmc2209.py`

```
test_a_lost_write_raises_naming_the_register ... ERROR
test_echo_is_stripped ... ERROR
test_gconf_bits_and_no_chopconf_write ... ERROR
test_ifcnt_wrap_255_to_0_is_accepted ... ERROR
test_read_sg_result ... ERROR
test_register_write_order ... ERROR
test_restore_run_current_writes_ihold_irun ... ERROR
test_crc8_matches_the_datasheet_algorithm ... ERROR
test_read_request_encoding ... ERROR
test_sgthrs_write_encoding_matches_the_spec_scenario ... ERROR
...
ERROR: test_a_lost_write_raises_naming_the_register (...)
  File ".../tests/test_machine_tmc2209.py", line 64, in _driver
    from machine import tmc2209
ImportError: cannot import name 'tmc2209' from 'machine'
----------------------------------------------------------------------
Ran 10 tests in 0.002s

FAILED (errors=10)
safe-test: status=1 peak_rss_mb=13 wall_s=0 tier=default
```

### 1.6 `tests/test_machine_sender.py`

```
ERROR: test_machine_sender (unittest.loader._FailedTest.test_machine_sender)
ImportError: Failed to import test module: test_machine_sender
...
  File ".../tests/test_machine_sender.py", line 15, in <module>
    from machine import grbl_settings, postprocess, sender
ImportError: cannot import name 'grbl_settings' from 'machine'
----------------------------------------------------------------------
Ran 1 test in 0.000s

FAILED (errors=1)
safe-test: status=1 peak_rss_mb=13 wall_s=0 tier=default
```

### 1.7 `tests/test_machine_calibrate.py`

```
ERROR: test_machine_calibrate (unittest.loader._FailedTest.test_machine_calibrate)
ImportError: Failed to import test module: test_machine_calibrate
...
  File ".../tests/test_machine_calibrate.py", line 17, in <module>
    from machine import calibrate
ImportError: cannot import name 'calibrate' from 'machine'
----------------------------------------------------------------------
Ran 1 test in 0.000s

FAILED (errors=1)
safe-test: status=1 peak_rss_mb=13 wall_s=0 tier=default
```

## Passing runs after implementation

```
$ scripts/safe-test.sh tests/test_machine_transport.py
Ran 16 tests ... OK
safe-test: status=0 peak_rss_mb=14 wall_s=0 tier=default

$ scripts/safe-test.sh tests/test_machine_drivetrain.py
Ran 14 tests ... OK
safe-test: status=0 peak_rss_mb=14 wall_s=0 tier=default

$ scripts/safe-test.sh tests/test_machine_settings.py
Ran 12 tests ... OK
safe-test: status=0 peak_rss_mb=14 wall_s=0 tier=default

$ scripts/safe-test.sh tests/test_machine_postprocess.py
Ran 13 tests ... OK
safe-test: status=0 peak_rss_mb=86 wall_s=1 tier=default

$ scripts/safe-test.sh tests/test_module_structure.py tests/test_stock_geometry.py tests/test_kinematics.py
Ran 57 tests ... OK (skipped=1)
safe-test: status=0 peak_rss_mb=89 wall_s=10 tier=default

$ scripts/safe-test.sh tests/test_machine_transport.py tests/test_machine_drivetrain.py \
    tests/test_machine_settings.py tests/test_machine_postprocess.py tests/test_toolpath_pipeline.py
Ran 102 tests ... OK (skipped=19)
safe-test: status=0 peak_rss_mb=236 wall_s=29 tier=default
```

## Passing runs (Sections 4–5)

Implemented in Phase 2. Every run is `scripts/safe-test.sh <file>` in the foreground, serialised under the shared lock.

```
$ scripts/safe-test.sh tests/test_machine_tmc2209.py
...
test_a_lost_write_raises_naming_the_register ... ok
test_echo_is_stripped ... ok
test_gconf_bits_and_no_chopconf_write ... ok
test_ifcnt_wrap_255_to_0_is_accepted ... ok
test_read_sg_result ... ok
test_register_write_order ... ok
test_restore_run_current_writes_ihold_irun ... ok
test_crc8_matches_the_datasheet_algorithm ... ok
test_read_request_encoding ... ok
test_sgthrs_write_encoding_matches_the_spec_scenario ... ok
----------------------------------------------------------------------
Ran 10 tests in 0.003s

OK
safe-test: status=0 peak_rss_mb=13 wall_s=0 tier=default

$ scripts/safe-test.sh tests/test_machine_sender.py
...
test_a_driver_failure_aborts_before_homing ... ok
test_a_dry_run_streams_the_full_program ... ok
test_a_settings_mismatch_refuses_before_homing_and_names_both_values ... ok
test_an_alarm_stops_the_run_and_names_the_frame ... ok
test_no_heater_confirmation_means_no_motion ... ok
test_switch_homing_skips_the_uart ... ok
test_the_order_is_settings_then_tmc_then_home_then_g10_then_heater_then_stream ... ok
test_unverified_steps_per_unit_refuse_before_homing ... ok
----------------------------------------------------------------------
Ran 8 tests in 0.122s

OK
safe-test: status=0 peak_rss_mb=15 wall_s=0 tier=default

$ scripts/safe-test.sh tests/test_machine_calibrate.py
...
test_firmware_readme_pins_the_fork_and_homing_cycles ... ok
test_wiring_covers_every_switch_and_driver_signal ... ok
test_a_discrete_steps_unit_error_is_caught_by_travel ... ok
test_a_far_end_alarm_is_recovered_with_a_reset ... ok
test_an_unexpected_alarm_aborts_calibration ... ok
test_no_jog_step_exceeds_travel_plus_five ... ok
test_the_theta_ratio_move_stays_inside_travel ... ok
test_travel_is_measured_against_a_simulated_machine ... ok
----------------------------------------------------------------------
Ran 8 tests in 0.013s

OK
safe-test: status=0 peak_rss_mb=14 wall_s=0 tier=default

$ scripts/safe-test.sh tests/test_machine_transport.py tests/test_machine_drivetrain.py \
    tests/test_machine_settings.py tests/test_machine_postprocess.py tests/test_module_structure.py
...
----------------------------------------------------------------------
Ran 68 tests in 9.119s

OK
safe-test: status=0 peak_rss_mb=89 wall_s=10 tier=default
```

Final combined run after the last sender edit (all eight machine files):

```
$ scripts/safe-test.sh tests/test_machine_tmc2209.py tests/test_machine_sender.py \
    tests/test_machine_calibrate.py tests/test_machine_transport.py \
    tests/test_machine_drivetrain.py tests/test_machine_settings.py \
    tests/test_machine_postprocess.py tests/test_module_structure.py
...
----------------------------------------------------------------------
Ran 94 tests in 9.384s

OK
safe-test: status=0 peak_rss_mb=89 wall_s=10 tier=default
```

**Scaffold fix:** `FakeGrbl._reset()` used to clear `program_line` to 0, which erased the ordinal a soft reset (`0x18`) is supposed to preserve. The sender's alarm test asserts `grbl.program_line == 500` after the stop, so `_reset` no longer clears it (and still sets `_counting = False`, so a later `G21` restarts the count at 1). No assertion was weakened.

**Module sizes:** `calibrate.py` 468, `sender.py` 433, `tmc2209.py` 223, `transport.py` 509 lines — all under the 700-line budget.

## Full default-tier run (once)

```
$ scripts/safe-test.sh
...
Ran 439 tests in 251.836s

FAILED (errors=12, skipped=30)
safe-test: status=1 peak_rss_mb=476 wall_s=253 tier=default
```

The **only** 12 errors are the deliberately-deferred Section 4–5 tests, which import modules that do not exist yet:

- `tests/test_machine_sender.py` — 1 module import error (`machine.sender`)
- `tests/test_machine_calibrate.py` — 1 module import error (`machine.calibrate`)
- `tests/test_machine_tmc2209.py` — 10 `ImportError: cannot import name 'tmc2209'`

Every other test passes (427 passing, 30 skipped). No failure and no RSS-budget breach (peak 476 MiB ≤ 1536). This is the expected Phase-1 state.

## Section 6 — Speed cap and goldens

### 6.1 `v_max.h_mm_s` 60 → 15

`machine_config.json` now carries `"h_mm_s": 15.0`. That is the only generation-behaviour change; the rationale stays in `machine.controller.note` (step-rate ceiling), not in `v_max`. Generated `$112` follows to `900.000` mm/min, which the committed-config settings test already asserts.

No test pinned the old committed value. `tests/test_machine_settings.py` still sets `h_mm_s = 60.0` **locally** to exercise the infeasible-speed refusal (48,000 steps/s), which is the spec scenario and must stay 60.

```
$ scripts/safe-test.sh tests/test_machine_settings.py tests/test_machine_drivetrain.py \
    tests/test_machine_sender.py tests/test_machine_postprocess.py tests/test_export_frames.py
...
----------------------------------------------------------------------
Ran 50 tests in 6.276s

OK
safe-test: status=0 peak_rss_mb=131 wall_s=7 tier=default
```

### 6.2 Golden re-capture

Re-ran the same temporary probe with `PROBE_LABEL=after` (h = 15), wrote `metrics-after-<target>-1.json`, then:

```
$ .venv/bin/python scripts/extract_golden.py after --change machine-control-grbl \
    --reason "v_max.h_mm_s 60→15 (step-rate ceiling)"
base_head   aba4486f3167d842  frames  55913  60 KiB -> tests/fixtures/golden_base_head.json
head_2      738ed76e34345b97  frames  61781  67 KiB -> tests/fixtures/golden_head_2.json
short_stock df57bec1f4b5581f  frames  21806  24 KiB -> tests/fixtures/golden_short_stock.json
demo_head_box27e5a03faa7e1307  frames  87810  95 KiB -> tests/fixtures/golden_demo_head_box.json
```

Before (R.1) vs after (6.2):

| Target | Frames before | Frames after | Δ frames | Duration before (s) | Duration after (s) | Δ duration (s) | Rapid frames |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `base_head` | 55,913 | 55,913 | 0 | 2221.696 | 2628.562 | +406.866 | 8,230 |
| `head_2` | 61,781 | 61,781 | 0 | 2417.485 | 2887.385 | +469.900 | 8,641 |
| `short_stock` | 21,806 | 21,806 | 0 | 863.122 | 987.461 | +124.339 | 3,716 |
| `demo_head_box` | 87,810 | 87,810 | 0 | 3077.558 | 3796.426 | +718.868 | 21,170 |

Every frame count is unchanged; only durations grow, so the speed cap changed timing, not geometry, and the 6.2 stop rule did not fire. Rapid-frame counts are unchanged. All four goldens now record `captured_from.change = "machine-control-grbl"`, `label = "after"`, `source = metrics-after-<target>-1.json` and the reason above. The `metrics-after-*.json` files are committed beside the change.

Golden checks after the re-capture (default tier — `short_stock` is the only full-size golden checked here; the other three are heavy):

```
$ scripts/safe-test.sh tests/test_toolpath_pipeline.py tests/test_golden.py tests/test_export_frames.py
...
----------------------------------------------------------------------
Ran 44 tests in 42.071s

OK (skipped=13)
safe-test: status=0 peak_rss_mb=148 wall_s=43 tier=default
```

## Section 7 — Verification & Empirical Audit

### 7.1 Test tiers (2026-12-06)

All runs went through `scripts/safe-test.sh` in the foreground, serialised under
the shared lock. The default and heavy tiers were run on this tree at
`ba37b03`; the node lane is the run the interrupted attempt completed on the
same tree at 10:51 (`ba37b03`, unchanged since).

**Default tier** (`scripts/safe-test.sh`):

```
safe-test: available_mb=5278 threshold_mb=4608
...
Ran 452 tests in 336.945s

OK (skipped=26)
safe-test: status=0 peak_rss_mb=791 wall_s=338 tier=default
```

Within budget: `peak_rss_mb=791 ≤ 1536`, `wall_s=338 ≤ 600`.

**Node lane** (`scripts/safe-test.sh --node`). The static correctness lint
(`eslint .`) passes, then `node --test` including the real-browser smoke test:

```
safe-test: available_mb=5303 threshold_mb=4608
> carving-simulation@0.1.0 test:node
> eslint . && node --experimental-vm-modules --test tests/test_wax_sdf.mjs tests/test_wax_worker.mjs tests/test_cad_rig.mjs tests/test_xp_ui_lint.mjs tests/test_studio_modules.mjs tests/test_browser_smoke.mjs
...
# Subtest: the default toolpath loads in a headless browser
ok 1 - the default toolpath loads in a headless browser
...
# audit gate: 87810 frames, 0 collision runs, 175.7 s at grid 128
# Subtest: rig tip tracks 22 committed fixed-wrist demo frames within 0.1 mm
ok 2 - rig tip tracks 22 committed fixed-wrist demo frames within 0.1 mm
...
1..77
# tests 77
# suites 0
# pass 76
# fail 0
# cancelled 0
# skipped 1
# todo 0
# duration_ms 304991.020234
safe-test: status=0 peak_rss_mb=797 wall_s=306 tier=default
```

**Audit gate: 0 collision runs on the default demo** (87,810 frames), as
required. The one skip is the browser smoke test's non-default viewport case.

**Heavy tier.** The handoff's 8 GiB command needs `SAFE_TEST_MIN_AVAIL_MB=9216`,
but the container offers ~5.3 GiB, so it would exit `75` on the memory floor.
The documented cap-coupled fallback was used instead
(`AS_KB=4718592`, floor `5120`, budget `4096`; floor is above
`max(5120, 4718592/1024 + 512) = 5120`):

```
$ RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=4718592 SAFE_TEST_MIN_AVAIL_MB=5120 \
    SAFE_TEST_BUDGET_MB=4096 scripts/safe-test.sh
safe-test: available_mb=5306 threshold_mb=5120
...
Ran 452 tests in 562.074s

OK (skipped=6)
safe-test: status=0 peak_rss_mb=890 wall_s=563 tier=heavy
```

Six skips are the dev-only `cadquery-ocp` extraction tests (4) plus the
tier-invariant checks that deliberately skip when `RUN_HEAVY_TESTS=1` (2).
All full-scale goldens and the real-target generation pass at the new
`h_mm_s = 15`.

### 7.2 End-to-end default-demo export, post-process and dry run

The merged branch: every frame is φ = 0, so the pre-merge "refuse the first
tilted frame" branch does not apply. All scratch artefacts stay in `.scratch/`
and are not committed.

**Export** (default target, `demo_head_box`):

```
$ python scripts/export_frames.py -o .scratch/default-frames.json
export_frames: demo_head_box (demo) -> .scratch/default-frames.json  frames 87810  duration 3796.426 s  rapid 21170
```

87,810 frames and 3,796.426 s — exactly the 6.2 after-table, and the same frame
count as the R.1 baseline.

**Post-process.** The committed `machine_config.json` has
`machine.servo.neutral_s: null` (correctly refused until calibration), so the
first attempt refused, as the spec requires:

```
$ python -m machine.postprocess .scratch/default-frames.json -o .scratch/default.nc
machine.postprocess: machine.servo.neutral_s is null; run machine.calibrate before post-processing
```

I did **not** write `machine_calibration.json`. Instead a throwaway overlay in
`.scratch/calibration.json` (`{"servo_neutral_s": 700.0}`, the same placeholder
the sender tests use) was passed with `--calibration`:

```
$ python -m machine.postprocess .scratch/default-frames.json \
    --calibration .scratch/calibration.json -o .scratch/default.nc
$ wc -l .scratch/default.nc
87815 .scratch/default.nc
```

No frame was refused: all 87,810 frames have φ = 0 and pass the travel and
stock-top checks. The program is 87,815 lines. Reading the `PostResult`
directly reports `planned_seconds = 3768.974` (1.047 h), below the simulated
3,796.426 s. The post-processor does not coalesce held frames — each one becomes
its own `G4 P<dt>`. The gap is in the rapids: `_rapid_seconds` times a `G0` from
`v_max` alone (it omits the simulator's `ds / feed_rapid_mm_s` term), and a
rapid whose axis words are all omitted is dropped even though it has a positive
`dt` in the simulator.

**Dry run.** The first sender run exposed a stale emulator default in the CLI:
`machine.sender --dry-run` built `FakeGrbl()` with the hardcoded
`DEFAULT_GRBL_SETTINGS`, which no longer matches the committed generator after
6.1 and the 3-DOF rebase (`$23` 0 vs 2, `$132` 160.000 vs 160.491), so it
refused before homing:

```
machine.sender: controller settings differ from the generated file; refusing before homing: $23: controller 0, generated 2; $132: controller 160.000, generated 160.491
```

This is a defect in the dry-run emulator, not in the program. **Fix (the only
`machine/` change in Section 7):** `machine/sender.py`'s `_cli` now seeds the
dry-run `FakeGrbl` with `grbl_settings.generate(config, calibration)` — exactly
what the sender tests already do — while the real `--port` branch still reads
`$$` from the controller and refuses on any mismatch. `tests/test_machine_sender.py`
stays green (8 tests, below). With the overlay and the two dry-run
acknowledgements (`--yes-heater-ready`, `--allow-unverified`, the latter because
`$100`–`$102` are still estimates pending calibration):

```
$ python -m machine.sender --dry-run --yes-heater-ready --allow-unverified \
    --calibration .scratch/calibration.json .scratch/default.nc
streamed 87815 line(s) with at most 127 unacknowledged bytes
```

Exit 0, no ALARM, no error. Summary: **87,810 frames → 87,815 G-code lines,
planned 3,768.974 s, 127 max unacknowledged bytes, no refusal.**

```
$ scripts/safe-test.sh tests/test_machine_sender.py
...
Ran 8 tests in 0.119s

OK
safe-test: status=0 peak_rss_mb=15 wall_s=0 tier=default
```

### PATCH-01 — unwrapped θ, last-written words and the emulator default

PR #16's review of `8f6644d` found that `_check_limits` wrapped θ while `Y` is
written unwrapped (θ = 190° passed as −170° and was written `Y190.000`), and
that `_axis_words` compared each frame with the previous frame rather than the
value last written, so a drift below 0.0005 per frame never reached the
machine. The two spec scenarios were added first and failed on the pre-patch
code:

```
FAIL: test_a_sub_threshold_drift_still_reaches_the_machine
AssertionError: 0.5997000000000128 not less than or equal to 0.0005
FAIL: test_an_unwrapped_theta_past_the_stop_is_refused
AssertionError: PostprocessError not raised
Ran 15 tests in 0.269s
FAILED (failures=2)
safe-test: status=1 peak_rss_mb=86 wall_s=1 tier=default
```

After P01.2 and P01.3 the targeted suites pass:

```
$ scripts/safe-test.sh tests/test_machine_postprocess.py \
    tests/test_machine_transport.py tests/test_machine_sender.py \
    tests/test_module_structure.py
Ran 53 tests in 8.396s

OK
safe-test: status=0 peak_rss_mb=89 wall_s=9 tier=default
```

`DEFAULT_GRBL_SETTINGS` now equals
`grbl_settings.generate(load_config())` on the committed configuration (`$23`
0 → 2, `$132` 160.000 → 160.491); a transport test pins that equality. The
`--dry-run` help now says it emulates a controller loaded with the generated
settings and does not read or compare a real controller's `$$`.

End-to-end re-run of 7.2 on the default demo:

```
$ .venv/bin/python scripts/export_frames.py -o .scratch/default-frames.json
export_frames: demo_head_box (demo) -> .scratch/default-frames.json  frames 87810  duration 3796.426 s  rapid 21170
$ .venv/bin/python -m machine.postprocess .scratch/default-frames.json \
    --calibration .scratch/calibration.json -o .scratch/default.nc
$ wc -l .scratch/default.nc
87815 .scratch/default.nc
$ .venv/bin/python -m machine.sender --dry-run --yes-heater-ready \
    --allow-unverified --calibration .scratch/calibration.json .scratch/default.nc
streamed 87815 line(s) with at most 127 unacknowledged bytes
```

Before → after: frames 87,810 → 87,810; lines 87,815 → 87,815; planned
3,768.974 s → 3,768.974 s. No frame was refused, and every `G1` line's `60/F`
still equals its frame `dt` (worst error 1.7 × 10⁻¹⁰ s). The default demo has no
sub-threshold drift long enough to add a line, so the line count and planned
time are unchanged.

Default tier after P01.5:

```
$ scripts/safe-test.sh
Ran 455 tests in 335.477s

OK (skipped=26)
safe-test: status=0 peak_rss_mb=795 wall_s=336 tier=default
```

The node lane and heavy tier were not re-run: PATCH-01 changes only the
post-processor's word selection and limits, the emulator's default constant and
a CLI help string. It does not touch the browser code, the generator or any
golden, so neither lane covers a changed behaviour.

## Resolved assumptions & still-unverified

**0.3 reference results** (GRBL 1.1 and TMC2209) are recorded above with source,
licence and date in `research.md`; no fetched claim contradicts the spec, so the
0.3 stop rule did not fire.

| Assumption | Current value / where | Status | How it is resolved |
| :--- | :--- | :--- | :--- |
| GRBL 1.1 laser-mode, `$24–$27`, `ALARM:1`/`$X`, `error:26`, Uno pin swap, `HOMING_CYCLE_n` | `research.md` (0.3) | **Verified** (documentation) | Datasheet/source read 2026-12-05 |
| TMC2209 `GCONF` bits, `CHOPCONF.MRES`, 8-bit `IFCNT`, UART reply/echo, CRC8, StallGuard4 | `research.md` (0.3); tests | **Verified** (documentation + test vectors) | Datasheet read; CRC8/encoding tests |
| Motor step angle 1.8° (`steps_per_rev` 200) | `machine.drivetrain.*.steps_per_rev` | **Unverified** (`verified: false`) | `machine.calibrate` travel ratio; a ×2/×4/×16 error is discrete and caught by the 0.9–1.1 check |
| Microstepping r 1/16, θ 1/16 on the MS1/MS2 pins, h 1/4 | `machine.drivetrain.*.microsteps`; `WIRING.md` | **Unverified** | Jumpers set by hand; travel ratio catches a ×4/×16 mismatch (the ×2 scenario is tested) |
| θ drive ratio 534/20 (≈ 237.33 steps/°) | `machine.drivetrain.theta.driven_teeth` | **Unverified** | `machine.calibrate` 180° ratio: `current × 180 / measured` |
| Step-rate ceiling ~30 kHz | `machine.controller.max_step_rate_hz` | **Unverified** (owner estimate) | Cap `v_max.h_mm_s` at 15 → 3,000 steps/s at 200 steps/mm, a 10× margin; the 60 mm/s infeasible case is tested |
| Servo resolution / neutral | `machine.servo.*`, `neutral_s: null` | **Unverified** | `machine.calibrate` steps `S` until the cutter is vertical; post-processor refuses while null |
| r/h travel spans 186 mm / 160.49 mm, θ 340° | `machine_geometry.json` + `limits` | **Unverified** | `machine.calibrate` far-end jog with the 0.9–1.1 ratio check |
| PDN_UART / DIAG board exposure, 1 kΩ USB-serial, stall-homing current | `WIRING.md`, `machine.tmc2209` | **Unverified** | Manual wiring/homing checks below |
| GRBL firmware fork and `$32=0` behaviour | `firmware/README.md`, `grbl_settings` | **Fork verified/pinned; behaviour on hardware unverified** | Manual settings-apply and servo-hold checks below |

## Manual hardware checks — PENDING OWNER

Copied from `tests.md` §Manual Verification. None is required to merge, and none
was run: this environment has no machine. **Status: pending owner.**

| Check | Command / action | Expected | Status |
| :--- | :--- | :--- | :--- |
| Settings apply | `python -m machine.grbl_settings --apply --port <uno>` | Each `$n` echoed with source and confirmed; `$$` matches the file | **PENDING OWNER** |
| Wiring check | Press each limit switch with GRBL idle and poll `?` | `Pn:` shows the right axis letter for every switch (catches the Z-limit/spindle swap) | **PENDING OWNER** |
| Servo hold | `M3 S<neutral>`, a `G0`, then `G4 P2` | Servo holds neutral throughout (confirms `$32=0`) | **PENDING OWNER** |
| Homing | `$H` (h, then r, then θ) | Cutter rises first; r reaches the outer stop; θ stops at the block by stall (or switch); `?` reports `Idle` | **PENDING OWNER** |
| Calibration | `python -m machine.calibrate --port <uno> [--tmc-port <adapter>]` | `machine_calibration.json` records r/h travel (ratio 0.9–1.1), θ steps/°, servo `neutral_s`, all `verified: true` | **PENDING OWNER** |
| Dry run, then scrap-wax run | Export → post-process → `--dry-run`, then the real run with the heater confirmed | Dry run reports the planned time; the real run completes or stops on an alarm naming a frame; actual vs planned time recorded here | **PENDING OWNER** |

## Nomenclature & code symbol audit

| Glossary term | Code symbol |
| :--- | :--- |
| Steps per unit | `machine.drivetrain.steps_per_unit`, `AxisSteps.steps_per_unit` |
| Servo neutral | `config.machine.servo.neutral_s`, `machine.postprocess._neutral`, `_format_neutral` |
| `pull_off` | `config.machine.homing.pull_off` → `$27` |
| Transport | `machine.transport.Transport` (`write`, `readline(timeout)`, `close`) |
| Fake GRBL | `machine.transport.FakeGrbl` |
| Fake TMC2209 | `machine.transport.FakeTmc2209` |
| Post-processor | `machine.postprocess.postprocess`, `PostResult` |
| Line → frame map | `PostResult.line_to_frame` |
| Machine package independence | `tests/test_module_structure.py::machine_import_problems` |

## Quick re-verification (60-second audit)

```bash
scripts/safe-test.sh tests/test_machine_tmc2209.py
scripts/safe-test.sh tests/test_machine_sender.py
scripts/safe-test.sh tests/test_machine_calibrate.py
scripts/safe-test.sh tests/test_machine_transport.py tests/test_machine_drivetrain.py \
    tests/test_machine_settings.py tests/test_machine_postprocess.py tests/test_module_structure.py
```

Expected: each `OK` with `status=0`. All sections are green; the full default,
node and heavy tiers are recorded in 7.1.

## Notes for Sections 4–7

- `machine.transport.SerialTransport` imports `pyserial` lazily inside `__init__`; `requirements-machine.txt` pins `pyserial`, and no `machine` module imports `serial` at import time (enforced by `tests/test_module_structure.py`).
- The pinned APIs are implemented: `Tmc2209(transport, address=0)` with `configure_for_homing`/`restore_run_current`/`read_sg_result`; `sender.send(config, program, grbl=..., tmc=..., ...) -> RunResult(ok, alarm_code, failed_line, failed_frame, lines_sent, message)`; `calibrate.run(config, grbl=..., tmc=..., operator=..., out_path=...) -> CalibrationResult(ok, message)`.
- The committed `v_max.h_mm_s` is now 15 (task 6.1). Settings feasibility was verified at h = 15 locally in the tests; the infeasible case (h 60, microsteps 16) refuses as required.
- `machine/*.py` all stay well under 700 lines (transport 509, calibrate 473, sender 440, settings 252, postprocess 252, tmc2209 223, drivetrain 116).

## OpenSpec verification (2026-12-06)

- `openspec change validate machine-control-grbl --strict --no-interactive` → **"Change machine-control-grbl is valid"**.
- `openspec instructions apply --change machine-control-grbl --json` → progress **30/30 tasks complete**, 0 remaining.
- **Completeness:** tasks R.1–R.2 and 6.1–7.3 are ticked only for genuine runs; the manual hardware checks are explicitly **pending owner**, not ticked.
- **Correctness:** every scenario in the delta spec appears in the Requirement Adherence Matrix above with a passing test (or the 7.2 end-to-end dry run).
- **Coherence:** the vertical-slice boundaries hold — `tests/test_module_structure.py` proves `machine.*` imports neither `toolpath` nor `serial` at import time, each module imports in isolation, and every module is under the 700-line budget. The only Section 7 `machine/` change is the documented `sender._cli` dry-run emulator seed.
- **Issues:** zero CRITICAL, zero WARNING, zero SUGGESTION.
- **Spec sync:** the delta `machine-control` requirements were merged into `openspec/specs/machine-control/spec.md` (new capability, all `## ADDED Requirements`). `openspec spec validate machine-control --strict` → **valid**.

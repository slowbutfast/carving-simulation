## 0. Preconditions and reference checks

- [x] 0.1 Check the state of `fixed-wrist-3dof`. If it has merged, rebase onto `main` first. If it is still parked (`feat/fixed-wrist-3dof` @ `c00d22c`, task 3.7 stop rule), proceed on today's `main`: sections 1–5 don't depend on it (architecture decision 16). Record which case applied in verification.md.
- [x] 0.2 Record the baseline in verification.md: frame count and simulated duration of the current default demo and of each golden target with `v_max.h_mm_s` = 60 (`tests/_phase_probe.py`), for the before/after comparison in 6.2.
- [x] 0.3 Fetch and record in research.md (source, licence, date), moving each item from "Unverified assumptions" to "Verified facts" or "Superseded claims":
  - **GRBL 1.1:** laser-mode PWM behaviour on `G0`/`G4`/idle; `$24–$27` are global; `ALARM:1` needs a reset before `$X`; `error:26`; the Uno Z-limit/spindle pin swap with variable spindle; `HOMING_CYCLE_n` in `config.h`.
  - **TMC2209 datasheet:** `GCONF` bit positions (`pdn_disable` bit 6, `mstep_reg_select` bit 7, `en_SpreadCycle` bit 2); `CHOPCONF.MRES` reset value; `IFCNT` width; the UART read-reply format and echo; the CRC8 algorithm; the StallGuard4 DIAG condition.

  If any contradicts the spec, stop and report before section 1.

## 1. Test Scaffolding (TDD)

- [x] 1.1 Write `machine/transport.py`'s test doubles and their tests in `tests/test_machine_transport.py`:
  - **`FakeGrbl`:** the banner; `$$` answered in the alarm state; `$H`; `$J=`; `$X` rejected after `ALARM:1` until `0x18`; `G10`; injected `error:`/`ALARM:` at a line; a far-end alarm position per axis; an RX-byte accounting assertion; a log of every byte received.
  - **`FakeTmc2209`:** register file; an 8-bit `IFCNT` with a settable start value; droppable writes; optional echo.
- [x] 1.2 Write failing tests in `tests/test_machine_drivetrain.py` for "Machine configuration block with provenance" (including shared homing scalars, and `controller.note` instead of a key in `v_max`) and "Drivetrain-derived steps per unit".
- [x] 1.3 Write failing tests in `tests/test_machine_settings.py` for "Generated GRBL settings with step-rate feasibility" (including `$32=0` and `$24–$27` from the shared scalars).
- [x] 1.4 Write failing tests in `tests/test_machine_postprocess.py` for "G93 joint-space post-processor".
  - Build the input in the test: synthetic φ = 0 joints (rings, a descent, rapids, a held frame) through `kinematics.build_trajectory`, at least 2,000 frames. The golden fixtures hold digests, not frames.
  - Cover the approach, the dwell, the columnar-input refusal, the below-stock first frame, and φ ≠ 0.
- [x] 1.5 Write failing tests in `tests/test_machine_tmc2209.py` for "TMC2209 UART stall-homing configuration": the CRC8 vector derived by hand in the test from the datasheet algorithm; `GCONF` bits; no `CHOPCONF` write; echo; `IFCNT` wrap; lost write.
- [x] 1.6 Write failing tests in `tests/test_machine_sender.py` for every "Streaming sender…" scenario. Assert from the `FakeGrbl` byte log that no `$H` and no TMC write happen before the `$$` and unverified checks pass.
- [x] 1.7 Write failing tests in `tests/test_machine_calibrate.py` for "Measured calibration" (reset recovery, 180° θ move, travel-ratio refusal) and "Firmware and wiring record" (three homing cycles named).
- [x] 1.8 Add `machine` to the scanned packages in `tests/test_module_structure.py`, with the no-`serial`-at-import and no-`toolpath`-import checks ("Machine package structure").

## 2. Config and drivetrain

- [x] 2.1 Add the `machine` block to `machine_config.json` with its validation in `machine_config.py`:
  - controller, with `note`
  - drivetrain, with `accel`
  - shared homing scalars plus per-axis `method`/`direction`
  - tmc2209
  - servo

  Use the values and `verified`/`source` exactly as the spec's defaults. Update the presets and `legacy_cylinder_config()` fixtures that need it.
- [x] 2.2 Implement `machine/drivetrain.py` (steps per unit, calibration overlay, provenance).

## 3. Settings, post-processor and frame export

- [x] 3.1 Implement `machine/grbl_settings.py`: a pure generator, the feasibility gate, a file writer, and an `--apply` CLI that echoes and confirms each line over a transport.
- [x] 3.2 Implement `machine/postprocess.py`: approach, G93 lines, `G0` for rapids, `G4` for held frames, unit conversion, omitted unchanged words, refusals, the line → frame map. CLI: `python -m machine.postprocess <frames.json> -o <file.nc>`, refusing `/result` payloads.
- [x] 3.3 Add `scripts/export_frames.py`: generate a preset or config target and write its float64 frames as JSON (`t, r, theta, h, phi, z_s, is_rapid, stage`).

## 4. Driver and sender

- [x] 4.1 Implement `machine/tmc2209.py`: datagrams, CRC8, echo handling, register constants, `configure_for_homing` (`GCONF` with `mstep_reg_select = 0`), `restore_run_current`, `read_sg_result`, and wrap-aware `IFCNT` verification.
- [x] 4.2 Implement `machine/transport.py` `SerialTransport` with a lazy `import serial`. Add `requirements-machine.txt` (`pyserial`).
- [x] 4.3 Implement `machine/sender.py` in the spec's order: checks before any motion, TMC, `$H`, `G10 L20` with the pull-off signs, heater gate, character counting, safe stop, `--dry-run`.

## 5. Calibration and firmware record

- [x] 5.1 Implement `machine/calibrate.py` travel measurement:
  - far-end jog in bounded increments
  - `0x18` → banner → `$H` recovery
  - the 0.9–1.1 travel-ratio check against the configured span
  - abort on unexpected alarms
- [x] 5.2 Add the stall-threshold step: log `SG_RESULT`, raise `SGTHRS` stepwise from the conservative default, and record the chosen value.
- [x] 5.3 Add the θ ratio step (180° from the home stop, refused until θ travel is measured) and the servo neutral step. Make the operator prompts injectable for tests. Write `machine_calibration.json` only on full success.
- [x] 5.4 Write `machine/firmware/README.md`:
  - the fork URL and pinned commit
  - our `config.h` changes: variable spindle for the servo, `HOMING_CYCLE_0 = Z`, `HOMING_CYCLE_1 = X`, `HOMING_CYCLE_2 = Y`, homing directions
  - build and flash steps
  - `$32=0` and why

  Write `machine/firmware/WIRING.md` with every item in the spec, including the Uno Z-limit/spindle pin swap and the microstepping jumpers (r 1/16, θ 1/16 on the pins, h 1/4).

  Pick the fork by checking its licence (GPLv3), last activity and Uno support. Record the date and the rejected candidates in research.md.

## 6. Speed cap and goldens

- [x] 6.1 Set `v_max.h_mm_s` to 15 (the rationale lives in `machine.controller.note`, not in `v_max`).
- [x] 6.2 Re-capture every golden on the branch with `scripts/extract_golden.py after --change machine-control-grbl --reason "v_max.h_mm_s 60→15 (step-rate ceiling)"` after sections 1–5 pass. Record the before/after frame count and simulated duration against 0.2.

## 7. Verification & Empirical Audit

- [x] 7.1 Run `scripts/safe-test.sh` (default tier, `peak_rss_mb ≤ 1536`, `wall_s ≤ 600`), `scripts/safe-test.sh --node`, and the heavy tier once.
- [x] 7.2 Export the default demo with `scripts/export_frames.py` and post-process it.
  - If `fixed-wrist-3dof` has merged: dry-run it through `machine.sender --dry-run` and record the planned time and line count.
  - If not: record the expected refusal on the first tilted frame (index and stage).
- [x] 7.3 Populate verification.md:
  - the Requirement Adherence Matrix
  - the 0.3 reference results
  - the assumptions resolved and still unverified (step angle, microstepping, θ ratio, step-rate ceiling, servo resolution)
  - verbatim execution logs
  - the tests.md manual hardware checks, marked **pending owner**

## R. Resume after fixed-wrist-3dof merged (2026-12-06)

`fixed-wrist-3dof` merged as PR #15 (`e1fbaf0`). Sections 0–5 were rebased onto it (`8e9d4f8`). The only fallout was `test_v_max_gains_no_keys`, which still expected the removed `v_max.phi_deg_s` (fixed in `44aa5b1`). After the fix, the machine, config and module-structure suites (97 tests) pass. Tasks 0.1 and 0.2 recorded the pre-merge `main`, so they are re-done here before section 6.

- [x] R.1 Re-record 0.1 (the "merged" case: rebased onto `e1fbaf0`) and the 0.2 baseline on this tree, with `v_max.h_mm_s` = 60 for all four golden targets (`base_head`, `head_2`, `short_stock`, `demo_head_box`; `demo_head_box` is the default demo). Keep the old 0.2 table, marked superseded. The new table is the "before" for 6.2
- [x] R.2 Add a `demo_head_box` target to `scripts/export_frames.py`, built exactly as `tests/_phase_probe.py` builds it, and make it the default `--target`. Add a test that the exported frames all have φ = 0 and match the probe's frame count

## Patch 01: Post-processor θ travel check and sub-threshold word drift

- [ ] P01.1 Write failing tests in `tests/test_machine_postprocess.py` for the two new spec scenarios: "An unwrapped theta past the stop is refused" (θ = 190°) and "A sub-threshold drift still reaches the machine" (2,000 frames, +0.0003 mm `h` each). Run them and record the failures
- [ ] P01.2 `machine/postprocess.py`: check θ unwrapped in degrees in `_check_limits`, and compare axis words against the last written `X/Y/Z` (seeded by the two approach lines) instead of the previous frame. Rapids and `G1`s both update the last written value; dropped rapids and `G4` dwells don't
- [ ] P01.3 `machine/transport.py`: bring `DEFAULT_GRBL_SETTINGS` up to date with `grbl_settings.generate(load_config())`, and add a test in `tests/test_machine_transport.py` that pins the two equal, so the default can't drift again. Don't change the `FakeGrbl()` signature; 13 tests use the default. `machine/sender.py`: the `--dry-run` help says it emulates a controller loaded with the generated settings and does not compare against a real `$$`
- [ ] P01.4 Re-run the machine suites; re-run 7.2's post-process + dry run on the default demo (frame count, line count, planned time); fix the 7.2 explanation of planned vs simulated time
- [ ] P01.5 Run the default tier; update verification.md; mark PATCH-01 resolved; push to `exec/machine-control-grbl` (PR #16)

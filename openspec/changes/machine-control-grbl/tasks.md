## 0. Preconditions

- [ ] 0.1 Confirm `fixed-wrist-3dof` is merged to `main`; rebase this branch onto it. If it is not merged, stop: this change consumes its φ = 0 frame format and its four goldens.
- [ ] 0.2 Record the baseline in verification.md: default demo frame count and simulated duration with `v_max.h_mm_s` = 60 (`tests/_phase_probe.py`), for the before/after comparison in 6.2.

## 1. Test Scaffolding (TDD)

- [ ] 1.1 Write `machine/transport.py`'s test doubles first (`FakeGrbl`: banner, `$$`, `$H`, `$J=`, `$X`, `G10`, injected `error:`/`ALARM:` at a line, per-axis far-end alarm position, RX-byte accounting assertion; `FakeTmc2209`: register file, `IFCNT`, droppable writes) and their own unit tests
- [ ] 1.2 Write failing tests in `tests/test_machine_drivetrain.py` for "Machine configuration block with provenance" and "Drivetrain-derived steps per unit"
- [ ] 1.3 Write failing tests in `tests/test_machine_settings.py` for "Generated GRBL settings with step-rate feasibility"
- [ ] 1.4 Write failing tests in `tests/test_machine_postprocess.py` for "G93 joint-space post-processor" (use the `short_stock` golden as input)
- [ ] 1.5 Write failing tests in `tests/test_machine_tmc2209.py` for "TMC2209 UART stall-homing configuration"; derive the CRC8 test vector by hand from the datasheet algorithm in the test, not from the implementation
- [ ] 1.6 Write failing tests in `tests/test_machine_sender.py` for every "Streaming sender…" scenario
- [ ] 1.7 Write failing tests in `tests/test_machine_calibrate.py` for "Measured calibration" and "Firmware and wiring record"
- [ ] 1.8 Add `machine` to the scanned packages in `tests/test_module_structure.py` and add the no-`serial`-at-import and no-`toolpath`-import checks ("Machine package structure")

## 2. Config and drivetrain

- [ ] 2.1 Add the `machine` block to `machine_config.json` (controller, drivetrain with `accel`, homing, tmc2209, servo; values and `verified`/`source` exactly as the spec's defaults) and its validation in `machine_config.py`; update presets and `legacy_cylinder_config()` fixtures that need it
- [ ] 2.2 Set `v_max.h_mm_s` to 15 with a note naming the step-rate ceiling
- [ ] 2.3 Implement `machine/drivetrain.py` (steps per unit, calibration overlay, provenance)

## 3. Settings and post-processor

- [ ] 3.1 Implement `machine/grbl_settings.py` (pure generator, feasibility gate, file writer, `--apply` CLI that echoes and confirms each line over a transport)
- [ ] 3.2 Implement `machine/postprocess.py` (G93 lines, `G0` for rapids, unit conversion, omitted unchanged words, refusals, line → frame map, `python -m machine.postprocess <result.json> -o <file.nc>` CLI)

## 4. Driver and sender

- [ ] 4.1 Implement `machine/tmc2209.py` (datagrams, CRC8, register constants, `configure_for_homing`, `restore_run_current`, `read_sg_result`, `IFCNT` verification)
- [ ] 4.2 Implement `machine/transport.py` `SerialTransport` with a lazy `import serial`; add `requirements-machine.txt` (`pyserial`)
- [ ] 4.3 Implement `machine/sender.py` in the spec's order, with character counting, the safe stop, the unverified gate, the heater gate, `--dry-run`

## 5. Calibration and firmware record

- [ ] 5.1 Implement `machine/calibrate.py` travel measurement (far-end jog, bounded increments, `$X` and re-home, abort on unexpected alarms)
- [ ] 5.2 Add the stall-threshold step: log `SG_RESULT`, raise `SGTHRS` stepwise from the conservative default, record the chosen value
- [ ] 5.3 Add θ ratio and servo neutral steps (operator prompts injectable for tests); write `machine_calibration.json` only on full success
- [ ] 5.4 Write `machine/firmware/README.md` (fork URL and pinned commit, our `config.h` changes: variable spindle for the servo, homing cycle Z first then X and Y, directions; build and flash steps) and `machine/firmware/WIRING.md` (all items in the spec, including the Uno Z-limit/spindle pin swap and the microstepping jumpers r 1/16, θ 1/16 or UART, h 1/4). Pick the fork by checking its licence (GPLv3), last activity and Uno support; record the date and rejected candidates in research.md

## 6. Goldens

- [ ] 6.1 Re-capture all goldens with `scripts/extract_golden.py after --change machine-control-grbl --reason "v_max.h_mm_s 60→15 (step-rate ceiling)"` after sections 1–5 pass
- [ ] 6.2 Record the before/after frame count and simulated duration against 0.2

## 7. Verification & Empirical Audit

- [ ] 7.1 Run `scripts/safe-test.sh` (default tier, `peak_rss_mb ≤ 1536`, `wall_s ≤ 600`), `scripts/safe-test.sh --node`, and the heavy tier once
- [ ] 7.2 Dry-run the default demo through `machine.sender --dry-run` and record planned time and line count
- [ ] 7.3 Populate verification.md with the Requirement Adherence Matrix, resolved and still-unverified assumptions (step angle, microstepping, θ ratio, step-rate ceiling, servo resolution), verbatim execution logs, and mark the tests.md manual hardware checks **pending owner**

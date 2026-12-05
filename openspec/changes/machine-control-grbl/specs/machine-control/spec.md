## ADDED Requirements

### Requirement: Machine configuration block with provenance
`machine_config.json` SHALL carry a `machine` block, validated by `machine_config.validate_config`:
- `controller`: `firmware` (`"grbl-1.1-servo"`), `baud` (115200), `max_step_rate_hz` (30000), `rx_buffer_bytes` (128).
- `drivetrain.r`, `drivetrain.theta`, `drivetrain.h`, each with `steps_per_rev` (200), `microsteps`, and either `belt_pitch_mm` + `pulley_teeth` (r: 2, 20; θ: 2, 20, plus `driven_teeth` ≈ 534) or `lead_mm` (h: 4), plus `accel` (mm/s² or °/s²; r 200, θ 90, h 50). Every drivetrain value SHALL carry a `verified` boolean and a `source` string. The defaults are microsteps r 16, θ 16, h 4, all `verified: false` except `h.lead_mm` (owner-confirmed T8x4).
- `homing.r` and `homing.h`: `method: "switch"`, `direction` (`"max"` for r, toward the outer rail stop; `"max"` for h, toward `Z_Home_Switch` at the top). `homing.theta`: `method: "stall"` (or `"switch"`), `direction: "min"`. All three carry `seek_rate`, `feed_rate` and `pull_off`.
- `tmc2209`: `uart_port` (null until configured), `address` (0), `homing_irun` (0–31), `run_irun`, `sgthrs` (0–255), `tcoolthrs`; all `verified: false`.
- `servo`: `model: "MG90D-270"`, `range_deg: 270`, `pulse_min_us: 500`, `pulse_max_us: 2500`, `s_max: 1000`, `neutral_s` (null until calibrated).

Validation SHALL reject a non-positive drivetrain number, an unknown homing method or direction, `homing.theta.method: "stall"` without a `tmc2209` block, and out-of-range TMC values. Each error SHALL name the key path.

#### Scenario: The committed machine block validates and is marked unverified
- **WHEN** the committed `machine_config.json` is loaded
- **THEN** it validates, and every drivetrain value except `h.lead_mm` reports `verified: false` with a non-empty `source`

#### Scenario: Stall homing without a driver block is rejected
- **WHEN** a config sets `homing.theta.method: "stall"` and omits `tmc2209`
- **THEN** validation fails naming `machine.tmc2209`

### Requirement: Drivetrain-derived steps per unit
`machine/drivetrain.py` SHALL compute steps per unit from the drivetrain:
- belt axis: `steps_per_rev × microsteps ÷ (belt_pitch_mm × pulley_teeth)` steps/mm (r)
- belt axis with a driven drum: `steps_per_rev × microsteps × (driven_teeth ÷ pulley_teeth) ÷ 360` steps/degree (θ)
- leadscrew axis: `steps_per_rev × microsteps ÷ lead_mm` steps/mm (h)

A value in `machine_calibration.json` (see "Measured calibration") SHALL override the derived value for that axis. The result SHALL report which source won and whether it is verified.

#### Scenario: Default drivetrain numbers
- **WHEN** steps per unit are computed from the committed defaults with no calibration file
- **THEN** r is 80.0 steps/mm, h is 200.0 steps/mm, θ is `200 × 16 × (534 / 20) / 360` ≈ 237.33 steps/degree, and all three report `verified: false`

#### Scenario: Calibration overrides the estimate
- **WHEN** `machine_calibration.json` records θ at 241.10 steps/degree with `verified: true`
- **THEN** θ is 241.10 steps/degree and reports the calibration as its source

### Requirement: Generated GRBL settings with step-rate feasibility
`machine/grbl_settings.py` SHALL generate the GRBL `$` settings from the configuration:
- `$100–$102` from "Drivetrain-derived steps per unit"
- `$110–$112` from `v_max` converted to mm/min and degrees/min
- `$120–$122` from `machine.drivetrain.<axis>.accel`
- `$130–$132` as the travel span (from `machine_calibration.json`, else `machine_geometry.json` for r and h, else `limits.theta_limits_deg` for θ)
- `$5=0` (normally-open, internal pull-ups), `$20=1`, `$21=1`, `$22=1`
- `$23` from the homing directions; `$24/$25/$27` from the homing block
- `$32=1` (laser mode, so `S` changes stay synchronised with motion for the servo)

Output SHALL be a text file with one `$n=value` per line, and each line SHALL be followed by a comment naming its source and `verified` state. Generation SHALL fail, naming the axis, the required step rate and the ceiling, when `v_max_axis × steps_per_unit > controller.max_step_rate_hz`. The committed `v_max.h_mm_s` SHALL be 15.

#### Scenario: Committed settings are feasible
- **WHEN** settings are generated from the committed configuration
- **THEN** generation succeeds, `$102=200.000`, `$112=900.000`, `$5=0`, `$32=1`, and every line carries a source comment

#### Scenario: Infeasible speed is refused
- **WHEN** `v_max.h_mm_s` is 60 with `microsteps` 16 on h (800 steps/mm → 48,000 steps/s)
- **THEN** generation fails naming `h`, 48000 and 30000

### Requirement: G93 joint-space post-processor
`machine/postprocess.py` SHALL convert a trajectory's frames into a G-code program:
- The preamble is `G21 G90 G93 G54`, `M3 S<servo.neutral_s>`, then a `G4` dwell of the servo settle time.
- Every consecutive frame pair becomes one line: `G0` when the destination frame is rapid, else `G1` with `F = 60 / dt` (inverse minutes), where `dt` is the frames' time difference.
- Axis words are `X = r` (mm), `Y = θ` in degrees, and `Z = h` (mm), with 3 decimals. Axis words that did not change by ≥ 0.0005 are omitted.
- The program ends with `M5`, `G94`, `M2`.

The post-processor SHALL refuse, without writing anything, when any of these hold:
- any frame has `|φ| > 1e-9`, naming the frame (until the `nostril-tilt` change)
- any joint lies outside the soft-limit travel
- `servo.neutral_s` is null
- a `G1` segment has `dt ≤ 0`

It SHALL also return a line → source-frame index map.

#### Scenario: Segment durations match the simulator
- **WHEN** the `short_stock` golden trajectory is post-processed
- **THEN** for every `G1` line, `60 / F` equals the frames' `dt` within 1e-6 s, and the sum over all lines of `60 / F` plus the computed `G0` durations equals the trajectory's cutting time within 0.1 %

#### Scenario: Joint units are converted
- **WHEN** a frame has `theta = π/2` rad
- **THEN** its line carries `Y90.000`

#### Scenario: Tilted frames are refused
- **WHEN** a trajectory contains a frame with `phi = 0.1`
- **THEN** post-processing fails naming that frame index, and no file is written

### Requirement: TMC2209 UART stall-homing configuration
`machine/tmc2209.py` SHALL implement the TMC2209 single-wire UART datagrams:
- write: sync `0x05`, address, register | `0x80`, 4 data bytes MSB-first, CRC8
- read request: sync, address, register, CRC8
- CRC8 with polynomial `0x07`, processing each byte LSB-first, as specified in the TMC2209 datasheet

It SHALL provide `configure_for_homing(cfg)` and `restore_run_current(cfg)`:
- `configure_for_homing` writes `GCONF` with StealthChop enabled and UART control of current, `IHOLD_IRUN` with `homing_irun`, `TCOOLTHRS`, and `SGTHRS`.
- `restore_run_current` writes `IHOLD_IRUN` with `run_irun`.

It SHALL also provide `read_sg_result()`, and verify every write by reading back `IFCNT` (the write counter), raising an error naming the register on a mismatch. The transport SHALL be injectable, so tests run without hardware.

#### Scenario: Datagram encoding matches the datasheet
- **WHEN** a write of `0x00000014` to `SGTHRS` (`0x40`) at address 0 is encoded
- **THEN** the 8 bytes are `05 00 C0 00 00 00 14 <crc>`, and `<crc>` equals the datasheet CRC8 of the first 7 bytes, checked against a datasheet-derived test vector

#### Scenario: A lost write is detected
- **WHEN** the fake driver ignores one write, so `IFCNT` does not advance
- **THEN** `configure_for_homing` raises naming the register that was not written

### Requirement: Streaming sender with homing, settings check and safe stop
`machine/sender.py` SHALL run a program on GRBL through an injectable transport, in this order:
1. Open the port and wait for the `Grbl 1.1` banner.
2. For `homing.theta.method: "stall"`, configure the TMC2209 for homing.
3. Send `$H` and wait for `ok`.
4. For stall homing, restore the run current.
5. Read `$$` and compare it with the generated settings. Refuse on any mismatch, naming every differing `$n` and both values.
6. Set `G10 L20 P1` with the home pose's joint values (r, θ in degrees, h, each net of `pull_off`), so `G54` work coordinates equal joint values.
7. Require an explicit operator confirmation that the heater is at temperature. `--yes-heater-ready` is the non-interactive equivalent.
8. Refuse to stream while any `$100–$102` value is unverified, unless `--allow-unverified` is given.
9. Stream the program with GRBL character counting, keeping ≤ `rx_buffer_bytes − 1` unacknowledged bytes.

On any `error:` or `ALARM:` response, the sender SHALL stop sending, issue a feed hold (`!`) followed by a soft reset (`0x18`), and exit non-zero. Its report SHALL give the GRBL code, the offending line, and the source frame index from the post-processor's map. `--dry-run` SHALL use a fake GRBL that emulates the banner, `ok`/`error:`/`ALARM:`, `$$` and the 128-byte buffer.

#### Scenario: A dry run streams a golden program
- **WHEN** the `short_stock` program is sent with `--dry-run`
- **THEN** every line is acknowledged, the fake never holds more than 127 unacknowledged bytes, and the sender exits 0

#### Scenario: An alarm stops the run and names the frame
- **WHEN** the fake GRBL answers line 500 with `ALARM:1` (hard limit)
- **THEN** the sender sends no further program lines, sends `!` then `0x18`, exits non-zero, and reports `ALARM:1`, line 500 and its source frame index

#### Scenario: A settings mismatch refuses to run
- **WHEN** the fake GRBL reports `$102=800.000` while the generated settings say `200.000`
- **THEN** the sender refuses before homing completes its run phase, names `$102` with both values, and sends no program lines

#### Scenario: Unverified steps per unit refuse to stream
- **WHEN** any of `$100–$102` comes from an estimate (`verified: false`) and `--allow-unverified` is not given
- **THEN** the sender refuses before streaming, naming each unverified axis; calibration (which never streams programs) is unaffected

#### Scenario: No heater confirmation, no motion
- **WHEN** the sender runs non-interactively without `--yes-heater-ready`
- **THEN** it exits non-zero after homing and before streaming any program line

### Requirement: Measured calibration
`machine/calibrate.py` SHALL, through the same transport:
- **Travel (r, h, θ):** home each axis, then jog toward the far end in bounded `$J=` increments until the far switch (or stall) raises an alarm, and record the travel span. It then unlocks (`$X`) and re-homes.
- **θ ratio:** command a 360° move between two operator-marked positions and record the operator's measured angle, from which it computes steps/degree.
- **Servo neutral:** step `S` until the operator confirms the cutter is vertical.

Results SHALL be written to `machine_calibration.json`, each with `verified: true`, the date, and the method. `grbl_settings.py` and `postprocess.py` SHALL prefer these values. The jog increments SHALL never exceed the configured travel plus 5 mm per step, and calibration SHALL abort on any alarm other than the expected far-end limit.

#### Scenario: Travel is measured against a simulated machine
- **WHEN** calibration runs against a fake GRBL whose r axis alarms 182.4 mm from home
- **THEN** `machine_calibration.json` records r travel 182.4 mm within one jog increment, with `verified: true` and the method `far-end jog`

#### Scenario: An unexpected alarm aborts calibration
- **WHEN** the fake GRBL raises `ALARM:3` (reset while in motion) during the θ ratio step
- **THEN** calibration aborts without writing `machine_calibration.json`

### Requirement: Firmware and wiring record
`machine/firmware/` SHALL record:
- the GRBL servo fork's repository URL and pinned commit
- our `config.h` changes (variable spindle for the servo PWM, homing cycle order, homing direction)
- the build and flash steps
- `WIRING.md`

`WIRING.md` SHALL name:
- every limit input and its two switches, by CAD part (`Switch_SS-5GL:1/:2` on r; `Z_Home_Switch` and `Switch_SS-5GL:3` on h), wired normally-open in parallel, with a ~0.1 µF capacitor
- the TMC2209 DIAG jumper to the θ limit input
- the USB-to-serial connection to PDN_UART through 1 kΩ
- the servo on the spindle PWM pin, with the Uno Z-limit/spindle pin swap called out
- the microstepping jumper settings per axis

No firmware source SHALL be vendored into this repository.

#### Scenario: Wiring covers every switch and driver signal
- **WHEN** `WIRING.md` is checked by the test
- **THEN** it names all four CAD switch parts, `DIAG`, `PDN_UART`, the 1 kΩ resistor, the spindle PWM pin, and a microstepping setting for each of r, θ and h

### Requirement: Machine package structure
The `machine` package SHALL be covered by the repository structure guard:
- each `machine.*` module imports in isolation in a fresh `python -I`
- each module stays within the 700-line source budget
- importing any module SHALL NOT import `serial`; only the real transport imports `pyserial`, lazily

#### Scenario: The default test tier runs without pyserial
- **WHEN** the default test tier runs in an environment without `pyserial`
- **THEN** every `machine` test passes, using the fake transport

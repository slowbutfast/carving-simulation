# machine-control Specification

## Purpose
Define the host-side machine-control slice for the thermal CNC wax carver: a validated machine configuration with provenance, drivetrain-derived steps per unit, GRBL settings with a step-rate feasibility gate, the G93 joint-space post-processor, TMC2209 UART stall-homing, the streaming sender with homing/settings check/safe stop, measured calibration, and the firmware and wiring record.

## Requirements

### Requirement: Machine configuration block with provenance
`machine_config.json` SHALL carry a `machine` block, validated by `machine_config.validate_config`:
- `controller`: `firmware` (`"carver-r4-grbl"`), `baud` (115200), `max_step_rate_hz` (30000), `rx_buffer_bytes` (128).
- `drivetrain.r`, `drivetrain.theta`, `drivetrain.h`, each with `steps_per_rev` (200), `microsteps`, and either `belt_pitch_mm` + `pulley_teeth` (r: 2, 20; θ: 2, 20, plus `driven_teeth` ≈ 534) or `lead_mm` (h: 4), plus `accel` (mm/s² or °/s²; r 200, θ 90, h 50). Every drivetrain value SHALL carry a `verified` boolean and a `source` string. The defaults are microsteps r 8, θ 8, h 8 (3× TMC2209 standalone, no MS jumpers), all `verified: false` except `h.lead_mm` (owner-confirmed T8x4).
- `homing`: shared scalars `seek_rate` (`$25`), `feed_rate` (`$24`), `pull_off` (`$27`) and `debounce_ms` (`$26`). GRBL 1.1 has one of each for all axes, so `pull_off` is applied in mm on r and h and in degrees on θ. Per axis, `homing.r`, `homing.h` and `homing.theta` carry only:
  - `method`: `"switch"` for r and h; `"stall"` (default) or `"switch"` for θ
  - `direction`: `"max"` for r (outer rail stop), `"max"` for h (`Z_Home_Switch`, top), `"min"` for θ (the stop block)
- `tmc2209`: `uart_port` (null until configured), `address` (0), `homing_irun` (0–31), `run_irun`, `sgthrs` (0–255), `tcoolthrs`; all `verified: false`.
- `controller.note`: the step-rate rationale for `v_max.h_mm_s` (no keys are added inside `v_max`).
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
- **THEN** r is 40.0 steps/mm, h is 400.0 steps/mm, θ is `200 × 8 × (534 / 20) / 360` ≈ 118.67 steps/degree, and all three report `verified: false`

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
- `$23` from the per-axis homing directions; `$24/$25/$26/$27` from the shared homing scalars
- `$32=0` (spindle mode). Laser mode (`$32=1`) forces the PWM to zero during `G0`, `G4` and idle, which would drop the servo signal on every rapid and keep it from ever reaching neutral in the preamble's dwell.

Output SHALL be a text file with one `$n=value` per line, and each line SHALL be followed by a comment naming its source and `verified` state. Generation SHALL fail, naming the axis, the required step rate and the ceiling, when `v_max_axis × steps_per_unit > controller.max_step_rate_hz`. The committed `v_max.h_mm_s` SHALL be 15.

#### Scenario: Committed settings are feasible
- **WHEN** settings are generated from the committed configuration
- **THEN** generation succeeds, `$102=400.000`, `$112=900.000`, `$5=0`, `$32=0`, and every line carries a source comment

#### Scenario: Infeasible speed is refused
- **WHEN** `v_max.h_mm_s` is 60 with `microsteps` 16 on h (800 steps/mm → 48,000 steps/s)
- **THEN** generation fails naming `h`, 48000 and 30000

### Requirement: G93 joint-space post-processor
`machine/postprocess.py` SHALL convert a trajectory's frames into a G-code program:
- The input is a list of float64 frame dicts (`t`, `r`, `theta`, `h`, `phi`, `z_s`, `is_rapid`, `stage`), as `kinematics.build_trajectory` returns them. The CLI reads a frames JSON written by `scripts/export_frames.py`. It SHALL refuse the server's columnar `/result` payload, naming the reason: float32 `t` loses per-frame `dt` precision.
- The preamble is `G21 G90 G93 G54`, `M3 S<servo.neutral_s>`, then a `G4` dwell of the servo settle time.
- **Approach.** The sender leaves the tool at the home pose (h at the top). The program then moves `G0 X<r0> Y<θ0>` at the current h, followed by `G0 Z<h0>`, where `(r0, θ0, h0)` is `frames[0]`. Nothing ever moves in one straight line from home to the first cut.
- **Motion.** Every later frame becomes one line: `G0` when the frame is rapid, else `G1` with `F = 60 / dt` (inverse minutes), where `dt` is its time difference from the previous frame.
- **Words.** Axis words are `X = r` (mm), `Y = θ` in degrees, and `Z = h` (mm), with 3 decimals. An axis word is omitted when it differs by less than 0.0005 from the value **last written** for that axis (the approach lines count as written), not from the previous frame. A slow drift below 0.0005 per frame therefore still reaches the machine once it accumulates, instead of being dropped every frame. A non-rapid frame whose words are all omitted and whose `dt > 0` becomes `G4 P<dt>` (seconds), so the program never emits a `G1` without axis words (GRBL `error:26`) and the time the iron spends there is kept. A rapid frame with no change is dropped.
- The program ends with `M5`, `G94`, `M2`.

The post-processor SHALL refuse, without writing anything, when any of these hold:
- any frame has `|φ| > 1e-9`, naming the frame (until the `nostril-tilt` change)
- any joint lies outside the soft-limit travel. θ is checked **unwrapped**, in the same degrees that are written to `Y`: the orbit has a hard stop and cannot wrap, so θ = 190° is out of a [−170°, 170°] travel even though it wraps to −170°
- `servo.neutral_s` is null
- a `G1` segment has `dt ≤ 0`
- `frames[0]` is below the stock top (`z_s` under the configured stock height), because the approach is a rapid

It SHALL also return a line → source-frame index map covering every motion and dwell line.

#### Scenario: Segment durations match the simulator
- **WHEN** a φ = 0 trajectory of at least 2,000 frames, built by `kinematics.build_trajectory` from synthetic joints (rings, a descent, rapids and a held frame), is post-processed. The golden fixtures hold digests, not frames.
- **THEN** for every `G1` line, `60 / F` equals the frames' `dt` within 1e-6 s, and the sum over all lines of `60 / F` plus the computed `G0` durations equals the trajectory's cutting time within 0.1 %

#### Scenario: Joint units are converted
- **WHEN** a frame has `theta = π/2` rad
- **THEN** its line carries `Y90.000`

#### Scenario: The approach never cuts straight from home
- **WHEN** a trajectory starts at `r0 = 40`, `θ0 = 30°`, `h0 = 150` above the stock
- **THEN** the first motion lines are `G0 X40.000 Y30.000`, then `G0 Z150.000`, and both map to frame 0

#### Scenario: A held frame becomes a dwell
- **WHEN** two consecutive non-rapid frames have identical joints and `dt = 0.25`
- **THEN** the second emits `G4 P0.250`, and no line is a `G1` without axis words

#### Scenario: An unwrapped theta past the stop is refused
- **WHEN** a φ = 0 frame has `theta` = 190° (in radians) and the travel is [−170°, 170°]
- **THEN** post-processing refuses and names the frame and `theta=190.000 deg`, although 190° wraps to −170°

#### Scenario: A sub-threshold drift still reaches the machine
- **WHEN** 2,000 non-rapid frames each raise `h` by 0.0003 mm with `dt` > 0
- **THEN** the `Z` word last written in the program is within 0.0005 mm of the final frame's `h`

#### Scenario: Columnar results are refused
- **WHEN** the CLI is given a server `/result` JSON (with `columns`)
- **THEN** it exits non-zero, explains the float32 `t` precision, and points at `scripts/export_frames.py`

#### Scenario: Tilted frames are refused
- **WHEN** a trajectory contains a frame with `phi = 0.1`
- **THEN** post-processing fails naming that frame index, and no file is written

### Requirement: TMC2209 UART stall-homing configuration
`machine/tmc2209.py` SHALL implement the TMC2209 single-wire UART datagrams:
- write: sync `0x05`, address, register | `0x80`, 4 data bytes MSB-first, CRC8
- read request: sync, address, register, CRC8. The reply is 8 bytes, from sync `0x05` and master address `0xFF`.
- CRC8 with polynomial `0x07`, processing each byte LSB-first, as specified in the TMC2209 datasheet
- Single-wire echo: every byte sent comes back on RX. The reader SHALL discard exactly the bytes it sent before parsing a reply, and reject a reply with a bad CRC.

It SHALL provide `configure_for_homing(cfg)` and `restore_run_current(cfg)`:
- `configure_for_homing` writes, in order:
  - `GCONF` with `pdn_disable = 1` (the UART owns the pin), `en_SpreadCycle = 0` (StealthChop, required for StallGuard4) and **`mstep_reg_select = 0`**, so microstepping stays on the MS1/MS2 pins. Setting it to 1 without also writing `CHOPCONF.MRES` would fall back to the reset value of 256 microsteps and make θ move 16× too slowly.
  - `IHOLD_IRUN` with `homing_irun`
  - `TCOOLTHRS`
  - `SGTHRS`
- `restore_run_current` writes `IHOLD_IRUN` with `run_irun`.

It SHALL also provide `read_sg_result()`, and verify every write by reading back `IFCNT` (an 8-bit write counter), expecting `(before + 1) & 0xFF`, and raising an error naming the register on a mismatch. The transport SHALL be injectable, so tests run without hardware.

#### Scenario: Datagram encoding matches the datasheet
- **WHEN** a write of `0x00000014` to `SGTHRS` (`0x40`) at address 0 is encoded
- **THEN** the 8 bytes are `05 00 C0 00 00 00 14 <crc>`, and `<crc>` equals the datasheet CRC8 of the first 7 bytes, checked against a datasheet-derived test vector

#### Scenario: Microstepping stays on the pins
- **WHEN** `configure_for_homing` runs against the fake driver
- **THEN** the `GCONF` value written has bit 7 (`mstep_reg_select`) clear and bit 6 (`pdn_disable`) set, and `CHOPCONF` is not written

#### Scenario: Echo and counter wrap are handled
- **WHEN** the fake transport echoes every sent byte and `IFCNT` reads 255 before a write and 0 after it
- **THEN** the reply is parsed after the echo, and the write is accepted

#### Scenario: A lost write is detected
- **WHEN** the fake driver ignores one write, so `IFCNT` does not advance
- **THEN** `configure_for_homing` raises naming the register that was not written

### Requirement: Streaming sender with homing, settings check and safe stop
`machine/sender.py` SHALL run a program on GRBL through an injectable transport, in this order:
1. Open the port and wait for the `Grbl 1.1` banner. GRBL answers `$$` in the alarm state, before homing.
2. Read `$$` and compare it with the generated settings. Refuse on any mismatch, naming every differing `$n` and both values. Nothing has moved yet: a wrong `$23`, `$5` or `$100–$102` must never reach `$H`.
3. Refuse while any `$100–$102` value is unverified, unless `--allow-unverified` is given.
4. For `homing.theta.method: "stall"`, configure the TMC2209 for homing.
5. Send `$H` and wait for `ok`.
6. For stall homing, restore the run current.
7. Send `G10 L20 P1 X<r_max − pull_off> Y<θ_min + pull_off> Z<h_max − pull_off>` (θ in degrees, travel from calibration or config), so `G54` work coordinates equal joint values.
8. Require an explicit operator confirmation that the heater is at temperature. `--yes-heater-ready` is the non-interactive equivalent.
9. Stream the program with GRBL character counting, keeping ≤ `rx_buffer_bytes − 1` unacknowledged bytes.

On any `error:` or `ALARM:` response, the sender SHALL stop sending, issue a feed hold (`!`) followed by a soft reset (`0x18`), and exit non-zero. Its report SHALL give the GRBL code, the offending line, and the source frame index from the post-processor's map. `--dry-run` SHALL use a fake GRBL that emulates the banner, `ok`/`error:`/`ALARM:`, `$$` and the 128-byte buffer.

#### Scenario: A dry run streams a full program
- **WHEN** the post-processed synthetic trajectory (≥ 2,000 lines) is sent with `--dry-run`
- **THEN** every line is acknowledged, the fake never holds more than 127 unacknowledged bytes, and the sender exits 0

#### Scenario: An alarm stops the run and names the frame
- **WHEN** the fake GRBL answers line 500 with `ALARM:1` (hard limit)
- **THEN** the sender sends no further program lines, sends `!` then `0x18`, exits non-zero, and reports `ALARM:1`, line 500 and its source frame index

#### Scenario: A settings mismatch refuses to run
- **WHEN** the fake GRBL reports `$102=800.000` while the generated settings say `200.000`
- **THEN** the sender refuses before `$H` is sent, names `$102` with both values, writes nothing to the TMC2209, and sends no program lines

#### Scenario: Unverified steps per unit refuse to stream
- **WHEN** any of `$100–$102` comes from an estimate (`verified: false`) and `--allow-unverified` is not given
- **THEN** the sender refuses before `$H` is sent, naming each unverified axis; calibration (which never streams programs) is unaffected

#### Scenario: No heater confirmation, no motion
- **WHEN** the sender runs non-interactively without `--yes-heater-ready`
- **THEN** it exits non-zero after homing and before streaming any program line

### Requirement: Measured calibration
`machine/calibrate.py` SHALL, through the same transport:
- **Travel (r, h, θ):** home, then jog toward the far end in bounded `$J=` increments until the far switch (or stall) raises `ALARM:1`, and record the travel span. A hard-limit alarm locks GRBL until reset, so recovery is: soft reset (`0x18`), wait for the banner, then `$H` (or `$X` and a pull-off jog if the switch is still pressed), never `$X` alone.
- **θ ratio:** command a 180° move from the home stop (`θ_min + pull_off`), which is inside the ~340° travel, and record the operator's measured angle between two marks. The result is `steps_per_deg_new = steps_per_deg_current × commanded_deg ÷ measured_deg`. It refuses to run until θ travel has been measured and exceeds 180° + 2 × `pull_off`.
- **Servo neutral:** step `S` until the operator confirms the cutter is vertical.

Results SHALL be written to `machine_calibration.json`, each with `verified: true`, the date, and the method. `grbl_settings.py` and `postprocess.py` SHALL prefer these values. Calibration SHALL refuse to write when a measured r or h travel differs from its configured span by more than 10 %, reporting the ratio. Step-angle and microstepping errors are discrete factors (×2, ×4, ×16), not small drift. The jog increments SHALL never exceed the configured travel plus 5 mm per step, and calibration SHALL abort on any alarm other than the expected far-end limit.

#### Scenario: Travel is measured against a simulated machine
- **WHEN** calibration runs against a fake GRBL whose r axis alarms 182.4 mm from home
- **THEN** `machine_calibration.json` records r travel 182.4 mm within one jog increment, with `verified: true` and the method `far-end jog`

#### Scenario: A discrete steps/unit error is caught by travel
- **WHEN** the measured r travel is 93.0 against a configured span of 186.0 (r −51 … 135)
- **THEN** calibration stops before writing, reports the ratio 0.50, and names a likely ×2 step-angle or microstepping mismatch on r

#### Scenario: A far-end alarm is recovered with a reset
- **WHEN** the fake GRBL raises `ALARM:1` at the far end of r and rejects `$X` until reset
- **THEN** calibration sends `0x18`, waits for the banner, re-homes, and continues

#### Scenario: The θ ratio move stays inside travel
- **WHEN** the measured θ travel is 338° and the operator reports 182.0° for a commanded 180°
- **THEN** no commanded θ exceeds `θ_min + pull_off + 180°`, and the new steps/degree is `current × 180 / 182.0`

#### Scenario: An unexpected alarm aborts calibration
- **WHEN** the fake GRBL raises `ALARM:3` (reset while in motion) during the θ ratio step
- **THEN** calibration aborts without writing `machine_calibration.json`

### Requirement: Firmware and wiring record
`machine/firmware/` SHALL house the first-party Arduino Uno R4 WiFi sketches (`sketches/bench_smoke`, `sketches/bench_stall_uart`, `sketches/bench_calibrate`, `sketches/carver_r4`) and record:
- target board (`Arduino Uno R4 WiFi`, `arduino:renesas_uno:unor4wifi`), required libraries (`AccelStepper`, `TMCStepper`), build and flash steps
- homing in three separate cycles (`Z` first, `X` second, `Y` last alone via pure-UART `Serial1` `SG_RESULT` polling so X/Z are stationary during polling and the cutter always lifts first)
- why `$32=0` holds the D13 servo signal through `G0`, `G4` and idle
- `WIRING.md`

`WIRING.md` SHALL name:
- every limit input and its switches, by CAD part (`Switch_SS-5GL:1/:2` on r/D9; `Z_Home_Switch` and `Switch_SS-5GL:3` on h/D11), wired normally-open in parallel, with a ~0.1 µF capacitor
- the Uno R4 WiFi `Serial1` (`D0` RX direct, `D1` TX through 1 kΩ) connection to `PDN_UART` for pure-UART `SG_RESULT` stall homing (noting `DIAG` is unplugged / not required)
- the servo on Pin D13 (`SpnDir`) with 5 V power and common GND
- the 1/8 microstepping configuration (no MS1/MS2 jumpers) for all three TMC2209 drivers (r, θ, h)

No third-party GPLv3 GRBL firmware source SHALL be vendored into this repository.

#### Scenario: Wiring covers every switch and driver signal
- **WHEN** `WIRING.md` is checked by the test
- **THEN** it names all four CAD switch parts, `Serial1`, `PDN_UART`, the 1 kΩ resistor, `SG_RESULT`, `D13`, and 1/8 microstepping for each of r, θ and h

### Requirement: Machine package structure
The `machine` package SHALL be covered by the repository structure guard:
- each `machine.*` module imports in isolation in a fresh `python -I`
- each module stays within the 700-line source budget
- importing any module SHALL NOT import `serial`; only the real transport imports `pyserial`, lazily

#### Scenario: The default test tier runs without pyserial
- **WHEN** the default test tier runs in an environment without `pyserial`
- **THEN** every `machine` test passes, using the fake transport

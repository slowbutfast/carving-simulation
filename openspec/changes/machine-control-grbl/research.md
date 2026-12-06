## Source material

**2026-12-05, owner, pasted notes and transcript of a conversation with the person building the machine (excerpt, verbatim):**

> cnc heat shield will control all of the motors
> 3 steppers 1 servo
> 3 steppers for each DOF
> 1 servo controls the tilt (might disable for this project, except for the nostrils which might need a cave in
>
> calibration:
> - 3 limit switches

> "Now, the limit switches go at the ends of each axis. … each limit switch is basically just at the end of the two, like, so, end of the radiant, like the radio axis, and then of, like, the ZX. So it's like versus height."

> "So, these chips on their own, these, uh, red stepper driver motors can't do that, because these motors can only send a signal to turn in one direction or the other direction. But I ordered a special chip … They're on Amazon. These things plug straight into the CNC heat shield, but they're called TMC 2209 chips. Stepper motor driver. Separate motor driver with stall torque."

> "This is gonna do a theta. … If you go all the way in one direction, eventually you're gonna hit the heart limit and you're gonna stall. … So then you'll know that this point is your zero. And then you go all the way in the other direction, you're gonna hit your, you're gonna hit your one."

> "It is a physical limit … the driver will stall on… I think it will stall. This is not something that I'm 100% sure of. Um, It depends on how powerful these separate motors are, but what we can do is we can input a maximum torque that we want the separate motor to act at. This thing is probably powerful enough to break some parts."

> "That part is part J. It's called the stop."

**2026-12-05, owner, answers to follow-up questions (verbatim):**

> 1. arduino r3, v3 engraver a4988, tmc 2209 for the motor that needs stall calibration
> 2. 2 limit switches per axis for radius and height, stall calibration for theta
> 3. belt for radius and theta, z is lead screw
> 4. yes. *(to: "Is the tilt servo coming back for the nostrils?")*

> 1. - pulley teeth: not sure yet
> - no idea yet *(θ ring tooth count / gear ratio)*
> - 4mm T8x4
> - microstepping jumpers - not sure
> - can you source the motor steps per revolution from here: "Stepper motor NEMA17 (orbit + radial) / Stepper motor NEMA17, 40 mm, with 1/2" rigid coupler (Z)"
> 2. normally-open, and they're on the end of the height and radial axis (you should be able to source them from the model. they're on the end of the railing
> 3. 270 degrees, mg90 servo
> 4. not sure *(USB-to-serial adapter, TMC2209 board variant)*

**2026-12-05, owner:** "ff the artifacts of that change with what we have now". Decision recorded in the conversation: keep machine control in this repository (`machine/`), with stock-firmware GRBL settings generated from `machine_config.json`. A separate firmware repo is only justified if custom firmware is written.

### Raised but not acted on

- **The nostril tilt.** The owner confirmed the servo comes back for nostril undercuts. That is a separate later change (`nostril-tilt`) that re-adds a servo-limited φ. This change only provides the servo **command path** (`M3 S`, settings and calibration of the neutral angle), so φ stays 0 in every program it emits.
- **Heater control.** The heated cartridge is not on the CNC shield. This change does not switch it; the sender requires an operator confirmation that the iron is at temperature before a run.
- **A θ limit switch in place of stall homing.** The CAD models `Orbit_Limit_Switches` at the orbit stop, and a switch is safer and simpler. The owner chose stall homing; the design keeps a switch as a configuration alternative (`homing.theta.method: "switch"`), not the default.
- **Custom firmware or a separate repo.** Rejected while stock GRBL plus a servo fork covers the machine (see Candidate tech).
- **Moving to an ESP32 / FluidNC / grblHAL.** Not needed for 3 steppers and a servo; would remove the Uno's step-rate and Timer2 limits. Revisit if those bite.
- **Measuring the real block and fixture zero.** Deferred by the owner (fixed-wrist-3dof research); this change's calibration covers axis travel and drive ratios, not the stock.
- **Unwrapped θ in `kinematics.validate_joint`.** PATCH-01 made the post-processor check θ unwrapped, in the degrees written to `Y`, but the generator's own limit check still wraps θ. Generation code is outside this change's blast radius; a separate change should decide whether `kinematics.validate_joint` must also check unwrapped θ.

## Glossary

| Term | Means | Does NOT mean |
| :--- | :--- | :--- |
| GRBL | GRBL 1.1 (servo-capable fork) running on the Uno: parses G-code, plans motion, steps three axes, reads limit pins. | Our Python code, or any firmware we write. |
| Joint axis mapping | GRBL `X` = joint `r` (mm, signed), `Y` = joint `θ` (**degrees**), `Z` = joint `h` (mm). | Cartesian X/Y/Z of the tool tip, or of the wax. |
| Post-processor | `machine/postprocess.py`: a generated trajectory (frames) → a G-code program. | The trajectory generator (`toolpath/`), which it never changes. |
| `G93` inverse-time mode | Each `G1` carries `F` = 1 / (segment duration in minutes), so a multi-axis joint move takes the time the simulator planned. | `G94` units-per-minute feed, which mixes mm and degrees meaninglessly here. |
| Steps per unit | Driver microsteps per mm (r, h) or per degree (θ): `$100–$102`. | Motor full steps per revolution alone. |
| Microstepping | Driver step subdivision: A4988 MS1–3 jumpers on the shield; TMC2209 MS pins or UART. | Motion smoothing in software. |
| Drive ratio (θ) | Belt teeth on the platform drum ÷ motor pulley teeth (≈ 26.7, unverified). | A gearbox; there is none. |
| Hard limit | A limit switch (or θ stall signal) trips an `ALARM` and stops motion (`$21=1`). | A soft limit (`$20=1`), which GRBL checks in software against `$130–$132` after homing. |
| Homing | `$H`: each axis seeks its home end at `$25` speed, backs off `$27`, re-seeks at `$24`, and sets machine zero. | Calibration, which also measures travel and ratios. |
| Stall homing (sensorless) | TMC2209 StallGuard4 asserts DIAG when load exceeds `SGTHRS`; DIAG is jumpered to the θ limit input so GRBL sees it as a switch. | Reading motor current, or a switch at the stop. |
| `SGTHRS` / `IRUN` / `TCOOLTHRS` | TMC2209 registers: stall threshold, run current, and the velocity above which StallGuard is active. Set over UART; lost at power-off. | GRBL `$` settings. |
| Calibration | `machine/calibrate.py`: home, then measure travel to the far end of each axis and the θ ratio, writing **measured** values back to config with `verified: true`. | Homing alone, or editing CAD-derived numbers by hand. |
| Servo neutral | The `M3 S<n>` value that holds the tilt at φ = 0 (cutter vertical), measured on the machine. | S = 0, or the servo's mid-range by assumption. |
| Dry run | The sender's mode with a fake serial transport that emulates GRBL's `ok`/`error`/`ALARM` protocol. | Running the machine with the heater off. |
| Unverified | Every drivetrain number not measured on the hardware; settings carry its provenance. | Wrong; it means "estimated, replace after calibration". |

## External research

| Source | What it establishes | Licence | Accessed |
| :--- | :--- | :--- | :--- |
| GRBL 1.1 source and wiki (`gnea/grbl` @ master: `config.h`, `grbl.h`, `report.h`, `spindle_control.c`, `protocol.c`, `limits.c`; wiki *Grbl v1.1 Configuration*, *Commands*, *Laser Mode*) | `$24–$27` are global; `error:26` = `STATUS_GCODE_NO_AXIS_WORDS`; `ALARM:1`'s critical loop exits only on `EXEC_RESET` (`0x18`), so `$X` is blocked until reset; `VARIABLE_SPINDLE` swaps Z-limit D11 / spindle D12; `HOMING_CYCLE_0/1/2` bitmasks; laser mode enables PWM only in `G1/G2/G3`, so `G0`, idle and the preamble's `G4` (modal motion still `G0`) leave PWM at 0 | GPLv3 (firmware; study only) | 2026-12-05, webfetch of the wiki + raw source |
| `vankesteren/grbl-servo` @ `478583c245b2ce7780f3fe04e84abf4c8e778715` (branch `servo`) | Spindle PWM re-timed to ~50 Hz servo pulses on the Uno's 8-bit Timer2, driven by `M3 S<n>`; Uno supported; last servo commit 2021-12-29; chosen as our firmware fork (task 5.4) | GPLv3 (`COPYING`) | chosen 2026-12-05 |
| Trinamic TMC2209 datasheet, Rev 1.03 / 2019-JUN-26 (analog.com / Trinamic PDF) | `GCONF` bits (`en_SpreadCycle` bit 2, `pdn_disable` bit 6, `mstep_reg_select` bit 7); `CHOPCONF` reset `0x10000053` → MRES `%0000` (native 256 microsteps); `IFCNT` is an 8-bit write counter (wraps 255→0); read reply is 8 bytes (sync `0x05`, master `0xFF`, register, data[4], CRC) on a half-duplex single wire; CRC8-ATM, polynomial `0x07`, initial 0, LSB-first; StallGuard4 DIAG active when `SG_RESULT ≤ 2·SGTHRS`, StealthChop only, gated by `TCOOLTHRS ≥ TSTEP > TPWMTHRS` | datasheet (reference) | 2026-12-05, websearch of the analog.com PDF |
| CNC Shield V3 pinout | One endstop input per axis (X±, Y±, Z± share a pin); TMC2209 DIAG is not routed | open hardware | from prior knowledge, **not fetched this session** |

## Candidate tech

| Option | Decision | Reason | Date |
| :--- | :--- | :--- | :--- |
| Stock GRBL 1.1 (servo fork) + host-side Python | **Adopted** | Covers 3 steppers, limit switches, homing, soft limits and a PWM servo on the exact hardware (Uno + CNC Shield V3). Our deliverable becomes config + post-processor + sender, all testable in CI without hardware. | 2026-12-05 |
| Custom Arduino firmware | Rejected | Re-implements a planner and step generator for no gain; only StallGuard UART setup is missing, and the host can do that. | 2026-12-05 |
| Separate firmware repository | Rejected | Steps/unit, travel, speed caps and axis zeros must come from `machine_config.json`; a second repo would hold a drifting copy. Revisit only with custom firmware. | 2026-12-05 |
| `G93` inverse-time feed | **Adopted** | Joint moves mix mm and degrees; inverse time reproduces the simulator's per-segment durations exactly. | 2026-12-05 |
| `G94` units/min feed | Rejected | GRBL would compute feed over √(Δr² + Δθ² + Δh²) in mixed units. | 2026-12-05 |
| `pyserial` for the real transport | **Adopted**, optional (`requirements-machine.txt`) | De-facto standard; imported lazily so the default test tier never needs it. Not currently installed (`ModuleNotFoundError`). | 2026-12-05 |
| A host-driven TMC2209 UART link via a USB-to-serial adapter | **Adopted** for stall homing | GRBL on the Uno cannot talk to the driver; `SGTHRS` is volatile, so the host sets it every power-up. | 2026-12-05 |
| Stall homing on θ vs a switch at the stop | Stall is the default (owner); switch is a supported alternative | Owner's choice; the CAD already has `Orbit_Limit_Switches`, so the fallback costs one config value. | 2026-12-05 |
| ESP32 + FluidNC / grblHAL | Deferred | Removes the step-rate and servo-resolution limits but needs new hardware. | 2026-12-05 |
| `vankesteren/grbl-servo` @ `478583c` (branch `servo`) | **Adopted** as the firmware fork | GPLv3, Arduino Uno supported, an active three-year servo branch with the 50 Hz Timer2 pulse path this machine needs; recorded in `machine/firmware/README.md`. | 2026-12-05 |
| `cprezzi/grbl-servo` | Rejected | Older, eggbot-oriented branch; less directly applicable to the Uno + CNC Shield build. | 2026-12-05 |
| `lavolpecheprogramma/grbl-1-1h-servo` | Rejected | Thinner 4-commit patch over GRBL 1.1h; less mature servo path. | 2026-12-05 |

## Patterns adopted

- GRBL's character-counting streaming (keep ≤ 127 bytes of unacknowledged commands in the 128-byte RX buffer) for the sender, from the GRBL wiki's streaming notes. Approach only.
- The project's existing "derived artifact with provenance" pattern (`machine_geometry.json` from the STEP, `presets/*.json` sidecars): `grbl_settings.py` writes a settings file where every value names its source and `verified` state.
- Synthetic φ = 0 trajectories built through `kinematics.build_trajectory` as post-processor and sender test inputs (the golden fixtures hold digests, not frames).

## Verified facts

| Claim | Value | How verified | Date | Volatility |
| :--- | :--- | :--- | :--- | :--- |
| No machine-control code exists in the repo or on this machine | No `.ino`, PlatformIO, serial or G-code output code; `HANDOFF.md` defers GRBL/G93 | `git grep`, `find / -name '*.ino' -o -name platformio.ini -o -name '*.gcode'` | 2026-12-05 | decays |
| Radial and orbit motor pulleys are 20-tooth GT2 | `Radial_Pulley_GT2_20T_9mm`, `Orbit_Pulley_GT2_20T_9mm` (+ `Radial_Idler_GT2_20T_9mm`) | part names in `machine_geometry.json` links | 2026-12-05 | decays (CAD) |
| The orbit belt wraps the platform drum | `Orbit_Belt_GT2_9mm_OnDrum`, outer extent 341.7 × 342.7 mm | trimesh bounds of the node in `static/models/static.glb` | 2026-12-05 | decays (CAD) |
| Z drive is a T8 leadscrew, 4 mm lead | CAD `Z_LeadScrew_T8_286`; owner "4mm T8x4" | CAD part name + owner | 2026-12-05 | stable |
| Radial limit switches at both rail ends | `Switch_SS-5GL:1` (x −80.7…−66.9, z 213.5) beside `Radial_Stop_M_PLA:1`; `Switch_SS-5GL:2` (x 150.9…164.7) beside `Radial_Stop_M_PLA:2` | GLB node bounds | 2026-12-05 | decays (CAD) |
| Height limit switches at both ends | `Z_Home_Switch` (z 280.5, top); `Switch_SS-5GL:3` (z 19.7) by `Z_Bottom_Switch_Clamp_U_PLA` | GLB node bounds | 2026-12-05 | decays (CAD) |
| The CAD also has orbit switches at the stop | `Orbit_Limit_Switches:1` (y span 77.9) at `Stop_Block_PLA:1` (y span 63.9) | GLB node bounds | 2026-12-05 | decays (CAD) |
| Switches are normally-open | Owner | Owner answer | 2026-12-05 | stable |
| Tilt servo | `Tilt_Servo_MG90D_270`; owner "270 degrees, mg90" | CAD part name + owner | 2026-12-05 | stable |
| CAD joint travel | r −51 … 135 mm; h 71.0091 … 231.5 mm; θ `null` (not measurable from bboxes) | `machine_geometry.json` (`r_travel_mm`, `h_travel_mm`, `theta_travel_deg`) | 2026-12-05 | decays |
| Configured speed caps | `v_max`: r 60 mm/s, θ 1.0 rad/s, h 60 mm/s, φ 120 °/s | `machine_config.json` | 2026-12-05 | decays |
| Trajectory frames carry joints in radians for θ and φ | `frame["theta"]`, `frame["phi"]` in rad; `r`, `h` in mm; `t` in s; `is_rapid`; `stage` | `kinematics.build_trajectory`, `segment_timing` | 2026-12-05 | decays (`fixed-wrist-3dof` keeps the frame tuple, φ = 0) |
| The simulator's timing has no acceleration term | `dt = max(ds/feed, max_i |dq_i|/v_max_i)` | `kinematics.segment_timing` docstring and code | 2026-12-05 | decays |
| `pyserial` is not installed | `ModuleNotFoundError: No module named 'serial'` | `.venv/bin/python -I -c "import serial"` | 2026-12-05 | decays |
| Golden fixtures hold digests, not frames | `golden_short_stock.json` keys: `canonical_version`, `captured_from`, `collision_events_per_code`, `diagnostic_codes`, `frame_block`, `frame_blocks`, `frame_count`, `sections`, `sha256`, `summary` | loaded the JSON and listed its keys | 2026-12-05 | stable |
| The server's `/result` trajectory is float32 columnar | `t`, `r`, `theta`, `h`, `phi`, `r_s`, `theta_s`, `z_s`, `v_tip` as float32 base64 columns; `stage` as a uint8 index into `stage_names` | read `server_support/encoding.py` `_encode_trajectory` | 2026-12-05 | decays |
| `machine_config.py` does not validate `v_max` keys | no `v_max` reference in `machine_config.py`; `kinematics.segment_timing` reads keys by name | grep | 2026-12-05 | decays |
| `fixed-wrist-3dof` is parked at its 3.7 stop rule | `feat/fixed-wrist-3dof` @ `c00d22c` (not pushed); audit 487 → 33 runs over 88,276 frames; first run at frame 41934 (shaft, SDF −1.067, W margin −4.25 mm, roughing, non-rapid cut); replay oracle: 5 finishing frames (70461, 70602, 73741, 77856, 86410), margins 0.134–0.761 mm; `SHAFT_BLOCKED_AREA` 1.82 %; no goldens captured | the implementing agent's stop report and `openspec/changes/fixed-wrist-3dof/verification.md` "Stop rule: 3.7" | 2026-12-05 | decays |
| The structure guard scans packages by name | `tests/test_module_structure.py` globs root `*.py`, listed packages and `static/**/*.js`; 700-line source / 900-line test budgets | Read | 2026-12-05 | stable |
| GRBL `$24–$27` are global | one `homing_feed_rate`, `homing_seek_rate`, `homing_debounce_delay`, `homing_pulloff` for all axes | `gnea/grbl` wiki *Configuration*; `report.c` prints one of each | 2026-12-05 | stable |
| `ALARM:1` blocks `$X` until a reset | `protocol_exec_rt_system` enters `do {} while (bit_isfalse(sys_rt_exec_state,EXEC_RESET))` for hard/soft limits; only `0x18` sets `EXEC_RESET` | `gnea/grbl` `protocol.c` | 2026-12-05 | stable |
| `error:26` is a motion block with no axis words | `STATUS_GCODE_NO_AXIS_WORDS 26` | `gnea/grbl` `report.h` | 2026-12-05 | stable |
| Uno Z-limit/spindle pin swap with variable spindle | "When enabled, the Z-limit pin D11 and spindle enable pin D12 switch!" | `gnea/grbl` `config.h` (`VARIABLE_SPINDLE`) | 2026-12-05 | stable |
| `HOMING_CYCLE_0/1/2` exist in `config.h` | bitmask defines executed in suffix order; default `HOMING_CYCLE_0 = (1<<Z_AXIS)`, `HOMING_CYCLE_1 = X|Y` | `gnea/grbl` `config.h` | 2026-12-05 | stable |
| Laser mode drops PWM on `G0`, idle and the preamble's `G4` | Only `G1/G2/G3` enable the laser; `G0` always disables; `M4` off when not moving; `spindle_set_state` zeroes `M4` rpm in laser mode. The preamble runs `M3 S<n>` while modal motion is still `G0`, then `G4`, so PWM stays at 0 | `gnea/grbl` wiki *Laser Mode*, `spindle_control.c` | 2026-12-05 | stable |
| TMC2209 `GCONF` bits | `en_SpreadCycle` bit 2, `pdn_disable` bit 6, `mstep_reg_select` bit 7 | TMC2209 datasheet §5.1 | 2026-12-05 | stable |
| `CHOPCONF.MRES` reset value | `CHOPCONF` reset `0x10000053`; MRES bits 27–24 = `%0000` = native 256 microsteps | TMC2209 datasheet §5.5 | 2026-12-05 | stable |
| `IFCNT` is 8-bit and wraps | `R 0x02 8 IFCNT`, incremented per successful write, wraps 255→0 | TMC2209 datasheet §5.1 | 2026-12-05 | stable |
| TMC2209 UART reply and echo | Half-duplex single wire; read request 4 bytes, reply 8 bytes (`0x05, 0xFF, reg, data[4], CRC`); the host reads its own sent bytes back | TMC2209 datasheet §4.1 | 2026-12-05 | stable |
| TMC2209 CRC8 | Polynomial `0x07`, initial 0, LSB-first; datasheet gives a C example | TMC2209 datasheet §4.2 | 2026-12-05 | stable |
| StallGuard4 DIAG condition | `SG_RESULT ≤ 2·SGTHRS`; only in StealthChop and when `TCOOLTHRS ≥ TSTEP > TPWMTHRS` | TMC2209 datasheet §5.3, §11 | 2026-12-05 | stable |

**0.3 note (laser mode / `G4`).** The spec's shorthand "laser mode forces PWM to zero during `G0`, `G4` and idle" is confirmed for `G0` (always) and for the preamble's `G4`, whose modal motion is still `G0` after reset. It is not a claim that an arbitrary `G4` between `G1` cuts zeroes PWM. `$32=0` remains the correct choice: spindle mode holds the servo PWM through `G0`, `G4` and idle. No fetched reference contradicts the spec, so the 0.3 stop rule did not fire.

## Unverified assumptions

- **Motor step angle 1.8° (200 steps/rev).** The description ("NEMA17, 40 mm") gives frame size and body length only; 0.9° motors exist in the same frame. Check the motor label. Cost: a glance.
- **θ drive ratio ≈ 26.7 : 1.** From the drum belt's outer extent (342 mm) minus ~2 × 1.13 mm belt-to-pitch-line offset → ~340 mm pitch diameter → ~534 teeth ÷ 20. A printed drum differs from CAD; calibration measures it (task 5.3).
- **Microstepping r 1/16, θ 1/16, h 1/4.** The jumpers are unknown. 1/4 on Z is chosen to keep the step rate inside GRBL-on-Uno limits (below).
- **GRBL on the Uno steps reliably up to ~30 kHz.** Commonly quoted; it sets the Z microstepping and speed cap. Cost: a bench run.
- **`v_max.h_mm_s` = 15 is achievable on the T8x4 + NEMA17.** 225 RPM; leadscrew NEMA17 torque falls off at high RPM. Replaces 60 mm/s (48 kHz at 1/16, 900 RPM).
- **The servo fork's resolution is ~64 µs per step (~8–9° on a 270° servo).** From the Timer2 approach; fine for a fixed neutral, coarse for the later nostril tilt.
- **MG90D-270 pulse range 500–2500 µs.** Typical for 270° hobby servos; the neutral S value is measured in calibration.
- **The TMC2209 board exposes PDN_UART and DIAG.** Board-dependent; the owner doesn't know the variant. If not, θ falls back to the stop switches.
- **A USB-to-serial adapter is available.** Owner "not sure". Required only for stall homing.
- **Stall homing stops before the stop block or the drum is damaged** at reduced `IRUN` and slow homing speed. The builder flagged the risk themselves; calibration starts at the lowest current that moves the ring.
- **The joint frames of `fixed-wrist-3dof` keep the tuple `(t, r, θ, h, φ, …, is_rapid, stage)` with φ = 0.** Its spec says so; re-check after it merges.

  *(The 2026-12-05 review's GRBL/TMC claims were checked in task 0.3 and moved to "Verified facts" above; none was superseded.)*

## Superseded claims

The first five come from the 2026-12-05 peer review of this change; each fix is in the spec.
- **"`$32=1` laser mode keeps `S` changes synchronised for the servo."** Laser mode forces PWM to zero on `G0`, `G4` and at idle, so the servo would lose its signal on every rapid and never reach neutral in the preamble's dwell. Replaced by `$32=0`.
- **"Home first, then check `$$`."** A wrong `$23`/`$5`/`$100–$102` would be discovered by homing into a stop. Replaced by checking `$$` and the verified state before `$H`. GRBL answers `$$` in the alarm state.
- **"`GCONF` with `mstep_reg_select`."** With the bit set and no `CHOPCONF` write, θ falls back to 256 microsteps (16× slow). Replaced by `mstep_reg_select = 0`, with jumpers authoritative.
- **"Use the `short_stock` golden as the post-processor input."** Goldens are digests. Replaced by synthetic φ = 0 trajectories built in the test.
- **"Measure the θ ratio with a 360° move."** θ travel is ~340° (stop block). Replaced by a 180° move from the home stop.
- **"Per-axis `seek_rate`/`feed_rate`/`pull_off`."** GRBL's `$24–$27` are global. Replaced by shared `machine.homing` scalars.
- **"`$X` after a far-end alarm."** A hard-limit alarm needs a soft reset first. Replaced by `0x18` → banner → `$H`.
- **"Implement after `fixed-wrist-3dof` merges."** That change is parked at its stop rule. Replaced by implementing on `main` with synthetic test inputs; only the end-to-end dry run waits.

- *2026-12-05, earlier in this session:* "θ ring tooth count unknown, ask the builder." **Superseded:** the CAD gives both 20T pulleys and the drum belt, so the ratio is estimated (≈ 26.7) and calibration measures it.
- *2026-12-05, earlier in this session:* "Wire the two switches per axis normally-closed in series." **Superseded** by the owner's normally-open switches: wire in parallel, `$5=0`; accept no wire-break detection and add RC filtering.

## Links out

- `machine_config.json`, `machine_geometry.json`, `cad_part_roles.json`, `static/models/*.glb` (CAD evidence)
- `HANDOFF.md` §2.1 (the deferred G-code decision)
- `openspec/changes/fixed-wrist-3dof/` (frame format this change consumes; must merge first)
- `openspec/specs/carver-kinematics/spec.md` (timing model), `openspec/specs/machine-cad-model/spec.md` (travel evidence)

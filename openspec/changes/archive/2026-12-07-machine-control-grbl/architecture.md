> [!NOTE]
> This document specifies **technical system architecture only** (data flow, storage, APIs, concurrency, state synchronization, and security).
> All visual, aesthetic, and UI design decisions (colors, typography, component styling, responsive layout) must be defined in `design.md`.

## Context

The pipeline stops at a joint-space trajectory: frames `(t, r, θ, h, φ, …, is_rapid, stage)`, with θ and φ in radians and segment durations from `kinematics.segment_timing`. There's no G-code output, no controller settings, and no host link (research.md, Verified facts).

The hardware is:
- an Arduino Uno R3 + CNC Shield V3
- A4988 drivers on r and h, and a TMC2209 on θ
- GT2 20T belts on r and θ, driving a ~534T drum belt for θ
- a T8x4 leadscrew on h
- normally-open switches at both ends of r and h
- an MG90D-270 servo on the spindle PWM pin

This change depends on `fixed-wrist-3dof`, which merges first. Every frame it emits has φ = 0, and it owns the fourth golden (`demo_head_box`).

## System Architecture Diagram

```mermaid
flowchart LR
  subgraph repo["this repo (host side)"]
    CFG[machine_config.json<br/>+ machine block] --> DT[machine/drivetrain.py<br/>steps/unit + provenance]
    CAL[(machine_calibration.json<br/>measured, verified)] --> DT
    GEO[machine_geometry.json<br/>CAD travel] --> GS
    DT --> GS[machine/grbl_settings.py<br/>$-settings + feasibility]
    GEN[toolpath pipeline<br/>frames] --> PP[machine/postprocess.py<br/>G93 joint G-code + line→frame map]
    CFG --> PP
    CAL --> PP
    GS --> SND[machine/sender.py]
    PP --> SND
    TMC[machine/tmc2209.py<br/>UART datagrams] --> SND
    TMC --> CALIB[machine/calibrate.py]
    CALIB --> CAL
  end
  SND -- "USB serial 115200<br/>(transport.py)" --> GRBL[Uno + GRBL servo fork]
  SND -- "USB-UART → PDN_UART" --> DRV[TMC2209 θ]
  CALIB -- serial --> GRBL
  DRV -- DIAG → Y-limit pin --> GRBL
  GRBL --> MOT[r / θ / h steppers + servo]
  SW[NO switches r, h] --> GRBL
```

## Goals / Non-Goals

**Goals:**
- One source of truth. Every controller number is derived from `machine_config.json`, overridden only by measured calibration, and carries provenance.
- A program runs on the machine with the segment durations the simulator planned (modulo acceleration; see Risks).
- Nothing moves without homing, a settings match, and an operator heater confirmation. Any alarm stops the run and names the frame.
- The whole host stack is testable in the default tier without hardware or `pyserial`.

**Non-Goals:**
- Custom firmware, firmware source in the repo, or a separate repo.
- φ motion. Programs hold the servo at neutral; tilt is `nostril-tilt`.
- Heater control, stock zeroing/probing, a UI for sending, or streaming over the HTTP API.
- Feeding acceleration back into the simulator's timing model.

## Technical Decisions

1. **Joint-space G-code, not Cartesian.** GRBL's X/Y/Z are r, θ (degrees) and h. The kinematics already lives in Python. GRBL only interpolates linearly in joint space between frames, which is what the simulator assumes between consecutive frames.
   - *Alternative rejected:* teaching GRBL the polar kinematics. That needs custom firmware, and our frames are already dense.

2. **`G93` inverse time with `F = 60 / dt` per `G1`.** It reproduces `segment_timing` durations exactly, whatever the unit mix. `G0` uses GRBL's `$110–$112` max rates. The post-processor computes each rapid's duration as `max_i |Δq_i| / rate_i` for its time total.
   - *Alternative rejected:* `G94` with a feed in mm/min. GRBL would compute path length over mixed mm and degrees.

3. **`$`-settings generated, never hand-edited.**
   - `grbl_settings.py` is a pure function: (config, calibration, geometry) → `[(n, value, source, verified)]`.
   - The sender compares the controller's `$$` with this list, and refuses rather than overwriting. Writing EEPROM settings from a sender that's about to stream is how a config typo becomes a crash.
   - The settings file is applied by the operator once, through a separate `python -m machine.grbl_settings --apply` that echoes and confirms each line.

4. **The step-rate feasibility gate lives in the generator.** `v_max_axis × steps_per_unit ≤ max_step_rate_hz` (30 kHz on the Uno, unverified). That forces `v_max.h_mm_s` 60 → 15 and Z microstepping 1/4 (200 steps/mm → 3 kHz). The simulator reads the same `v_max`, so simulated time stays honest.
   - *Alternative rejected:* leaving `v_max` alone and clamping `$112`. The simulator would then under-report time, and G93 segments would request feeds GRBL silently caps.

5. **The calibration file is an overlay, not an edit.**
   - `machine_calibration.json` is committed (there's one physical machine, and the repo is its record). It holds measured values with `verified: true`, the date and the method.
   - `drivetrain` and `grbl_settings` prefer it.
   - `machine_config.json` keeps the CAD/owner estimates, so the provenance of both survives.

6. **Homing order and directions.**
   - `$23` homes r toward max (outer rail stop), h toward max (`Z_Home_Switch`, top, clear of the stock) and θ toward min (the stop block).
   - `config.h` sets three separate homing cycles: `HOMING_CYCLE_0 = Z`, `HOMING_CYCLE_1 = X`, `HOMING_CYCLE_2 = Y`. Z goes first so the cutter lifts before anything else moves. θ homes alone, so r's motion and any supply sag can't false-trigger its StallGuard.
   - GRBL 1.1 has one `$24/$25/$26/$27` for all axes. The config holds them as shared `machine.homing` scalars, and `pull_off` is mm on r and h but degrees on θ.
   - After `$H`, `G10 L20 P1 X<r_max − pull_off> Y<θ_min + pull_off> Z<h_max − pull_off>` makes work coordinates equal joint values. The post-processor therefore emits raw joint values, and GRBL soft limits (`$130–$132`, machine space) still apply.
   - **The sender checks before it moves.** It reads `$$` and the verified state of `$100–$102` *before* `$H`. GRBL answers `$$` in the alarm state, and homing is the first motion. A wrong `$23`, `$5` or steps/unit would otherwise be discovered by driving into a stop.

7. **Stall homing is host-orchestrated.**
   - `SGTHRS` is volatile, so before `$H` the sender opens the second (USB-UART) port and writes:
     - `GCONF`: `pdn_disable = 1`, `en_SpreadCycle = 0` (StealthChop, which StallGuard4 needs), and `mstep_reg_select = 0`
     - `IHOLD_IRUN` (homing current)
     - `TCOOLTHRS`
     - `SGTHRS`

     It verifies each write against the 8-bit `IFCNT`, expecting `(before + 1) & 0xFF`.
   - **Microstepping stays on the MS1/MS2 pins.** With `mstep_reg_select = 1`, the driver reads `CHOPCONF.MRES`, which resets to 256 microsteps. θ would then run 16× slow against `$101`.
     - *Alternative rejected:* also writing `CHOPCONF`. It needs a valid `toff`/`hstrt`/`hend` set we haven't measured, and it adds a second source of truth for microstepping.
   - **Single-wire UART echo.** The reader discards its own echoed bytes before parsing the 8-byte reply, and checks the reply's CRC.
   - DIAG is wired to the θ limit pin, so GRBL treats a stall as a switch.
   - After homing the sender restores run current.
   - With `homing.theta.method: "switch"`, the UART step is skipped. That's the fallback if the board lacks PDN_UART/DIAG or no adapter is available.
   - Because the θ limit pin is also a hard limit during a run, a stall mid-carve raises `ALARM:1`. That's a feature: a jammed ring stops the job.

8. **The transport is an interface.**
   - `transport.py` defines `Transport` (`write(bytes)`, `readline(timeout)`, `close()`) with two implementations. `SerialTransport` imports `serial` inside `__init__`. `FakeGrbl` is a state machine for the banner, `$$`, `$H`, `$J=`, `$X`, `ok`/`error:`/`ALARM:` injection, an RX buffer accounting assertion, and a configurable far-end alarm position per axis.
   - `FakeTmc2209` holds a register file and `IFCNT`, and can drop writes.
   - Every test uses the fakes.

9. **Streaming uses character counting.** The sender tracks the byte length of each unacknowledged line and sends while `sum + len(next) ≤ rx_buffer_bytes − 1`. It pops a length per `ok`.
   - On `error:`/`ALARM:` it stops sending, writes `!` and then `0x18`, and maps the line to its frame.
   - The line → frame map comes from the post-processor, so reports name the source frame and stage.

10. **φ refusal is a hard gate.** Until `nostril-tilt` lands, `postprocess` raises on any `|φ| > 1e-9`. The neutral `S` value comes only from calibration (null → refuse), so a guessed servo neutral can't put the blade at an angle.

11. **Package placement.**
    - `machine/` is a top-level package beside `toolpath/` and `server_support/`.
    - `tests/test_module_structure.py` adds it to the scanned packages (isolation import, 700-line budget).
    - No `machine` module imports `toolpath`. The post-processor takes plain frame dicts, so the machine layer can't drag generation code into the sender.

12. **Golden re-capture.** The `v_max.h_mm_s` change alters `t` on h-dominated segments, so the goldens on `main` at implementation time are re-captured, with `--change machine-control-grbl --reason "v_max.h_mm_s 60→15 (step-rate ceiling)"`. That's the only behavioural change to generation.
    - Whichever of this change and `fixed-wrist-3dof` merges second rebases and re-captures. `fixed-wrist-3dof` task 5.3 re-captures every golden anyway, so it picks up `v_max.h_mm_s = 15` automatically. The only textual conflict is the one `v_max` line.

13. **Servo PWM runs in spindle mode (`$32=0`).** GRBL 1.1's laser mode forces PWM to zero on `G0`, during `G4` and at idle. That would drop the servo signal on every rapid, and the preamble's `M3 S<neutral>` + `G4` would never reach neutral. In spindle mode the 50 Hz signal holds through every motion type.
    - *Cost:* an `S` change synchronises the planner (a short stop). That's irrelevant while φ = 0, and it's revisited in `nostril-tilt`.

14. **The post-processor takes float64 frames, never `/result`.**
    - The server's columnar `/result` stores `t` as float32. At t ≈ 4,000 s the float32 spacing is ~0.24 ms, against frame `dt`s of a few ms, so G93 feeds derived from it would be off by several percent.
    - `scripts/export_frames.py` (a script, so it may import the generator) writes the float64 frames as JSON. `machine.postprocess` reads only that format, and refuses a payload with `columns`.

15. **No straight line from home.**
    - The sender ends homing at the top of h. The program's approach is `G0` on X/Y at that height, then `G0` on Z down to `frames[0]`. `frames[0]` must be above the stock, or the post-processor refuses.
    - A non-rapid frame with no axis change becomes `G4 P<dt>`, never a word-less `G1` (GRBL `error:26`). That keeps the time the iron dwells there.

16. **Tests don't depend on the toolpath branch.** Post-processor and sender tests build φ = 0 trajectories from synthetic joints through `kinematics.build_trajectory` (tests may import the generator; `machine/` may not). The golden fixtures hold digests, not frames, and the default path on `main` still tilts. So sections 1–5 can be implemented on today's `main`, whether or not `fixed-wrist-3dof` has merged.

## Risks / Trade-offs

- **GRBL accelerates; the simulator doesn't.** On short, dense segments the real run is slower than `G93` requests. GRBL plans to the requested feed but caps on acceleration, so the duration is a lower bound, not exact.
  - Mitigation: `--dry-run` reports planned time. A logged real run records the actual time. Revisit the timing model if the ratio is large.
- **Microstepping and step angle are unverified.** A wrong `$100–$102` scales every move.
  - Mitigation: the settings carry `verified: false`. Calibration measures travel (r, h) and the θ ratio before any carve. Step-angle and microstepping mistakes are discrete (×2, ×4, ×16), so calibration compares measured travel with the CAD travel and stops on a ratio outside 0.9–1.1, naming the likely factor. The sender refuses to stream if any `$100–$102` source is still unverified, unless `--allow-unverified`. That flag exists for the first calibration jog only, and calibration doesn't stream programs.
- **Stall homing may not stop before the stop block or drum is damaged.**
  - Mitigation: start at `homing_irun` 8/31 with a slow `$25`. Calibration logs `SG_RESULT` and raises `SGTHRS` stepwise from a conservative default. The CAD's `Orbit_Limit_Switches` give a one-key fallback (`method: "switch"`).
- **NO switches can't detect a broken wire.** A cut lead means no limit.
  - Mitigation: soft limits (`$20=1`) after homing. `WIRING.md` calls for short leads and an RC filter. Revisit NC wiring if the switches support it.
- **Servo resolution is about 8–9° per S step on the Timer2 fork.** Fine for a fixed neutral, but limiting for `nostril-tilt`.
  - Mitigation: calibrate neutral by stepping S. Record the resolution as a measured fact for the next change.
- **Uno Z-limit/spindle pin swap.** With variable spindle enabled, GRBL 1.1 moves Z-limit to D12 and the spindle PWM to D11. The CNC Shield's labels are then wrong for both.
  - Mitigation: `WIRING.md` documents the swap, and calibration's first step jogs each axis to its limit and checks the right axis alarms.
- **A second serial port (UART adapter) adds a failure mode.**
  - Mitigation: it's used only before `$H`. If it fails, the sender aborts before any motion.

## Migration & Rollback Plan

- **Additive code.** `machine/` is new, and nothing in generation imports it.
- **Config.**
  - The `machine` block is new. Validation requires it, so the base config, presets and `legacy_cylinder_config()` fixtures gain it.
  - `v_max.h_mm_s` 60 → 15 is the one behavioural change. Roll back by restoring the value and the previous goldens. The goldens are re-captured in a single commit, so revert that commit.
- **Order.** Merge after `fixed-wrist-3dof`. Re-base onto it before the golden re-capture, so the four goldens come from the 3-DOF path.
- **Hardware rollout:**
  1. Flash the fork.
  2. Run `--apply` on the settings.
  3. Run calibration (`r`, `h`, θ ratio, servo neutral) and commit `machine_calibration.json`.
  4. Dry-run a program.
  5. Do a first real run on scrap wax, heater on, with a hand on the E-stop.
- **No API, UI or data migration.**

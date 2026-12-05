## Why

The project ends at a simulated joint-space trajectory: no code anywhere drives the real carver (research.md, Verified facts). The hardware is now known well enough to plan the last mile:
- an Arduino Uno R3 + CNC Shield V3
- A4988 drivers on r and h, and a TMC2209 on θ for stall homing
- GT2 20T belts on r and θ, and a T8x4 leadscrew on h
- normally-open switches at both ends of r and h
- an MG90D-270 tilt servo

Stock GRBL covers all of it. What's missing is the host side: settings derived from our one config, a post-processor that preserves the simulator's timing, a sender that homes and streams safely, and a calibration routine that turns the CAD estimates into measured numbers.

## What Changes

- **New `machine/` package** (host-side Python, in this repo; owner decision, research.md Source material):
  - `drivetrain.py`: steps per unit from the drivetrain description (`steps_per_rev × microsteps ÷ mm-or-degrees per motor rev`), with provenance and a `verified` flag on every number.
  - `grbl_settings.py`: generates the GRBL `$` settings file from `machine_config.json` (plus `machine_calibration.json` when present). It **rejects** an axis whose `v_max × steps/unit` exceeds the controller's step-rate ceiling.
  - `postprocess.py`: a trajectory (frames) → a `G93` inverse-time G-code program in joint coordinates (`X` = r mm, `Y` = θ degrees, `Z` = h mm), so every `G1` takes the duration the simulator planned. Rapids become `G0`. The servo is held at its measured neutral with `M3 S<n>`. Any frame with φ ≠ 0, or outside travel, is refused.
  - `tmc2209.py`: the single-wire UART datagram protocol (CRC8) and the stall-homing register set (`GCONF`, `IHOLD_IRUN`, `TCOOLTHRS`, `SGTHRS`, `SG_RESULT`).
  - `sender.py`: connects, configures the TMC2209 (stall method), homes (`$H`), checks the controller's `$$` against the generated settings, sets `G54` so program coordinates equal joint values, requires an operator heater confirmation, then streams with GRBL character counting. It stops on any `error:`/`ALARM:` and reports the source frame. `--dry-run` uses a fake GRBL.
  - `calibrate.py`: homes, measures each axis's travel to its far end, and measures the θ drive ratio and the servo neutral. Results go to `machine_calibration.json` with `verified: true`.
  - `firmware/`: the pinned GRBL servo fork, our `config.h` diff, flashing steps, and `WIRING.md` (switch wiring, DIAG jumper, UART adapter, Z-limit/spindle pin swap).
- **Config:**
  - New `machine` block in `machine_config.json`:
    - `controller`: baud rate, step-rate ceiling
    - `drivetrain` per axis
    - `homing` per axis (method `switch`/`stall`, direction, speeds)
    - `tmc2209`
    - `servo`
  - `v_max.h_mm_s` drops **60 → 15** to fit the step-rate ceiling at 1/4 microstepping. Simulated durations get longer, so the goldens are re-captured (the `toolpath-performance` procedure).
- **Dependency:** `pyserial` in a new, optional `requirements-machine.txt`. It is imported lazily by the real transport only; the default test tier never needs it.

## Capabilities

### New Capabilities
- `machine-control`: drivetrain-derived GRBL settings with step-rate feasibility, the G93 joint-space post-processor, TMC2209 UART stall-homing configuration, the streaming sender with homing, settings check, alarms and dry-run, measured calibration, and the firmware/wiring record.

### Modified Capabilities
- None at the requirement level. The `v_max.h_mm_s` change is a configured value under the existing timing requirement (`carver-kinematics`, "Relative tip speed, timing model, and axis singularity detection"). Its golden re-capture follows the existing `toolpath-performance` procedure.

## Impact

- **Code:**
  - `machine/` [NEW]: `__init__`, `drivetrain`, `grbl_settings`, `postprocess`, `tmc2209`, `sender`, `transport`, `calibrate`, and `firmware/`.
  - `machine_config.{json,py}`: the `machine` block, its validation, and `v_max.h_mm_s`.
  - `tests/test_module_structure.py`: scans the `machine` package.
  - `scripts/extract_golden.py`: run only to re-capture.
- **Tests:** new `tests/test_machine_{drivetrain,settings,postprocess,tmc2209,sender,calibrate}.py`; the four golden fixtures are re-captured.
- **Dependencies:** `pyserial` (optional, `requirements-machine.txt`).
- **Hardware (owner):** flash the fork; wire switches in parallel with RC filtering; jumper TMC2209 DIAG to the θ limit input; connect a USB-to-serial adapter to PDN_UART through 1 kΩ (stall method only); set microstepping jumpers (r, θ 1/16; h 1/4).
- **Depends on:** `fixed-wrist-3dof` (merged first). Its frame format, with φ = 0, `stage` and four goldens, is what the post-processor consumes and what this change re-captures.
- **Not changed:** the trajectory generator, the studio UI, the API.

# Controller firmware (Arduino Uno R4 WiFi)

The carver runs on an **Arduino Uno R4 WiFi** (`arduino:renesas_uno:unor4wifi`, Renesas RA4M1 48 MHz Cortex-M4) with an **Arduino CNC Shield v3.0**, **3× TMC2209** stepper drivers at **1/8 microstepping (no MS jumpers)**, an **MG90D-270** tilt servo on **D13 (`SpnDir`)**, and **pure-UART `Serial1` (`SG_RESULT`)** stall homing on Theta (`Y`, no `DIAG` wire and no external USB-to-serial adapter).

No third-party GPLv3 GRBL firmware source is vendored into this repository. All sketches under [`sketches/`](sketches/) are first-party Arduino sketches.

Once flashed, follow [`BRINGUP.md`](BRINGUP.md) step by step (Phase A switchless bench bring-up → Phase B full homing, travel calibration, and scrap wax).

## Directory layout

| Path | Role |
| :--- | :--- |
| [`sketches/bench_smoke/bench_smoke.ino`](sketches/bench_smoke/bench_smoke.ino) | Phase A2 continuous 3-axis + D13 servo smoke test (verifies power, Vref, smooth stepping) |
| [`sketches/bench_stall_uart/bench_stall_uart.ino`](sketches/bench_stall_uart/bench_stall_uart.ino) | Phase A3 pure-UART `Serial1` `SG_RESULT` stall-reverse & live threshold tuner (no `DIAG` wire) |
| [`sketches/bench_limits/bench_limits.ino`](sketches/bench_limits/bench_limits.ino) | Live debounced limit-switch monitor (`X` D9, `Y` D10, `Z` D11, `SpnEn` D12) |
| [`sketches/bench_z_oscillate/bench_z_oscillate.ino`](sketches/bench_z_oscillate/bench_z_oscillate.ino) | Safe Z-axis (`h`) endstop-to-endstop oscillation & travel span measurement |
| [`sketches/bench_combined_demo/bench_combined_demo.ino`](sketches/bench_combined_demo/bench_combined_demo.ino) | Simultaneous Theta (UART stall) + Z (limit bounce) + D13 servo (`135° ±30°`) demo |
| [`sketches/bench_calibrate/bench_calibrate.ino`](sketches/bench_calibrate/bench_calibrate.ino) | Phase A4 interactive serial calibrator paired with `python -m machine.bench` |
| [`sketches/carver_r4/carver_r4.ino`](sketches/carver_r4/carver_r4.ino) | Production GRBL-1.1-compatible Uno R4 WiFi firmware (`FspTimer` 40 kHz DDA, 32-block queue, EEPROM `$` settings, D13 servo, 3-cycle `$H` with pure-UART Theta stall homing) |
| [`WIRING.md`](WIRING.md) | CNC Shield v3.0 pinout, 3× TMC2209 @ 1/8 setup, `Serial1` UART wiring, servo, and limit switches |
| [`BRINGUP.md`](BRINGUP.md) | Step-by-step electronics bench bring-up, calibration, and first wax cut |
| [`COMMANDS.md`](COMMANDS.md) | Copy-paste command cheat sheet (flash, monitor, `machine.jog`, `machine.bench`, `carver_r4`) |

## Toolchain & libraries

- **Board core:** `arduino:renesas_uno` (*Arduino UNO R4 Boards*, FQBN `arduino:renesas_uno:unor4wifi`)
- **Libraries (Arduino Library Manager or `arduino-cli`):**
  - `AccelStepper` (used by bench sketches)
  - `TMCStepper` (used by `bench_stall_uart`, `bench_calibrate`, and `carver_r4`)
  - `Servo` (bundled with Arduino IDE; install explicitly for `arduino-cli`)
- Built-in Uno R4 core libraries used by `carver_r4`: `<FspTimer.h>`, `<EEPROM.h>`.

## Build and flash (`arduino-cli` or Arduino IDE)

Install core and libraries once:

```bash
arduino-cli core install arduino:renesas_uno
arduino-cli lib install AccelStepper TMCStepper Servo
```

Compile and upload any sketch (replace `/dev/cu.usbmodemXXXX` with your Uno R4 WiFi port):

```bash
# Phase A2: Smoke test
arduino-cli compile --fqbn arduino:renesas_uno:unor4wifi machine/firmware/sketches/bench_smoke
arduino-cli upload  --fqbn arduino:renesas_uno:unor4wifi -p /dev/cu.usbmodemXXXX machine/firmware/sketches/bench_smoke

# Phase A3: Pure-UART Theta stall tuner
arduino-cli compile --fqbn arduino:renesas_uno:unor4wifi machine/firmware/sketches/bench_stall_uart
arduino-cli upload  --fqbn arduino:renesas_uno:unor4wifi -p /dev/cu.usbmodemXXXX machine/firmware/sketches/bench_stall_uart

# Phase A4: Switchless interactive bench calibrator
arduino-cli compile --fqbn arduino:renesas_uno:unor4wifi machine/firmware/sketches/bench_calibrate
arduino-cli upload  --fqbn arduino:renesas_uno:unor4wifi -p /dev/cu.usbmodemXXXX machine/firmware/sketches/bench_calibrate

# Production GRBL-compatible controller firmware
arduino-cli compile --fqbn arduino:renesas_uno:unor4wifi machine/firmware/sketches/carver_r4
arduino-cli upload  --fqbn arduino:renesas_uno:unor4wifi -p /dev/cu.usbmodemXXXX machine/firmware/sketches/carver_r4
```

You can also open any `.ino` file directly in the Arduino IDE, select **Arduino UNO R4 WiFi**, and click **Upload**.

## `carver_r4` homing & servo design

1. **Three isolated homing cycles (`$H`).** Defined in [`sketches/carver_r4/homing.h`](sketches/carver_r4/homing.h):
   - **Cycle 0 (`Z` / `h`):** homes first to the top `Z_Home_Switch` on D11 so the cutter lifts clear before anything else moves.
   - **Cycle 1 (`X` / `r`):** homes second to the outer rail switch on D9.
   - **Cycle 2 (`Y` / `theta`):** homes last, **alone** (while `X` and `Z` are stationary), polling `driverY.SG_RESULT()` over hardware `Serial1` every `15 ms` at reduced homing current (`$141`), then pulling off (`$27`) and restoring full run current (`$142`). A travel-limit guard aborts with `ALARM:9` if no stall occurs. Setting `$144=1` selects the D10 physical switch fallback (`Orbit_Limit_Switches`).
2. **Homing directions (`$23`).** Generated from `machine_config.json` by `machine.grbl_settings`:
   - `r` (`X`) → **max** (outer rail stop)
   - `h` (`Z`) → **max** (top `Z_Home_Switch`)
   - `theta` (`Y`) → **min** (stop block)
3. **Why `$32=0` (spindle mode, not laser mode).** Laser mode (`$32=1`) drops PWM on `G0`, `G4` and idle. Spindle mode (`$32=0`) holds the D13 MG90D-270 pulse (`M3 S<0..1000>` → `500–2500 µs` via `writeMicroseconds()`) through `G0`, `G4` and idle so the cutter stays at its commanded neutral angle.
4. **Additional `carver_r4` EEPROM settings & diagnostics:**
   - `$3` — step direction invert bitmask (`bit 0=X`, `bit 1=Y`, `bit 2=Z`; default `0`, Z verified `+Z` = UP), automatically written by `machine.grbl_settings` once measured in `machine_calibration.json`.
   - `$140` — pure-UART `SG_RESULT` stall trip threshold (`0–510`, bench-verified default **`140`**).
   - `$141` — Theta homing RMS current (`mA`, default `400`).
   - `$142` — Theta run RMS current (`mA`, default `600`).
   - `$143` — stall homing startup grace window (`ms`, default `300`).
   - `$144` — Theta homing mode (`0` = pure-UART `Serial1` stall, `1` = D10 physical switch).
   - `$145` — Theta pure-UART stall homing speed (`steps/s`, bench-verified default **`2600.000`**; ~`21.9 deg/s` on the 26.7:1 drum, ~`0.33°` per 15 ms poll).
   - `$SG` — prints live TMC2209 `VER`, `SG_RESULT`, and threshold (`[TMC:VER=0x21 SG=... THR=...]`).

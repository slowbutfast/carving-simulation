# Uno R4 WiFi Flash, Monitor & Control Cheat Sheet

Quick copy-paste commands for flashing the **Arduino Uno R4 WiFi**, tuning pure-UART Theta stall detection, driving all axes + servo freestyle, and running calibration.

> **Before flashing:** Make sure no terminal is holding the serial port open (`Ctrl-C` to exit `arduino-cli monitor`, or `K` / `Esc` to exit `machine.jog`).

---

## 0. One-Time Setup & Find Port

Find your Uno R4 WiFi port (example below uses `/dev/cu.usbmodemF0F5BD52BC702`):

```bash
arduino-cli board list
```

Save it to a shell variable so every command below can reuse `$PORT`:

```bash
export PORT=/dev/cu.usbmodemF0F5BD52BC702
```

Install Python serial dependency once (for `machine.jog`, `machine.bench`, `machine.grbl_settings`, `machine.calibrate`, `machine.sender`):

```bash
.venv/bin/pip install -r requirements-machine.txt
```

Install Arduino core & libraries once (if on a new machine):

```bash
arduino-cli core install arduino:renesas_uno
arduino-cli lib install AccelStepper TMCStepper Servo
```

---

## 1. Freestyle Manual Control (`bench_calibrate` + `machine.jog`)

Drive **X (`r`), Y (`theta`), Z (`h`), and the D13 servo** live from your keyboard, watch live `SG_RESULT`, and test Theta torque (`mA`):

### Flash `bench_calibrate`
```bash
arduino-cli compile --upload --fqbn arduino:renesas_uno:unor4wifi -p "$PORT" machine/firmware/sketches/bench_calibrate
```

### Launch live keyboard controller
```bash
.venv/bin/python -m machine.jog --port "$PORT"
```

### Keyboard Controls (`machine.jog`)
| Key | Action |
| :--- | :--- |
| **`A` / `D`** or **`←` / `→`** | Move **X (`r`)** `-` / `+` |
| **`J` / `L`** | Move **Y (`theta`)** `-` / `+` |
| **`W` / `S`** or **`↑` / `↓`** | Move **Z (`h`)** `+` / `-` |
| **`Q` / `E`** | Tilt **Servo (D13)** `-` / `+` µs |
| **`C`** | Center Servo (`1500 µs` / `S500`) |
| **`1` `2` `3` `4`** | Step size: `0.5 / 2 / 10 / 25 mm`, `1 / 5 / 15 / 45°`, `5 / 20 / 50 / 100 µs` |
| **`[` / `]`** | Speed slower / faster (`600` → `6000 steps/s`) |
| **`-` / `+`** | Adjust Theta TMC2209 torque (`150–1200 mA RMS` in `100 mA` steps) |
| **`G`** | Toggle **Live SG Watch** (streams `SG` & tracks `min SG` every 120 ms) |
| **`T`** | Run 1-button pure-UART Theta stall test at current `mA` |
| **`M`** | Toggle steppers ON / OFF |
| **`P`** | Poll UART version, `SG_RESULT`, and limit pins |
| **`:`** | Type exact command (`x 10`, `y -90`, `z 5`, `rev y 10`, `curr 800`, `stall 100`, `us 1700`, `deg 135`, `zero`) |
| **`SPACE`** | Instant **E-STOP** (`0x18`) |
| **`K` / `Esc`** | Quit |

---

## 2. Theta Pure-UART Stall Tuning (`bench_stall_uart` + Serial Monitor)

Spins Theta (`Y`) continuously and reverses on stall using `Serial1` `SG_RESULT` (no `DIAG` wire):

### Flash `bench_stall_uart`
```bash
arduino-cli compile --upload --fqbn arduino:renesas_uno:unor4wifi -p "$PORT" machine/firmware/sketches/bench_stall_uart
```

### Open Serial Monitor (`115200` baud)
```bash
arduino-cli monitor -p "$PORT" -c baudrate=115200
```

### Live Monitor Commands *(type and press Enter; local typing may not echo until Enter)*
| Command | Action |
| :--- | :--- |
| **`100`** *(any `1–510`)* | Set `SG_TRIP_THRESHOLD` directly (higher = more sensitive, lower = needs harder stall) |
| **`+` / `-`** | Nudge threshold by `+10` / `-10` |
| **`c 400`** *(any `150–1500`)* | Set Theta TMC2209 `rms_current` in `mA` (torque) |
| **`f 2400`** *(any `400–6000`)* | Set stepping speed in `steps/s` (default `2080`) |
| **`s`** | Pause / resume spinning |
| **`Ctrl-C`** | Exit monitor |

---

## 3. Switchless Calibration Wizard (`bench_calibrate` + `machine.bench`)

Guided calibration without limit switches (checks 1-rev microstepping, `$3` axis polarity, ruler/protractor steps/unit, and servo neutral → writes `machine_calibration.json`):

### Flash `bench_calibrate` *(skip if already flashed)*
```bash
arduino-cli compile --upload --fqbn arduino:renesas_uno:unor4wifi -p "$PORT" machine/firmware/sketches/bench_calibrate
```

### Run guided bench calibration
```bash
.venv/bin/python -m machine.bench calibrate --port "$PORT"
```

### Other `machine.bench` utilities
```bash
# Interactive raw command shell (PING, STATUS, REV X 1, SERVOUS 1500, SG, LIMITS, STOP)
.venv/bin/python -m machine.bench shell --port "$PORT"

# Single pure-UART Theta stall probe
.venv/bin/python -m machine.bench stall --port "$PORT" --speed 1200 --threshold 100 --rms-ma 400

# Read X (D9), Y (D10), Z (D11) limit switch pin states
.venv/bin/python -m machine.bench limits --port "$PORT"
```

---

## 4. Basic Continuous Smoke Test (`bench_smoke`)

Runs all 3 motors back and forth + continuous D13 servo sweep to verify power & TMC2209 `Vref`:

```bash
arduino-cli compile --upload --fqbn arduino:renesas_uno:unor4wifi -p "$PORT" machine/firmware/sketches/bench_smoke
```

---

## 5. Production GRBL-Compatible Firmware (`carver_r4`)

### Flash `carver_r4`
```bash
arduino-cli compile --upload --fqbn arduino:renesas_uno:unor4wifi -p "$PORT" machine/firmware/sketches/carver_r4
```

### Switchless Desk Mode (no limit switches wired yet)
```bash
# Write EEPROM settings with $20=0, $21=0, $22=0 (limits & homing off)
.venv/bin/python -m machine.grbl_settings --bench --apply --port "$PORT"

# Optional: switchless GRBL calibration or live keyboard jog
.venv/bin/python -m machine.calibrate --bench --port "$PORT"
.venv/bin/python -m machine.jog --port "$PORT"
```

### Production Mode (once X on D9 and Z on D11 switches are wired)
```bash
# Write production EEPROM settings ($20=1, $21=1, $22=1, $32=0)
.venv/bin/python -m machine.grbl_settings --apply --port "$PORT"

# Full homing ($H) + travel span + 180-deg theta + live M3 servo calibration
.venv/bin/python -m machine.calibrate --port "$PORT"

# Export trajectory -> post-process -> stream to Uno R4 WiFi
.venv/bin/python scripts/export_frames.py -o frames.json
.venv/bin/python -m machine.postprocess frames.json -o demo.nc
.venv/bin/python -m machine.sender --port "$PORT" --yes-heater-ready demo.nc
```

---

## Troubleshooting

- **Upload fails with `No device found on cu.usbmodem...`:**
  1. Check if another terminal is holding the port open:
     ```bash
     lsof "$PORT"
     ```
     Close `arduino-cli monitor` (`Ctrl-C`) or `machine.jog` (`K`).
  2. If nothing is holding the port, **double-tap the white RESET button** on the Uno R4 WiFi (orange LED pulses slowly = bootloader mode) and re-run the upload command.
- **Port name changed after unplugging:** Re-run `arduino-cli board list` and update `export PORT=...`.

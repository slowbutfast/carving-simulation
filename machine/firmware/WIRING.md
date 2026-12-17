# Wiring (Arduino Uno R4 WiFi + CNC Shield v3.0)

Axis letters map to the machine's joints as **X = `r`** (mm), **Y = `theta`** (degrees), and **Z = `h`** (mm). An **Arduino Uno R4 WiFi** sits on a **CNC Shield v3.0** populated with **three TMC2209 drivers** (`r`, `theta`, `h`).

Because `carver_r4` runs on the Uno R4 WiFi (Renesas RA4M1, independent hardware timers + dedicated `Serial1`), **the CNC Shield v3.0 silkscreen is accurate for every pin**—there is **no** Uno R3 D11/D12 pin swap, and **no wire needs to move** between bench sketches and production firmware.

## Pinout summary

| Function | CNC Shield v3.0 Header | Uno R4 WiFi Pin | Notes |
| :--- | :--- | :---: | :--- |
| `r` (`X`) Step / Dir | `X` slot | D2 / D5 | TMC2209, no MS jumpers (1/8) |
| `theta` (`Y`) Step / Dir | `Y` slot | D3 / D6 | TMC2209, no MS jumpers (1/8) |
| `h` (`Z`) Step / Dir | `Z` slot | D4 / D7 | TMC2209, no MS jumpers (1/8); default DIR polarity (`$3` bit 2 = `0`) verified `+Z` = UP |
| Stepper Enable | `EN` | D8 | Active LOW (`LOW` = enabled) |
| `r` (`X`) Limit | `X+` / `X-` | D9 | `Switch_SS-5GL:1` & `Switch_SS-5GL:2` in parallel |
| `theta` (`Y`) Fallback Limit | `Y+` / `Y-` | D10 | Optional `Orbit_Limit_Switches` (`$144=1`); unused for pure-UART stall |
| `h` (`Z`) Limit | `Z+` / `Z-` | D11 | `Z_Home_Switch` & `Switch_SS-5GL:3` in parallel (matches shield label) |
| Tilt Servo (MG90D-270) | `SpnDir` | **D13** | 500–2500 µs signal; external 5 V supply + common GND |
| TMC2209 (`theta`) UART | Uno `RX0` / `TX1` | **D0 / D1** | `D0` direct to `PDN_UART`, `D1` through **1 kΩ** resistor to `PDN_UART` |

## Limit inputs (Phase B — once switches are mounted)

Every physical endstop input is **normally-open** and the two switches on that axis are wired **in parallel**, so pressing either one pulls the input low. Fit a **~0.1 µF** capacitor from each input to GND to filter switch bounce and induced noise on long leads. Firmware uses internal pull-ups (`$5=0`).

| Joint | GRBL axis | Limit input | Switches (CAD parts) |
| :--- | :--- | :--- | :--- |
| `r` | X | X limit (D9) | `Switch_SS-5GL:1` (inner rail end) and `Switch_SS-5GL:2` (outer rail end), in parallel |
| `h` | Z | Z limit (D11) | `Z_Home_Switch` (top) and `Switch_SS-5GL:3` (bottom, by `Z_Bottom_Switch_Clamp_U_PLA`), in parallel |
| `theta` | Y | Pure UART (`Serial1`) | TMC2209 `SG_RESULT` over `PDN_UART` (no `DIAG` wire); CAD `Orbit_Limit_Switches` on D10 is the optional switch fallback (`$144=1`) |

All four physical endstop parts wire onto the two switch inputs (`Switch_SS-5GL:1/:2` on `r`, `Z_Home_Switch` and `Switch_SS-5GL:3` on `h`). During **Phase A bench testing**, no limit switches need to be wired at all.

## TMC2209 (`theta`) pure-UART stall homing (No `DIAG` wire)

- Connect Uno R4 WiFi **`D0` (`Serial1` RX)** directly to the `Y` TMC2209's **`PDN_UART`** pin.
- Connect Uno R4 WiFi **`D1` (`Serial1` TX)** to the same **`PDN_UART`** pin through a **1 kΩ** series resistor (single-wire half-duplex UART).
- **Leave `DIAG` unplugged:** `carver_r4` homes `theta` (`Y`) alone (while `X` and `Z` are stationary) and polls **`SG_RESULT`** over `Serial1` every `15 ms` (bench-verified defaults: threshold `$140 = 140`, homing speed `$145 = 2600 steps/s`, homing current `$141 = 400 mA`, run current `$142 = 600 mA`). Dropping the `DIAG` wire avoids clone solder-pad quirks and floating-pin noise, and eliminates any external USB-to-serial adapter.
- Address jumpers: no MS1/MS2 jumpers gives UART address `0b00` (`0`), matching `machine.tmc2209.address`.

## Servo (MG90D-270)

- Wire the MG90D-270 signal lead to **Pin D13 (`SpnDir` on CNC Shield v3.0)**—this stays on D13 for **both** the bench sketches and `carver_r4`, leaving D11 (`Z+`) free for the Z limit switch.
- Power the servo from a **dedicated 5 V supply** (capable of ≥1.5 A peak) with **GND tied to the Uno / CNC Shield GND** so servo current spikes never brown out the Uno R4 WiFi.

## Measured mechanical limits & safety envelope (2026-12-14)

Enforced in `machine/safety.py`, `machine/jog.py`, `bench_calibrate.ino`, and `carver_r4` (with **4.0 mm headroom** on linear axes):

| Constraint | Raw measured (0 mm clearance) | Enforced safe limit (4 mm headroom) | Notes |
| :--- | :--- | :--- | :--- |
| Servo flat outward | `820 µs` (`S160.0` / `43.2°`) | `>= 820 µs` | Hard-clamped in firmware & host |
| Servo vertical down | `1560 µs` (`S530.0` / `143.1°`) | `1560 µs` neutral (`S530`) | Startup & `C` center pose |
| Servo flat inward | `2240 µs` (`S870.0` / `234.9°`) | `<= 2240 µs` | Hard-clamped in firmware & host |
| `Z(h)` baseplate floor (from `Z+` top switch, tip down, **`T8×8` `200 steps/mm`**) | `-155.5 mm` (`38 mm` wax block top at `-117.5 mm`) | **`-151.5 mm`** (`$132 = 151.5`) | Corrected from earlier `400 steps/mm` assumption (`T8×4`); see `CALIBRATION_LOG.md` |
| `X(r)` rail span (from `X-` inner switch, **`$23 = 3`**) | `+186.5 mm` (`+34.0 mm` to orbit center `r = 0`) | **`+182.0 mm`** (`$130 = 182.0`) | Matches CAD `186.0 mm`; 4-corner `140×140` square at `+133.0 mm` (`+132.0 mm` post-pull-off) |
| `Y(θ)` rotary sweep (stop-to-stop) | `340.0°` (`~20°` stop-block dead zone) | **`336.0°`** (`$131 = 336.0`) | `$144 = 2` manual Theta home until `FspTimer` StallGuard or `D10` switch |

See [`CALIBRATION_LOG.md`](CALIBRATION_LOG.md) for the full 4-corner square metrology fit, as-built iron dimensions (`L1 = 122.56 mm`, `L2 = 137.19 mm`), StallGuard4 probe findings, and thermal carving lessons.

## Microstepping jumpers & TMC2209 `Vref`

All three axes use **TMC2209 drivers with zero MS1/MS2/MS3 jumpers installed** on the CNC Shield v3.0. In TMC2209 standalone mode, `MS1=LOW, MS2=LOW` selects **1/8 microstepping** (with internal 256× StealthChop interpolation) = `1,600` microsteps/rev on a 1.8° NEMA 17:

| Joint | Driver | Microstepping | CNC Shield Jumpers | Derived Steps / Unit | Peak Step Rate at `v_max` |
| :--- | :--- | :---: | :--- | ---: | ---: |
| `r` | TMC2209 | **1/8** | None (MS1/MS2/MS3 open) | 40.000 steps/mm | 2,400 Hz (`60 mm/s`) |
| `theta` | TMC2209 | **1/8** | None (MS1/MS2/MS3 open; `Serial1` also sets `microsteps(8)`) | 118.667 steps/deg | 6,799 Hz (`1.0 rad/s`) |
| `h` | TMC2209 | **1/8** | None (MS1/MS2/MS3 open; **`T8×8` 8 mm lead verified**) | **200.000 steps/mm** | 3,000 Hz (`15 mm/s`) |

All three axes stay well below the 30 kHz step-rate cap.

### Setting TMC2209 `Vref` (for standalone `X` and `Z`)
For `X` (`r`) and `Z` (`h`), motor current is set by the small `Vref` potentiometer on the TMC2209 stepstick (`Y` is set over UART via `rms_current()`, though setting a safe `Vref` is still good practice):
- Measure DC voltage between the potentiometer metal top (or `VREF` pad) and `GND` with logic 5 V connected (motor power can be off).
- Approximate rule for standard `0.11 Ω` sense resistors: $V_{\text{ref}} \approx I_{\text{RMS}} \times 1.41$ (e.g., **0.70 V ≈ 500 mA RMS**, **0.85 V ≈ 600 mA RMS**). Start conservatively around **0.70–0.80 V** so motors and drivers stay cool during bench testing.

## Field Reliability & Strain-Relief Notes (2026-12-15)

Live multi-hour hot-wax runs surfaced four physical wiring items worth securing before long unattended or high-duty sessions:

1. **Servo 3-pin harness strain relief (MG90D on D13 + 5 V/GND):** Sustained `±6 S @ 10 Hz` servo rocking vibrated the servo `GND` lead loose mid-carve, causing the servo to lose holding torque and sag to `~45°` while the board still commanded `S536`. Lock/tape or crimp-latch the `5 V`, `GND`, and `D13` leads with strain relief along the carriage cable chain, and verify the servo holds stiffly at `S530` before any hot run.
2. **Uno R4 WiFi USB cable & 5 V isolation:** The Uno R4 WiFi uses an ESP32-S3 USB-to-serial bridge in front of the RA4M1 MCU. If macOS still lists `/dev/cu.usbmodem*` while `$I` times out and `arduino-cli upload` reports `No device found`, unplug the servo 3-pin lead to check for a 5 V rail sag/short, then unplug and replug the USB cable. Use a short, well-seated USB-C cable with strain relief away from stepper motor cables to avoid mid-run `[Errno 6] Device not configured` drops.
3. **Z limit switch (`D11`) EMI / bounce:** Rapid Z retracts tripped `ALARM:1 (Pn:Z)` mid-travel (`Z -81.5`). Route the `D9` / `D11` switch wires away from the stepper motor leads (twisted pair or shielded cable, or a small `0.1 µF` RC filter across the switch input) if false `Pn:Z` trips recur.
4. **TMC2209 `Serial1` (`D0`/`D1`) jumper check:** Late `machine.jog` snapshots read `UART=0x00` (previously `0x21`). Inspect the `D0`/`D1` + `1 kΩ` half-duplex wire before re-enabling StallGuard4 (`$144=0`).


# Hardware Calibration & Test Log — Uno R4 WiFi Carver

**Date:** 2026-12-14  
**Controller:** Arduino Uno R4 WiFi (`arduino:renesas_uno:unor4wifi`, `carver_r4` firmware)  
**Drivers:** 3× TMC2209 on CNC Shield v3.0, zero MS1/MS2/MS3 jumpers (**1/8 microstepping**)  
**Wax Test Block:** Cast square block, **`140.0 × 140.0 × 38.0 mm`**

---

## 1. Verified Drivetrain & Steps / Unit

| Axis | Hardware (Verified) | Setting | Steps / Unit | Verification Method |
| :--- | :--- | :--- | ---: | :--- |
| **`X` (`r`)** | `20T` GT2 pulley, 2 mm pitch, 1/8 step | **`$100`** | **`40.000 steps/mm`** | 4-corner `140×140` square fit (`197.99` & `197.96 mm` diagonals, `0.03 mm` err) + `X-`→`X+` rail span `186.51 mm` vs CAD `186.0 mm` |
| **`Y` (`θ`)** | `534:20` GT2 belt on ~340 mm drum, 1/8 step | **`$101`** | **`118.667 steps/deg`** | `±340°` stop-to-stop sweep (`40,347` steps, `~20°` dead zone) + 4 square corners at `89°, 91°, 91°, 89°` (mean **exact `90.00°`**) |
| **`Z` (`h`)** | **`T8×8` (8 mm lead, 4-start)** screw, 1/8 step | **`$102`** | **`200.000 steps/mm`** | Corrected from `400.0` (`T8×4` assumption caused `2×` real Z travel); verified via `38 mm` wax block height and CAD `160.5 mm` Z travel |
| **`S` (`φ`)** | MG90D-270 on **Pin D13 (`SpnDir`)** | `M3 S...` | `500..2500 µs = S0..S1000` | Flat outward `820 µs` (`S160`), vertical down **`1560 µs` (`S530`)**, flat inward `2240 µs` (`S870`), `45°` inward `1900 µs` (`S700`) |

### As-Built Soldering Iron Geometry
- **`L1` (servo shaft center → hot tip):** **`122.56 mm`** *(old CAD STEP assumed `60.0 mm` T12 cartridge — a **`62.56 mm`** offset that will crash unmodified CAD-generated `face.gcode` into the baseplate unless anchored to the real tip or updated in `machine_config`)*
- **`L2` (servo shaft center → handle end):** **`137.19 mm`**
- **Orientation convention:** `φ = 0°` (`1560 µs` / `S530`) points straight down.

---

## 2. 4-Corner Square Metrology & Machine Anchors

Measured in `machine.jog` (`bench_calibrate.ino`) with tip vertical (`1560 µs` / `S530`), zeroed at the **`X-` inner switch**, **`Z+` top switch**, and **`Y=0` stop block**, using calibrated `40.0 / 118.667 / 200.0`:

| Corner | `X` (from `X-`) | `Y` (`θ`) | `Z` (from `Z+`) |
| :--- | ---: | ---: | ---: |
| Corner 1 | `+133.00 mm` | `+34.0°` | `-117.50 mm` |
| Corner 2 | `+133.00 mm` | `+123.0°` | `-117.50 mm` |
| Corner 3 | `+133.00 mm` | `+214.0°` | `-117.50 mm` |
| Corner 4 | `+133.00 mm` | `+305.0°` | `-117.50 mm` |

### Solved Geometry
- **Block centering:** `< 0.5 mm` radial offset (all 4 corners at identical `X = +133.00 mm`).
- **Block levelness:** Dead level across all 4 corners (`Z = -117.50 mm` at all 4).
- **Square reconstruction:** Corner radius `140 / √2 = 98.995 mm`; diagonals `197.99` & `197.96 mm` (target `197.99 mm`); side lengths `138.8–141.2 mm` (within `±1°` step resolution).
- **Block rotation offset:** **`-11.0°`** relative to `0°/90°/180°/270°` (flat square edges face **`79°, 169°, 259°, 349°`**).
- **Orbit center (`r = 0`):**
  - From **`X-` inner switch:** `133.00 − 98.995` = **`+34.01 mm`**
  - From **`X+` outer switch** (pinpoint spin test): **`-152.50 mm`**
  - **Implied total `X-` → `X+` rail span:** `34.01 + 152.50` = **`186.51 mm`** (matches CAD `$130 = 186.0 mm` within `0.5 mm`).
  - **Real `r` travel relative to orbit center:** **`[-34.0 .. +152.5 mm]`** (note: old CAD assumed `[-51 .. +135 mm]`; keep carving passes at `r >= 2 mm` or within `[-30 .. +145 mm]` to stay clear of `X-`).
- **True `Z` surface & baseplate (from `Z+` top switch):**
  - Wax top surface: **`-117.50 mm`**
  - Baseplate (`38 mm` block): **`-155.50 mm`**

---

## 3. Verified `carver_r4` EEPROM Settings (`$23=3`, `$144=2`)

Switching **`$23 = 3`** homes `X` directly to the **`X-` inner switch** (instead of `X+`), eliminating rail-span subtraction error so `carver_r4` `MPos` matches `machine.jog` 1:1 (shifted only by `$27 = 1.0 mm` switch pull-off):

| Setting | Value | Meaning |
| :--- | :--- | :--- |
| **`$3`** | `0` | Verified polarity: `+X` outward, `+Y` away from stop block, `+Z` up |
| **`$20` / `$21` / `$22`** | `1` / `1` / `1` | Soft limits, hard limits (`D9` X±, `D11` Z±), homing enabled |
| **`$23`** | **`3`** | `X → X-` inner switch, `Y → min` (manual), `Z → Z+` top switch |
| **`$27`** | `1.000` | Switch pull-off (`1 mm`) |
| **`$100` / `$101` / `$102`** | `40.000` / `118.667` / **`200.000`** | Verified 1/8 TMC2209 + `T8×8` Z leadscrew |
| **`$111`** | **`2235.395`** | Reduced Theta max rate (~`0.65 rad/s` = `37.3 deg/s`, smoother & safer for wax) |
| **`$130` / `$131` / `$132`** | **`182.000`** / **`336.000`** / **`151.500`** | Safe travel limits (`4 mm` headroom inside `186.5 mm` X, `340°` Y, `-155.5 mm` Z baseplate) |
| **`$140` / `$141` / `$142`** | `140` / **`600`** / `600` | Theta StallGuard4 threshold & RMS current (mA) |
| **`$144`** | **`2`** | Manual Theta home (`$H` homes `Z` + `X` automatically, zeroes `Y=0` at operator's stop-block mark) |

### Post-`$H` Anchors (`MPos` after `$27 = 1.0 mm` pull-off)
- **Orbit center (`r = 0`):** `MPos X = +33.0 mm`
- **Square edge midpoints (`r = 70 mm`):** `MPos X = +103.0 mm`
- **Square corners (`r = 99 mm`):** `MPos X = +132.0 mm`
- **Wax top surface:** `MPos Z = -116.5 mm`
- **Baseplate:** `MPos Z = -154.5 mm` (blocked at `-151.5 mm` by `$132`)

---

## 4. Motion, StallGuard4 & Thermal Carving Lessons

### Motion Engine (`carver_r4`)
- 40 kHz `FspTimer` DDA + 32-slot ring buffer streamed 500+ simultaneous 3-axis `G93` inverse-time segments (`X/Y/Z` + `M3 S530`/`S700` servo tilts) across `15°..325°` with zero errors, zero alarms, and `0.003°` repeatability.

### Theta StallGuard4 Root-Cause Findings (`bench_sg_probe`)
- At low speed (`230 steps/s`), `SG_RESULT` is smooth and positively autocorrelated (`acf1 ≈ +0.55..+0.60`), proving the TMC2209 sensor works on this motor, with slow angular drift (`CV 0.34`) from position-dependent mechanical/wire drag.
- At homing speed (`1800–2600 steps/s`), polling `Serial1` inside a blocking `delayMicroseconds()` step loop caused **two stacked errors**:
  1. **Blocking read stumble:** Each ~`1.4 ms` UART read halted step pulses for 2.5–4 steps, sagging back-EMF and causing fake `SG=0` dips.
  2. **Aliasing:** `SG_RESULT` updates once per fullstep (`4.4 ms` at `1800 steps/s`), so `15 ms` polling sampled a beat frequency (`acf1` flipped negative).
- **Workaround / Fix Path:** `$144=2` (manual Theta home) cleanly unblocks all calibration and carving now. To restore automatic Theta homing later, either move Y homing stepping onto `FspTimer` while polling `SG_RESULT` at the fullstep cadence from `loop()`, or wire a physical microswitch to `D10` and set `$144=1`.
- **Hardware note:** The last `machine.jog` snapshot showed `UART=0x00` (previously `0x21`) — inspect the `Serial1` (`D0`/`D1`) jumper wire before re-enabling StallGuard4.

### First Hot-Wax Carving Physics Lessons
- **Exact `Z_top` matters:** Early hot runs used `-122.6 mm` instead of true `-117.5 mm` (`5.1 mm` too low), plunging `5.6–9.6 mm` into solid cold wax and straining the MG90D servo.
- **Outer-edge peeling + tight stepover (`<= 1.75 mm`) is mandatory:** Stepping inward by `6 mm` full-slots the hot tip into solid wax (solid walls on both sides + unmelted ridges that catch the unheated shaft). Always:
  1. Start in free air outside the wax edge (`r >= 72–99 mm`) and peel inward by **`<= 1.75 mm`** per ring so one side of the tip is always open to melted space.
  2. Keep stepdowns shallow (**`~2.0–2.5 mm`** per layer).
  3. Keep melt feed gentle (**`~4–5 mm/s`**) so the iron liquifies wax ahead of itself rather than prying sideways on the servo.

---

## 5. Local `machine_calibration.json` Overlay

Keep `machine_calibration.json` **untracked** at the repository root on the host Mac (unit tests in `tests/test_machine_drivetrain.py` assert default uncalibrated `machine_config.json` values when no root overlay is committed):

```json
{
  "schema_version": 1,
  "measured_at": "2026-12-14",
  "axes": {
    "r": { "steps_per_unit": 40.0, "verified": true },
    "theta": { "steps_per_unit": 118.666667, "verified": true },
    "h": { "steps_per_unit": 200.0, "verified": true }
  },
  "servo_neutral_s": 530.0,
  "anchor": {
    "x_center_from_xmin_mm": 34.01,
    "x_center_from_xplus_mm": -152.5,
    "x_total_span_mm": 186.51,
    "r_limits_real_mm": [-34.0, 152.5],
    "z_wax_top_from_zplus_mm": -117.5,
    "z_baseplate_from_zplus_mm": -155.5,
    "block_rotation_deg": -11.0,
    "block_corners_deg": [34.0, 123.0, 214.0, 305.0],
    "wax_block_mm": [140.0, 140.0, 38.0]
  },
  "safety_envelope": {
    "z_baseplate_from_top_mm": -155.5,
    "r_max_outward_from_xmin_mm": 186.5,
    "r_max_inward_from_xmin_mm": 164.5,
    "servo_outward_us": 820,
    "servo_vertical_us": 1560,
    "servo_inward_us": 2240,
    "z_headroom_mm": 4.0,
    "r_headroom_mm": 4.0
  }
}
```

## 6. Next Follow-Ups
1. Visually confirm the 2-ring verification pass (`X = +33.0` center spin, `X = +132.0` 4-corner pauses) and run a true **outer-edge-peeling** (`<= 1.75 mm` stepover, `2 mm` stepdown, `4–5 mm/s`) hot-wax carve.
2. In the upcoming as-built config PR (coordinated with `wax-carver` Tasks 13–18): update `machine_config.json` (`lead_mm = 8.0`, `pivot_to_tip_mm = 122.56`, `l2 = 137.19`, `servo.neutral_s = 530`, `v_max.theta_rad_s ≈ 0.65`, `$23 = 3`, `r_limits_mm = [-34, 152.5]`) together with its unit tests, and run `scripts/safe-test.sh` + `scripts/safe-test.sh --node` in Linux/CI.

---

## 7. 2026-12-15 Post-Transport Anchors (Assumed) & Tilt Reading

The machine was transported and the Theta center-pin screw re-secured. One measurement was retaken; every other anchor is **assumed unchanged** from sections 2–3 and has not been re-verified:

| Anchor | Value | Status |
| :--- | :--- | :--- |
| Corner / wax top `Z` | **`124.00 mm` below `Z+`** (`Z(h) = -124.00` in `machine.jog`) → **`MPos Z = -123.0`** (`$27 = 1.0 mm` pull-off) | Re-measured after transport (supersedes a first reading of `118.0` / `MPos -117.0`, which left the tip floating `~5 mm` above the block) |
| Orbit center (`r = 0`) | `MPos X = +33.0` | Assumed |
| Square corners (`r = 99 mm`) | `MPos X = +132.0`, `Y = 34 / 123 / 214 / 305°` | Assumed |
| Edge midpoints / block rotation | `79 / 169 / 259 / 349°`, `-11.0°` | Assumed |
| Block | `140 × 140`, `36 mm` thick (re-measured 2026-12-14) | Assumed |

History of the wax-top anchor, for context: `MPos -116.5` (2026-12-14 corner metrology) → `MPos -127.0` (re-measure before the first face run) → `MPos -123.0` (this entry). Regenerate any program built on another value before running it.

### Servo Tilt Reading (one sample)
- At **`S700`** the tip held its point with carriage **`dX = +60.97 mm`, `dZ = -30.56 mm`** (the nominal `L1 = 122.56`, `90°/370 S` model predicted `dX +80.97`; Z matched).
- One reading fits several geometries: `L 122.56` with the tip `23.3 mm` off the shaft line at `31.7°`, or the tip on the shaft line with `L 76.1 mm` at `53.2°`. They diverge away from `S700`, by up to `24 mm` in Z at `S360`.
- Resolve with a 3-angle centre calibration (`scripts/tilt_calibrate.py --s 600 650 700`), or read it off `scripts/corner_tilt_gcode.py`: its header lists where the tip stops at each corner under each geometry.
- **Reach limits from this reading:** inward tilts at the corners (`X 132`) top out near `S664` before the carriage hits `X 182`; a hot `S700` pivot puts the carriage `30.6 mm` below the tip, so with the `-151.5` floor the tip must stay at `Z >= -120.9`: above the `-123.0` wax top, so `S700` cannot reach the wax at all. `S650` (`dZ -18.1`) reaches tip `Z >= -133.4` (`~10 mm` into the wax), `S600` (`dZ -8.4`) reaches `>= -143.1`.

## 8. 2026-12-15 Concave Cylinder Stock ("Bowl")

New stock installed in place of the square block: a cylinder 140 mm in diameter
(R 70) and 80 mm tall, with a concave (dished) top.

| Reading (software Z(h), from Z+) | MPos (+1 mm pull-off) |
|---|---|
| rim: -84.00 mm | Z -83.0 |
| centre: -94.00 mm | Z -93.0 |

- Dish depth 10 mm. Modelled as a spherical cap through the rim and the centre:
  radius (70² + 10²) / 20 = 250 mm. At r 35 that model puts the surface at MPos
  Z -90.53. A reading there would confirm the profile; a parabola differs by only
  ~0.04 mm at that radius, but a flat-bottomed or conical dish would not match.
- Centred on the orbit (MPos X 33.0) is assumed, as with the block.
- Melt inside the bowl runs to the centre. `scripts/polar_patterns.py --stock bowl`
  (the default) cuts outward through the rim where it can, and cuts the outer
  terraces before the inner ones.
- The theta dead wedge (Y 335.5..360.5) still leaves a 25° sector uncut on full rings.
- Cone level 1 (`bowl_cone_gcode.py`) faced the top flat at MPos Z -85.

### S360 lean trim (edge-flush run)

With the iron leaned to S360, the tip landed about 2 mm radially inward and 1 mm
higher than commanded. The vertical rim trace was exact, so the error is in the
lean compensation: the tilt model is a single S700 reading mirrored to S360. The
correction is carriage X +2.0, Z -1.0 at S360 on top of the model:
comp(360) = (-67.93, -6.07) becomes (-65.93, -7.07). It is applied by
`polar_patterns.py --tilt-trim 2 -1` (the default, only at `--tilt-trim-s 360`).

---

## 9. 2026-12-15 Live Session Ledger & Hardware Reliability Findings

For the full operational rules and script recipes derived from these runs, see [`docs/THERMAL_CARVING_PLAYBOOK.md`](../../docs/THERMAL_CARVING_PLAYBOOK.md) and [`docs/EXPERIMENTS.md`](../../docs/EXPERIMENTS.md).

### Verified Hardware Runs (2026-12-15)
| Run | Program | Outcome & Takeaways |
| :--- | :--- | :--- |
| Face peel L1 (hot) | `logs/peel/pitch6_10hz_d3w3_HOT_L1.nc` | **Completed `54,440 / 54,440` lines (`30.2 min`)**, zero errors. Proved `±6 S @ 10 Hz` rocking + outside-in layer-first peeling at `3×3 mm`. |
| Radial grooves (hot) | `logs/lines/grooves_hot.nc` | **Completed `43 / 43` lines (`110 s`)**, `1.0–1.5 mm` stepdown @ `2–4 mm/s` (`0.5 mm/s` plunge). Caught `M2` 32-slot drain timeout (>30 s → raised to `300 s`). |
| 4-corner vertical & `S360` lean (cold) | `logs/corners/corner_vertical.nc`, `corner_tilt.nc` | **Completed cleanly (`89.4 s` / `142.1 s`)**. At `S360`, tip tracked corner X and sat `~2 mm` low — eliminating both `ax = 0` and `nominal` (`+26.5 mm` high) and confirming physical radial offset `ax ≈ -23..-26 mm`. |
| Bowl rim trace (cold) | `logs/rim/rim_trace.nc` | **Completed `28 / 28` lines (`116.0 s`)**. Confirmed `MPos = switch_reading + 1 mm` (`-83` rim) and orbit centering `X = 33.0`. |
| Bowl sunburst (hot) | `logs/patterns/bowl_sunburst_HOT.nc` | **Completed `489 / 489` lines (`17.7 min`)**, 23 outward-flushing vertical rays (`Z -90 / -87.5`). Proved open-exit outward melt drainage works cleanly with zero pooling. |
| Bowl dome (hot, resumable) | `logs/cone/bowl_dome_HOT.nc` + `RESUME_L2R4` / `L2R6` | Completed **Levels 1–2 (`Z -87, -89`)** and Level 3 Rings 1–7 (`Z -91`, stopped at `X 87.5, Y 158.41°, Z -91.0`; `--resume 87.5 158.410 -91.0`). Continuous `6°` spiral blends ran smoothly; rocking melt reach required `--swing-credit 0.5` and outer ring start `r = 75.5`. |
| Deeper CCW outside-in sunburst (hot) | `logs/patterns/bowl_sunburst_f91_ccw_HOT.nc` | Completed **16 / 33 rays (`Y 329° → 179°`, `25m 32s`)** dropping in free air outside the wall (`X 112`, `Z -90..-95`) before USB disconnect at Ray 17 (`Y 169°`). |

### Two-Sided Tilt Fit (`S360` + `S700`)
Combining the observed `S700` offset (`+60.97, -28.56` after `-2 mm` Z correction) with the corner `S360` lean observation (`-67.93, -4.07`) in `scripts/box_corner_calibrate.py` (`solve_symmetric_pair`) separates all 3 parameters to **`0.37 mm` RMS**:
- `ax = -25.92 mm`, `az = -135.46 mm` (`L = 137.92 mm`), `deg_per_s = 0.16712` (`±28.4°` at `S360 / S700`).
- Still based on visual `~2 mm` Z estimates; run `scripts/tilt_calibrate.py` or `scripts/box_corner_calibrate.py` for sub-millimetre multi-angle calibration.

### Hardware & Firmware Failure Modes Observed Live
1. **MG90D servo GND wire disconnect under 10 Hz rocking:** During `bowl_dome_RESUME_L2R6`, the servo went limp and hung at `~45°` while `carver_r4` commanded `S536`. Root cause was a loose servo GND lead (also likely behind earlier `~3–5 mm` inward drift during rocking). Reconnecting GND restored full torque; add mechanical strain relief on the 3-pin servo harness (see `WIRING.md`).
2. **Uno R4 WiFi USB CDC hang & mid-run drop:** After ~1 h idle, `/dev/cu.usbmodem*` still enumerated (ESP32-S3 bridge alive) while RA4M1 stopped answering (`$I` timeout, `bossac` `No device found`) until USB was unplugged/replugged. Later, `bowl_sunburst_f91_ccw_HOT.nc` dropped USB at `25m 32s` (`Errno 6: Device not configured`).
3. **`ALARM:1 (Pn:Z)` during fast retract:** Tripped at `Z -81.51` while lifting out of `Z -91.0` after e-stop (possible Z limit switch EMI/bounce during rapid Z move).
4. **Streaming safety traps (fixed in `scripts/stream_gcode.py`):**
   - `G10 L20 P1 X0 Y0 Z0` in MPos programs shifts `WCO` when run with `--no-home` → forbidden in MPos programs and blocked by mandatory `$#` = `[G54:0.000,0.000,0.000]` + `G10` check.
   - Tilted e-stop recovery must retract to `Z -10` and wait for `Idle` **before** commanding `M3 S530`.
   - Never run `G0 Z-10` after a board reset (`MPos = 0,0,0`) — use `$H` (`Z → Z+`) or manual power-off lift.


# Thermal Wax Carving Playbook

Operational reference and physical lessons learned across hardware bring-up (`feat/uno-r4-firmware-bench`) and live wax carving experiments (`feat/wax-carve-experiments`) on the 3-DOF polar thermal carver (`carver_r4` on Arduino Uno R4 WiFi).

For chronological metrology readings, raw corner tables, and per-session logs, see [`machine/firmware/CALIBRATION_LOG.md`](../machine/firmware/CALIBRATION_LOG.md). For pinouts, jumpers, and electrical strain-relief notes, see [`machine/firmware/WIRING.md`](../machine/firmware/WIRING.md). For the script catalog and CLI recipes, see [`docs/EXPERIMENTS.md`](EXPERIMENTS.md).

---

## 1. Machine Quick Reference

Three stepper axes driven by TMC2209 drivers at **1/8 microstepping** (zero MS1/MS2/MS3 jumpers) on CNC Shield v3.0, plus an MG90D-270 pitch servo on **Pin D13 (`SpnDir`)**:

| Axis | Physical motion | Verified scale | Max rate | Soft envelope |
| :--- | :--- | ---: | ---: | :--- |
| **`X` (`r`)** | Radial carriage (20T GT2 belt) | `$100 = 40.000 steps/mm` | `60 mm/s` | `0.5 .. 181.5 mm` (`$130 = 182.0`) |
| **`Y` (`θ`)** | Turntable drum (534:20 GT2 belt), **CW on `+Y`** | `$101 = 118.667 steps/deg` | `37.26 °/s` (`$111 = 2235.395`) | `0.5 .. 335.5°` (`$131 = 336.0`) |
| **`Z` (`h`)** | Vertical **`T8×8` (8 mm lead, 4-start)** screw | **`$102 = 200.000 steps/mm`** | `15 mm/s` | `Z >= -151.5` (or `-157.0` with lowered iron; `$132`) |
| **`S` (`φ`)** | MG90D-270 pitch in `X–Z` plane | `M3 S`, `S = (µs − 500) / 2` | Stepped in G-code | `S160 .. S870` (`820 .. 2240 µs`) |

### As-Built Soldering Iron Geometry
- **Chisel tip:** `~3.75 mm` wide along the ring (`θ`), `~3.0 mm` radial melt width, **`~7 mm` heated length**.
- **Cold barrel:** above the `7 mm` heated tip, the shaft/barrel is cold and wider than the chisel. Any vertical wall taller than **`6 mm`** risks barrel rubbing (`SHANK_COLLISION` in studio audit).
- **Lever arm (`L1`, servo shaft → hot tip):** nominally `122.56 mm` (shifts with clamp seating; `~135 mm` after re-clamping higher/lower) vs `60 mm` assumed in the original CAD (`L2 = 137.19 mm` toward handle). Studio 3D arm poses remain approximate until the as-built config PR lands.

---

## 2. Coordinates, Homing & Anchor Discipline

- **Homing mode (`$23 = 3`, `$144 = 2`, `$27 = 1.0`):**
  - `$H` homes **`Z → Z+` (top switch)** and **`X → X-` (inner switch)**, then pulls off `1.0 mm`.
  - **`Y` (`θ`) is homed manually (`$144 = 2`):** place the drum gently against the **`Y = 0` stop-block mark** before running `$H`. StallGuard4 on Y works at low speed (`230 steps/s`) but failed at homing speed due to blocking `1.4 ms` `Serial1` reads inside `delayMicroseconds()` (see `CALIBRATION_LOG.md` §4).
- **Pull-off conversion rule (verified exact by the bowl rim trace):**
  $$\text{MPos} = (\text{reading from switch in } \texttt{machine.jog}) + 1.0\text{ mm}$$
  Example: `Z(h) = -84.00` below `Z+` → `MPos Z = -83.0`; `X = +34.0` from `X-` → **`MPos X = +33.0`** (orbit center `r = 0`).
- **Theta sense & dead wedge:**
  - `+Y` rotates the drum **clockwise** seen from above (a larger `Y` brings a smaller stock angle under the tip; text/asymmetric targets must use `--theta-sense cw` so they don't mirror).
  - Usable `Y ∈ [0.5°, 335.5°]` leaves a **`~25°` unreachable dead wedge**. The carriage can cross past center (`X = 33 − r`) only for **`r <= 32.5 mm`**; beyond that, every full-ring pattern leaves a `25°` uncut sector. Orient asymmetric features (e.g., face chin at `259°` CW) so the dead wedge falls on background.
- **Re-measure `Z` after EVERY transport, clamp touch, or stock change:**
  - Across sessions, `X` (`33.0`) and `θ` stayed stable through transport, while `Z_top` shifted `5–10 mm` (`-116.5 → -127.0 → -123.0 → -83.0`). Never trust a stale `Z_top` on a hot iron — re-measure and run an `AIR15`/`AIR28` dry pass first.

---

## 3. Servo Tilt Kinematics & Rocking ("Vibration")

| Command | Pulse | Pose | Notes |
| :--- | ---: | :--- | :--- |
| `S160` | `820 µs` | Flat outward | Hard clamp min |
| `S360` | `1220 µs` | "45° outward" | Actually `~28–32°` true; reaches corners & bowl rim (`X ≈ 33–65`) |
| `S530` | `1560 µs` | **Vertical down** | Neutral pose (`φ = 0°`) |
| `S700` | `1900 µs` | "45° inward" | Actually `~28–32°` true; cannot reach square corners (`X 193 > 182`) or `-123` square top (`Z -155.6`) |
| `S870` | `2240 µs` | Flat inward | Hard clamp max |

### Key Tilt Findings
1. **The tip sits ~23–26 mm off the servo rotation axis (`ax`):**
   - A single `S700` reading (`dX = +60.97, dZ = -30.56`) leaves `(ax, az, deg_per_s)` underdetermined and diverges by up to `24 mm` in Z when mirrored to `S360`.
   - Testing `S360` on the square corners ruled out `ax = 0` and `nominal` (both predicted `+26.5 mm` high; real tip was `~2 mm` low).
   - Combining symmetric `S360` + `S700` readings gives a closed-form 3-parameter fit (`scripts/box_corner_calibrate.py`: `ax ≈ -25.9 mm, az ≈ -135.5 mm, 0.167°/S`, **0.37 mm RMS**). On the bowl rim `S360` edge-flush pass, an empirical carriage trim (`--tilt-trim 2 -1`) dialled in tip contact cleanly.
   - For high-precision multi-angle tilted cuts, run a 3-angle interactive `scripts/tilt_calibrate.py --s 600 650 700` (or `box_corner_calibrate.py`).
2. **Tip-safe pivot ordering (`tilt_kinematics.pivot_lines`):**
   - Increasing tilt (`S` rising): step **servo first**, then move carriage.
   - Decreasing tilt (`S` falling): move **carriage first**, then step servo.
   - Every half-step keeps the tip at or above the target point, never below it.
3. **Servo rocking (`±6 S @ 10 Hz`):**
   - Splits ring/ramp moves into `0.05 s` segments alternating `M3 S524` and `M3 S536` (~20–40 lines/s, handled cleanly by `carver_r4`'s 32-slot buffer).
   - **Real melt reach is less than geometric swing:** count only **50% of the rocking swing** (`--swing-credit 0.5`) when computing overlap or outer-edge contact, otherwise thin wax lips remain uncut.
   - **Watch servo heat & wiring:** sustained 10 Hz rocking vibrates Dupont connectors loose (a loose MG90D GND lead dropped torque mid-dome and caused gradual inward drift before letting the iron hang at ~45°). Secure the 3-pin servo lead with strain relief, and verify `S524 / S530 / S536` symmetry in cold air if rings drift radially.

---

## 4. Thermal Wax Physics: Rules That Actually Work

Almost every failure mode in hot-wax carving comes from **trapped molten wax refreezing** or **cold-wax side loads stalling the servo**:

1. **Always give molten wax an open exit (gravity + push):**
   - **What fails:** blind dots (`poke_grid`) pool and freeze into raised rims; flat closed rings drag wax into refrozen ridges along the path.
   - **What works:** cuts that slope downhill toward an open edge, radial strokes that push straight out past the outer wall (`bowl_sunburst_HOT.nc` finished all 23 rays cleanly in 17.7 min; `bowl_sunburst_f91_ccw_HOT.nc` cut 16/33 deeper outside-in rays cleanly before USB drop), and layer-first outside-in peeling (`pitch6_10hz_d3w3_HOT_L1.nc` finished all 54,440 lines in 30.2 min; `bowl_dome_HOT.nc` cut Levels 1–2 and half of Level 3 cleanly).
   - Put a drip tray underneath whenever melt flushes off the outer cylinder wall.
2. **The peel rule:**
   - Enter wax from **free air** or sideways off an **already-open channel** so one side of the tip always faces empty space.
   - Never plunge straight down into solid wax except at true melt speed (**`0.5 mm/s`**).
   - On a dished bowl, bowl-air drop-ins stop working once `Z <= Z_center` (`-93.0`); below that depth, drop in free air outside the rim (`r = 79 mm`, `X 112`), cut inward at `3 mm/s`, and flush straight back out at `6 mm/s`.
3. **Layer-first, outside-in, conservative parameters:**
   - Finish each depth level across all rings before stepping down so walls stay short.
   - **Stepdown:** `1.0 mm` for full radial slots (`sunburst`, `grooves`), `1.5–3.0 mm` for open-side peel rings (deeper loads the MG90D servo).
   - **Stepover:** `<= 1.75 mm` unrocked, or `3.0–3.5 mm` with `±6 S @ 10 Hz` rocking.
   - **Feed:** `3–5 mm/s` on open peel rings (`2–3 mm/s` for full-width radial chisel pushes; `0.5 mm/s` vertical plunge).
   - **Continuous spiral blends (`--blend-deg 6`):** blend ring transitions over 6° of drum rotation at ring speed to eliminate 3 s dwell marks between rings.
4. **Cold-barrel depth cap:**
   - Vertical walls: cap at **`<= 6 mm`** (`7 mm` heated tip − `1 mm` margin).
   - Leaned bevels: cap at `~7·cos(φ) − 0.3 mm`, and make the bevel **~9° flatter** than the iron lean angle so the cold barrel lifts away from the face.
   - Terrace dead-wedge ring ends inward by `2 mm` per level (`--terrace-mm 2`) so the barrel never rubs a sheer vertical fin.

---

## 5. G-Code, Streaming & Safety Protocol

### G-Code Invariants (Checked Before Every Run)
- `G21 G90 G93 G54` (inverse-time feed for multi-axis & rocking moves; `G94` ok for pure-Z pokes).
- **Never emit `G10 L20 P1 X0 Y0 Z0`** in MPos files: with `--no-home`, it overwrites `WCO = current MPos` and shifts the entire job.
- Rapids move **one axis at a time**, always at safe clearance height after a vertical retract.
- First lift out of a freshly cut groove is a controlled `G1` move (studio flags rapids starting against a fresh wall as collisions).
- Every hot program should have an **`AIR15` / `AIR28`** cold dry-run twin lifted at least `relief_depth + 5 mm` above the wax.

### Pre-Run & E-Stop Checklist
1. **Verify firmware & offset:** `scripts/stream_gcode.py` probes `$I` (`[VER:1.1f.CarverR4:]`) and refuses to move unless `$#` reports **`[G54:0.000,0.000,0.000]`**.
2. **Never guess `Y` state (`$144 = 2`):**
   - If you reset the drum to the `Y = 0` stop mark (or after any e-stop / reset), **always run `$H`** (omit `--no-home`).
   - Use `--no-home` **only** if the previous run finished cleanly without e-stop and nobody touched the drum.
3. **Never leave a hot iron unattended** — keep motor power switch within reach.
4. **E-stop & recovery:**
   - `Ctrl-C` in `scripts/stream_gcode.py` sends immediate feed-hold + soft reset (`!` + `0x18`).
   - **Record `MPos` (`?`) before lifting** (for `--resume X Y Z`).
   - Unlock (`$X`), lift straight up (`G90 G94 G0 Z-10.000`), and **wait for `Idle` at `Z -10` BEFORE commanding `M3 S530`** if the iron was tilted.
   - If the board reset (`MPos` reads `0,0,0`), **never send `G0 Z-10`** (that drives downward!) — lift with motor power off or run `$H` (`Z → Z+` goes straight up first).
   - If resuming mid-ring (`bowl_cone_gcode.py --resume X Y Z`), verify sweep direction from consecutive G-code `Y` lines (`--resume-back-deg 2` enters `2°` behind in open groove).
5. **Known firmware edge cases:**
   - `M2` waits for the 32-slot planner queue to drain (`scripts/stream_gcode.py` uses a `300 s` timeout on `M2`, `60 s` on other lines).
   - `gcode_parser.h`'s `checkSoftLimits()` currently adds `±2 mm` slop past `$130..$132` (tracked for the upcoming config/firmware PR).

---

## 6. Simulation Studio & Testing Policy

- **Previewing custom toolpaths:** run the server (`[::1]:8000`) and open `http://localhost:8000/?toolpath=<name>.json` (files live in gitignored `static/toolpaths/`), then press **Carve to End**.
- **Headless collision audit:** `scripts/audit_collisions.mjs` checks wax collisions, rapids in wax, and `SHANK_COLLISION` (now supports concave bowl stock via `dish_depth_mm`).
- **Pre-PR test policy (`AGENTS.md`):** all Python and Node tests must run through `scripts/safe-test.sh` and `scripts/safe-test.sh --node` on Linux/CI (macOS lacks Linux `flock`/`/proc`/`ulimit -v`, and the node lane needs `npm ci` + cached Playwright Chromium 1255). Keep `machine_calibration.json` untracked at repo root so `tests/test_machine_drivetrain.py` passes against default `machine_config.json`.

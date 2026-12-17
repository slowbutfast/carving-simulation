# Wax Carving & Calibration Scripts Catalog

Reference index for the experimental G-code generators, calibration utilities, and live streamer added across `feat/uno-r4-firmware-bench` and `feat/wax-carve-experiments`.

All generated `.nc` programs and preview PNGs write into gitignored `logs/`; studio simulation payloads write into gitignored `static/toolpaths/`.

> **Safety reminder:** Always check [`docs/THERMAL_CARVING_PLAYBOOK.md`](THERMAL_CARVING_PLAYBOOK.md) before running hot. Re-measure `Z_top` after moving the rig or changing stock, confirm `$#` reports `[G54:0.000,0.000,0.000]`, and stream cold `AIR15`/`AIR28` first.

---

## 1. Streaming & Live Hardware Control

| Script | Purpose | Typical Usage |
| :--- | :--- | :--- |
| [`scripts/stream_gcode.py`](../scripts/stream_gcode.py) | Safe `carver_r4` G-code streamer with `$I` probe, mandatory `G54=0` check, `G10` guard on `--no-home`, `$H` homing, `300 s` `M2` drain timeout, and `Ctrl-C` e-stop (`!` + `0x18`). | `.venv/bin/python scripts/stream_gcode.py --program logs/patterns/bowl_sunburst_HOT.nc` |
| `machine.jog` (`bench_calibrate.ino`) | Interactive keyboard jogger with live StallGuard4 HUD and soft-limit arming (uses local untracked `machine_calibration.json` overlay). | `.venv/bin/python -m machine.jog --port /dev/cu.usbmodemF0F5BD52BC702` |

---

## 2. Calibration & Verification Scripts

| Script | Purpose | Key Options / Notes |
| :--- | :--- | :--- |
| [`scripts/tilt_kinematics.py`](../scripts/tilt_kinematics.py) | `TiltModel` kinematics (`ax`, `az`, `deg_per_s`), tip-safe `pivot_lines()` step ordering, and cold pivot-in-place bench generator. | `show --cal <json>` / `bench --cal <json> --ref-z -100 --points 33 53 13 -o logs/tilt/bench.nc` |
| [`scripts/tilt_calibrate.py`](../scripts/tilt_calibrate.py) | Interactive cold 3-angle center tilt calibration (`X/Z` jog onto a raised center dot at multiple `S` values); fits `(deg_per_s, ax, az)` and saves `tilt_calibration.json`. | `.venv/bin/python scripts/tilt_calibrate.py --ref-z -100 --s 600 650 700` (`--dry-run` first) |
| [`scripts/box_corner_calibrate.py`](../scripts/box_corner_calibrate.py) | Interactive cold corner-to-corner calibration at `90°` (`S530`) and `45°` outward (`S360`) with **zero `Y` commands** (for clamped/manual-index drum); includes exact closed-form symmetric `S360 + S700` solver. | `.venv/bin/python scripts/box_corner_calibrate.py` (`--dry-run` supported) |
| [`scripts/corner_tilt_gcode.py`](../scripts/corner_tilt_gcode.py) | Cold 4-corner registration & outward `S360` lean test with multi-candidate high-Z safety bracketing so unknown geometry cannot plunge into wax. | `--tilt-s 530` (vertical check) or `--tilt-s 360` (outward lean); `--cal <json>` replaces bracket |
| [`scripts/rim_trace_gcode.py`](../scripts/rim_trace_gcode.py) | Cold rim height & centering verification trace for the `R = 70 mm` bowl stock (pauses 2 s at `Y 0.5 / 90.5 / 180.5 / 270.5 / 335.5` and back). | `--side top` (default, `X103 Z-81`) or `--side outside` (`X105 Z-85`) |
| [`scripts/line_test_gcode.py`](../scripts/line_test_gcode.py) | X/Z-only radial groove melt-rate test (zero `Y` commands, 4 grooves with tunable `depth:stepdown:feed`). | `.venv/bin/python scripts/line_test_gcode.py --x-from 100 --x-to 20 -o logs/lines/grooves_hot.nc` |

---

## 3. Carving & Pattern Generators

| Script | Target Stock | What It Generates | Key Flags & Studio Preview |
| :--- | :--- | :--- | :--- |
| [`scripts/peel_rough_gcode.py`](../scripts/peel_rough_gcode.py) | Square block (`140×140×36 mm`) | Layer-first outside-in bas-relief roughing of `demo_head.stl` with optional `±6 S @ 10 Hz` rocking, center checks, and pivot-in-place tilts. Completed Level 1 hot (`54,440` lines, `30.2 min`). | `--pitch-amp-s 6 --pitch-hz 10 --theta-sense cw --center-check level` |
| [`scripts/bowl_cone_gcode.py`](../scripts/bowl_cone_gcode.py) | Concave cylinder ("bowl", `R = 70 mm`, rim `-83`, center `-93`) | Faces the dished bowl into a raised **cone** or **dome** using continuous 6°-blended rocking rings (`--blend-deg 6`), stepped dead-wedge fins (`--terrace-mm 2`), optional tilts, and mid-ring resume. | `--shape dome --face-z -85 --tilts 0 --first-ring-out 5.5 --resume X Y Z` |
| [`scripts/polar_patterns.py`](../scripts/polar_patterns.py) | Both `bowl` (default) and `box` | Unified generator writing both machine G-code (`--gcode`) and matching Studio playback JSON (`--sim static/toolpaths/<name>.json`): **`sunburst`**, **`edgeflush`** (`S360` outward-flushing bevel), **`vibechamfer`** (rocking ring/stroke chamfer), **`chamfer`**, **`staircase`** (box), **`terraces`** (bowl), and **`text`** (e.g. `MAYA`). | `http://localhost:8000/?toolpath=<name>.json`<br>`--face-z -85`, `--tilt-trim 2 -1`, `--swing-credit 0.5`, `--theta-sense cw`, `--order ccw\|cw`, `--allow-deep` |
| [`scripts/poke_grid_gcode.py`](../scripts/poke_grid_gcode.py) | Square block | Grid or hex lattice of slow (`0.5 mm/s`) vertical thermal pokes with optional tilted `S700` dead-wedge pokes. | `--pattern grid\|hex --pitch 10 --depth 5 --wax-top -123 --wedge-tilt-s 0` |
| [`scripts/gesture_gcode.py`](../scripts/gesture_gcode.py) | Air / demo | X/Z/S kinetic air-drawing & gaze-lock gesture demos (`pivot`, `gaze`, `heart`, `spiro`, `rose`, `infinity`, `spiral`, `star`), zero `Y` commands. | `.venv/bin/python scripts/gesture_gcode.py <subcommand> --help` |

---

## 4. Common Recipes

### Cold rim check before carving the bowl
```bash
.venv/bin/python scripts/rim_trace_gcode.py -o logs/rim/rim_trace.nc
.venv/bin/python scripts/stream_gcode.py --program logs/rim/rim_trace.nc
```

### Generate & preview a bowl sunburst (air + hot + studio JSON)
```bash
.venv/bin/python scripts/polar_patterns.py sunburst \
  --face-z -85 --from-center -1 --order cw \
  --gcode logs/patterns/bowl_sunburst_HOT.nc \
  --sim static/toolpaths/bowl_sunburst.json

# Cold dry run (+15 mm higher):
.venv/bin/python scripts/polar_patterns.py sunburst \
  --face-z -70 --rim-z -68 --center-z -78 --from-center -1 --order cw \
  --gcode logs/patterns/bowl_sunburst_AIR15.nc
```

### Resume a stopped bowl dome carve from recorded `MPos`
```bash
.venv/bin/python scripts/bowl_cone_gcode.py \
  --shape dome --face-z -85 --tilts 0 \
  --resume 87.5 158.410 -91.0 \
  -o logs/cone/bowl_dome_RESUME_L3R8.nc
```

### Headless studio collision audit
```bash
node scripts/audit_collisions.mjs
```

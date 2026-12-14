# Hardware bring-up (Uno R4 WiFi)

How to take the electronics from a bare bench setup (no limit switches wired yet) through calibration, homing, air cut, and a first cut on scrap wax. Work through **Phase A** on the desk first, then **Phase B** once physical X and Z limit switches are mounted.

None of this is run by the automated test suite; every `machine` test runs against emulators in `machine/transport.py` (`FakeGrbl`, `FakeTmc2209`, `FakeBenchArduino`).

Related documents:
- [`README.md`](README.md): sketch layout, `arduino-cli` / Arduino IDE build & flash, `carver_r4` settings.
- [`WIRING.md`](WIRING.md): Uno R4 WiFi + CNC Shield v3.0 pinout, 3× TMC2209 @ 1/8 (no jumpers), `Serial1` pure-UART wiring, D13 servo, `Vref`.

Port names below are examples: on macOS the Uno R4 WiFi is typically `/dev/cu.usbmodemXXXX`; on Linux `/dev/ttyACM0`.

---

## Phase 0 — Software only (no hardware)

```bash
pip install -r requirements-machine.txt                      # pyserial
python -m machine.grbl_settings -o grbl_settings.txt         # inspect generated $ settings
python scripts/export_frames.py -o frames.json               # default demo (demo_head_box), float64
echo '{"servo_neutral_s": 500.0}' > /tmp/cal.json            # placeholder until Phase A4
python -m machine.postprocess frames.json --calibration /tmp/cal.json -o demo.nc
python -m machine.sender --dry-run --yes-heater-ready --allow-unverified \
    --calibration /tmp/cal.json demo.nc
```

**Warnings:**
- **Never send a `.nc` program built with the placeholder calibration to the machine.**
- Never post-process the server's `/result` download (its `t` is float32). Always use `scripts/export_frames.py`.

---

## Phase A — Switchless Electronics Bench Bring-Up (No Limit Switches Needed)

### A1. Mechanical & electrical sanity (motor power OFF first)

1. Confirm **zero MS1/MS2/MS3 jumpers** are installed under all three TMC2209 drivers (`1/8` microstepping = `1,600` microsteps/rev).
2. Confirm TMC2209 orientation (`EN` matches `EN` on the CNC Shield v3.0) and trim `Vref` to ~**0.70–0.80 V** (`~500–600 mA RMS`) per [`WIRING.md`](WIRING.md).
3. Confirm `Y` TMC2209 pure-UART wiring: Uno `D0` direct to `PDN_UART`, Uno `D1` via **1 kΩ** resistor to `PDN_UART`, **`DIAG` unplugged**.
4. Confirm MG90D-270 servo signal is on **D13 (`SpnDir`)** with external 5 V power + common GND.

### A2. Smoke test (`bench_smoke.ino`)

Flash [`sketches/bench_smoke/bench_smoke.ino`](sketches/bench_smoke/bench_smoke.ino) (board: **Arduino UNO R4 WiFi**), then turn on motor power.

**Expect:**
- All three NEMA 17 motors turn smoothly back and forth (X/Z 1 rev, Y 3 revs) in quiet StealthChop with no buzzing or missed steps.
- The servo sweeps continuously without resetting the Uno R4 WiFi.

### A3. Pure-UART Theta stall threshold tuning (`bench_stall_uart.ino`)

Flash [`sketches/bench_stall_uart/bench_stall_uart.ino`](sketches/bench_stall_uart/bench_stall_uart.ino) and open Serial Monitor at `115200` baud (newline).

**Expect:**
- Prints `UART OK (0x21) - Pure UART stall-reverse active (no DIAG wire).`
- Prints live `SG=...` while spinning at the bench-verified **`2600 steps/s`** default.
- Bench-verified values recorded in `machine_config.json` and `carver_r4`: **`$140 = 180`** (`sg_trip_threshold`) at **`$145 = 2600 steps/s`** (`stall_speed_steps_s`). Type `c 400` to re-check at reduced homing current (`$141 = 400 mA`) if mechanics or belt tension change.

### A4. Switchless bench calibration (`bench_calibrate.ino` + `machine.bench`)

Flash [`sketches/bench_calibrate/bench_calibrate.ino`](sketches/bench_calibrate/bench_calibrate.ino), then run:

```bash
python -m machine.bench calibrate --port /dev/cu.usbmodemXXXX
```

It guides you through:
1. **1-rev microstep check (`REV X/Y/Z 1`):** Put a piece of tape on each motor shaft and confirm `1,600` microsteps equals an exact `360°` turn (catches 0.9° motors or stray jumpers immediately).
2. **Axis direction polarity (`$3`):** Confirms `+X` moves outward, `+Y` turns away from the stop block, `+Z` moves upward—recording GRBL's `$3` bitmask automatically without rewiring any motor. *(Verified on hardware: default non-inverted Z moves UP on `+Z`.)*
3. **Ruler/protractor steps-per-unit:** Commands `50 mm` (`r`), `40 mm` (`h`), and `90°` (`theta`), asks for measured travel, enforces the `0.9–1.1` discrete-mismatch guard on `r`/`h`, and writes verified `steps_per_unit`.
4. **Servo neutral (`SERVOUS`):** Steps the D13 servo in microseconds (`500–2500 µs`) until the cutter is vertical and converts directly to GRBL `servo.neutral_s = (neutral_us - 500) / 2`.
5. **Writes `machine_calibration.json`** (all steps/unit, `$3` `direction_invert_mask`, and `servo.neutral_s` verified).

For ad-hoc bench commands or testing switches later, you also have:
```bash
python -m machine.bench shell  --port /dev/cu.usbmodemXXXX
python -m machine.bench stall  --port /dev/cu.usbmodemXXXX --speed 2600 --threshold 180 --rms-ma 400
python -m machine.bench limits --port /dev/cu.usbmodemXXXX
```

### A5. Flash production `carver_r4` & verify switchless GRBL mode

No wires need to change! Flash [`sketches/carver_r4/carver_r4.ino`](sketches/carver_r4/carver_r4.ino), open `115200` baud to verify the `Grbl 1.1f ['$' for help]` banner, then apply **bench-safe** settings (`$20=0, $21=0, $22=0`, plus your calibrated `$3` and `$100–$102`):

```bash
python -m machine.grbl_settings --bench --apply --port /dev/cu.usbmodemXXXX
```

Verify on the desk (Serial Monitor or `python -m machine.calibrate --bench --port /dev/cu.usbmodemXXXX`):
1. Send `$SG` → confirm `[TMC:VER=0x21 SG=... THR=180]` (and `$$` shows `$140=180`, `$145=2600.000`).
2. **Servo hold check:** send `M3 S<neutral>`, `G0 X1`, `G4 P2` → confirm the D13 servo moves to neutral and **stays stiff** through `G0` and `G4` (confirms `$32=0`).
3. **Small bench jogs:** `$J=G91 X5 F600`, `$J=G91 Z5 F300`, `$J=G91 Y10 F600` → confirm smooth direction and exact distance.

---

## Phase B — Full Machine Switches, Homing & Scrap Wax

Once the mechanical frame and X (`D9`) + Z (`D11`) limit switches are wired:

### B1. Wiring check (motor power off)

Press each switch by hand, send `?`, and read the `Pn:` field:
- `r` switches (`Switch_SS-5GL:1/:2` on D9) → `Pn:X`
- `h` switches (`Z_Home_Switch`, `Switch_SS-5GL:3` on D11) → `Pn:Z`
- `theta` uses pure-UART `Serial1` (`$SG` shows `VER=0x21`); if using the optional D10 switch fallback, set `$144=1` and check `Pn:Y`.

### B2. Apply production settings (limits & homing ON)

```bash
python -m machine.grbl_settings --apply --port /dev/cu.usbmodemXXXX
```

Confirm `$$` shows `$20=1`, `$21=1`, `$22=1`, `$32=0`, and your calibrated `$3`, `$100–$102`.

### B3. Home (`$H`)

Keep a hand on reset (`Ctrl-X` or Uno reset button) and send `$H`:
- **Cycle 0:** `h` (`Z`) rises to the top `Z_Home_Switch` (D11) first.
- **Cycle 1:** `r` (`X`) seeks the outer rail switch (D9).
- **Cycle 2:** `theta` (`Y`) turns alone toward the stop block at reduced current (`$141`), stops cleanly via pure-UART `SG_RESULT < $140`, pulls off `$27`, and restores `$142` run current.
- `?` reports `Idle`.

### B4. Full travel calibration

```bash
python -m machine.calibrate --port /dev/cu.usbmodemXXXX
```

Measures `r`/`h`/`theta` travel spans (with `0.9–1.1` guard), refines `theta` 180° ratio, confirms live `M3 S<n>` servo neutral, and updates `machine_calibration.json`. Then re-apply `python -m machine.grbl_settings --apply --port /dev/cu.usbmodemXXXX` so `$130–$132` match measured travel.

### B5. Air cut, then scrap wax

```bash
python -m machine.postprocess frames.json -o demo.nc
python -m machine.sender --port /dev/cu.usbmodemXXXX --yes-heater-ready demo.nc
```

*(No `--tmc-port` flag is needed—`carver_r4` manages the `Y` TMC2209 directly over `Serial1`.)*

Run an **air cut first** (no stock, heater off, hand on reset) to verify links clear the stock height and `theta` never approaches the stop block, then run **scrap wax** with the heater on and compare actual vs. planned duration.

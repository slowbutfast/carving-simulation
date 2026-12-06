# Controller firmware

We run a stock GRBL 1.1 fork that retimes the spindle PWM output to ~50 Hz,
so `M3 S<n>` drives the tilt servo instead of a spindle. **No firmware source is
vendored in this repository**; this directory records the fork, the small
`config.h` edits and how to build and flash it.

Once it's flashed, follow [`BRINGUP.md`](BRINGUP.md) step by step: settings, wiring
check, servo hold, jog directions, homing, calibration, air cut, then scrap wax.

## Chosen fork

- **Repository:** <https://github.com/vankesteren/grbl-servo>
- **Branch:** `servo` (the default branch)
- **Pinned commit:** `478583c245b2ce7780f3fe04e84abf4c8e778715`
- **Licence:** GPLv3 (see the fork's `COPYING`)
- **Last servo commit:** 2021-12-29
- **Target:** Arduino Uno R3 supported

The fork re-implements the spindle PWM on the Uno's 8-bit Timer2 as a ~50 Hz
servo pulse train. The pulse width is set by `M3 S<n>` and cleared by `M5`.
Our MG90D-270 servo takes 500–2500 µs over 270°, so an `S` word maps linearly
across that range (see the measured `servo.neutral_s` in
`machine_calibration.json`).

## Our `config.h` changes

Edit the fork's `config.h` before building:

1. **Variable spindle for the servo.** Define `VARIABLE_SPINDLE` so GRBL emits
   a PWM signal in response to `M3 S<n>` rather than only on/off spindle
   enable. On the Uno this moves the **Z-limit input to D12 and the spindle
   PWM output to D11** (see `WIRING.md` — the CNC Shield silkscreen is then
   wrong for both pins).

2. **Three separate homing cycles.** Comment out the default
   `HOMING_CYCLE_0 = (1<<Z_AXIS)` / `HOMING_CYCLE_1 = (X|Y)` pair and use one
   axis per cycle so each axis homes alone:

   ```c
   #define HOMING_CYCLE_0 (1<<Z_AXIS)   // h first: lift the cutter clear
   #define HOMING_CYCLE_1 (1<<X_AXIS)   // r second
   #define HOMING_CYCLE_2 (1<<Y_AXIS)   // theta last, alone
   ```

   h homes first so the tool is at the top before anything else moves. theta
   homes alone so r's motion (and any supply sag it causes) cannot
   false-trigger theta's StallGuard4 DIAG signal.

3. **Homing directions.** `$23` encodes the direction masks, generated from
   `machine_config.json`:

   - **r** (`X`) homes toward **max**, the outer rail stop.
   - **h** (`Z`) homes toward **max**, the top `Z_Home_Switch`, clear of the
     stock.
   - **theta** (`Y`) homes toward **min**, the stop block.

   Do not invert the direction bits by hand; let `machine.grbl_settings` write
   `$23`.

4. **Servo pulse range.** In the fork's `servo_control.c` the pulse mapping is
   set for the MG90D-270: **500 µs at one end, 2500 µs at the other**, spanning
   270°. Keep that range; the neutral `S` value is measured by
   `machine.calibrate`, not hard-coded here.

## Build and flash

1. Install the Arduino IDE and its AVR core (Arduino Uno / ATmega328P).
2. Clone the fork at the pinned commit:
   ```bash
   git clone https://github.com/vankesteren/grbl-servo
   cd grbl-servo
   git checkout 478583c245b2ce7780f3fe04e84abf4c8e778715
   ```
3. Apply the `config.h` edits above.
4. Build the `grbl` sketch and upload it to the Uno (Arduino IDE: *Upload*, or
   `arduino-cli compile --fqbn arduino:avr:uno grbl` then `arduino-cli upload`).
5. Open the serial monitor at 115200 baud and confirm the `Grbl 1.1` banner.
6. Apply the generated `$` settings once, interactively:
   ```bash
   python -m machine.grbl_settings --apply --port /dev/ttyACM0
   ```
   Then verify `$$` matches the generated file.

## Why `$32=0` (spindle mode, not laser mode)

GRBL's laser mode (`$32=1`) forces the PWM output to zero whenever the machine
is not cutting: on every `G0` rapid, during a `G4` dwell, and at idle. That
would drop the servo signal on every rapid, and the preamble's
`M3 S<neutral>` followed by `G4` would never actually reach neutral. Spindle
mode (`$32=0`) holds the ~50 Hz pulse through `G0`, `G4` and idle, so the tilt
stays where it was commanded.

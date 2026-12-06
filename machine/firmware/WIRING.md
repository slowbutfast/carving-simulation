# Wiring

GRBL's axis letters map to the machine's joints as **X = `r`** (mm), **Y =
`theta`** (degrees) and **Z = `h`** (mm). The Arduino Uno R3 sits on a CNC
Shield V3; `r` and `h` use A4988 drivers, and `theta` uses a TMC2209.

## Limit inputs

Every endstop input is **normally-open** and the two switches on that axis are
wired **in parallel**, so pressing either one pulls the input low. Fit a
**~0.1 µF** capacitor from each input to GND to filter switch bounce and
induced noise on the long leads. GRBL is configured normally-open with the
internal pull-ups (`$5=0`).

| Joint | GRBL axis | Limit input | Switches (CAD parts) |
| :--- | :--- | :--- | :--- |
| `r` | X | X limit | `Switch_SS-5GL:1` (inner rail end) and `Switch_SS-5GL:2` (outer rail end), in parallel |
| `h` | Z | Z limit | `Z_Home_Switch` (top) and `Switch_SS-5GL:3` (bottom, by `Z_Bottom_Switch_Clamp_U_PLA`), in parallel |
| `theta` | Y | Y limit | TMC2209 `DIAG` (stall homing); the CAD `Orbit_Limit_Switches` are the switch fallback |

So all four endstop parts appear on the two switch inputs: `Switch_SS-5GL:1`
and `Switch_SS-5GL:2` on `r`, `Z_Home_Switch` and `Switch_SS-5GL:3` on `h`.

## TMC2209 (`theta`) stall homing

- Jumper the TMC2209 **`DIAG`** output to the **Y-limit input** (the `theta`
  limit). GRBL then sees a StallGuard4 stall as a switch closure. During a run
  the same pin is a hard limit, so a jammed ring raises `ALARM:1` and stops the
  job.
- Connect the USB-to-serial adapter's **TX/RX** to the driver's **`PDN_UART`**
  through a **1 kΩ** series resistor (single-wire UART). The host sets
  `GCONF`, `IHOLD_IRUN`, `TCOOLTHRS` and `SGTHRS` before `$H`, because they are
  volatile and lost at power-off.
- Address jumpers: AD0/AD1 to GND gives address 0 (matches
  `machine.tmc2209.address`).

## Servo

- Wire the MG90D-270 signal lead to the **spindle PWM** output and its power to
  a 5 V supply with a common ground.
- **Uno Z-limit / spindle pin swap:** with `VARIABLE_SPINDLE` enabled, GRBL
  1.1 moves the **Z-limit input to D12** and the **spindle PWM output to D11**.
  The CNC Shield V3 silkscreen still labels those pins the other way around, so
  wire to the GRBL pin function, not the shield label. Check with the `Pn:`
  field of `?` that each switch reports the right axis.

## Microstepping jumpers

The TMC2209 keeps microstepping on its **MS1/MS2 pins**
(`GCONF.mstep_reg_select = 0`); do not rely on a UART `CHOPCONF` write.

| Joint | Driver | Microstepping | Jumper setting |
| :--- | :--- | :--- | :--- |
| `r` | A4988 | 1/16 | MS1, MS2, MS3 all installed |
| `theta` | TMC2209 | 1/16 | MS1, MS2 installed (pins, not UART) |
| `h` | A4988 | 1/4 | MS2 installed only |

`h` at 1/4 keeps the step rate under the Uno's ~30 kHz ceiling at the capped
`v_max.h_mm_s`; `r` and `theta` at 1/16 give the resolution the carving needs.

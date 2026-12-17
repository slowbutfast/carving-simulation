"""Visit the four wax-slab corners and lean the iron ~45 degrees over each (COLD iron).

    .venv/bin/python scripts/corner_tilt_gcode.py -o logs/corners/corner_tilt.nc
    .venv/bin/python scripts/corner_tilt_gcode.py -o logs/corners/corner_vertical.nc --tilt-s 530

For each corner: retract, rotate theta to the corner, move X over it, descend to
``--hover`` above the corner with the tip vertical (registration check), then
pivot the iron to ``--tilt-s`` while the carriage compensates so the tip should
stay over the corner, dwell, pivot back and lift.

Anchors (``machine/firmware/CALIBRATION_LOG.md`` sections 2, 3 and 7), assumed
unchanged after the 2026-12-15 move except Z:

* corners at tip ``MPos X 132.0`` (r = 99.0 about the orbit centre X 33.0) and
  ``Y 34 / 123 / 214 / 305`` deg (block rotated -11 deg);
* corner / wax top ``124.00 mm`` below the Z+ switch = ``MPos Z -123.0`` after the
  1 mm pull-off (``--corner-z``).

Why outward: leaning inward (S > 530) moves the carriage outward by the tilt
compensation, ~+61..+81 mm at S700, which puts it at X 193..213 for a corner at
X 132, past the 182 mm limit. Leaning outward (default S360, the mirror of the
S700 "45 deg inward" pose) pulls the carriage inward and fits.

Tilt geometry is only known from one reading (S700 -> carriage +60.97, -30.56),
which fits several irons equally well. Three candidates bracket it:

* ``obs``: L fixed at 122.56 below the shaft, tip 23.3 mm off the shaft line,
  0.1866 deg/S (``logs/tilt/model_obs_S700.json``);
* ``ax0``: tip on the shaft line, L 76.1 mm, 0.3132 deg/S (closed form);
* ``nominal``: L 122.56, 90 deg / 370 S.

They agree at S700 but not outward: at S360 their carriage dZ are -6.1, -30.6
and -30.6 mm and dX -67.9, -61.0 and -81.0. Trusting the wrong one could drive
the tip 24 mm into the corner. So X follows ``--model`` (default ``obs``) and Z
follows the *highest-riding* candidate at every step: the tip can only end up at
or above ``--hover``, never below. Where it actually stops tells you which
geometry is real; the program header prints the expected tip offset at full
tilt for each candidate. A ``tilt_calibration.json`` from
``scripts/tilt_calibrate.py`` (``--cal``) replaces the bracket with one model.

Checked before writing: no move outside X 0..182, Z -151.5..-5, Y 0.5..335.5 or
``--s-range``; every candidate keeps the tip >= ``--min-clear`` above the corner
at every step and at the intermediate state of each servo/carriage step (the
order with the higher tip is chosen per step). Retracts are vertical before any
X or Y rapid.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tilt_kinematics import S0, TiltModel, pivot_steps  # noqa: E402

CORNERS_Y = [34.0, 123.0, 214.0, 305.0]
CORNER_X = 132.0
CORNER_Z = -123.0
S700_READING = {"s": 700, "dx": 60.971, "dz": -30.557}
RATE = {"X": 3600.0 / 60.0, "Y": 2235.395 / 60.0, "Z": 900.0 / 60.0}  # $110..$112 per second


def candidate_models() -> dict[str, TiltModel]:
    obs = TiltModel(deg_per_s=0.18662613408933548, ax=-23.2810577979646, az=-122.56,
                    source="obs: S700 reading with L fixed 122.56 (tip 23.3 mm off the shaft line)",
                    samples=[dict(S700_READING)])
    ax0 = TiltModel.fit([dict(S700_READING)])
    ax0.source = "ax0: S700 reading with the tip on the shaft line (L 76.1)"
    nominal = TiltModel(source="nominal: L 122.56, 90 deg / 370 S")
    return {"obs": obs, "ax0": ax0, "nominal": nominal}


def build(a) -> tuple[list[str], dict]:
    cands = candidate_models()
    if a.cal:
        main = TiltModel.load(a.cal)
        cands = {"cal": main} if main.calibrated and not a.keep_bracket else {**cands, "cal": main}
        main_name = "cal"
    else:
        main_name = a.model
        main = cands[main_name]
    cx0, cz0 = a.corner_x, a.corner_z
    hz = cz0 + a.hover  # target tip height over the corner
    floor_tip = cz0 + a.min_clear
    problems: list[str] = []
    t = 0.0

    def carriage(s: int) -> tuple[float, float]:
        return cx0 + main.comp(s)[0], hz + max(m.comp(s)[1] for m in cands.values())

    def lowest_tip(x: float, z: float, s: int) -> float:
        return min(z - m.comp(s)[1] for m in cands.values())

    def check(where: str, x: float, z: float, s: int, y: float) -> None:
        if not (a.x_range[0] <= x <= a.x_range[1]):
            problems.append(f"{where}: carriage X{x:.2f} outside {a.x_range}")
        if not (a.z_floor <= z <= -5.0):
            problems.append(f"{where}: carriage Z{z:.2f} outside [{a.z_floor}, -5]")
        if not (a.s_range[0] <= s <= a.s_range[1]):
            problems.append(f"{where}: S{s} outside {a.s_range}")
        if not (a.y_range[0] <= y <= a.y_range[1]):
            problems.append(f"{where}: Y{y:.2f} outside {a.y_range}")

    def pivot(y: float, s_from: int, s_to: int) -> list[str]:
        nonlocal t
        out = []
        values = pivot_steps(main, s_from, s_to, a.step)
        dt = a.tilt_seconds / max(1, len(values))
        px, pz = carriage(s_from)
        ps = s_from
        for s in values:
            x, z = carriage(s)
            servo_first = lowest_tip(px, pz, s)
            carriage_first = lowest_tip(x, z, ps)
            worst = min(max(servo_first, carriage_first), lowest_tip(x, z, s))
            if worst < floor_tip - 1e-6:
                problems.append(f"Y{y:g} S{s}: a candidate tip reaches Z{worst:.2f} < {floor_tip:.2f}")
            check(f"Y{y:g} S{s}", x, z, s, y)
            move = f"G1 X{x:.3f} Z{z:.3f} F{60.0 / dt:.4f}"
            out += [f"M3 S{s}", move] if servo_first >= carriage_first else [move, f"M3 S{s}"]
            px, pz, ps = x, z, s
            t += dt
        return out

    def rapid(axis: str, frm: float, to: float) -> str:
        nonlocal t
        t += abs(to - frm) / RATE[axis]
        return f"G0 {axis}{to:.3f}"

    ex = {}
    for name, m in cands.items():
        cxm, czm = carriage(a.tilt_s)
        tx, tz = cxm - m.comp(a.tilt_s)[0], czm - m.comp(a.tilt_s)[1]
        ex[name] = {"tip_dx_from_corner": round(tx - cx0, 1), "tip_above_corner": round(tz - cz0, 1),
                    "phi_deg": round((a.tilt_s - m.s0) * m.deg_per_s, 1)}
    lines = [
        "; corner_tilt_gcode.py -- COLD iron. Four slab corners, tip vertical then leaned to "
        f"S{a.tilt_s}, compensated to hold the tip over each corner.",
        f"; anchors: corners tip X{cx0:.3f} Y{'/'.join(f'{y:g}' for y in a.corners_y)} Z{cz0:.3f} "
        f"(124.00 below Z+ minus 1 mm pull-off); hover {a.hover:g} mm",
        f"; X follows model '{main_name}': {main.source}",
        "; Z follows the highest-riding candidate, so the tip can only stop at or above the hover point.",
        "; expected tip at full tilt if each candidate is the real iron (dX + is outward, beyond the corner):",
    ]
    for name, e in ex.items():
        lines.append(f";   {name:8s} phi {e['phi_deg']:+6.1f} deg: tip dX {e['tip_dx_from_corner']:+6.1f} mm, "
                     f"{e['tip_above_corner']:+6.1f} mm above the corner")
    lines += ["G21 G90 G93 G54", f"M3 S{S0}", "G4 P0.500"]
    cur = {"X": None, "Y": None, "Z": None}
    lines.append(f"G0 Z{a.safe_z:.3f}")
    cur["Z"] = a.safe_z
    t += 0.5 + 2.0  # unknown start height; budget a couple of seconds
    for i, y in enumerate(a.corners_y):
        check(f"corner {i + 1}", cx0, hz, S0, y)
        lines.append(f"; ---- corner {i + 1}: Y{y:g}")
        if cur["Z"] != a.safe_z:
            lines.append(rapid("Z", cur["Z"], a.safe_z))
            cur["Z"] = a.safe_z
        lines.append(rapid("Y", cur["Y"] if cur["Y"] is not None else 0.0, y))
        lines.append(rapid("X", cur["X"] if cur["X"] is not None else a.x_range[0], cx0))
        cur["X"], cur["Y"] = cx0, y
        lines.append(rapid("Z", a.safe_z, hz + a.approach))
        lines.append(f"G1 Z{hz:.3f} F{60.0 / (a.approach / a.descend_mm_s):.4f}")
        t += a.approach / a.descend_mm_s
        lines.append(f"G4 P{a.dwell:.3f}")
        t += a.dwell
        if a.tilt_s != S0:
            lines += pivot(y, S0, a.tilt_s)
            lines.append(f"G4 P{a.dwell:.3f}")
            lines += pivot(y, a.tilt_s, S0)
            lines.append("G4 P1.000")
            t += a.dwell + 1.0
        lines.append(f"G1 Z{hz + a.approach:.3f} F{60.0 / (a.approach / a.descend_mm_s):.4f}")
        t += a.approach / a.descend_mm_s
        cur["Z"] = hz + a.approach
    lines += [rapid("Z", cur["Z"], -10.0), f"M3 S{S0}", "G94", "M2"]
    if any("Y" in ln.split(";")[0] for ln in lines if ln.startswith("G1")):
        problems.append("a Y word in a feed move")
    info = {
        "lines": len(lines),
        "seconds_est": round(t, 1),
        "tilt_s": a.tilt_s,
        "x_model": main_name,
        "z_bracket": list(cands),
        "tilted_carriage": [round(v, 2) for v in carriage(a.tilt_s)],
        "expected_tip_at_full_tilt": ex,
        "problems": problems[:12],
        "n_problems": len(problems),
    }
    return lines, info


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--tilt-s", type=int, default=360, help="lean at each corner (530 = none; >530 inward)")
    ap.add_argument("--model", choices=["obs", "ax0", "nominal"], default="obs", help="tilt model for X")
    ap.add_argument("--cal", default=None, help="tilt_calibration.json; a calibrated one replaces the bracket")
    ap.add_argument("--keep-bracket", action="store_true", help="keep the candidate Z bracket with --cal")
    ap.add_argument("--corner-x", type=float, default=CORNER_X, help="tip MPos X over the corners")
    ap.add_argument("--corner-z", type=float, default=CORNER_Z, help="MPos Z of the corner tops")
    ap.add_argument("--corners-y", type=float, nargs="+", default=CORNERS_Y)
    ap.add_argument("--hover", type=float, default=2.0, help="tip height above the corner (mm)")
    ap.add_argument("--min-clear", type=float, default=0.5, help="no candidate tip may go lower than this")
    ap.add_argument("--approach", type=float, default=10.0, help="slow final descent length (mm)")
    ap.add_argument("--descend-mm-s", type=float, default=3.0)
    ap.add_argument("--safe-z", type=float, default=-60.0, help="carriage Z for theta and X rapids")
    ap.add_argument("--step", type=int, default=2, help="S per compensated step")
    ap.add_argument("--tilt-seconds", type=float, default=4.0, help="each pivot direction")
    ap.add_argument("--dwell", type=float, default=4.0)
    ap.add_argument("--s-range", type=int, nargs=2, default=[350, 710])
    ap.add_argument("--z-floor", type=float, default=-151.5)
    ap.add_argument("--x-range", type=float, nargs=2, default=[0.0, 182.0])
    ap.add_argument("--y-range", type=float, nargs=2, default=[0.5, 335.5])
    a = ap.parse_args(argv)
    if a.s_range[0] < 160 or a.s_range[1] > 870:
        raise SystemExit("--s-range outside the 820..2240 us servo clamp (S160..S870)")
    if a.hover < a.min_clear:
        raise SystemExit("--hover must be >= --min-clear")
    lines, info = build(a)
    print(json.dumps(info, indent=1))
    if info["n_problems"]:
        print("REFUSED: not written", file=sys.stderr)
        return 2
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

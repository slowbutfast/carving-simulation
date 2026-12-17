"""X/Z-only radial groove tests for carver_r4 (theta locked or out of service).

    .venv/bin/python scripts/line_test_gcode.py --x-from 110 --x-to 40 -o logs/lines/grooves.nc
    .venv/bin/python scripts/line_test_gcode.py --x-from 110 --x-to 40 --air-offset 10 -o logs/lines/grooves_air.nc

The program never writes a ``Y`` word, so every groove lands on the one radial line
under the arm wherever theta is sitting. Grooves are laid end to end along X,
from ``--x-from`` toward ``--x-to``, each with its own ``depth:stepdown:feed``
(``--groove``, repeatable):

* every groove is a full slot (wax on both sides), so it is cut in shallow passes,
  serpentine along X, stepping down at the end of each pass with a vertical
  plunge at ``--plunge-feed`` (never a diagonal move into wax);
* moving radially, the chisel's wide edge (along the ring) is broadside to the
  travel, so feeds default lower than the ring carve's 5 mm/s;
* between grooves the tip retracts vertically, moves in X above the slab and
  descends vertically.

Output is absolute MPos for ``$23=3`` homing, ``G54 = 0``. Every move is checked
against the X travel, the Z soft floor and the plinth before the file is written.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

RAPID_X_MM_S = 3600.0 / 60.0
RAPID_Z_MM_S = 900.0 / 60.0


def _parse_groove(text: str) -> tuple[float, float, float]:
    try:
        depth, step, feed = (float(v) for v in text.split(":"))
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"groove {text!r} must be depth:stepdown:feed") from error
    if depth <= 0 or step <= 0 or feed <= 0:
        raise argparse.ArgumentTypeError(f"groove {text!r}: all values must be positive")
    return depth, step, feed


class Program:
    def __init__(self, args) -> None:
        self.args = args
        self.lines: list[str] = []
        self.x = math.nan
        self.z = -10.0
        self.seconds = 0.0
        self.cut_mm = 0.0
        self.z_low = args.z_top - 0.0
        self.bounds = {"X": [math.inf, -math.inf], "Z": [math.inf, -math.inf]}

    def _check(self, x: float | None, z: float | None) -> None:
        a = self.args
        if x is not None:
            if not (a.x_range[0] <= x <= a.x_range[1]):
                raise ValueError(f"X{x:.3f} outside travel {a.x_range}")
            self.bounds["X"] = [min(self.bounds["X"][0], x), max(self.bounds["X"][1], x)]
        if z is not None:
            floor = max(a.z_soft_floor, a.z_base + a.plinth) + a.air_offset
            if not (floor <= z <= -5.0):
                raise ValueError(f"Z{z:.3f} outside [{floor:.3f}, -5]")
            self.bounds["Z"] = [min(self.bounds["Z"][0], z), max(self.bounds["Z"][1], z)]

    def rapid(self, x: float | None = None, z: float | None = None) -> None:
        if x is not None and z is not None:
            raise ValueError("a rapid moves one axis at a time")
        self._check(x, z)
        if x is not None and (math.isnan(self.x) or abs(x - self.x) > 5e-4):
            self.seconds += (abs(x - self.x) if not math.isnan(self.x) else 0.0) / RAPID_X_MM_S + 0.15
            self.x = x
            self.lines.append(f"G0 X{x:.3f}")
        if z is not None and abs(z - self.z) > 5e-4:
            self.seconds += abs(z - self.z) / RAPID_Z_MM_S + 0.15
            self.z = z
            self.lines.append(f"G0 Z{z:.3f}")

    def cut(self, x: float | None = None, z: float | None = None, feed: float = 1.0) -> None:
        if x is not None and z is not None:
            raise ValueError("a cut moves one axis at a time (no diagonal into wax)")
        self._check(x, z)
        dist = abs(x - self.x) if x is not None else abs(z - self.z)
        if dist < 5e-4:
            return
        dt = max(dist / feed, 1e-3)
        word = f"X{x:.3f}" if x is not None else f"Z{z:.3f}"
        self.lines.append(f"G1 {word} F{60.0 / dt:.4f}")
        self.seconds += dt
        self.cut_mm += dist
        if x is not None:
            self.x = x
        else:
            self.z = z


def build(args) -> tuple[Program, list[dict]]:
    p = Program(args)
    air = args.air_offset
    top = args.z_top + air
    z_safe = top + args.clearance
    direction = -1.0 if args.x_to < args.x_from else 1.0
    span = abs(args.x_to - args.x_from)
    need = len(args.groove) * args.length + (len(args.groove) - 1) * args.gap
    if need > span + 1e-9:
        raise ValueError(f"{len(args.groove)} grooves need {need:.1f} mm of X, the range gives {span:.1f} mm")

    p.lines += [
        f"; line_test_gcode.py  {'AIR TEST +%.1f mm' % air if air else 'HOT WAX GROOVES'}  -- X/Z only, no Y words",
        f"; wax top Z{args.z_top:.3f} (MPos, $23=3, G54=0); grooves from X{args.x_from:g} toward X{args.x_to:g}, "
        f"{args.length:g} mm long, {args.gap:g} mm apart; plunge {args.plunge_feed:g} mm/s",
        "G21 G90 G93 G54",
        "G0 Z-10.000",
        f"M3 S{args.servo_s}",
        "G4 P0.400",
    ]
    p.seconds += 0.4
    table = []
    x0 = args.x_from
    for gi, (depth, step, feed) in enumerate(args.groove, 1):
        a, b = x0, x0 + direction * args.length
        bottom = top - depth
        p.lines.append(f"; ---- groove {gi}: X{a:.3f} -> X{b:.3f}, depth {depth:g} mm "
                       f"(Z{bottom:.3f}), stepdown {step:g}, feed {feed:g} mm/s")
        t0, c0 = p.seconds, p.cut_mm
        p.rapid(z=z_safe)
        p.rapid(x=a)
        p.rapid(z=top + 0.5)
        level = top
        end = a
        passes = 0
        while level > bottom + 1e-9:
            level = max(bottom, level - step)
            p.cut(z=level, feed=args.plunge_feed)  # vertical plunge at the current end
            end = b if end == a else a
            p.cut(x=end, feed=feed)  # one pass along the line
            passes += 1
        if args.dwell_end:
            p.lines.append(f"G4 P{args.dwell_end:.3f}")
            p.seconds += args.dwell_end
        p.rapid(z=z_safe)
        table.append({"groove": gi, "x": [round(a, 3), round(b, 3)], "depth": depth,
                      "stepdown": step, "feed_mm_s": feed, "passes": passes,
                      "bottom_Z": round(bottom, 3), "minutes": round((p.seconds - t0) / 60, 2),
                      "cut_mm": round(p.cut_mm - c0, 1)})
        x0 = b + direction * args.gap
    p.rapid(z=-10.0)
    p.lines += ["M5", "G94", "M2"]
    return p, table


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--x-from", type=float, required=True, help="MPos X where the first groove starts")
    ap.add_argument("--x-to", type=float, required=True, help="MPos X limit the grooves run toward")
    ap.add_argument("--groove", type=_parse_groove, action="append", default=None,
                    help="depth:stepdown:feed (mm, mm, mm/s); repeatable")
    ap.add_argument("--length", type=float, default=15.0, help="groove length along X (mm)")
    ap.add_argument("--gap", type=float, default=6.0, help="uncut wax between grooves (mm)")
    ap.add_argument("--plunge-feed", type=float, default=0.5)
    ap.add_argument("--dwell-end", type=float, default=0.0, help="hold at the bottom after the last pass (s)")
    ap.add_argument("--z-top", type=float, default=-127.0, help="MPos Z of the wax surface under the line")
    ap.add_argument("--z-base", type=float, default=-163.0)
    ap.add_argument("--plinth", type=float, default=8.0)
    ap.add_argument("--z-soft-floor", type=float, default=-151.5)
    ap.add_argument("--x-range", type=float, nargs=2, default=[0.0, 182.0])
    ap.add_argument("--clearance", type=float, default=3.0)
    ap.add_argument("--air-offset", type=float, default=0.0, help="lift every Z for a cold air run")
    ap.add_argument("--servo-s", type=int, default=530)
    args = ap.parse_args(argv)
    if not args.groove:
        args.groove = [(3.0, 1.0, 2.0), (3.0, 1.0, 3.0), (3.0, 1.5, 3.0), (3.0, 1.0, 4.0)]
    if args.air_offset and args.air_offset < max(g[0] for g in args.groove) + 5.0:
        raise SystemExit("--air-offset leaves the deepest groove inside the wax; use >= depth + 5")
    if any(g[1] > 2.5 for g in args.groove):
        raise SystemExit("stepdown over 2.5 mm into a full slot is past the tested limit")
    try:
        prog, table = build(args)
    except ValueError as error:
        print(f"REFUSED: {error}", file=sys.stderr)
        return 2
    if any(" Y" in ln or ln.startswith("Y") for ln in prog.lines if not ln.startswith(";")):
        print("REFUSED: a Y word slipped into the program", file=sys.stderr)
        return 2
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(prog.lines) + "\n")
    print(json.dumps({
        "out": str(out), "lines": len(prog.lines),
        "estimated_minutes": round(prog.seconds / 60.0, 1),
        "cut_length_mm": round(prog.cut_mm, 1),
        "bounds_mpos": {k: [round(v[0], 3), round(v[1], 3)] for k, v in prog.bounds.items()},
        "grooves": table,
    }, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

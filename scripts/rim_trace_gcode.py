"""Air trace of the bowl rim: the tip circles over (or beside) the rim at a small gap.

    .venv/bin/python scripts/rim_trace_gcode.py                    # 2 mm above the rim edge
    .venv/bin/python scripts/rim_trace_gcode.py --side outside     # 2 mm out from the wall, 2 mm below the rim

A visual check of the bowl anchors (CALIBRATION_LOG section 8): if the stock is
centred on the orbit (MPos X 33.0) and the rim is at MPos Z -83.0, the gap stays
the same all the way round. The trace stops at each quarter (--dwell) so you can
check it with a feeler or ruler. Y travels 0.5..335.5, so 25 deg of the circle
(the dead wedge) is not traced. Nothing touches wax; run it with the iron cold.

Single-axis moves only: Y first, then X, then Z down, at a clearance height.
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RATE = {"X": 60.0, "Y": 2235.395 / 60.0, "Z": 15.0}  # per second


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=str(ROOT / "logs/rim/rim_trace.nc"))
    ap.add_argument("--gap", type=float, default=2.0, help="tip-to-rim distance (mm)")
    ap.add_argument("--side", choices=["above", "outside"], default="above",
                    help="above: over the rim edge; outside: beside the wall, below the rim")
    ap.add_argument("--rim-z", type=float, default=-83.0)
    ap.add_argument("--stock-r", type=float, default=70.0)
    ap.add_argument("--x-center", type=float, default=33.0)
    ap.add_argument("--y-range", type=float, nargs=2, default=[0.5, 335.5])
    ap.add_argument("--speed", type=float, default=10.0, help="tip speed along the rim (mm/s)")
    ap.add_argument("--dwell", type=float, default=2.0, help="pause at each quarter (s)")
    ap.add_argument("--laps", type=int, default=1, help="out-and-back laps")
    ap.add_argument("--approach", type=float, default=5.0, help="rapid down to this far above the trace height")
    ap.add_argument("--safe-z", type=float, default=-10.0)
    a = ap.parse_args(argv)

    if a.side == "above":
        r, z = a.stock_r, a.rim_z + a.gap
    else:
        r, z = a.stock_r + a.gap, a.rim_z - a.gap
    x = a.x_center + r
    z_hover = max(z, a.rim_z) + a.approach
    y0, y1 = a.y_range
    if not (0.5 <= x <= 181.5):
        raise SystemExit(f"X{x:.2f} outside 0.5..181.5")
    if not (-151.5 <= z <= -5.0):
        raise SystemExit(f"Z{z:.2f} outside -151.5..-5")
    if a.gap < 0.5:
        raise SystemExit("--gap under 0.5 mm is a touch, not a trace")

    # quarter stops along the travel
    stops = [y0 + k * 90.0 for k in range(1, 4) if y0 + k * 90.0 < y1] + [y1]
    lines = [
        f"; rim_trace_gcode.py -- AIR trace, iron cold. Tip {a.gap:g} mm {a.side} the rim: "
        f"tip X{x:.3f} (r {r:g}) Z{z:.3f}, Y {y0}..{y1}, {a.speed:g} mm/s, {a.laps} lap(s)",
        f"; rim Z{a.rim_z:g}, stock R{a.stock_r:g}, orbit centre X{a.x_center:g}; dead wedge {y1}..{y0 + 360:g} not traced",
        "G21 G90 G93 G54",
        f"G0 Z{a.safe_z:.3f}",
        "M3 S530",
        "G4 P0.800",
        f"G0 Y{y0:.3f}",
        f"G0 X{x:.3f}",
        f"G0 Z{z_hover:.3f}",
    ]
    t = 3.0 + abs(a.safe_z - z_hover) / RATE["Z"]
    dz = z_hover - z
    dt = max(dz / 2.0, dz / (0.9 * RATE["Z"]))  # settle in at 2 mm/s
    lines += [f"G1 Z{z:.3f} F{60.0 / dt:.4f}", f"G4 P{a.dwell:.3f}"]
    t += dt + a.dwell

    y = y0
    for _lap in range(a.laps):
        for leg in (stops, [s for s in reversed([y0] + stops[:-1])]):
            for target in leg:
                arc = r * math.radians(abs(target - y))
                dt = max(arc / a.speed, abs(target - y) / (0.9 * RATE["Y"]))
                lines += [f"G1 Y{target:.3f} F{60.0 / dt:.4f}", f"G4 P{a.dwell:.3f}"]
                t += dt + a.dwell
                y = target
    lines += [f"G0 Z{a.safe_z:.3f}", "G94", "M2"]
    t += abs(a.safe_z - z) / RATE["Z"]

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n")
    print(f"{out}: {len(lines)} lines, ~{t / 60.0:.1f} min, tip X{x:.2f} Z{z:.2f}, stops at Y {[round(s, 1) for s in stops]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

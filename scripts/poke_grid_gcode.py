"""Poke a dot matrix of melted holes across the wax top (HOT iron, theta in use).

    .venv/bin/python scripts/poke_grid_gcode.py -o logs/poke/grid10_AIR15.nc --air-offset 15 --preview logs/poke/grid10.png
    .venv/bin/python scripts/poke_grid_gcode.py -o logs/poke/grid10_HOT.nc

Each hole: rapid at ``--clear`` above the top to the next dot (vertical retract
first, then theta and X), fast drop to 0.5 mm above the top, plunge at the melt
rate ``--plunge-mm-s`` to ``--depth``, dwell so the melt pools, lift out.

Dots are laid out in the slab's own frame (``u`` along the edge normal at
``--edge-deg``, ``v`` 90 deg on) as a square ``grid`` or ``hex`` lattice, or read
from ``--points`` (CSV of u,v in mm about the slab centre), then mapped to the
drum: a dot at polar (r, a) is poked with the drum at ``Y = a`` and the tip at
``X = centre + r``. Dots whose azimuth falls in the dead theta wedge (beyond the
Y travel) are poked from the far side (``Y = a + 180``, ``X = centre - r``) when
r is small enough for the X- side; the rest are skipped and reported.

Anchors (``machine/firmware/CALIBRATION_LOG.md`` section 7): orbit centre MPos
X 33.0, wax top MPos Z -123.0 (124.00 below Z+, 1 mm pull-off), square edges facing 79/169/259/349 deg, 140 mm
square. Dots are ordered in radius bands with theta serpentined per band, so
travel is short and theta never crosses the dead wedge.

``--tilt-s`` pokes with the iron leaned at a fixed angle for the whole run (set
once at the safe height); every carriage position is offset by the tilt model's
compensation (``--cal``, default ``logs/tilt/model_obs_S700.json``) so the tip still
lands on the dot. Outward leans (S < 530) need r >= ~35 mm.

Dots that cannot be reached vertically (the dead wedge beyond r ~32.5) are
poked last from the far side with the iron leaned inward to ``--wedge-tilt-s``
(S700 by default: the one measured pose, carriage +60.97 / -30.56), which
extends far-side reach to r ~93 mm, as long as the hot hole bottom plus the
lean's carriage drop stays above the Z floor (with the wax top at -123 it does
not: those dots are skipped and reported). The lean is changed only at ``--safe-z``.

``--air-offset`` lifts the whole program for a cold dry run. Checked before
writing: X 0..182, Y within travel, Z >= -151.5, tip never deeper than
``--depth`` below the top, vertical retract before every X/Y rapid.
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tilt_kinematics import S0, TiltModel  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RATE = {"X": 3600.0 / 60.0, "Y": 2235.395 / 60.0, "Z": 900.0 / 60.0}  # $110..$112 per second


def lattice(a) -> np.ndarray:
    """Dot centres (u, v) in mm about the slab centre."""
    if a.points:
        return np.loadtxt(a.points, delimiter=",", ndmin=2)[:, :2]
    lim = a.half - a.margin
    pts = []
    if a.pattern == "grid":
        n = int(math.floor(lim / a.pitch))
        for i in range(-n, n + 1):
            for j in range(-n, n + 1):
                pts.append((i * a.pitch, j * a.pitch))
    else:  # hex: rows a.pitch * sqrt(3)/2 apart, odd rows shifted half a pitch
        dy = a.pitch * math.sqrt(3) / 2
        rows = int(math.floor(lim / dy))
        for j in range(-rows, rows + 1):
            off = 0.5 * a.pitch if j % 2 else 0.0
            n = int(math.floor((lim + off) / a.pitch)) + 1
            for i in range(-n, n + 1):
                u = i * a.pitch - off
                if abs(u) <= lim + 1e-9:
                    pts.append((u, j * dy))
    return np.array(pts)


def place(a, uv: np.ndarray, tilt: int, comp: tuple[float, float], wedge: tuple | None):
    """Map slab-frame dots to (X, Y, S) drum moves; return placed and skipped dots.

    ``wedge`` is ``(S, (dX, dZ))``: a far-side inward lean for dots in the dead theta wedge.
    """
    placed, skipped = [], []
    for u, v in uv:
        r = math.hypot(u, v)
        az = (a.edge_deg + math.degrees(math.atan2(v, u))) % 360.0
        far = (az + 180.0) % 360.0
        options = [(az, a.x_center + r, tilt, comp), (far, a.x_center - r, tilt, comp)]
        if r < 1e-6:
            options = [(a.y_range[0], a.x_center, tilt, comp)]
        if wedge:
            options.append((far, a.x_center - r, wedge[0], wedge[1]))
        for y, tip_x, s, (cx, cz) in options:
            z_ok = a.wax_top - a.depth + cz >= a.z_floor
            if a.y_range[0] <= y <= a.y_range[1] and a.x_range[0] <= tip_x + cx <= a.x_range[1] and z_ok:
                placed.append({"u": u, "v": v, "r": r, "Y": y, "X": tip_x + cx, "tip_x": tip_x,
                               "S": s, "cz": cz})
                break
        else:
            skipped.append({"u": u, "v": v, "r": r, "az": az})
    return placed, skipped


def order(a, placed: list[dict]) -> list[dict]:
    """Group by lean (main lean first); per group radius bands inside-out, theta serpentined."""
    out = []
    for s in sorted({p["S"] for p in placed}, key=lambda s: (s != a.tilt_s, s)):
        out += _bands(a, [p for p in placed if p["S"] == s])
    return out


def _bands(a, placed: list[dict]) -> list[dict]:
    bands: dict[int, list[dict]] = {}
    for p in placed:
        bands.setdefault(int(p["r"] // a.pitch), []).append(p)
    out = []
    for k, key in enumerate(sorted(bands)):
        out += sorted(bands[key], key=lambda p: p["Y"], reverse=bool(k % 2))
    return out


def build(a):
    model = TiltModel.load(a.cal) if Path(a.cal).exists() else None
    comp = model.comp(a.tilt_s) if a.tilt_s != S0 else (0.0, 0.0)
    wedge = None
    if a.tilt_s == S0 and a.wedge_tilt_s and a.wedge_tilt_s != S0 and model is not None:
        wedge = (a.wedge_tilt_s, model.comp(a.wedge_tilt_s))
    placed, skipped = place(a, lattice(a), a.tilt_s, comp, wedge)
    dots = order(a, placed)
    top = a.wax_top + a.air_offset
    problems: list[str] = []
    if not (a.s_range[0] <= a.tilt_s <= a.s_range[1]):
        problems.append(f"S{a.tilt_s} outside {a.s_range}")
    t = 0.0
    lean_note = "vertical" if a.tilt_s == S0 else f"S{a.tilt_s}, carriage offset {comp[0]:+.2f}, {comp[1]:+.2f}"
    lines = [
        f"; poke_grid_gcode.py -- {'COLD AIR RUN +%g mm' % a.air_offset if a.air_offset else 'HOT'}: "
        f"{len(dots)} holes, {a.depth:g} mm deep at {a.plunge_mm_s:g} mm/s, dwell {a.dwell:g} s",
        f"; anchors: centre X{a.x_center:g}, wax top Z{a.wax_top:g}, edges {a.edge_deg:g}+90k deg, "
        f"{2 * a.half:g} mm square; pattern {a.points or a.pattern} pitch {a.pitch:g} margin {a.margin:g}",
        f"; lean {lean_note}; tilt model: {model.source if model else 'none'}",
    ]
    if wedge:
        n_w = sum(1 for d in dots if d["S"] == wedge[0])
        lines.append(f"; {n_w} dead-wedge holes poked last from the far side leaned to S{wedge[0]} "
                     f"(carriage offset {wedge[1][0]:+.2f}, {wedge[1][1]:+.2f})")
    lines += [f"; skipped {len(skipped)} unreachable dots", "G21 G90 G94 G54", f"G0 Z{a.safe_z:.3f}"]
    t += 2.0
    cx = cy = cs = None
    cz = a.safe_z
    plunge_len = 0.5 + a.depth
    zs = []
    for i, d in enumerate(dots):
        z_clear, z_near, z_bot = top + a.clear + d["cz"], top + 0.5 + d["cz"], top - a.depth + d["cz"]
        zs += [z_clear, z_bot]
        lines.append(f"; hole {i + 1}/{len(dots)} u{d['u']:+.1f} v{d['v']:+.1f} r{d['r']:.1f} S{d['S']}")
        if d["S"] != cs:
            # change lean only at the safe height, iron far above the wax
            if cz < a.safe_z - 1e-9:
                lines.append(f"G0 Z{a.safe_z:.3f}")
                t += (a.safe_z - cz) / RATE["Z"]
                cz = a.safe_z
            lines += [f"M3 S{d['S']}", "G4 P0.800"]
            t += 0.8
            cs = d["S"]
        elif cz < z_clear - 1e-9:
            lines.append(f"G0 Z{z_clear:.3f}")
            t += (z_clear - cz) / RATE["Z"]
            cz = z_clear
        if cy is None or abs(d["Y"] - cy) > 1e-6:
            t += abs(d["Y"] - (cy if cy is not None else 0.0)) / RATE["Y"]
            lines.append(f"G0 Y{d['Y']:.3f}")
            cy = d["Y"]
        if cx is None or abs(d["X"] - cx) > 1e-6:
            t += abs(d["X"] - (cx if cx is not None else 0.0)) / RATE["X"]
            lines.append(f"G0 X{d['X']:.3f}")
            cx = d["X"]
        if cz > z_clear + 1e-9:
            lines.append(f"G0 Z{z_clear:.3f}")
            t += (cz - z_clear) / RATE["Z"]
        lines += [
            f"G0 Z{z_near:.3f}",
            f"G1 Z{z_bot:.3f} F{a.plunge_mm_s * 60.0:.3f}",
            f"G4 P{a.dwell:.3f}",
            f"G0 Z{z_clear:.3f}",
        ]
        t += 2 * (a.clear - 0.5) / RATE["Z"] + plunge_len / a.plunge_mm_s + a.dwell + plunge_len / RATE["Z"]
        cz = z_clear
        if not (a.x_range[0] <= d["X"] <= a.x_range[1]) or not (a.y_range[0] <= d["Y"] <= a.y_range[1]):
            problems.append(f"hole {i + 1}: X{d['X']:.2f} Y{d['Y']:.2f} outside travel")
        if not (a.s_range[0] <= d["S"] <= a.s_range[1]):
            problems.append(f"hole {i + 1}: S{d['S']} outside {a.s_range}")
        for z in (z_clear, z_near, z_bot):
            if not (a.z_floor <= z <= -5.0):
                problems.append(f"hole {i + 1}: carriage Z{z:.2f} outside [{a.z_floor}, -5]")
        if z_bot - d["cz"] < a.wax_top + a.air_offset - a.depth - 1e-9:
            problems.append(f"hole {i + 1}: tip deeper than --depth")
    lines += [f"G0 Z{a.safe_z:.3f}", f"M3 S{S0}", "G4 P0.500", "M2"]
    info = {
        "holes": len(dots),
        "wedge_holes_leaned": sum(1 for d in dots if wedge and d["S"] == wedge[0]),
        "skipped": len(skipped),
        "skipped_uv": [[round(q["u"], 1), round(q["v"], 1)] for q in skipped][:20],
        "far_side_holes": sum(1 for d in dots if d["tip_x"] < a.x_center),
        "lines": len(lines),
        "minutes_est": round(t / 60.0, 1),
        "carriage_X": [round(min(d["X"] for d in dots), 2), round(max(d["X"] for d in dots), 2)] if dots else [],
        "carriage_Z": [round(min(zs), 2), round(max(zs), 2)] if zs else [],
        "tip_bottom_Z": round(top - a.depth, 2),
        "problems": problems[:12],
        "n_problems": len(problems),
    }
    return lines, info, dots, skipped


def preview(a, dots, skipped, path: Path) -> None:
    """Top view in the slab frame: square, dots coloured by order, skipped dots as red x."""
    sc, pad = 4.0, 10.0
    size = int((2 * a.half + 2 * pad) * sc)
    img = np.full((size, size, 3), 255, np.uint8)

    def px(u, v):
        return int((u + a.half + pad) * sc), int((a.half + pad - v) * sc)

    def disc(u, v, rad, color):
        cu, cv = px(u, v)
        r = int(rad * sc)
        y0, y1, x0, x1 = max(0, cv - r), min(size, cv + r + 1), max(0, cu - r), min(size, cu + r + 1)
        yy, xx = np.ogrid[y0:y1, x0:x1]
        img[y0:y1, x0:x1][(yy - cv) ** 2 + (xx - cu) ** 2 <= r * r] = color

    h = a.half
    for t in np.linspace(-h, h, int(4 * h * sc)):
        for u, v in ((t, -h), (t, h), (-h, t), (h, t)):
            disc(u, v, 0.15, (150, 110, 60))
    n = max(1, len(dots) - 1)
    for i, d in enumerate(dots):
        f = i / n
        disc(d["u"], d["v"], 1.6, (int(40 + 200 * f), int(80 * (1 - f)), int(220 * (1 - f))))
    for s in skipped:
        for t in np.linspace(-1.8, 1.8, 15):
            disc(s["u"] + t, s["v"] + t, 0.3, (220, 0, 0))
            disc(s["u"] + t, s["v"] - t, 0.3, (220, 0, 0))
    disc(0, 0, 0.5, (0, 0, 0))
    raw = b"".join(b"\x00" + img[y].tobytes() for y in range(size))

    def chunk(t, dd):
        return struct.pack(">I", len(dd)) + t + dd + struct.pack(">I", zlib.crc32(t + dd) & 0xFFFFFFFF)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--preview", default=None, help="top-view PNG in the slab frame")
    ap.add_argument("--pattern", choices=["grid", "hex"], default="grid")
    ap.add_argument("--points", default=None, help="CSV of u,v (mm about the slab centre) instead of a lattice")
    ap.add_argument("--pitch", type=float, default=10.0, help="dot spacing (mm)")
    ap.add_argument("--margin", type=float, default=8.0, help="keep dots this far inside the slab edge")
    ap.add_argument("--depth", type=float, default=5.0,
                    help="hole depth below the original top (mm); 5 = 2 mm into the floor left by the 3 mm first peel layer")
    ap.add_argument("--plunge-mm-s", type=float, default=0.5, help="melt-rate plunge speed")
    ap.add_argument("--dwell", type=float, default=0.8, help="seconds at the bottom of each hole")
    ap.add_argument("--clear", type=float, default=3.0, help="tip height above the top between holes")
    ap.add_argument("--air-offset", type=float, default=0.0, help="lift everything for a cold dry run")
    ap.add_argument("--tilt-s", type=int, default=S0, help="fixed lean for the whole run (530 = vertical)")
    ap.add_argument("--cal", default=str(ROOT / "logs/tilt/model_obs_S700.json"), help="tilt model for leaned pokes")
    ap.add_argument("--wedge-tilt-s", type=int, default=700,
                    help="inward lean for far-side pokes into the dead theta wedge (0 = skip those dots)")
    ap.add_argument("--wax-top", type=float, default=-123.0, help="MPos Z of the wax top")
    ap.add_argument("--x-center", type=float, default=33.0, help="MPos X of the orbit centre")
    ap.add_argument("--edge-deg", type=float, default=79.0, help="drum Y facing one square edge")
    ap.add_argument("--half", type=float, default=70.0, help="half the slab side (mm)")
    ap.add_argument("--safe-z", type=float, default=-10.0)
    ap.add_argument("--s-range", type=int, nargs=2, default=[350, 710])
    ap.add_argument("--z-floor", type=float, default=-151.5)
    ap.add_argument("--x-range", type=float, nargs=2, default=[0.5, 181.5])
    ap.add_argument("--y-range", type=float, nargs=2, default=[0.5, 335.5])
    a = ap.parse_args(argv)
    if a.air_offset and a.air_offset < a.depth + 5.0:
        raise SystemExit(f"--air-offset {a.air_offset:g} leaves the tip in the wax; use >= depth + 5")
    if a.plunge_mm_s > 2.0:
        raise SystemExit("--plunge-mm-s above 2 mm/s outruns the melt and loads the servo")
    if a.tilt_s != S0 and not Path(a.cal).exists():
        raise SystemExit(f"--tilt-s needs a tilt model; {a.cal} not found")
    lines, info, dots, skipped = build(a)
    if a.preview:
        preview(a, dots, skipped, Path(a.preview))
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

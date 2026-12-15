"""Cold-iron performance moves for carver_r4 using only X, Z and the tilt servo.

    .venv/bin/python scripts/perform_gcode.py lissajous -o logs/perform/lissajous.nc --preview logs/perform/lissajous.png
    .venv/bin/python scripts/perform_gcode.py pivot     -o logs/perform/pivot.nc     --preview logs/perform/pivot.png
    .venv/bin/python scripts/perform_gcode.py windup    -o logs/perform/windup.nc    --preview logs/perform/windup.png

With theta out of service the machine is a planar three-axis arm: X slides the
carriage, Z lifts it, and the servo swings the iron about its shaft. These moves
choreograph that arm:

* ``lissajous``: X, the servo and a slow Z drift oscillate at an integer
  frequency ratio while their phase precesses, so the tip draws a slowly
  morphing knot in the X-Z plane;
* ``pivot``: the tip holds one point in the air while the body bows around it,
  using the carriage compensation from ``scripts/tilt_kinematics.py``. Any
  visible drift of the tip is the tilt calibration error;
* ``windup``: anticipation (slow tilt one way while the carriage leans and
  crouches the other), a held, quivering pause, a servo snap past centre, then a
  damped settle; repeats mirrored.

Every program is checked before it is written: no ``Y`` word, carriage inside
the X travel and Z soft floor, servo inside ``--s-range``, and the hot tip (from
the tilt model) at least ``--tip-margin`` above the wax top at every sample.
Segments that would exceed 90 % of an axis's max rate are stretched and counted.
Servo steps are ordered so that a tilt-induced tip move is always upward:
servo-then-carriage when S rises, carriage-then-servo when S falls.

The iron must be COLD: these programs move fast near the wax.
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

V_X = 0.9 * 3600.0 / 60.0  # mm/s, 90 % of $110
V_Z = 0.9 * 900.0 / 60.0  # mm/s, 90 % of $112


def ease(u: float) -> float:
    """Cosine ease-in-out on [0, 1]."""
    u = min(1.0, max(0.0, u))
    return 0.5 - 0.5 * math.cos(math.pi * u)


class Show:
    """A list of carriage samples ``(dt, X, Z, S)`` starting from a rest pose."""

    def __init__(self, args, model: TiltModel, x0: float, z0: float) -> None:
        self.args = args
        self.model = model
        self.rest = (x0, z0)
        self.samples: list[tuple[float, float, float, int]] = []
        self.x, self.z, self.s = x0, z0, S0

    def to(self, x: float, z: float, s: float, dt: float) -> None:
        self.samples.append((dt, x, z, int(round(s))))
        self.x, self.z, self.s = x, z, int(round(s))

    def glide(self, x: float, z: float, s: float, seconds: float) -> None:
        """Eased move from the current pose to (x, z, s)."""
        x1, z1, s1 = self.x, self.z, self.s
        # a cosine ease peaks at pi/2 x the average speed: size the move for that peak
        seconds = max(seconds, 0.5 * math.pi * max(abs(x - x1) / V_X, abs(z - z1) / V_Z))
        n = max(1, int(math.ceil(seconds / self.args.dt)))
        for k in range(1, n + 1):
            e = ease(k / n)
            self.to(x1 + e * (x - x1), z1 + e * (z - z1), s1 + e * (s - s1), seconds / n)

    def hold(self, seconds: float) -> None:
        if seconds > 0:
            self.samples.append((seconds, self.x, self.z, self.s))

    def tip(self, x: float, z: float, s: float) -> tuple[float, float]:
        cx, cz = self.model.comp(s)
        return (x - cx, z - cz)


def validate_and_emit(show: Show, title: str) -> tuple[list[str], dict]:
    a = show.args
    x0, z0 = show.rest
    wax_ok = a.wax_top + a.tip_margin
    problems: list[str] = []
    stretched = 0
    lines = [
        f"; perform_gcode.py {title} -- COLD iron, X/Z/servo only (no Y words)",
        f"; rest pose X{x0:.3f} Z{z0:.3f} S{S0}; tip kept >= Z{wax_ok:.3f}; servo S{a.s_range[0]}..S{a.s_range[1]}; "
        f"tilt model: {show.model.source}",
        "G21 G90 G93 G54",
        "G0 Z-10.000",
        f"M3 S{S0}",
        "G4 P0.400",
        f"G0 X{x0:.3f}",
        f"G0 Z{z0:.3f}",
        "G4 P1.000",
    ]
    seconds = 0.4 + 1.0
    px, pz, ps = x0, z0, S0
    tips = [show.tip(x0, z0, S0)]
    poses = [(x0, z0, S0)]
    for i, (dt, x, z, s) in enumerate(show.samples):
        where = f"sample {i}"
        if not (a.x_range[0] <= x <= a.x_range[1]):
            problems.append(f"{where}: carriage X{x:.2f} outside {a.x_range}")
        if not (a.z_floor <= z <= -5.0):
            problems.append(f"{where}: carriage Z{z:.2f} outside [{a.z_floor}, -5]")
        if not (a.s_range[0] <= s <= a.s_range[1]):
            problems.append(f"{where}: S{s} outside {a.s_range}")
        # the tip at this sample, and at the intermediate state of the step order
        for sx, sz, ss in ((x, z, s), (px, pz, s) if s > ps else (x, z, ps)):
            tx, tz = show.tip(sx, sz, ss)
            if tz < wax_ok - 1e-6:
                problems.append(f"{where}: tip Z{tz:.2f} below {wax_ok:.2f}")
        need = max(abs(x - px) / V_X, abs(z - pz) / V_Z)
        if need > dt + 1e-9:
            dt = need
            stretched += 1
        moved = abs(x - px) > 5e-4 or abs(z - pz) > 5e-4
        move = f"G1 X{x:.3f} Z{z:.3f} F{60.0 / dt:.4f}" if moved else f"G4 P{dt:.3f}"
        servo = f"M3 S{s}" if s != ps else None
        if servo and s > ps:
            lines += [servo, move]
        elif servo:
            lines += [move, servo]
        else:
            lines.append(move)
        seconds += dt
        px, pz, ps = x, z, s
        tips.append(show.tip(x, z, s))
        poses.append((x, z, s))
    if ps != S0:
        lines.append(f"M3 S{S0}")
    lines += ["G4 P0.500", "G0 Z-10.000", "G94", "M2"]
    if any(("Y" in ln) for ln in lines if not ln.startswith(";")):
        problems.append("a Y word slipped into the program")
    tip_arr = np.array(tips)
    info = {
        "lines": len(lines),
        "seconds": round(seconds, 1),
        "stretched_segments": stretched,
        "carriage_X": [round(min(p[0] for p in poses), 2), round(max(p[0] for p in poses), 2)],
        "carriage_Z": [round(min(p[1] for p in poses), 2), round(max(p[1] for p in poses), 2)],
        "servo_S": [min(p[2] for p in poses), max(p[2] for p in poses)],
        "tip_X": [round(float(tip_arr[:, 0].min()), 2), round(float(tip_arr[:, 0].max()), 2)],
        "tip_Z": [round(float(tip_arr[:, 1].min()), 2), round(float(tip_arr[:, 1].max()), 2)],
        "peak_lines_per_s": round(max(
            (2 if s1 != s0 else 1) / max(d, 1e-3)
            for (d, _x, _z, s1), (_d0, _x0, _z0, s0) in zip(show.samples[1:], show.samples[:-1])
        ), 1) if len(show.samples) > 1 else 0.0,
        "problems": problems[:12],
        "n_problems": len(problems),
    }
    info["_poses"] = poses
    return lines, info


def preview(show: Show, poses: list, path: Path) -> None:
    """Side view (X right, Z up): iron skeletons, tip trail by time, wax top line."""
    a = show.args
    sc = 3.0
    x_lo, x_hi, z_lo, z_hi = -40.0, 200.0, a.wax_top - 25.0, 0.0
    w, h = int((x_hi - x_lo) * sc), int((z_hi - z_lo) * sc)
    img = np.full((h, w, 3), 255, np.uint8)

    def px(x, z):
        return int((x - x_lo) * sc), int((z_hi - z) * sc)

    def dot(x, z, color, r=1):
        u, v = px(x, z)
        img[max(0, v - r):min(h, v + r + 1), max(0, u - r):min(w, u + r + 1)] = color

    def seg(p, q, color, r=0):
        n = int(max(abs(p[0] - q[0]), abs(p[1] - q[1])) * sc) + 1
        for t in np.linspace(0, 1, n):
            dot(p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]), color, r)

    seg((x_lo, a.wax_top), (x_hi, a.wax_top), (150, 110, 60), 1)
    seg((x_lo, a.wax_top + a.tip_margin), (x_hi, a.wax_top + a.tip_margin), (230, 200, 160))
    for xb in a.x_range:
        seg((xb, z_lo), (xb, z_hi), (220, 220, 220))
    _, az = show.model.ax, show.model.az
    stride = max(1, len(poses) // 40)
    for i, (x, z, s) in enumerate(poses):
        tx, tz = show.tip(x, z, s)
        if i % stride == 0:
            shaft = (tx - show.model.tip(s)[0], tz - show.model.tip(s)[1])
            seg(shaft, (tx, tz), (190, 190, 205))
            dot(shaft[0], shaft[1], (90, 90, 120), 1)
    n = len(poses)
    for i, (x, z, s) in enumerate(poses):
        tx, tz = show.tip(x, z, s)
        f = i / max(1, n - 1)
        dot(tx, tz, (int(40 + 200 * f), int(80 * (1 - f)), int(220 * (1 - f))), 1)
    raw = b"".join(b"\x00" + img[y].tobytes() for y in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


# --------------------------------------------------------------------- moves
def build_lissajous(a, model) -> Show:
    sh = Show(a, model, a.x0, a.z0)
    fx, fs = a.ratio[0] * a.f0, a.ratio[1] * a.f0
    fz = a.z_ratio * a.f0
    n = int(math.ceil(a.duration / a.dt))
    for k in range(1, n + 1):
        t = k * a.dt
        env = ease(t / a.ramp) * ease((a.duration - t) / a.ramp)
        delta = a.phase + 2.0 * math.pi * t / a.precess
        x = a.x0 + env * a.x_amp * math.sin(2 * math.pi * fx * t + delta)
        s = S0 + env * a.s_amp * math.sin(2 * math.pi * fs * t)
        z = a.z0 + env * a.z_amp * math.sin(2 * math.pi * fz * t)
        sh.to(x, z, s, a.dt)
    sh.glide(a.x0, a.z0, S0, 1.0)
    return sh


def build_pivot(a, model) -> Show:
    px, pz = a.point_x, a.point_z  # the tip point held still (vertical-pose MPos)
    sh = Show(a, model, px, pz + a.approach)
    sh.glide(px, pz, S0, a.approach / 3.0 + 0.5)
    sh.hold(1.5)
    for _ in range(a.repeat):
        for peak in a.peaks:
            for leg in ((S0, peak), (peak, S0)):
                n = max(2, int(math.ceil(abs(leg[1] - leg[0]) / a.max_step)))
                n = max(n, int(math.ceil(a.bow_time / 0.25)))
                steps = []
                for k in range(1, n + 1):
                    s = leg[0] + ease(k / n) * (leg[1] - leg[0])
                    cx, cz = model.comp(s)
                    steps.append((px + cx, pz + cz, s))
                # slow the whole leg evenly if any step outruns X or Z, so the bow stays smooth
                dt = a.bow_time / n
                prev = (sh.x, sh.z)
                ratio = 1.0
                for x, z, _s in steps:
                    ratio = max(ratio, abs(x - prev[0]) / V_X / dt, abs(z - prev[1]) / V_Z / dt)
                    prev = (x, z)
                for x, z, s in steps:
                    sh.to(x, z, s, dt * ratio)
                sh.hold(a.hold if leg[0] == S0 else a.rest)
    sh.glide(px, pz + a.approach, S0, a.approach / 3.0 + 0.5)
    return sh


def build_windup(a, model) -> Show:
    sh = Show(a, model, a.x0, a.z0)
    for rep in range(a.repeat):
        m = 1 if rep % 2 == 0 else -1  # mirror every other repetition
        wind_s = S0 + m * (a.wind_s - S0)
        snap_s = S0 + m * (a.snap_s - S0)
        # 1. anticipation: tilt one way, lean back and crouch
        sh.glide(a.x0 + m * a.wind_x, a.z0 - a.crouch, wind_s, a.wind_time)
        # 2. tension: hold with a fine quiver
        n = max(1, int(round(a.hold * a.quiver_hz * 2)))
        for k in range(n):
            sh.to(sh.x, sh.z, wind_s + (a.quiver if k % 2 == 0 else -a.quiver), 0.5 / a.quiver_hz)
        sh.to(sh.x, sh.z, wind_s, 0.05)
        # 3. snap: the servo jumps past centre at once; the body follows as fast as Z/X allow
        x_snap, z_snap = a.x0 - m * a.snap_x, a.z0 + a.snap_rise
        sh.to(sh.x, sh.z, snap_s, 0.08)
        follow = max(0.25, 0.5 * math.pi * max(abs(x_snap - sh.x) / V_X, abs(z_snap - sh.z) / V_Z))
        x1, z1 = sh.x, sh.z
        nf = max(1, int(math.ceil(follow / a.dt)))
        for k in range(1, nf + 1):
            e = ease(k / nf)
            sh.to(x1 + e * (x_snap - x1), z1 + e * (z_snap - z1), snap_s, follow / nf)
        # 4. follow-through: damped oscillation of the servo while the body settles home
        ns = int(math.ceil(a.settle_time / a.dt))
        x2, z2 = sh.x, sh.z
        for k in range(1, ns + 1):
            t = k * a.dt
            e = ease(t / a.settle_time)
            s = S0 + (snap_s - S0) * math.exp(-t / a.settle_tau) * math.cos(2 * math.pi * a.settle_hz * t)
            sh.to(x2 + e * (a.x0 - x2), z2 + e * (a.z0 - z2), s, a.dt)
        sh.to(a.x0, a.z0, S0, 0.1)
        sh.hold(a.pause)
    return sh


def main(argv=None) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-o", "--out", required=True)
    common.add_argument("--preview", default=None, help="side-view PNG of the tip trail and iron poses")
    common.add_argument("--cal", default=None, help="tilt model JSON (default tilt_calibration.json, else nominal)")
    common.add_argument("--wax-top", type=float, default=-127.0, help="MPos Z of the highest wax under the arm")
    common.add_argument("--tip-margin", type=float, default=10.0)
    common.add_argument("--s-range", type=int, nargs=2, default=[350, 710], help="servo limits (about +-45 deg)")
    common.add_argument("--z-floor", type=float, default=-151.5)
    common.add_argument("--x-range", type=float, nargs=2, default=[0.0, 182.0])
    common.add_argument("--dt", type=float, default=0.05, help="segment duration (s)")

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="move", required=True)

    li = sub.add_parser("lissajous", parents=[common], help="morphing X/servo knot")
    li.add_argument("--x0", type=float, default=80.0)
    li.add_argument("--z0", type=float, default=-100.0)
    li.add_argument("--ratio", type=int, nargs=2, default=[3, 2], help="X : servo frequency ratio")
    li.add_argument("--f0", type=float, default=0.05, help="base frequency (Hz)")
    li.add_argument("--x-amp", type=float, default=40.0)
    li.add_argument("--s-amp", type=float, default=60.0, help="servo amplitude (S units)")
    li.add_argument("--z-amp", type=float, default=5.0)
    li.add_argument("--z-ratio", type=float, default=1.0)
    li.add_argument("--phase", type=float, default=math.pi / 2)
    li.add_argument("--precess", type=float, default=90.0, help="seconds per full phase drift")
    li.add_argument("--duration", type=float, default=120.0)
    li.add_argument("--ramp", type=float, default=5.0)

    pv = sub.add_parser("pivot", parents=[common], help="tip holds a point while the body bows")
    pv.add_argument("--point-x", type=float, default=60.0, help="MPos X of the held tip point")
    pv.add_argument("--point-z", type=float, default=-100.0, help="MPos Z of the held tip point")
    pv.add_argument("--peaks", type=int, nargs="+", default=[700, 600, 420],
                    help="bow targets in S (above 530 inward, below outward)")
    pv.add_argument("--bow-time", type=float, default=4.0, help="seconds per bow leg")
    pv.add_argument("--hold", type=float, default=1.5, help="hold at the bottom of a bow")
    pv.add_argument("--rest", type=float, default=1.0, help="hold upright between bows")
    pv.add_argument("--max-step", type=float, default=2.0, help="max S per compensated step")
    pv.add_argument("--approach", type=float, default=15.0)
    pv.add_argument("--repeat", type=int, default=1)

    wu = sub.add_parser("windup", parents=[common], help="anticipation, snap, follow-through")
    wu.add_argument("--x0", type=float, default=80.0)
    wu.add_argument("--z0", type=float, default=-100.0)
    wu.add_argument("--wind-s", type=int, default=660, help="wind-up tilt (mirrored on repeats)")
    wu.add_argument("--wind-x", type=float, default=30.0, help="carriage lean during the wind-up")
    wu.add_argument("--crouch", type=float, default=6.0)
    wu.add_argument("--wind-time", type=float, default=2.5)
    wu.add_argument("--hold", type=float, default=0.8)
    wu.add_argument("--quiver", type=int, default=3, help="+-S during the held tension")
    wu.add_argument("--quiver-hz", type=float, default=8.0)
    wu.add_argument("--snap-s", type=int, default=410, help="snap target past centre")
    wu.add_argument("--snap-x", type=float, default=25.0)
    wu.add_argument("--snap-rise", type=float, default=8.0)
    wu.add_argument("--settle-time", type=float, default=3.0)
    wu.add_argument("--settle-hz", type=float, default=1.3)
    wu.add_argument("--settle-tau", type=float, default=0.6)
    wu.add_argument("--pause", type=float, default=1.5)
    wu.add_argument("--repeat", type=int, default=2)

    a = ap.parse_args(argv)
    if a.s_range[0] < 160 or a.s_range[1] > 870:
        raise SystemExit("--s-range outside the 820..2240 us servo clamp (S160..S870)")
    model = TiltModel.load(a.cal)
    show = {"lissajous": build_lissajous, "pivot": build_pivot, "windup": build_windup}[a.move](a, model)
    lines, info = validate_and_emit(show, a.move)
    poses = info.pop("_poses")
    if a.preview:
        preview(show, poses, Path(a.preview))
    info["tilt_model"] = model.source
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

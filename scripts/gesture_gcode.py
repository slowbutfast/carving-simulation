"""Expressive cold-iron gestures for carver_r4 with only X, Z and the tilt servo.

    .venv/bin/python scripts/gesture_gcode.py gaze  -o logs/gesture/gaze.nc  --preview logs/gesture/gaze.png
    .venv/bin/python scripts/gesture_gcode.py draw  -o logs/gesture/star.nc  --shape star --preview logs/gesture/star.png
    .venv/bin/python scripts/gesture_gcode.py pivot -o logs/gesture/pivot.nc --preview logs/gesture/pivot.png

With theta out of service the machine is a planar arm: X slides the carriage, Z
lifts it, the servo swings the iron about its shaft. The servo is by far the
fastest joint, X is next (60 mm/s) and Z is slow (15 mm/s), so these gestures put
their speed in the servo and X and keep Z for small, slow accents.

* ``gaze``: the iron's line of sight (servo axis -> tip, extended) stays locked
  on a target while the body wanders; then saccades (instant servo re-aims with
  the body frozen), a double take and lunge, and tracking a moving target with
  the body following late.
* ``draw``: the tip traces a single-stroke figure in the X-Z plane (star, heart,
  spiral, infinity, rose, spirograph or a CSV of points). The spare degree of
  freedom is the iron's lean: ``brush`` drags the tip behind the stroke,
  ``focus`` keeps the iron pointed at one spot like a spotlight, ``fixed`` and
  ``upright`` hold an angle. Speeds are planned with corner stops and an
  acceleration limit. Tape an LED to the tip and take a long exposure.
* ``pivot``: the iron swings like a pendulum around a still point that walks
  down the iron: the servo axis (servo only, fast), mid-shaft, the tip (the
  carriage carries the full compensation, slow and broad), then a point in the
  air beyond the tip; a bow with nods to each side closes it. Each pendulum
  keeps its period while its amplitude decays, and the period is the fastest
  the axes allow at that still point.

Every program is checked before it is written: no ``Y`` word, carriage inside the
X travel and Z soft floor, servo inside ``--s-range``, the tip (from the tilt
model) at least ``--tip-margin`` above the wax at every sample and at the
intermediate state of each servo step. Servo steps are ordered so a tilt-induced
tip move is upward: servo-then-carriage when S rises, carriage-then-servo when S
falls. Motion is paced to 90 % of each axis's max rate and to ``--servo-dps``.

The iron must be COLD.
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
SERVO_HW_DPS = 400.0  # a hobby servo's own slew, used to time instant snaps


def ease(u: float) -> float:
    """Cosine ease-in-out on [0, 1]."""
    u = min(1.0, max(0.0, u))
    return 0.5 - 0.5 * math.cos(math.pi * u)


def lerp(p: float, q: float, e: float) -> float:
    return p + e * (q - p)


class Show:
    """Carriage samples ``(dt, X, Z, S)`` from a rest pose, plus the geometry helpers.

    Carriage MPos (X, Z) is where the tip sits at ``S0``; the servo axis is at
    ``(X - ax, Z - az)`` and the tip at ``axis + model.tip(S)``.
    """

    def __init__(self, args, model: TiltModel, x0: float, z0: float) -> None:
        self.args = args
        self.model = model
        self.rest = (x0, z0)
        self.samples: list[tuple[float, float, float, int]] = []
        self.markers: list[tuple[float, float]] = []
        self.x, self.z, self.s = x0, z0, S0
        self.v_s = args.servo_dps / model.deg_per_s  # S units per second

    # -- geometry -------------------------------------------------------------
    def axis(self, x: float, z: float) -> tuple[float, float]:
        return (x - self.model.ax, z - self.model.az)

    def tip(self, x: float, z: float, s: float) -> tuple[float, float]:
        cx, cz = self.model.comp(s)
        return (x - cx, z - cz)

    def aim(self, dx: float, dz: float) -> float:
        """Servo value whose axis -> tip direction is (dx, dz)."""
        phi = math.atan2(self.model.az, self.model.ax) - math.atan2(dz, dx)
        phi = (phi + math.pi) % (2.0 * math.pi) - math.pi
        return self.model.s0 + math.degrees(phi) / self.model.deg_per_s

    def look_at(self, x: float, z: float, target) -> float:
        px, pz = self.axis(x, z)
        return self.aim(target[0] - px, target[1] - pz)

    # -- timeline -------------------------------------------------------------
    def to(self, x: float, z: float, s: float, dt: float) -> None:
        self.samples.append((dt, x, z, int(round(s))))
        self.x, self.z, self.s = x, z, int(round(s))

    def hold(self, seconds: float) -> None:
        if seconds > 0:
            self.samples.append((seconds, self.x, self.z, self.s))

    def paced(self, fn, seconds: float) -> float:
        """Follow pose ``fn(u) -> (x, z, s)`` for u in (0, 1] in at least ``seconds``.

        The whole move is slowed uniformly until no step outruns X, Z or the
        servo, so eases and pendulums keep their shape; steps are subdivided so a
        servo step stays within ``--max-step`` (down to ``--dt-min``).
        """
        a = self.args
        start = (self.x, self.z, self.s)

        def sample(n):
            return [fn(k / n) for k in range(1, n + 1)]

        def stats(poses):
            need = ds = 0.0
            px, pz, ps = start
            for x, z, s in poses:
                need = max(need, abs(x - px) / V_X, abs(z - pz) / V_Z, abs(s - ps) / self.v_s)
                ds = max(ds, abs(s - ps))
                px, pz, ps = x, z, s
            return need, ds

        n = max(1, math.ceil(seconds / a.dt))
        poses = sample(n)
        need, ds = stats(poses)
        total = max(seconds, need * n)
        if ds > a.max_step:
            n2 = min(math.ceil(n * ds / a.max_step), max(n, int(total / a.dt_min)))
            if n2 > n:
                n = n2
                poses = sample(n)
                need, _ = stats(poses)
                total = max(seconds, need * n)
        for x, z, s in poses:
            self.to(x, z, s, total / n)
        return total

    def glide(self, x: float, z: float, s: float, seconds: float) -> None:
        x1, z1, s1 = self.x, self.z, self.s
        self.paced(lambda u: (lerp(x1, x, ease(u)), lerp(z1, z, ease(u)), lerp(s1, s, ease(u))), seconds)

    def snap(self, s: float) -> None:
        """Servo-only jump at the servo's own speed; the body stays frozen."""
        dphi = abs(s - self.s) * self.model.deg_per_s
        self.to(self.x, self.z, s, max(0.1, dphi / SERVO_HW_DPS))


# ------------------------------------------------------------------ emit/check
def validate_and_emit(show: Show, title: str) -> tuple[list[str], dict]:
    a = show.args
    x0, z0 = show.rest
    wax_ok = a.wax_top + a.tip_margin
    problems: list[str] = []
    stretched = 0
    lines = [
        f"; gesture_gcode.py {title} -- COLD iron, X/Z/servo only (no Y words)",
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
    seconds = 1.4
    px, pz, ps = x0, z0, S0
    tips = [show.tip(x0, z0, S0)]
    poses = [(x0, z0, S0)]
    rates = []
    for i, (dt, x, z, s) in enumerate(show.samples):
        where = f"sample {i}"
        if not (a.x_range[0] <= x <= a.x_range[1]):
            problems.append(f"{where}: carriage X{x:.2f} outside {a.x_range}")
        if not (a.z_floor <= z <= -5.0):
            problems.append(f"{where}: carriage Z{z:.2f} outside [{a.z_floor}, -5]")
        if not (a.s_range[0] <= s <= a.s_range[1]):
            problems.append(f"{where}: S{s} outside {a.s_range}")
        for sx, sz, ss in ((x, z, s), (px, pz, s) if s > ps else (x, z, ps)):
            tz = show.tip(sx, sz, ss)[1]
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
        rates.append((2 if servo else 1) / max(dt, 1e-3))
        seconds += dt
        px, pz, ps = x, z, s
        tips.append(show.tip(x, z, s))
        poses.append((x, z, s))
    if ps != S0:
        lines.append(f"M3 S{S0}")
    lines += ["G4 P0.500", "G0 Z-10.000", "G94", "M2"]
    if any("Y" in ln for ln in lines if not ln.startswith(";")):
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
        "peak_lines_per_s": round(max(rates), 1) if rates else 0.0,
        "problems": problems[:12],
        "n_problems": len(problems),
    }
    if rates and max(rates) > 90:
        problems.append(f"peak line rate {max(rates):.0f}/s is too close to the streamer's ~110/s")
        info["n_problems"] = len(problems)
        info["problems"] = problems[:12]
    info["_poses"] = poses
    return lines, info


def preview(show: Show, poses: list, path: Path) -> None:
    """Side view (X right, Z up): iron poses, tip trail coloured by time, markers, wax top."""
    a = show.args
    sc = 3.0
    top = max(show.axis(x, z)[1] for x, z, _s in poses)
    x_lo, x_hi, z_lo, z_hi = -40.0, 220.0, a.wax_top - 25.0, max(40.0, top + 8.0)
    w, h = int((x_hi - x_lo) * sc), int((z_hi - z_lo) * sc)
    img = np.full((h, w, 3), 255, np.uint8)

    def dot(x, z, color, r=1):
        u, v = int((x - x_lo) * sc), int((z_hi - z) * sc)
        if -r <= u < w + r and -r <= v < h + r:  # negative slice bounds would wrap
            img[max(0, v - r):min(h, v + r + 1), max(0, u - r):min(w, u + r + 1)] = color

    def seg(p, q, color, r=0):
        n = int(max(abs(p[0] - q[0]), abs(p[1] - q[1])) * sc) + 1
        for t in np.linspace(0, 1, n):
            dot(p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]), color, r)

    seg((x_lo, a.wax_top), (x_hi, a.wax_top), (150, 110, 60), 1)
    seg((x_lo, a.wax_top + a.tip_margin), (x_hi, a.wax_top + a.tip_margin), (230, 200, 160))
    for xb in a.x_range:
        seg((xb, z_lo), (xb, z_hi), (220, 220, 220))
    stride = max(1, len(poses) // 40)
    for i, (x, z, s) in enumerate(poses):
        if i % stride == 0:
            tx, tz = show.tip(x, z, s)
            ax_pt = show.axis(x, z)
            seg(ax_pt, (tx, tz), (195, 195, 210))
            dot(ax_pt[0], ax_pt[1], (90, 90, 120), 1)
    n = len(poses)
    for i, (x, z, s) in enumerate(poses):
        tx, tz = show.tip(x, z, s)
        f = i / max(1, n - 1)
        dot(tx, tz, (int(40 + 200 * f), int(80 * (1 - f)), int(220 * (1 - f))), 1)
    for mx, mz in show.markers:
        seg((mx - 4, mz - 4), (mx + 4, mz + 4), (0, 150, 60), 1)
        seg((mx - 4, mz + 4), (mx + 4, mz - 4), (0, 150, 60), 1)
    raw = b"".join(b"\x00" + img[y].tobytes() for y in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


# ------------------------------------------------------------------------ gaze
def build_gaze(a, model) -> Show:
    sh = Show(a, model, a.x0, a.z0)
    work, left, right = tuple(a.work), tuple(a.left), tuple(a.right)
    sh.markers += [work, left, right]

    def lock(x_fn, z_fn, target_fn, seconds):
        sh.paced(lambda u: (x_fn(u), z_fn(u), sh.look_at(x_fn(u), z_fn(u), target_fn(u))), seconds)

    def body_to(x1, z1, target, seconds):
        xs, zs = sh.x, sh.z
        lock(lambda u: lerp(xs, x1, ease(u)), lambda u: lerp(zs, z1, ease(u)), lambda u: target, seconds)

    def breathe(target, seconds):
        xb, zb = sh.x, sh.z
        c = max(1, round(seconds / a.breath_period))
        lock(lambda u: xb, lambda u: zb + a.breath * (0.5 - 0.5 * math.cos(2 * math.pi * c * u)),
             lambda u: target, seconds)

    def saccade(target, fixate):
        sh.snap(sh.look_at(sh.x, sh.z, target))
        if fixate >= a.breath_period:
            breathe(target, fixate)
        else:
            sh.hold(fixate)

    # open: settle onto the work and breathe
    sh.glide(a.x0, a.z0, sh.look_at(a.x0, a.z0, work), 1.0)
    breathe(work, 2 * a.breath_period)
    # 1. the body wanders, the gaze does not
    body_to(a.x0 - a.sweep, a.z0 + a.bob, work, 2.0)
    body_to(a.x0 + a.sweep, a.z0 - a.bob, work, 3.0)
    body_to(a.x0, a.z0, work, 2.0)
    sh.hold(0.8)
    # 2. saccades: frozen body, instant re-aims, fixations
    saccade(left, 1.6)
    saccade(right, 1.6)
    saccade(work, 1.0)
    # 3. double take, then lean in on the left target and back off still staring
    saccade(left, 0.3)
    saccade(work, 0.8)
    saccade(left, 0.35)
    body_to(a.x0 - a.lunge, a.z0 - a.crouch, left, 1.0)
    breathe(left, a.breath_period)
    body_to(a.x0, a.z0, left, 1.6)
    saccade(work, 0.8)
    # 4. track a moving target along the work line; the body follows late
    c = a.track_cycles

    def env(u):
        return ease(min(1.0, u * c / 0.5)) * ease(min(1.0, (1.0 - u) * c / 0.5))

    def target(u):
        return (work[0] + a.track_amp * env(u) * math.sin(2 * math.pi * c * u), work[1])

    def body_x(u):
        return a.x0 + a.follow * a.track_amp * env(u) * math.sin(2 * math.pi * c * u - a.lag)

    sh.glide(sh.x, sh.z, sh.look_at(sh.x, sh.z, target(0.0)), 0.3)
    lock(body_x, lambda u: a.z0, target, c * a.track_period)
    # 5. home and a nod
    body_to(a.x0, a.z0, work, 0.8)
    sh.hold(0.6)
    body_to(a.x0, a.z0 - a.nod, work, 0.35)
    body_to(a.x0, a.z0, work, 0.5)
    sh.hold(0.8)
    sh.glide(a.x0, a.z0, S0, 0.6)
    return sh


# ------------------------------------------------------------------------ draw
def shape_points(a) -> tuple[np.ndarray, bool]:
    """Single-stroke figure, centred and scaled to ``--size`` mm (unless from CSV)."""
    if a.shape == "points":
        if not a.points:
            raise SystemExit("--shape points needs --points file.csv (x,z in mm about --center)")
        return np.loadtxt(a.points, delimiter=",", ndmin=2)[:, :2], True
    if a.shape == "star":
        th = np.arange(6) * 4.0 * np.pi / 5.0
        pts = np.c_[np.sin(th), np.cos(th)]
    elif a.shape == "heart":
        t = np.linspace(0, 2 * np.pi, 600)
        pts = np.c_[16 * np.sin(t) ** 3, 13 * np.cos(t) - 5 * np.cos(2 * t) - 2 * np.cos(3 * t) - np.cos(4 * t)]
    elif a.shape == "spiral":
        t = np.linspace(0, 2 * np.pi * a.turns, int(300 * a.turns))
        r = t / t[-1]
        pts = np.c_[r * np.sin(t), r * np.cos(t)]
    elif a.shape == "infinity":
        t = np.linspace(0, 2 * np.pi, 600)
        d = 1 + np.sin(t) ** 2
        pts = np.c_[np.cos(t) / d, np.sin(t) * np.cos(t) / d]
    elif a.shape == "rose":
        span = np.pi if a.rose_k % 2 else 2 * np.pi
        t = np.linspace(0, span, 300 * a.rose_k)
        r = np.cos(a.rose_k * t)
        pts = np.c_[r * np.cos(t), r * np.sin(t)]
    elif a.shape == "spiro":
        big, small, d = a.spiro
        span = 2 * np.pi * small / math.gcd(int(big), int(small))
        t = np.linspace(0, span, int(400 * span / (2 * np.pi)))
        k = (big - small) / small
        pts = np.c_[(big - small) * np.cos(t) + d * np.cos(k * t), (big - small) * np.sin(t) - d * np.sin(k * t)]
    else:
        raise SystemExit(f"unknown shape {a.shape}")
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    pts = (pts - 0.5 * (lo + hi)) / (0.5 * (hi - lo).max()) * (0.5 * a.size)
    return pts, False


def densify(pts: np.ndarray, ds: float) -> tuple[np.ndarray, np.ndarray]:
    """Resample to <= ds spacing; also return which samples are original vertices."""
    out, vert = [pts[0]], [True]
    for p, q in zip(pts[:-1], pts[1:]):
        n = max(1, int(math.ceil(np.hypot(*(q - p)) / ds)))
        for k in range(1, n + 1):
            out.append(p + (q - p) * k / n)
            vert.append(k == n)
    arr = np.array(out)
    keep = np.r_[True, np.hypot(*np.diff(arr, axis=0).T) > 1e-6]
    return arr[keep], np.array(vert)[keep]


def plan_speeds(pts: np.ndarray, a) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Tip speed at each sample: per-axis caps, stops at sharp corners, accel limit."""
    d = np.diff(pts, axis=0)
    seg_len = np.hypot(d[:, 0], d[:, 1])
    u = d / seg_len[:, None]
    seg_cap = np.minimum(0.85 * V_X / np.maximum(np.abs(u[:, 0]), 1e-6),
                         0.85 * V_Z / np.maximum(np.abs(u[:, 1]), 1e-6))
    v = np.full(len(pts), a.speed)
    v[:-1] = np.minimum(v[:-1], seg_cap)
    v[1:] = np.minimum(v[1:], seg_cap)
    corner = np.zeros(len(pts), bool)
    for i in range(1, len(pts) - 1):
        th = math.acos(float(np.clip(u[i - 1] @ u[i], -1.0, 1.0)))
        if th > math.radians(a.corner_deg):
            v[i] = 0.0
            corner[i] = True
        elif th > 1e-6:
            v[i] = min(v[i], math.sqrt(a.accel * 0.5 * (seg_len[i - 1] + seg_len[i]) / th))
    v[0] = v[-1] = 0.0
    for i in range(1, len(pts)):
        v[i] = min(v[i], math.sqrt(v[i - 1] ** 2 + 2 * a.accel * seg_len[i - 1]))
    for i in range(len(pts) - 2, -1, -1):
        v[i] = min(v[i], math.sqrt(v[i + 1] ** 2 + 2 * a.accel * seg_len[i]))
    dt = 2 * seg_len / np.maximum(v[:-1] + v[1:], 0.5)
    tang = np.vstack([u[:1], 0.5 * (u[:-1] + u[1:]), u[-1:]])
    return v, tang, dt, corner


def build_draw(a, model) -> Show:
    raw, absolute = shape_points(a)
    cx, cz = a.center
    pts, _vert = densify(raw + np.array([cx, cz]), 0.5)
    v, tang, dt_plan, corner = plan_speeds(pts, a)
    k = model.deg_per_s
    probe = Show(a, model, cx, cz)
    poses = []
    for (tx, tz), vi, tv in zip(pts, v, tang):
        if a.lean_mode == "upright":
            s = S0
        elif a.lean_mode == "fixed":
            s = a.lean_s
        elif a.lean_mode == "brush":
            s = model.s0 + a.lean * math.tanh(vi * tv[0] / (0.5 * a.speed)) / k
        else:  # focus: tip -> focus is the iron's direction
            s = probe.aim(a.focus[0] - tx, a.focus[1] - tz)
        s = int(round(s))
        ox, oz = model.comp(s)
        poses.append((tx + ox, tz + oz, s))
    v_s = a.servo_dps / k
    dts = []
    for i in range(1, len(poses)):
        (x0, z0, s0), (x1, z1, s1) = poses[i - 1], poses[i]
        dts.append(max(dt_plan[i - 1], abs(x1 - x0) / V_X, abs(z1 - z0) / V_Z, abs(s1 - s0) / v_s))
    # merge to >= --dt per line, never across a corner stop
    stroke, acc = [], 0.0
    for i in range(1, len(poses)):
        acc += dts[i - 1]
        if acc >= a.dt or corner[i] or i == len(poses) - 1:
            if acc < a.dt_min and stroke:
                # a sliver before a corner or the end: stretch the previous chord onto it
                stroke[-1] = (poses[i], stroke[-1][1] + acc)
            else:
                stroke.append((poses[i], max(acc, a.dt_min)))
            acc = 0.0

    x_s, z_s, s_s = poses[0]
    sh = Show(a, model, x_s, z_s + a.approach)
    if a.lean_mode == "focus":
        sh.markers.append(tuple(a.focus))
    closed = float(np.hypot(*(pts[0] - pts[-1]))) < 1.0
    sh.glide(x_s, z_s, s_s, 1.2)
    sh.hold(a.dwell)
    for loop in range(a.loops):
        if loop and not closed:
            sh.hold(0.4)
            sh.glide(x_s, z_s, s_s, 1.5)
            sh.hold(0.4)
        for (x, z, s), d in stroke:
            sh.to(x, z, s, d)
    sh.hold(a.dwell)
    sh.glide(sh.x, sh.z + a.approach, S0, 1.2)
    return sh


# ----------------------------------------------------------------------- pivot
def build_pivot(a, model) -> Show:
    px, pz = a.point
    sh = Show(a, model, px, pz + a.approach)
    k = model.deg_per_s
    wax_ok = a.wax_top + a.tip_margin

    def pose(f, phi):
        s = int(round(model.s0 + phi / k))
        cx, cz = model.comp(s)
        return (px + f * cx, pz + f * cz, s)

    def ok(f, phi):
        x, z, s = pose(f, phi)
        return (a.x_range[0] + 1 <= x <= a.x_range[1] - 1 and a.z_floor + 0.5 <= z <= -5
                and a.s_range[0] <= s <= a.s_range[1] and sh.tip(x, z, s)[1] >= wax_ok + 0.5)

    def amp_for(f):
        amp = float(a.amp)
        while amp > 2 and not all(ok(f, p) for p in np.linspace(-amp, amp, 41)):
            amp -= 1.0
        return amp

    sh.glide(px, pz, S0, 1.5)
    sh.hold(1.0)
    report = []
    for f in a.fractions:
        amp = amp_for(f)
        ax_pt = sh.axis(px, pz)
        sh.markers.append((ax_pt[0] + f * model.ax, ax_pt[1] + f * model.az))
        c = a.swings

        def swing(u, f=f, amp=amp, c=c):
            t = c * u
            env = ease(min(1.0, t / 0.5)) * ease(min(1.0, (c - t) / 0.5)) * a.decay ** t
            return pose(f, amp * env * math.sin(2 * math.pi * t))

        took = sh.paced(swing, c * a.min_period)
        report.append({"still_point": f, "amp_deg": amp, "period_s": round(took / c, 2)})
        sh.hold(a.rest)
    # finale: bow to each side at the tip, with nods
    amp = amp_for(1.0)
    for side in (1.0, -1.0):
        sh.paced(lambda u, side=side: pose(1.0, side * amp * ease(u)), a.bow_time)
        sh.hold(0.5)
        nod_amp = min(a.nod_deg, amp - 2)
        sh.paced(lambda u, side=side: pose(1.0, side * (amp - nod_amp * (0.5 - 0.5 * math.cos(2 * math.pi * a.nods * u)))),
                 a.nods * 0.5)
        sh.hold(0.4)
        sh.paced(lambda u, side=side: pose(1.0, side * amp * (1.0 - ease(u))), a.bow_time)
        sh.hold(0.8)
    sh.glide(px, pz + a.approach, S0, 1.5)
    sh.report = report
    return sh


# ------------------------------------------------------------------------ main
def main(argv=None) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-o", "--out", required=True)
    common.add_argument("--preview", default=None, help="side-view PNG of the tip trail and iron poses")
    common.add_argument("--cal", default=None, help="tilt model JSON (default tilt_calibration.json, else nominal)")
    common.add_argument("--wax-top", type=float, default=-127.0, help="MPos Z of the highest wax under the arm")
    common.add_argument("--tip-margin", type=float, default=10.0)
    common.add_argument("--s-range", type=int, nargs=2, default=[350, 710], help="servo limits (about +-44 deg)")
    common.add_argument("--z-floor", type=float, default=-151.5)
    common.add_argument("--x-range", type=float, nargs=2, default=[0.0, 182.0])
    common.add_argument("--servo-dps", type=float, default=150.0, help="servo rate cap for paced moves (deg/s)")
    common.add_argument("--max-step", type=float, default=3.0, help="max S per line in paced moves")
    common.add_argument("--dt", type=float, default=0.05, help="nominal segment duration (s)")
    common.add_argument("--dt-min", type=float, default=0.03, help="shortest segment (keeps the line rate down)")

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="move", required=True)

    gz = sub.add_parser("gaze", parents=[common], help="line of sight locked on targets while the body moves")
    gz.add_argument("--x0", type=float, default=95.0)
    gz.add_argument("--z0", type=float, default=-100.0)
    gz.add_argument("--work", type=float, nargs=2, default=[95.0, -135.0], help="X Z of the main target")
    gz.add_argument("--left", type=float, nargs=2, default=[15.0, -115.0])
    gz.add_argument("--right", type=float, nargs=2, default=[175.0, -115.0])
    gz.add_argument("--sweep", type=float, default=65.0, help="body X wander while locked")
    gz.add_argument("--bob", type=float, default=6.0)
    gz.add_argument("--lunge", type=float, default=45.0)
    gz.add_argument("--crouch", type=float, default=8.0)
    gz.add_argument("--breath", type=float, default=1.0, help="Z rise of an idle breath (mm)")
    gz.add_argument("--breath-period", type=float, default=1.6)
    gz.add_argument("--track-amp", type=float, default=60.0)
    gz.add_argument("--track-period", type=float, default=4.0)
    gz.add_argument("--track-cycles", type=int, default=2)
    gz.add_argument("--follow", type=float, default=0.6, help="body X gain while tracking")
    gz.add_argument("--lag", type=float, default=0.9, help="body phase lag while tracking (rad)")
    gz.add_argument("--nod", type=float, default=4.0)

    dr = sub.add_parser("draw", parents=[common], help="trace a figure in the air with the tip")
    dr.add_argument("--shape", default="star", choices=["star", "heart", "spiral", "infinity", "rose", "spiro", "points"])
    dr.add_argument("--points", default=None, help="CSV of x,z (mm, about --center) for --shape points")
    dr.add_argument("--center", type=float, nargs=2, default=[95.0, -75.0], help="tip X Z of the figure centre")
    dr.add_argument("--size", type=float, default=60.0, help="largest extent of the figure (mm)")
    dr.add_argument("--speed", type=float, default=30.0, help="max tip speed (mm/s)")
    dr.add_argument("--accel", type=float, default=150.0, help="tip acceleration limit (mm/s^2)")
    dr.add_argument("--corner-deg", type=float, default=45.0, help="turns sharper than this stop dead")
    dr.add_argument("--lean-mode", default="brush", choices=["brush", "focus", "fixed", "upright"])
    dr.add_argument("--lean", type=float, default=18.0, help="brush lean at full horizontal speed (deg)")
    dr.add_argument("--lean-s", type=int, default=S0, help="servo value for --lean-mode fixed")
    dr.add_argument("--focus", type=float, nargs=2, default=None, help="X Z the iron points at (default under the centre)")
    dr.add_argument("--turns", type=float, default=3.0)
    dr.add_argument("--rose-k", type=int, default=5)
    dr.add_argument("--spiro", type=float, nargs=3, default=[5.0, 3.0, 5.0], help="R r d")
    dr.add_argument("--loops", type=int, default=1)
    dr.add_argument("--dwell", type=float, default=1.5, help="still time before and after (shutter)")
    dr.add_argument("--approach", type=float, default=10.0)

    pv = sub.add_parser("pivot", parents=[common], help="pendulum about a still point that walks down the iron")
    pv.add_argument("--point", type=float, nargs=2, default=[91.0, -100.0], help="carriage X Z at rest (= tip point)")
    pv.add_argument("--fractions", type=float, nargs="+", default=[0.0, 0.5, 1.0, 1.6],
                    help="still point along the iron: 0 servo axis, 1 tip, >1 beyond the tip")
    pv.add_argument("--amp", type=float, default=40.0, help="pendulum amplitude (deg), cut to what fits")
    pv.add_argument("--swings", type=int, default=3)
    pv.add_argument("--decay", type=float, default=0.75, help="amplitude kept per swing")
    pv.add_argument("--min-period", type=float, default=1.2, help="fastest swing period (s)")
    pv.add_argument("--rest", type=float, default=1.2)
    pv.add_argument("--bow-time", type=float, default=2.0)
    pv.add_argument("--nods", type=int, default=3)
    pv.add_argument("--nod-deg", type=float, default=6.0)
    pv.add_argument("--approach", type=float, default=15.0)

    a = ap.parse_args(argv)
    if a.s_range[0] < 160 or a.s_range[1] > 870:
        raise SystemExit("--s-range outside the 820..2240 us servo clamp (S160..S870)")
    if a.move == "draw" and a.focus is None:
        a.focus = [a.center[0], a.wax_top]
    model = TiltModel.load(a.cal)
    show = {"gaze": build_gaze, "draw": build_draw, "pivot": build_pivot}[a.move](a, model)
    lines, info = validate_and_emit(show, a.move)
    poses = info.pop("_poses")
    if a.preview:
        preview(show, poses, Path(a.preview))
    info["tilt_model"] = model.source
    if getattr(show, "report", None):
        info["sections"] = show.report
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

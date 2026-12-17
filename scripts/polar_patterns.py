"""Polar demo carves: machine G-code plus a studio simulation payload.

Default stock is the concave 140 x 80 mm cylinder (``--stock bowl``, rim Z -83,
centre Z -93; CALIBRATION_LOG section 8):

    .venv/bin/python scripts/polar_patterns.py sunburst --gcode logs/patterns/bowl_sunburst_HOT.nc --sim static/toolpaths/bowl_sunburst.json
    .venv/bin/python scripts/polar_patterns.py terraces --gcode logs/patterns/bowl_terraces_HOT.nc --sim static/toolpaths/bowl_terraces.json
    .venv/bin/python scripts/polar_patterns.py chamfer  --gcode logs/patterns/bowl_chamfer_HOT.nc  --sim static/toolpaths/bowl_chamfer.json
    .venv/bin/python scripts/polar_patterns.py text     --gcode logs/patterns/bowl_text_HOT.nc     --sim static/toolpaths/bowl_text.json
    # then open http://localhost:8000/?toolpath=bowl_sunburst.json

On the bowl, ``sunburst`` cuts level-floored rays on the rim slope, each layer
dropped into the bowl's air and cut outward through the rim; ``terraces`` turns
the dish into concentric flat steps (outer first, inside-out); ``chamfer`` bevels
the outer rim; ``text`` follows the dish. The old square block patterns below
need ``--stock box``.

Every pattern gives the melt somewhere to go. Cuts start in free air beyond the
block edge or step sideways off an already-open cut (the peel rule), never by
plunging blind into solid wax, and every floor gets deeper toward the edge so
the melt runs out:

* ``sunburst``: radial grooves, alternately long and short, cut inward from
  beyond the edge as single-axis X moves. Each groove is cut in ``--stepdown``
  layers that stop progressively further out, so the floor steps down toward the
  edge and the melt drains out of the open end.
Depth is capped at what the heated tip reaches (``--sim-blade`` heated length
less 1 mm, or times cos(lean) when leaned): deeper, the cold barrel, wider than
the chisel, drags on the walls.

* ``staircase``: a spiral staircase around a central newel post. The floor drops
  one ``--riser`` per sector and one full turn per ``--tread`` of radius, deepest
  at the edge. It is cut layer-first, rings outside-in, serpentining so each
  ring steps sideways off the ring outside it. The dead theta wedge (Y beyond
  the travel) stays uncut and reads as the landing wall between turns.
* ``chamfer``: a flat bevel along the four top edges cut with the iron leaned
  outward (``--tilt-s``, default S360), layer-first, in square contours
  outside-in, so the blade rides along the bevel face.

Machine frame (``machine/firmware/CALIBRATION_LOG.md`` section 7): orbit centre
MPos X 33.0, wax top MPos Z -123.0, square edges facing Y 79/169/259/349 deg,
140 x 140 x 36 mm block, Y travel 0.5..335.5 (the 25 deg dead wedge contains
the middle of the 349 deg edge: the patterns skip it and report it).

Studio payload: the same moves sampled every ~1 mm into the studio's columnar
trajectory (tip and tool axis in the wax frame, box stock 140 x 140 x 36, wax
frame angle = Y - 79 deg), with the measured 3.75 mm chisel (``--sim-blade``)
and a ghost of the intended final surface. The studio rig is the CAD machine,
so its arm pose is indicative only; the carved wax is the point.

Checked before writing: X 0.5..181.5, Y in travel, carriage Z >= -151.5, tip
never deeper than the pattern depth, every X/Y rapid at the clearance height
(vertical retract first), every rapid descent below the top in free air.
"""

from __future__ import annotations

import argparse
import base64
import copy
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import kinematics  # noqa: E402
from tilt_kinematics import S0, TiltModel  # noqa: E402

RATE = {"X": 3600.0 / 60.0, "Y": 2235.395 / 60.0, "Z": 900.0 / 60.0}  # $110..$112 per second
EPS = 1e-6
ROCK_STAGES = {"ramp", "ring"}  # feed stages cut with the servo rocking (--pitch-amp-s)


# ------------------------------------------------------------------- geometry
class Block:
    """The stock seen from the machine: a flat-topped square block or a dished cylinder (bowl).

    ``top`` is the highest wax Z (the block top, or the bowl rim); ``surface(r)``
    is the local top. The bowl's dish is a spherical cap through the rim and the
    centre readings.
    """

    def __init__(self, a) -> None:
        self.a = a
        self.bowl = a.stock == "bowl"
        if self.bowl:
            self.R = self.half = a.stock_r
            self.top = a.rim_z
            self.height = a.stock_h
            self.dish = a.rim_z - a.center_z
            if not self.dish > 0:
                raise SystemExit("--rim-z must be above --center-z for a dished bowl")
            self.sphere = (self.R ** 2 + self.dish ** 2) / (2.0 * self.dish)
            self.face = a.face_z  # the top faced flat (cone level 1), or None
            if self.face is not None:
                self.top = min(self.top, self.face)
        else:
            self.top = a.wax_top
            self.half = a.half
            self.height = a.block_h

    def surface(self, r: float) -> float:
        if not self.bowl:
            return self.top
        r = min(abs(r), self.R)
        z = self.a.center_z + self.sphere - math.sqrt(self.sphere ** 2 - r * r)
        return z if self.face is None else min(z, self.face)

    def r_at_z(self, z: float) -> float:
        """Bowl: radius where the dish surface is at height ``z``."""
        h = min(max(z - self.a.center_z, 0.0), self.dish)
        return math.sqrt(max(0.0, self.sphere ** 2 - (self.sphere - h) ** 2))

    def offset_in(self, r: float, y: float) -> float:
        """How far inside the outer edge the point is (negative outside)."""
        if self.bowl:
            return self.R - abs(r)
        t = self.wax_angle(y)
        return self.half - max(abs(r * math.cos(t)), abs(r * math.sin(t)))

    def r_at_offset(self, offset: float, y: float) -> float:
        if self.bowl:
            return self.R - offset
        t = self.wax_angle(y)
        return (self.half - offset) / max(abs(math.cos(t)), abs(math.sin(t)))

    def wax_angle(self, y: float) -> float:
        """Stock-frame azimuth (CCW seen from above) of the wax under the tip at drum Y.

        With the drum's CW sense (CALIBRATION / peel runs) a larger Y brings wax at a
        smaller stock angle under the tip, so text and the dead wedge land un-mirrored.
        """
        sign = -1.0 if self.a.theta_sense == "cw" else 1.0
        return sign * math.radians(y - self.a.edge_deg)

    def edge_r(self, y: float) -> float:
        if self.bowl:
            return self.R
        t = self.wax_angle(y)
        return self.half / max(abs(math.cos(t)), abs(math.sin(t)))

    def inside(self, r: float, y: float, pad: float = 0.0) -> bool:
        if self.bowl:
            return abs(r) <= self.R + pad
        t = self.wax_angle(y)
        return max(abs(r * math.cos(t)), abs(r * math.sin(t))) <= self.half + pad

    def y_ok(self, y: float) -> bool:
        return self.a.y_range[0] - EPS <= y <= self.a.y_range[1] + EPS


class Program:
    """Tip-frame moves ``(kind, X, Y, Z, mm_s, stage)`` with checks; one lean ``S`` per program."""

    def __init__(self, a, block: Block, model: TiltModel, s: int, max_depth: float | None = None,
                 floor_z: float | None = None) -> None:
        self.a, self.b, self.model, self.s = a, block, model, s
        self.comp = model.comp(s) if s != S0 else (0.0, 0.0)
        self.trim = (0.0, 0.0)
        if s != S0 and s == a.tilt_trim_s:
            # measured correction on top of the model (the model is one S700 reading, mirrored)
            self.trim = (a.tilt_trim[0], a.tilt_trim[1])
            self.comp = (self.comp[0] + self.trim[0], self.comp[1] + self.trim[1])
        self.clear = block.top + a.clear
        self.floor_tip = floor_z if floor_z is not None else block.top - max_depth
        self.moves: list[tuple[str, float, float, float, float, str]] = []
        self.X: float | None = None
        self.Y: float | None = None
        self.Z = self.clear
        self.problems: list[str] = []

    def _r(self, x: float) -> float:
        return x - self.a.x_center

    def _push(self, kind, x, y, z, mm_s, stage) -> None:
        cx, cz = x + self.comp[0], z + self.comp[1]
        where = f"move {len(self.moves)} ({stage})"
        if not (self.a.x_range[0] - EPS <= cx <= self.a.x_range[1] + EPS):
            self.problems.append(f"{where}: carriage X{cx:.2f} outside {self.a.x_range}")
        if not (self.a.z_floor - EPS <= cz <= -5.0):
            self.problems.append(f"{where}: carriage Z{cz:.2f} outside [{self.a.z_floor}, -5]")
        if not self.b.y_ok(y):
            self.problems.append(f"{where}: Y{y:.2f} outside {self.a.y_range}")
        if z < self.floor_tip - 1e-4:
            self.problems.append(f"{where}: tip Z{z:.2f} below the pattern floor {self.floor_tip:.2f}")
        self.moves.append((kind, x, y, z, mm_s, stage))
        self.X, self.Y, self.Z = x, y, z

    def rapid(self, *, X=None, Y=None, Z=None, stage="rapid") -> None:
        given = [v is not None for v in (X, Y, Z)]
        assert sum(given) == 1, "rapids move one axis at a time"
        x = self.X if X is None else X
        y = self.Y if Y is None else Y
        z = self.Z if Z is None else Z
        if (X is not None and X != self.X) or (Y is not None and Y != self.Y):
            if self.Z < self.clear - 1e-4:
                self.problems.append(f"X/Y rapid at tip Z{self.Z:.2f} below clearance {self.clear:.2f}")
        if Z is not None and Z < self.Z and x is not None and y is not None:
            r, pad = self._r(x), 0.5 * self.a.melt_width
            local = max(self.b.surface(abs(r) - pad), self.b.surface(abs(r) + pad))
            if Z < local and self.b.inside(r, y, pad=pad):
                self.problems.append(f"rapid descent into the block at r{self._r(x):.1f} Y{y:.1f}")
        if x is None or y is None:  # first moves: position unknown yet
            self.X, self.Y, self.Z = x, y, z
            return
        self._push("rapid", x, y, z, 0.0, stage)

    def feed(self, *, X=None, Y=None, Z=None, mm_s: float, stage: str) -> None:
        self._push("feed", self.X if X is None else X, self.Y if Y is None else Y,
                   self.Z if Z is None else Z, mm_s, stage)

    def retract(self) -> None:
        # lift out of the wax at feed (the studio treats a rapid that starts
        # against a fresh cut wall as a collision), then rapid to clearance
        if self.Z < self.b.top + 0.5:
            self.feed(Z=self.b.top + 0.5, mm_s=self.a.lift_mm_s, stage="lift")
        if self.Z < self.clear - 1e-9:
            self.rapid(Z=self.clear)

    def goto(self, x: float, y: float) -> None:
        """Retract, then theta, then X, at the clearance height."""
        self.retract()
        if self.Y is None or abs(y - self.Y) > EPS:
            self.rapid(Y=y)
        if self.X is None or abs(x - self.X) > EPS:
            self.rapid(X=x)


# -------------------------------------------------------------- contour peel
def contour_peel(p: Program, layers, passes_for, open_at, mm_s: float, step_deg: float) -> None:
    """Layer-first, outside-in contour passes with sideways entry and serpentine.

    ``passes_for(depth)`` gives the passes of one layer, outside first, each a
    ``(r_fn, y_from, y_to)`` with ``r_fn(Y)`` the tip radius. ``open_at(r, Y,
    depth)`` says whether the tip may stand there at that depth (air or cut).
    """
    a, b = p.a, p.b
    for depth in layers:
        z = b.top - depth
        prev = None  # (r_fn, lo, hi) of the pass just cut at this depth
        for r_fn, y0, y1 in passes_for(depth):
            here = p.Y if p.Y is not None else y0
            start, end = (y0, y1) if abs(here - y0) <= abs(here - y1) else (y1, y0)
            r_start = r_fn(start)
            if prev is not None and p.Z == z and prev[1] - EPS <= start <= prev[2] + EPS:
                # slide along the open pass to the start, then step sideways in
                if abs(p.Y - start) > EPS:
                    _sweep(p, prev[0], p.Y, start, mm_s, step_deg, "reposition")
                p.feed(X=a.x_center + r_start, mm_s=mm_s, stage="step-in")
            else:
                # fresh entry: stand one pass outside, descend through open space, step in
                r_entry = r_start + a.stepover
                if not open_at(r_entry, start, depth):
                    p.problems.append(f"no open entry at r{r_entry:.1f} Y{start:.1f} depth {depth:.2f}")
                p.goto(a.x_center + r_entry, start)
                p.feed(Z=z, mm_s=a.descend_mm_s, stage="descend")
                p.feed(X=a.x_center + r_start, mm_s=mm_s, stage="step-in")
            _sweep(p, r_fn, start, end, mm_s, step_deg, "cut")
            prev = (r_fn, min(y0, y1), max(y0, y1))
        p.retract()


def _sweep(p: Program, r_fn, y_from: float, y_to: float, mm_s: float, step_deg: float, stage: str) -> None:
    n = max(1, int(math.ceil(abs(y_to - y_from) / step_deg)))
    const = abs(r_fn(y_from) - r_fn(0.5 * (y_from + y_to))) < 1e-9 and abs(r_fn(y_from) - r_fn(y_to)) < 1e-9
    if const:
        n = 1
    for k in range(1, n + 1):
        y = y_from + (y_to - y_from) * k / n
        p.feed(X=p.a.x_center + r_fn(y), Y=y, mm_s=mm_s, stage=stage)


def intervals(mask: np.ndarray, ys: np.ndarray) -> list[tuple[float, float]]:
    out, start = [], None
    for i, m in enumerate(mask):
        if m and start is None:
            start = i
        if (not m or i == len(mask) - 1) and start is not None:
            end = i if m else i - 1
            if end > start:
                out.append((float(ys[start]), float(ys[end])))
            start = None
    return out


# ------------------------------------------------------------------- patterns
def sunburst(a, b: Block, model):
    p = Program(a, b, model, S0, a.depth)
    sd = a.stepdown
    n_layers = int(math.ceil(a.depth / sd - 1e-9))
    rays, skipped = [], []
    for k in range(a.rays):
        y = (a.edge_deg + a.ray_offset + k * 360.0 / a.rays) % 360.0
        (rays if b.y_ok(y) else skipped).append((y, k % 2 == 0))
    rays.sort()
    spec = []
    for y, long_ray in rays:
        re = b.edge_r(y)
        r_in = a.r_in_long if long_ray else a.r_in_short
        r_out = re + a.air
        inner = [r_in + j * (re - r_in) / n_layers for j in range(n_layers)]
        spec.append((y, r_in, re, inner))
        p.goto(a.x_center + r_out, y)
        for j in range(n_layers):
            p.rapid(Z=b.top - min((j + 1) * sd, a.depth), stage="drop-in-air")
            p.feed(X=a.x_center + inner[j], mm_s=a.feed, stage="cut")
            p.feed(X=a.x_center + r_out, mm_s=a.return_feed, stage="return")
        p.retract()

    def depth_at(r, y):
        best = 0.0
        for yr, _r_in, re, inner in spec:
            dt = math.radians((y - yr + 180.0) % 360.0 - 180.0)
            if abs(r * math.sin(dt)) <= 0.5 * a.sim_blade[1] and r * math.cos(dt) > 0 and r <= re + 1:
                rr = r * math.cos(dt)
                for j, rin in enumerate(inner):
                    if rr >= rin:
                        best = max(best, min((j + 1) * sd, a.depth))
        return best

    notes = {"rays": len(rays), "skipped_rays_in_dead_wedge": [round(y, 1) for y, _ in skipped],
             "groove_depth_at_edge": a.depth, "layers": n_layers}
    return p, depth_at, notes


def sunburst_bowl(a, b: Block, model):
    """Rays on the bowl's rim slope: flat-floored grooves, open at both ends.

    Each layer is one level X move: the tip drops in the bowl's own air at
    ``--from-center`` (or ``--air-in`` inside where that level meets the dish),
    runs out through the air at ``--air-feed``, then cuts outward through the rim
    and out past the outer wall, pushing the melt off the outside of the stock.
    Rays go in ``--order`` (seen from above on the wax). The
    floor is level at ``--depth`` (long rays) or ``--depth-short`` below the rim,
    so the groove fades in where its floor meets the dish and is deepest at the rim.
    """
    p = Program(a, b, model, S0, floor_z=b.top - a.depth)
    sd = a.stepdown
    rays, skipped = [], []
    for k in range(a.rays):
        y = (a.edge_deg + a.ray_offset + k * 360.0 / a.rays) % 360.0
        (rays if b.y_ok(y) else skipped).append((y, k % 2 == 0))
    # stock angle falls as Y rises with the cw drum: ccw on the wax = descending Y
    rays.sort(key=lambda t: t[0], reverse=(a.order == "ccw") == (a.theta_sense == "cw"))
    spec = []
    r_out = b.R + a.air
    for y, long_ray in rays:
        d_ray = a.depth if long_ray else a.depth_short
        n = int(math.ceil(d_ray / sd - 1e-9))
        zs = [b.top - min((j + 1) * sd, d_ray) for j in range(n)]
        spec.append((y, b.r_at_z(zs[-1]), zs[-1]))
        for z in zs:
            r_cut = max(0.0, b.r_at_z(z) - a.air_in)  # the wax starts just past here
            r_start = min(r_cut, a.from_center) if a.from_center is not None else r_cut
            if b.surface(r_start + 0.5 * a.melt_width) >= z:
                p.problems.append(f"ray Y{y:.1f}: no bowl air at r{r_start:.1f} for Z{z:.2f}")
            p.goto(a.x_center + r_start, y)
            p.feed(Z=z, mm_s=a.descend_mm_s, stage="descend-in-bowl")
            if r_cut > r_start + EPS:
                p.feed(X=a.x_center + r_cut, mm_s=a.air_feed, stage="out-through-air")
            p.feed(X=a.x_center + r_out, mm_s=a.feed, stage="cut-outward")
            p.retract()

    def depth_at(r, y):
        best = 0.0
        for yr, r_meet, zf in spec:
            dt = math.radians((y - yr + 180.0) % 360.0 - 180.0)
            if abs(r * math.sin(dt)) <= 0.5 * a.sim_blade[1] and r * math.cos(dt) >= r_meet:
                best = max(best, b.surface(r) - zf)
        return best

    notes = {"rays": len(rays), "skipped_rays_in_dead_wedge": [round(y, 1) for y, _ in skipped],
             "floor_Z_long_short": [round(b.top - a.depth, 2), round(b.top - a.depth_short, 2)],
             "fade_in_r_long_short": [round(b.r_at_z(b.top - a.depth), 1), round(b.r_at_z(b.top - a.depth_short), 1)]}
    return p, depth_at, notes


def terraces(a, b: Block, model):
    """Amphitheatre: the dish cut into flat concentric terraces, one ``--riser`` apart.

    Terrace k is level at Z = centre + k * riser out to where the dish reaches the
    next level, so every wall is one riser tall. Outer terraces go first (melt
    dripping inward lands on wax that is cut later); each is cut inside-out, the
    first ring entered from the bowl's air and every later ring stepping sideways
    off the open ring inside it, serpentining in Y. The dead theta wedge stays
    uncut and reads as the aisle.
    """
    y0, y1 = a.y_range
    w, half_t = a.stepover, 0.5 * a.melt_width
    levels = []
    k = 1
    while b.a.center_z + k * a.riser < b.top - 0.25:
        levels.append(b.a.center_z + k * a.riser)
        k += 1
    p = Program(a, b, model, S0, floor_z=levels[0] if levels else b.top)
    plan = []
    for z in levels:
        r_lo = b.r_at_z(z)
        top_ring = z + a.riser >= b.top - 0.25
        r_hi = b.R if top_ring else b.r_at_z(z + a.riser)
        last = r_hi if top_ring else r_hi - half_t
        rings = list(np.arange(r_lo + half_t, last - 0.5, w)) + [last]
        plan.append((z, r_lo, r_hi, [float(r) for r in rings]))
    for z, r_lo, r_hi, rings in sorted(plan, key=lambda t: -t[0]):
        r_entry = max(0.0, r_lo - half_t - 1.0)  # blade fully in the bowl's air
        if b.surface(r_entry + half_t) >= z:
            p.problems.append(f"terrace Z{z:.2f}: no bowl air at r{r_entry:.1f}")
        here = p.Y if p.Y is not None else y0
        ya, yb = (y0, y1) if abs(here - y0) <= abs(here - y1) else (y1, y0)
        p.goto(a.x_center + r_entry, ya)
        p.feed(Z=z, mm_s=a.descend_mm_s, stage="descend-in-bowl")
        for r in rings:
            p.feed(X=a.x_center + r, mm_s=a.feed, stage="step-out")
            p.feed(Y=yb, mm_s=a.feed, stage="ring")
            ya, yb = yb, ya
        p.retract()

    def depth_at(r, y):
        if not b.y_ok(y):
            return 0.0
        for z, r_lo, r_hi, _rings in plan:
            if r_lo <= r <= r_hi:
                return max(0.0, b.surface(r) - z)
        return 0.0

    notes = {"terraces": [{"Z": round(z, 2), "r": [round(r_lo, 1), round(r_hi, 1)], "rings": len(rings)}
                          for z, r_lo, r_hi, rings in plan],
             "aisle_deg": [y1, y0 + 360.0]}
    return p, depth_at, notes


def staircase(a, b: Block, model):
    p = Program(a, b, model, S0, a.max_depth)
    y0, y1 = a.y_range
    span = y1 - y0

    def depth_at(r, y):
        if r < a.newel or not b.y_ok(y):
            return 0.0
        h = (r - a.newel) / a.tread + (y - y0) / span
        return min(a.max_depth, a.riser * math.floor(h * a.steps + 1e-9))

    w = a.stepover
    ys = np.arange(y0, y1 + 1e-9, a.scan_deg)
    rings = np.arange(b.half * math.sqrt(2) + w, a.newel - 1e-9, -w)
    depths = [round(k * a.riser, 6) for k in range(1, int(round(a.max_depth / a.riser)) + 1)]

    def passes_for(depth):
        out = []
        for r in rings:
            mask = np.array([b.inside(r, y, pad=0.5 * a.melt_width) and depth_at(r, y) >= depth - 1e-6 for y in ys])
            for lo, hi in intervals(mask, ys):
                out.append((lambda _y, r=float(r): r, lo, hi))
        return out

    def open_at(r, y, depth):
        return (not b.inside(r, y, pad=0.0)) or depth_at(r, y) >= depth - 1e-6

    contour_peel(p, depths, passes_for, open_at, a.feed, a.scan_deg)
    turns = (b.half * math.sqrt(2) - a.newel) / a.tread
    notes = {"layers": len(depths), "turns_to_corner": round(turns, 2),
             "drop_per_turn_mm": a.steps * a.riser, "dead_wedge_wall_deg": [y1, y0 + 360.0]}
    return p, depth_at, notes


def chamfer(a, b: Block, model):
    if a.tilt_s >= S0:
        raise SystemExit("--tilt-s must lean outward (< 530) for the bevel")
    lean = -math.radians((a.tilt_s - model.s0) * model.deg_per_s)  # outward lean, radians > 0
    # the bevel face is --bevel-margin flatter than the iron: the barrel (wider than the
    # chisel) then rises away from the face instead of lying along it
    bevel = lean + math.radians(a.bevel_margin)
    tan_l = math.tan(bevel)
    p = Program(a, b, model, a.tilt_s, a.depth)
    w, half_t = a.stepover, 0.5 * a.melt_width
    y0, y1 = a.y_range

    def bevel_offset(depth):
        """Inward offset from the edge of the bevel face at a depth (0 at the bottom edge)."""
        return (a.depth - depth) * tan_l

    def r_of(offset):
        return lambda y: b.r_at_offset(offset, y)

    def passes_for(depth):
        final = bevel_offset(depth) - half_t
        if final + half_t <= 0:
            return []
        offs = []
        o = final
        while o + half_t > -w:  # back out to a pass fully in air
            offs.append(o)
            o -= w
        offs = sorted(offs)  # outside (small offset) first
        return [(r_of(o), y0, y1) for o in offs]

    def open_at(r, y, depth):
        offset = b.offset_in(r, y)
        return offset <= 0 or offset <= bevel_offset(depth) - half_t + 1e-6 or b.surface(r - half_t) < b.top - depth

    def depth_at(r, y):
        """Local depth below the stock surface (the bevel plane runs up from the edge)."""
        offset = b.offset_in(r, y)
        if offset < 0 or not b.y_ok(y):
            return 0.0
        return max(0.0, b.surface(r) - (b.top - a.depth + offset / tan_l))

    layers = [min(a.depth, k * a.stepdown) for k in range(1, int(math.ceil(a.depth / a.stepdown - 1e-9)) + 1)]
    contour_peel(p, layers, passes_for, open_at, a.feed, a.scan_deg)
    gap_mm = round(math.radians(360.0 - (y1 - y0)) * b.half, 1)
    if b.bowl:
        notes_extra = {"rim_ring": True}
    else:
        notes_extra = {}
    notes = {"lean_deg": round(math.degrees(lean), 1), "bevel_deg_from_vertical": round(math.degrees(bevel), 1),
             "bevel_width_on_top_mm": round(a.depth * tan_l, 1),
             "layers": len(layers), "uncut_edge_gap_mm_in_dead_wedge": gap_mm,
             "carriage_offset": [round(v, 2) for v in p.comp], **notes_extra}
    return p, depth_at, notes


def edge_flush(a, b: Block, model):
    """Rough a bevel on the outer edge with the iron held leaned, every stroke from the edge.

    Ring passes drag the melt along the ring, where it freezes in place. Here
    every stroke starts in the air outside the wall: step sideways one chisel
    width out there, cut radially in beside the previous channel (open all the
    way to the edge), then wipe back out through the new channel, pushing the melt
    off the edge to drip down the outside. The iron never meets wax except from
    the edge with an open channel beside it.
    """
    if a.tilt_s >= S0:
        raise SystemExit("--tilt-s must lean outward (< 530)")
    if not b.bowl:
        raise SystemExit("edgeflush is for the bowl (--stock bowl)")
    lean = -math.radians((a.tilt_s - model.s0) * model.deg_per_s)
    bevel = max(lean + math.radians(a.bevel_margin), math.radians(a.bevel_deg or 0.0))
    tan_l = math.tan(bevel)
    p = Program(a, b, model, a.tilt_s, floor_z=b.top - a.depth)
    half_t = 0.5 * a.melt_width
    r_out = b.R + half_t + a.air
    y0, y1 = a.y_range
    layers = []
    d = a.stepdown
    while d < a.depth - 0.3 + 1e-9:
        layers.append(d)
        d += a.stepdown
    strokes = 0
    for j, d in enumerate(layers):
        z = b.top - d
        r_in = b.R - (a.depth - d) * tan_l + half_t  # blade inner edge on the bevel line
        dy = math.degrees(a.stroke_mm / r_in)
        n = max(1, int(math.ceil((y1 - y0) / dy)))
        ys = [y0 + (y1 - y0) * k / n for k in range(n + 1)]
        if j % 2:
            ys.reverse()
        p.goto(a.x_center + r_out, ys[0])
        p.feed(Z=z, mm_s=a.descend_mm_s, stage="descend-outside")
        for k, y in enumerate(ys):
            if k:
                p.feed(Y=y, mm_s=a.return_feed, stage="step-in-air")  # outside the wall
            p.feed(X=a.x_center + r_in, mm_s=a.feed, stage="cut-in")
            p.feed(X=a.x_center + r_out, mm_s=a.wipe_feed, stage="wipe-out")
        strokes += len(ys)
        p.retract()

    def depth_at(r, y):
        offset = b.offset_in(r, y)
        if offset < 0 or not b.y_ok(y):
            return 0.0
        return max(0.0, b.surface(r) - (b.top - a.depth + offset / tan_l))

    notes = {"lean_deg": round(math.degrees(lean), 1), "bevel_deg_from_vertical": round(math.degrees(bevel), 1),
             "bevel_width_on_top_mm": round(a.depth * tan_l, 1), "top_Z": b.top,
             "bevel_bottom_Z_at_wall": round(b.top - a.depth, 2),
             "layers": [{"Z": round(b.top - d, 2), "r_in": round(b.R - (a.depth - d) * tan_l + half_t, 2)}
                        for d in layers],
             "strokes": strokes, "carriage_offset": [round(v, 2) for v in p.comp]}
    return p, depth_at, notes


def vibe_chamfer(a, b: Block, model):
    """Chamfer the outer edge with the iron vertical and rocking, every stroke a ramp down and out.

    The bevel is cut in passes parallel to a ``--slope-deg`` chamfer line, each
    pass finished all the way round before the next, deeper one. A stroke starts
    just above the top, ramps down and outward along its pass line (X and Z
    together, the servo rocking the tip +-``--pitch-amp-s``), and exits past the
    outer wall, so the floor it leaves falls toward the side and the iron pushes
    the melt down it and off. Strokes step ``--stroke-mm`` round the rim; each
    lifts out in the air outside and returns over the top at clearance. The
    passes sit the rocking swath's reach outward of the chamfer line, so the
    inner edge of the swath, not the tip centre, traces the final bevel.
    """
    if not b.bowl:
        raise SystemExit("vibechamfer is for the bowl (--stock bowl)")
    tan_s = math.tan(math.radians(a.slope_deg))
    width = a.depth / tan_s
    half_t = 0.5 * a.melt_width
    swing = abs(model.comp(S0 + a.pitch_amp_s)[0]) if a.pitch_amp_s else 0.0
    # the rocking widens the melt by less than the full geometric swing (the first
    # run left ~0.5 mm at the wall): plan with only part of it
    reach = half_t + a.swing_credit * swing
    r_edge = b.R + a.edge_pad  # the chamfer line meets the wall this far out (no lip left)

    def z_bevel(r):
        return b.top - (r - (r_edge - width)) * tan_s

    if a.mode == "rings":
        return _vibe_rings(a, b, model, tan_s, width, half_t, swing, reach, r_edge, z_bevel)

    n_pass = int(math.ceil(a.depth / a.stepdown - 1e-9))
    sdv = a.depth / n_pass
    r_end = b.R + reach + a.air
    p = Program(a, b, model, S0, floor_z=z_bevel(r_end - reach) - 1e-6)
    y0, y1 = a.y_range
    passes = []
    for j in range(1, n_pass + 1):
        lift = (n_pass - j) * sdv

        def z_pass(r, lift=lift):
            return z_bevel(r - reach) + lift

        r_start = b.R - width + reach + (lift - a.start_above) / tan_s  # line meets top + start_above
        passes.append((r_start, z_pass(r_start), z_pass(r_end)))
        dy = math.degrees(a.stroke_mm / b.R)
        n = max(1, int(math.ceil((y1 - y0) / dy)))
        ys = [y0 + (y1 - y0) * k / n for k in range(n + 1)]
        if j % 2 == 0:
            ys.reverse()
        for y in ys:
            p.goto(a.x_center + r_start, y)
            p.rapid(Z=z_pass(r_start), stage="approach")
            p.feed(X=a.x_center + r_end, Z=z_pass(r_end), mm_s=a.feed, stage="ramp")
            p.retract()

    def depth_at(r, y):
        if not b.y_ok(y) or r < b.R - width:
            return 0.0
        return max(0.0, b.surface(r) - z_bevel(r))

    notes = {"slope_deg": a.slope_deg, "bevel_width_mm": round(width, 2), "depth_at_wall_mm": a.depth,
             "top_Z": b.top, "bevel_bottom_Z": round(b.top - a.depth, 2),
             "rocking": {"amp_S": a.pitch_amp_s, "hz": a.pitch_hz, "tip_swing_mm": round(swing, 2)},
             "passes": [{"r_start": round(rs, 2), "Z_start": round(zs, 2), "Z_exit": round(ze, 2)}
                        for rs, zs, ze in passes],
             "strokes_per_pass": len(ys), "r_exit": round(r_end, 2)}
    return p, depth_at, notes


def _vibe_rings(a, b: Block, model, tan_s, width, half_t, swing, reach, r_edge, z_bevel):
    """Ring version: layer-first, rings outside-in, serpentine, rocking (the square-block peel).

    Each level is finished before the next. The first ring of a level is entered
    from the air outside the wall; every later ring steps sideways inward off the
    open ring outside it, so the outer side always faces cut space or air. The
    innermost ring of a level puts the rocking swath's inner edge on the chamfer line.
    """
    layers = []
    d = a.stepdown
    while d < a.depth - 1e-9:
        layers.append(d)
        d += a.stepdown
    layers.append(a.depth)
    p = Program(a, b, model, S0, floor_z=b.top - a.depth)
    y0, y1 = a.y_range
    r_air = b.R + half_t + 1.0  # blade clear of the wall
    r_outer = b.R + a.edge_pad  # first ring: the swath straddles the wall
    plan = []
    for j, d in enumerate(layers):
        z = b.top - d
        r_b = r_edge - width + d / tan_s  # chamfer line at this level
        r_last = r_b + reach
        rings = [r_last]
        r = r_last
        while r + a.stepover < r_outer + 1e-9 or (r < r_outer - 1e-9 and r_last < r_outer):
            r = min(r + a.stepover, r_outer)
            rings.append(r)
            if r >= r_outer - 1e-9:
                break
        rings = sorted(set(round(x, 4) for x in rings), reverse=True)  # outside first
        plan.append((z, rings))
        here = p.Y if p.Y is not None else y0
        ya, yb = (y0, y1) if abs(here - y0) <= abs(here - y1) else (y1, y0)
        p.goto(a.x_center + max(r_air, rings[0] + a.stepover), ya)
        p.feed(Z=z, mm_s=a.descend_mm_s, stage="descend-outside")
        for r in rings:
            p.feed(X=a.x_center + r, mm_s=a.plunge_feed, stage="step-in")
            p.feed(Y=yb, mm_s=a.feed, stage="ring")
            ya, yb = yb, ya
        p.retract()

    def depth_at(r, y):
        if not b.y_ok(y) or r < r_edge - width:
            return 0.0
        return max(0.0, b.surface(r) - z_bevel(r))

    notes = {"mode": "rings", "slope_deg": a.slope_deg, "bevel_width_mm": round(width, 2),
             "depth_at_wall_mm": a.depth, "top_Z": b.top, "edge_pad_mm": a.edge_pad,
             "rocking": {"amp_S": a.pitch_amp_s, "hz": a.pitch_hz, "tip_swing_mm": round(swing, 2),
                         "planned_reach_mm": round(reach, 2)},
             "levels": [{"Z": round(z, 2), "rings": [round(r, 2) for r in rings]} for z, rings in plan]}
    return p, depth_at, notes


# Single-stroke letters in a W x H box (u right, v up), as polylines.
STROKE_FONT = {
    "A": [[(0.0, 0.0), (0.5, 1.0), (1.0, 0.0)], [(0.22, 0.42), (0.78, 0.42)]],
    "M": [[(0.0, 0.0), (0.0, 1.0), (0.5, 0.45), (1.0, 1.0), (1.0, 0.0)]],
    "Y": [[(0.0, 1.0), (0.5, 0.5), (0.5, 0.0)], [(1.0, 1.0), (0.5, 0.5)]],
}


def text(a, b: Block, model):
    """Engrave text as grooves on an arc, coin style: letter tops point outward.

    Letter u (rightward) maps to +Y (with the drum's CW sense that reads left to
    right seen from above; ``--mirror`` flips it), v (up) to radius. Each stroke
    is cut in ``--stepdown`` passes, serpentine: plunge at the melt rate at one
    end, run the stroke, plunge again at the far end into the open groove, run back.
    """
    missing = sorted({c for c in a.text.upper() if c != " " and c not in STROKE_FONT})
    if missing:
        raise SystemExit(f"no strokes for {missing}; the font has {sorted(STROKE_FONT)}")
    p = Program(a, b, model, S0, floor_z=b.surface(a.radius) - a.depth)
    w, h, gap = a.letter_width, a.letter_height, a.letter_gap
    chars = a.text.upper()
    total = len(chars) * w + (len(chars) - 1) * gap
    r_mid = a.radius + 0.5 * h
    # rightward along the line must run clockwise seen from above (stock angle falling)
    sign = (1.0 if a.theta_sense == "cw" else -1.0) * (-1.0 if a.mirror else 1.0)

    def to_polar(u, v):
        """Letter-line coordinates (u from the line centre) -> (r, Y)."""
        return a.radius + v, a.center_y + sign * math.degrees(u / r_mid)

    strokes = []
    for i, ch in enumerate(chars):
        u0 = -0.5 * total + i * (w + gap)
        for line in STROKE_FONT.get(ch, []):
            pts = []
            for (ua, va), (ub, vb) in zip(line[:-1], line[1:]):
                n = max(1, int(math.ceil(math.hypot((ub - ua) * w, (vb - va) * h) / a.sample_mm)))
                for k in range(0 if not pts else 1, n + 1):
                    f = k / n
                    pts.append(to_polar(u0 + (ua + f * (ub - ua)) * w, (va + f * (vb - va)) * h))
            strokes.append(pts)

    layers = [min(a.depth, k * a.stepdown) for k in range(1, int(math.ceil(a.depth / a.stepdown - 1e-9)) + 1)]
    for pts in strokes:
        r0, y0 = pts[0]
        p.goto(a.x_center + r0, y0)
        p.rapid(Z=b.surface(r0) + 0.5, stage="approach")
        path = pts
        for depth in layers:
            # the floor follows the stock surface (flat on the block, the dish in the bowl)
            p.feed(Z=b.surface(path[0][0]) - depth, mm_s=a.plunge_mm_s, stage="plunge")
            for r, y in path[1:]:
                p.feed(X=a.x_center + r, Y=y, Z=b.surface(r) - depth, mm_s=a.feed, stage="cut")
            path = path[::-1]
        p.retract()

    samples = [(r * math.cos(b.wax_angle(y)), r * math.sin(b.wax_angle(y))) for pts in strokes for r, y in pts]
    half_w = 0.5 * max(a.sim_blade[0], a.sim_blade[1])

    def depth_at(r, y):
        x0, y0_ = r * math.cos(b.wax_angle(y)), r * math.sin(b.wax_angle(y))
        return a.depth if any(math.hypot(x0 - sx, y0_ - sy) <= half_w for sx, sy in samples) else 0.0

    ys = [y for pts in strokes for _r, y in pts]
    notes = {"text": chars, "strokes": len(strokes), "passes_per_stroke": len(layers),
             "groove_floor_Z": [round(b.surface(a.radius) - a.depth, 2), round(b.surface(a.radius + h) - a.depth, 2)],
             "radius_band": [a.radius, a.radius + h],
             "y_span": [round(min(ys), 1), round(max(ys), 1)], "mirrored": bool(a.mirror)}
    return p, depth_at, notes


# --------------------------------------------------------------------- output
def tip_len(p: Program, x0, y0, z0, x1, y1, z1) -> float:
    r = 0.5 * (abs(x0 - p.a.x_center) + abs(x1 - p.a.x_center))
    return math.sqrt((x1 - x0) ** 2 + (z1 - z0) ** 2 + (r * math.radians(y1 - y0)) ** 2)


def emit_gcode(p: Program, title: str, notes: dict) -> tuple[list[str], float]:
    a = p.a
    lines = [
        f"; polar_patterns.py {title} -- HOT carve, X/Y/Z" + (f", iron leaned to S{p.s}" if p.s != S0 else ", iron vertical"),
        (f"; anchors: centre X{a.x_center:g}, bowl rim Z{a.rim_z:g} / centre Z{a.center_z:g}, R{a.stock_r:g}, "
         f"Y {a.y_range[0]}..{a.y_range[1]}" if p.b.bowl else
         f"; anchors: centre X{a.x_center:g}, wax top Z{a.wax_top:g}, edges {a.edge_deg:g}+90k deg, Y {a.y_range[0]}..{a.y_range[1]}"),
        f"; {json.dumps(notes)}",
        *([f"; tilt trim at S{p.s}: carriage X{p.trim[0]:+g} Z{p.trim[1]:+g} on top of the model "
           f"(comp {p.comp[0]:.2f}, {p.comp[1]:.2f})"] if p.trim != (0.0, 0.0) else []),
        "G21 G90 G93 G54",
        f"G0 Z{a.safe_z:.3f}",
        f"M3 S{p.s}",
        "G4 P0.800",
    ]
    t = 3.0
    first = p.moves[0]
    x, y, z = first[1], first[2], p.clear
    lines += [f"G0 Y{y:.3f}", f"G0 X{x + p.comp[0]:.3f}", f"G0 Z{z + p.comp[1]:.3f}"]
    amp = a.pitch_amp_s or 0
    rocking, phase = False, 1
    for kind, x1, y1, z1, mm_s, stage in p.moves:
        cx, cz = x1 + p.comp[0], z1 + p.comp[1]
        rock = amp and kind == "feed" and stage in ROCK_STAGES
        if rocking and not rock:  # servo back to the lean before rapids, lifts and steps
            lines.append(f"M3 S{p.s}")
            rocking = False
        if kind == "rapid":
            axis = "Y" if abs(y1 - y) > EPS else ("X" if abs(x1 - x) > EPS else "Z")
            val = {"X": cx, "Y": y1, "Z": cz}[axis]
            lines.append(f"G0 {axis}{val:.3f}")
            t += abs({"X": x1 - x, "Y": y1 - y, "Z": z1 - z}[axis]) / RATE[axis]
        else:
            length = tip_len(p, x, y, z, x1, y1, z1)
            if length < 1e-6:
                continue
            dt = length / mm_s
            for axis, d, dist in (("X", x1 - x, abs(x1 - x)), ("Y", y1 - y, abs(y1 - y)), ("Z", z1 - z, abs(z1 - z))):
                dt = max(dt, dist / (0.9 * RATE[axis]))
            n = max(1, int(round(dt * 2.0 * a.pitch_hz))) if rock else 1
            for k in range(1, n + 1):
                f = k / n
                if rock:  # rock the servo +-amp each half period (tip swings radially)
                    lines.append(f"M3 S{p.s + phase * amp}")
                    phase, rocking = -phase, True
                words = []
                if abs(x1 - x) > EPS:
                    words.append(f"X{x + f * (x1 - x) + p.comp[0]:.3f}")
                if abs(y1 - y) > EPS:
                    words.append(f"Y{y + f * (y1 - y):.3f}")
                if abs(z1 - z) > EPS:
                    words.append(f"Z{z + f * (z1 - z) + p.comp[1]:.3f}")
                lines.append(f"G1 {' '.join(words)} F{60.0 * n / dt:.4f}")
            t += dt
        x, y, z = x1, y1, z1
    if rocking:
        lines.append(f"M3 S{p.s}")
    lines += [f"G0 Z{a.safe_z:.3f}", f"M3 S{S0}", "G4 P0.500", "G94", "M2"]
    return lines, t


def sim_payload(p: Program, name: str, depth_at, notes: dict) -> dict:
    a, b = p.a, p.b
    config = copy.deepcopy(kinematics.load_config())
    if b.bowl:
        # a faced top is approximated by a shorter cylinder dished from the face to the centre
        faced = b.face is not None and b.face < b.a.rim_z
        config["stock"] = {**config.get("stock", {}), "shape": "cylinder", "R_stock_mm": b.R,
                           "H_stock_mm": b.height - (b.a.rim_z - b.top),
                           "dish_depth_mm": (b.top - b.a.center_z) if faced else b.dish, "z_plinth_mm": 0.0,
                           "note": "Concave cylinder: rim and centre readings (CALIBRATION_LOG section 8)"}
    else:
        config["stock"] = {**config.get("stock", {}), "shape": "box", "X_stock_mm": 2 * b.half,
                           "Y_stock_mm": 2 * b.half, "H_stock_mm": a.block_h, "z_plinth_mm": 0.0,
                           "note": "Measured wax block (CALIBRATION_LOG section 7)"}
    thick, width, heated = a.sim_blade
    config["tool"] = {**config.get("tool", {}), "blade_thickness_mm": thick, "blade_width_mm": width,
                      "blade_length_mm": heated, "heated_length_mm": heated,
                      "shaft_span_mm": [heated, max(heated + 1.0, config["tool"].get("shaft_span_mm", [14, 75])[1])]}
    p_tip = float(config["pivot_to_tip_mm"]) + float(config["arm_to_pivot_z_mm"])
    x_off = float(config["arm_radial_offset_mm"])
    phi = p.model.phi(p.s) if p.s != S0 else 0.0
    sp, cp = math.sin(phi), math.cos(phi)

    cols = {k: [] for k in ("t", "r", "theta", "h", "phi", "r_s", "theta_s", "z_s", "v_tip", "is_rapid", "stage")}
    tips, axes, stage_names = [], [], []

    def add(x, y, z, t, v, rapid, stage):
        r = x - a.x_center
        th = b.wax_angle(y)
        zz = b.height - (b.a.rim_z - b.top) + (z - b.top) if b.bowl else b.height + (z - b.top)
        tips.append((r * math.cos(th), r * math.sin(th), zz))
        # tool axis points from the blade toward the tip: outward lean (phi < 0) tips it outward
        axes.append((-sp * math.cos(th), -sp * math.sin(th), -cp))
        if stage not in stage_names:
            stage_names.append(stage)
        for key, val in (("t", t), ("r", r + x_off), ("theta", th), ("h", zz + p_tip), ("phi", phi),
                         ("r_s", r), ("theta_s", th), ("z_s", zz), ("v_tip", v),
                         ("is_rapid", 1 if rapid else 0), ("stage", stage_names.index(stage))):
            cols[key].append(val)

    x, y, z = p.moves[0][1], p.moves[0][2], p.clear
    t = 0.0
    add(x, y, z, t, 0.0, True, "start")
    for kind, x1, y1, z1, mm_s, stage in p.moves:
        length = tip_len(p, x, y, z, x1, y1, z1)
        if length < 1e-6:
            continue
        if kind == "rapid":
            axis_d = max(abs(x1 - x) / RATE["X"], abs(y1 - y) / RATE["Y"], abs(z1 - z) / RATE["Z"])
            dt, step = axis_d, 4.0
        else:
            dt, step = length / mm_s, a.sim_step
        n = max(1, int(math.ceil(length / step)))
        for k in range(1, n + 1):
            f = k / n
            add(x + f * (x1 - x), y + f * (y1 - y), z + f * (z1 - z), t + f * dt, length / max(dt, 1e-6),
                kind == "rapid", stage)
        t += dt
        x, y, z = x1, y1, z1

    def column(values, dtype):
        arr = np.asarray(values, dtype=dtype)
        return {"b64": base64.b64encode(arr.tobytes(order="C")).decode("ascii"), "dtype": np.dtype(dtype).name,
                "length": int(arr.size)}

    columns = {key: column(cols[key], "float32") for key in ("t", "r", "theta", "h", "phi", "r_s", "theta_s", "z_s", "v_tip")}
    columns["is_rapid"] = column(cols["is_rapid"], "uint8")
    columns["stage"] = column(cols["stage"], "uint8")
    columns["tip_xyz_wax"] = column(np.asarray(tips).reshape(-1), "float32")
    columns["tool_axis_wax"] = column(np.asarray(axes).reshape(-1), "float32")

    # ghost: the intended final top surface as a heightfield over the block
    n = int(2 * b.half / 2.0) + 1
    g = np.linspace(-b.half, b.half, n)
    verts, faces = [], []
    for j, yy in enumerate(g):
        for i, xx in enumerate(g):
            r = math.hypot(xx, yy)
            if b.bowl and r > b.R:  # pull the grid onto the disc
                xx, yy, r = xx * b.R / r, yy * b.R / r, b.R
            az = math.degrees(math.atan2(yy, xx))
            ydeg = (a.edge_deg + (-az if a.theta_sense == "cw" else az)) % 360.0
            h_top = b.height - (b.a.rim_z - b.top) if b.bowl else b.height
            verts.append((xx, yy, h_top + (b.surface(r) - b.top) - depth_at(r, ydeg)))
    for j in range(n - 1):
        for i in range(n - 1):
            v = j * n + i
            faces += [(v, v + 1, v + n + 1), (v, v + n + 1, v + n)]
    verts_a = np.asarray(verts, dtype=np.float32)
    faces_a = np.asarray(faces, dtype=np.uint32)
    target = {"vertices_b64": base64.b64encode(verts_a.tobytes()).decode("ascii"),
              "faces_b64": base64.b64encode(faces_a.tobytes()).decode("ascii"),
              "vertex_count": int(len(verts_a)), "face_count": int(len(faces_a)),
              "vertices_dtype": "float32", "faces_dtype": "uint32",
              "bounds": [verts_a.min(axis=0).tolist(), verts_a.max(axis=0).tolist()]}
    count = len(cols["t"])
    return {
        "status": "ok", "service": "polar_patterns", "version": "1", "preset": name,
        "sliders_enabled": False, "config": config, "target_mesh": target,
        "trajectory": {"frame_count": count, "stage_names": stage_names, "columns": columns,
                       "vector_columns": ["tip_xyz_wax", "tool_axis_wax"]},
        "diagnostics": [], "collision_log": None,
        "summary": {"generation_ms": 0, "roughing_frames": count, "finishing_frames": 0, "rapid_frames":
                    int(sum(cols["is_rapid"])), "unreachable_percent": 0.0, "sculpt_max_displacement_mm": 0.0,
                    "notes": notes},
    }


# ----------------------------------------------------------------------- main
def main(argv=None) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--gcode", default=None, help="machine G-code output")
    common.add_argument("--sim", default=None, help="studio payload JSON (serve from static/toolpaths/)")
    common.add_argument("--cal", default=str(ROOT / "logs/tilt/model_obs_S700.json"), help="tilt model (chamfer)")
    common.add_argument("--stock", choices=["bowl", "box"], default="bowl",
                        help="bowl: the concave 140 mm cylinder (CALIBRATION_LOG section 8); box: the old square block")
    common.add_argument("--rim-z", type=float, default=-83.0, help="bowl rim, MPos (Z+ reading -84.00 + 1 mm pull-off)")
    common.add_argument("--center-z", type=float, default=-93.0, help="bowl centre, MPos (Z+ reading -94.00)")
    common.add_argument("--face-z", type=float, default=None,
                        help="bowl: the top has been faced flat at this MPos Z (cone level 1: -85)")
    common.add_argument("--stock-r", type=float, default=70.0)
    common.add_argument("--stock-h", type=float, default=80.0, help="bowl height at the rim (sim only)")
    common.add_argument("--wax-top", type=float, default=-123.0, help="box top, MPos")
    common.add_argument("--tilt-trim", type=float, nargs=2, default=[2.0, -1.0], metavar=("DX", "DZ"),
                        help="carriage correction added to the model at --tilt-trim-s: the S360 edge run "
                             "(2026-12-15) put the tip 2 mm radially inward and 1 mm high")
    common.add_argument("--tilt-trim-s", type=int, default=360)
    common.add_argument("--pitch-amp-s", type=int, default=None,
                        help="rock the servo +-S on cutting ramps (vibechamfer default 6; others off)")
    common.add_argument("--pitch-hz", type=float, default=10.0)
    common.add_argument("--block-h", type=float, default=36.0)
    common.add_argument("--half", type=float, default=70.0)
    common.add_argument("--x-center", type=float, default=33.0)
    common.add_argument("--edge-deg", type=float, default=79.0)
    common.add_argument("--theta-sense", choices=["cw", "ccw"], default="cw",
                        help="drum sense: cw = a larger Y brings a smaller stock angle under the tip")
    common.add_argument("--clear", type=float, default=None,
                        help="tip clearance above the top for rapids (default 3; text 5)")
    common.add_argument("--safe-z", type=float, default=-10.0)
    common.add_argument("--feed", type=float, default=None,
                        help="melt feed, tip mm/s (default: sunburst 3, staircase 4, chamfer 3, text 2)")
    common.add_argument("--descend-mm-s", type=float, default=4.0)
    common.add_argument("--lift-mm-s", type=float, default=10.0, help="lift out of the wax before a rapid")
    common.add_argument("--stepover", type=float, default=3.0)
    common.add_argument("--melt-width", type=float, default=3.0, help="radial melt width (pad for edge tests)")
    common.add_argument("--scan-deg", type=float, default=1.0)
    common.add_argument("--sim-blade", type=float, nargs=3, default=[3.0, 3.75, 7.0],
                        help="studio blade: radial melt width, tangential chisel width, heated length (mm)")
    common.add_argument("--sim-step", type=float, default=1.0, help="studio frame spacing along cuts (mm)")
    common.add_argument("--allow-deep", action="store_true", help="allow walls taller than the heated tip")
    common.add_argument("--z-floor", type=float, default=-151.5)
    common.add_argument("--x-range", type=float, nargs=2, default=[0.5, 181.5])
    common.add_argument("--y-range", type=float, nargs=2, default=[0.5, 335.5])

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="pattern", required=True)
    sb = sub.add_parser("sunburst", parents=[common], help="sloped radial grooves cut in from the edge")
    sb.add_argument("--rays", type=int, default=24)
    sb.add_argument("--ray-offset", type=float, default=0.0, help="degrees added to every ray")
    sb.add_argument("--depth", type=float, default=None, help="groove depth at the edge (box 4; bowl long rays 5)")
    sb.add_argument("--depth-short", type=float, default=2.5, help="bowl: short-ray depth below the rim")
    sb.add_argument("--air-in", type=float, default=2.0, help="bowl: drop in this far inside where the floor meets the dish")
    sb.add_argument("--from-center", type=float, default=3.0,
                    help="bowl: drop in at this radius (near the centre) and push outward; negative = at --air-in")
    sb.add_argument("--air-feed", type=float, default=8.0, help="bowl: run out through the air to the wax")
    sb.add_argument("--order", choices=["ccw", "cw"], default="ccw", help="ray order seen from above on the wax")
    sb.add_argument("--stepdown", type=float, default=1.0)
    sb.add_argument("--r-in-long", type=float, default=15.0)
    sb.add_argument("--r-in-short", type=float, default=40.0)
    sb.add_argument("--air", type=float, default=5.0, help="start this far beyond the edge")
    sb.add_argument("--return-feed", type=float, default=8.0, help="back out through the open groove")
    te = sub.add_parser("terraces", parents=[common], help="bowl: the dish cut into concentric terraces")
    te.add_argument("--riser", type=float, default=2.0, help="terrace step height")
    st = sub.add_parser("staircase", parents=[common], help="spiral staircase around a newel post")
    st.add_argument("--newel", type=float, default=12.0, help="newel post radius (uncut)")
    st.add_argument("--tread", type=float, default=60.0, help="radial width of one full turn")
    st.add_argument("--steps", type=int, default=4, help="steps per turn")
    st.add_argument("--riser", type=float, default=2.0, help="step height = layer stepdown")
    st.add_argument("--max-depth", type=float, default=6.0)
    ch = sub.add_parser("chamfer", parents=[common], help="leaned-iron bevel along the top edges")
    ch.add_argument("--tilt-s", type=int, default=360, help="outward lean")
    ch.add_argument("--depth", type=float, default=5.5, help="bevel depth at the edge")
    ch.add_argument("--stepdown", type=float, default=1.5)
    ch.add_argument("--bevel-margin", type=float, default=9.0,
                    help="bevel face this many degrees flatter than the iron lean (barrel clearance)")
    ef = sub.add_parser("edgeflush", parents=[common], help="bowl: leaned-iron edge bevel, outward strokes")
    ef.add_argument("--tilt-s", type=int, default=360, help="outward lean")
    ef.add_argument("--depth", type=float, default=5.5, help="bevel depth at the outer wall")
    ef.add_argument("--stepdown", type=float, default=1.5)
    ef.add_argument("--bevel-margin", type=float, default=9.0, help="bevel this much flatter than the iron")
    ef.add_argument("--bevel-deg", type=float, default=55.0, help="bevel from vertical (>= lean + margin); flatter = wider")
    ef.add_argument("--stroke-mm", type=float, default=3.0, help="side-step between strokes (chisel 3.75)")
    ef.add_argument("--air", type=float, default=1.5, help="blade clears the outer wall by this much")
    ef.add_argument("--return-feed", type=float, default=8.0, help="side-step in the air outside")
    ef.add_argument("--wipe-feed", type=float, default=4.0, help="back out through the new channel")
    vc = sub.add_parser("vibechamfer", parents=[common], help="bowl: vertical rocking iron, ramped edge chamfer")
    vc.add_argument("--slope-deg", type=float, default=45.0, help="chamfer slope below horizontal")
    vc.add_argument("--depth", type=float, default=6.0, help="chamfer depth at the outer wall")
    vc.add_argument("--stepdown", type=float, default=1.5, help="level (rings) or pass (strokes) spacing")
    vc.add_argument("--stroke-mm", type=float, default=3.0, help="step round the rim between strokes (chisel 3.75)")
    vc.add_argument("--air", type=float, default=0.5, help="swath clears the outer wall by this much at the exit")
    vc.add_argument("--start-above", type=float, default=0.3, help="ramps start this far above the top")
    vc.add_argument("--mode", choices=["rings", "strokes"], default="rings",
                    help="rings: layer-first peel rings round the edge; strokes: 45 deg ramps out through the wall")
    vc.add_argument("--edge-pad", type=float, default=0.0, help="chamfer line meets the wall this far outside R")
    vc.add_argument("--swing-credit", type=float, default=0.5,
                    help="fraction of the rocking swing counted as melt reach when placing rings/passes")
    vc.add_argument("--plunge-feed", type=float, default=1.0, help="rings: sideways step-in feed")
    tx = sub.add_parser("text", parents=[common], help="engrave text as grooves around a ring")
    tx.add_argument("--text", default="MAYA")
    tx.add_argument("--radius", type=float, default=38.0, help="baseline radius (letter feet)")
    tx.add_argument("--letter-height", type=float, default=22.0)
    tx.add_argument("--letter-width", type=float, default=16.0)
    tx.add_argument("--letter-gap", type=float, default=7.0)
    tx.add_argument("--center-y", type=float, default=169.0, help="drum Y at the middle of the text")
    tx.add_argument("--mirror", action="store_true", help="flip the reading direction (if the air run reads backwards)")
    tx.add_argument("--depth", type=float, default=4.0,
                    help="groove floor below the top: 4 = 3 mm under the sunburst's 1 mm first layer (Z -127)")
    tx.add_argument("--stepdown", type=float, default=1.5)
    tx.add_argument("--plunge-mm-s", type=float, default=0.5)
    tx.add_argument("--sample-mm", type=float, default=1.0)
    a = ap.parse_args(argv)
    # per-pattern defaults here, not set_defaults: subparsers share the parent's actions
    if a.feed is None:
        a.feed = {"sunburst": 3.0, "staircase": 4.0, "terraces": 4.0, "chamfer": 3.0, "text": 2.0,
                  "edgeflush": 3.0, "vibechamfer": 3.0}[a.pattern]
    if a.pitch_amp_s is None:
        a.pitch_amp_s = 6 if a.pattern == "vibechamfer" else 0
    if a.pattern == "sunburst" and a.from_center is not None and a.from_center < 0:
        a.from_center = None
    if a.pattern == "sunburst" and a.depth is None:
        a.depth = 5.0 if a.stock == "bowl" else 4.0
    if a.pattern == "staircase" and a.stock == "bowl":
        raise SystemExit("staircase is for the box; on the bowl use terraces")
    if a.pattern == "terraces" and a.stock != "bowl":
        raise SystemExit("terraces needs --stock bowl")
    if a.clear is None:
        a.clear = 5.0 if a.pattern in ("text", "edgeflush") else 3.0
    if not (a.gcode or a.sim):
        raise SystemExit("nothing to write: give --gcode and/or --sim")
    if getattr(a, "stepdown", 0) > 3.0 or getattr(a, "riser", 0) > 3.0:
        raise SystemExit("stepdowns above 3 mm load the servo; keep <= 3")

    block = Block(a)
    model = TiltModel.load(a.cal)
    # Above the heated length the cold barrel is wider than the chisel: any wall
    # taller than the heated part rubs it (the studio flags SHANK_COLLISION).
    heated = a.sim_blade[2]
    deepest = getattr(a, "max_depth", None) or getattr(a, "depth", None) or a.riser
    reach = heated - 1.0
    if a.pattern in ("chamfer", "edgeflush"):
        reach = heated * math.cos(math.radians((S0 - a.tilt_s) * model.deg_per_s)) - 0.3
    if deepest > reach + 1e-9 and not a.allow_deep:
        raise SystemExit(f"depth {deepest:g} mm is past the {reach:.1f} mm the heated tip reaches before the "
                         f"barrel drags on the walls; use --allow-deep to override")
    builder = {"sunburst": sunburst_bowl if block.bowl else sunburst, "staircase": staircase,
               "terraces": terraces, "chamfer": chamfer, "text": text, "edgeflush": edge_flush,
               "vibechamfer": vibe_chamfer}[a.pattern]
    prog, depth_at, notes = builder(a, block, model)
    lines, seconds = emit_gcode(prog, a.pattern, notes)
    info = {"pattern": a.pattern, **notes, "moves": len(prog.moves), "gcode_lines": len(lines),
            "minutes_est": round(seconds / 60.0, 1), "lean_S": prog.s,
            "problems": prog.problems[:12], "n_problems": len(prog.problems)}
    if a.sim:
        payload = sim_payload(prog, a.pattern, depth_at, notes)
        info["sim_frames"] = payload["trajectory"]["frame_count"]
    print(json.dumps(info, indent=1))
    if prog.problems:
        print("REFUSED: not written", file=sys.stderr)
        return 2
    if a.gcode:
        Path(a.gcode).parent.mkdir(parents=True, exist_ok=True)
        Path(a.gcode).write_text("\n".join(lines) + "\n")
    if a.sim:
        Path(a.sim).parent.mkdir(parents=True, exist_ok=True)
        Path(a.sim).write_text(json.dumps(payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

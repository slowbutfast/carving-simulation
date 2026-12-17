"""Layer-first, outside-in peel roughing for the measured wax slab -> carver_r4 G-code.

    .venv/bin/python scripts/peel_rough_gcode.py -o logs/peel_rough.nc
    .venv/bin/python scripts/peel_rough_gcode.py -o logs/peel_rough_air.nc --air-offset 10

The target is the web app's default: ``presets/demo_head.stl`` with its sidecar's
top-anchored placement, fit-scaled onto the measured 140 x 140 x 38 mm slab. The
relief is capped at ``--relief-depth`` below the top anchor; with
``--source-depth`` the face is z-compressed (bas-relief) from that depth into the
cap instead of truncated, so the cheeks and eyes survive a shallow cap.

The schedule follows the thermal rules learned on real wax
(``machine/firmware/CALIBRATION_LOG.md`` section 4):

* every depth level is finished before the next one starts, so the wall beside the
  iron never exceeds one stepdown;
* within a level, rings run from the slab's corner circle inward, and a spot is cut
  only when the same azimuth one ring further out is already open (cut, or outside
  the slab): one side of the tip always faces melted space;
* air outside the 140 x 140 square is skipped, not orbited.

Output is absolute ``MPos`` for ``$23=3`` homing (``X`` from the ``X-`` switch,
``Z`` from the ``Z+`` switch, ``Y`` zeroed at the stop block), ``G54 = 0``. Every
coordinate is checked against the travel envelope and the plinth floor before the
file is written; a violation aborts without writing.

This is a script, so it may import the generator; nothing under ``machine/`` does.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import kinematics  # noqa: E402
import target_placement  # noqa: E402
import trimesh  # noqa: E402
from toolpath import heightmap as heightmap_module  # noqa: E402

#: The placed demo head's chin points along -Y in the stock frame.
MESH_CHIN_AZIMUTH_DEG = 270.0

#: Machine rapid rates from carver_r4 settings.h ($110..$112), per second.
RAPID_X_MM_S = 3600.0 / 60.0
RAPID_Y_DEG_S = 2235.395 / 60.0
RAPID_Z_MM_S = 900.0 / 60.0


class EnvelopeError(ValueError):
    """A move leaves the travel envelope or digs into the plinth."""


@dataclass
class Program:
    lines: list[str] = field(default_factory=list)
    seconds: float = 0.0
    cut_mm: float = 0.0
    pos: list[float] | None = None  # [X, Y, Z]
    bounds: dict[str, list[float]] = field(
        default_factory=lambda: {a: [math.inf, -math.inf] for a in "XYZ"}
    )


def _build_target(args) -> tuple[trimesh.Trimesh, dict, dict]:
    config = kinematics.load_config(str(ROOT / "machine_config.json"))
    stock = dict(config["stock"])
    stock.update(
        shape="box",
        X_stock_mm=args.block_size,
        Y_stock_mm=args.block_size,
        H_stock_mm=args.block_height,
        finish_allowance_mm=args.allowance,
    )
    config["stock"] = stock
    tool = dict(config["tool"])
    tool["blade_width_mm"] = args.tip_width  # along the ring
    tool["blade_length_mm"] = args.tip_length  # heated chisel depth; shaft starts above it
    tool["heated_length_mm"] = args.tip_length
    config["tool"] = tool
    sidecar = json.loads((ROOT / "presets" / "demo_head.json").read_text())
    placement = dict(sidecar["placement"])
    source_depth = args.source_depth or args.relief_depth
    placement["relief_depth_mm"] = source_depth
    raw = trimesh.load(ROOT / "presets" / "demo_head.stl", force="mesh")
    # Place on a virtual stock tall enough for the source slice; the XY fit only
    # depends on the footprint, so the scale is the same as on the real slab.
    virtual = dict(stock)
    virtual["H_stock_mm"] = max(args.block_height, source_depth + 1.0)
    virtual["z_plinth_mm"] = 0.0
    mesh, report = target_placement.place_target(raw, virtual, placement)
    z_top = args.block_height - float(placement.get("top_margin_mm", 0.5))
    shift = z_top - float(report["z_top"])
    report = dict(report)
    report["z_top"] = z_top
    vertices = np.array(mesh.vertices, dtype=np.float64)
    vertices[:, 2] += shift
    mesh = trimesh.Trimesh(vertices=vertices, faces=mesh.faces, process=False)
    if args.source_depth:
        k = args.relief_depth / args.source_depth
        vertices = np.array(mesh.vertices, dtype=np.float64)
        vertices[:, 2] = z_top - (z_top - vertices[:, 2]) * k
        mesh = trimesh.Trimesh(vertices=vertices, faces=mesh.faces, process=False)
    report = dict(report)
    report["z_floor"] = z_top - args.relief_depth
    report["source_depth_mm"] = source_depth
    report["relief_depth_mm"] = args.relief_depth
    return mesh, config, report


class Mapper:
    """Stock-frame azimuth <-> machine Y, and stock height <-> machine Z."""

    def __init__(self, args) -> None:
        self.ccw = args.theta_sense == "ccw"
        if self.ccw:
            self.offset = args.chin_deg - MESH_CHIN_AZIMUTH_DEG
        else:
            self.offset = args.chin_deg + MESH_CHIN_AZIMUTH_DEG
        self.x_center = args.x_center
        self.z_top_mpos = args.z_top
        self.block_height = args.block_height

    def stock_az_deg(self, machine_az_deg: np.ndarray) -> np.ndarray:
        if self.ccw:
            return machine_az_deg - self.offset
        return self.offset - machine_az_deg

    def z(self, stock_h: float) -> float:
        return self.z_top_mpos - (self.block_height - stock_h)


def _inside_square(r: np.ndarray, az_deg: np.ndarray, half: float) -> np.ndarray:
    a = np.radians(az_deg)
    return np.maximum(np.abs(r * np.cos(a)), np.abs(r * np.sin(a))) <= half


def _ring_samples(r: float, args, back_ok: bool):
    """Machine azimuths for one ring: (machine_az_deg, Y_cmd, X_sign)."""

    lo, hi = args.y_range
    step_deg = min(math.degrees(args.arc_step / max(r, 1e-6)), args.max_step_deg)
    n = max(2, int(math.ceil((hi - lo) / step_deg)))
    az = np.linspace(lo, hi, n + 1)
    front = [(float(a), float(a), 1.0) for a in az]
    back = []
    if back_ok:
        gap = lo + 360.0 - hi
        m = max(2, int(math.ceil(gap / step_deg)))
        for a in np.linspace(hi, lo + 360.0, m + 1)[1:-1]:
            back.append((float(a), float(a) - 180.0, -1.0))
    return front, back


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    runs, start = [], None
    for i, v in enumerate(mask):
        if v and start is None:
            start = i
        elif not v and start is not None:
            runs.append((start, i - 1))
            start = None
    if start is not None:
        runs.append((start, len(mask) - 1))
    return runs


def _nearest_open(prev_az: np.ndarray, prev_open: np.ndarray, az: np.ndarray) -> np.ndarray:
    """Open state of the previous ring at the nearest sampled azimuth (wrapped)."""

    if prev_az.size == 0:
        return np.ones(az.shape, dtype=bool)
    order = np.argsort(prev_az)
    pa, po = prev_az[order], prev_open[order]
    pa_ext = np.concatenate([pa - 360.0, pa, pa + 360.0])
    po_ext = np.concatenate([po, po, po])
    idx = np.clip(np.searchsorted(pa_ext, az), 1, len(pa_ext) - 1)
    left, right = pa_ext[idx - 1], pa_ext[idx]
    pick = np.where(np.abs(az - left) <= np.abs(right - az), idx - 1, idx)
    return po_ext[pick]


class Emitter:
    def __init__(self, args, env) -> None:
        self.args = args
        self.env = env
        self.p = Program()

    def _check(self, x, y, z, what) -> None:
        env = self.env
        for name, v, (lo, hi) in (("X", x, env["X"]), ("Y", y, env["Y"]), ("Z", z, env["Z"])):
            if v is None:
                continue
            if not (lo - 1e-9 <= v <= hi + 1e-9):
                raise EnvelopeError(f"{what}: {name}={v:.3f} outside [{lo}, {hi}]")
            b = self.p.bounds[name]
            b[0], b[1] = min(b[0], v), max(b[1], v)

    def raw(self, line: str) -> None:
        self.p.lines.append(line)

    def rapid(self, x=None, y=None, z=None) -> None:
        self.unpitch()
        self._check(x, y, z, f"line {len(self.p.lines) + 1} G0")
        pos = self.p.pos
        words, t = [], 0.0
        for i, (name, v, rate) in enumerate(
            (("X", x, RAPID_X_MM_S), ("Y", y, RAPID_Y_DEG_S), ("Z", z, RAPID_Z_MM_S))
        ):
            if v is None or abs(v - pos[i]) < 5e-4:
                continue
            words.append(f"{name}{v:.3f}")
            t = max(t, abs(v - pos[i]) / rate)
            pos[i] = v
        if words:
            self.p.lines.append("G0 " + " ".join(words))
            self.p.seconds += t + 0.15  # trapezoid ramp allowance

    pitched = False
    phase = 1

    def unpitch(self) -> None:
        """Return the servo to vertical before any retract, radial step or rapid."""
        if self.pitched:
            self.p.lines.append(f"M3 S{self.args.servo_s}")
            self.pitched = False

    def cut(self, x, y, z, feed_mm_s, x_center, pitch: bool = False) -> None:
        if pitch and self.args.pitch_amp_s > 0:
            self._pitched_cut(x, y, z, feed_mm_s, x_center)
            return
        self._cut(x, y, z, feed_mm_s, x_center)

    def _pitched_cut(self, x, y, z, feed_mm_s, x_center) -> None:
        """Split one segment into half-periods, rocking the servo +-amp between them."""
        pos = list(self.p.pos)
        dt = self._duration(pos, x, y, z, feed_mm_s, x_center)
        half = 0.5 / self.args.pitch_hz
        n = max(1, int(round(dt / half)))
        for k in range(1, n + 1):
            f = k / n
            s_val = self.args.servo_s + self.phase * self.args.pitch_amp_s
            self.p.lines.append(f"M3 S{s_val}")
            self.phase = -self.phase
            self.pitched = True
            self._cut(
                pos[0] + f * (x - pos[0]),
                pos[1] + f * (y - pos[1]),
                pos[2] + f * (z - pos[2]),
                feed_mm_s,
                x_center,
                min_dt=dt / n,
            )

    def _duration(self, pos, x, y, z, feed_mm_s, x_center) -> float:
        r0, r1 = pos[0] - x_center, x - x_center
        rm = 0.5 * (r0 + r1)
        dist = math.sqrt((r1 - r0) ** 2 + (rm * math.radians(y - pos[1])) ** 2 + (z - pos[2]) ** 2)
        return max(
            dist / feed_mm_s,
            abs(y - pos[1]) / self.args.theta_rate_deg_s,
            abs(z - pos[2]) / (0.9 * RAPID_Z_MM_S),
            abs(x - pos[0]) / (0.9 * RAPID_X_MM_S),
            1e-3,
        )

    def _cut(self, x, y, z, feed_mm_s, x_center, min_dt: float = 0.0) -> None:
        self._check(x, y, z, f"line {len(self.p.lines) + 1} G1")
        pos = self.p.pos
        r0, r1 = pos[0] - x_center, x - x_center
        dth = math.radians(y - pos[1])
        # Joint-linear interpolation: path length ~ chord in (r, theta) polar.
        rm = 0.5 * (r0 + r1)
        dist = math.sqrt((r1 - r0) ** 2 + (rm * dth) ** 2 + (z - pos[2]) ** 2)
        dt = max(
            dist / feed_mm_s,
            abs(y - pos[1]) / self.args.theta_rate_deg_s,
            abs(z - pos[2]) / (0.9 * RAPID_Z_MM_S),
            abs(x - pos[0]) / (0.9 * RAPID_X_MM_S),
            1e-3,
            min_dt,
        )
        words = []
        for i, (name, v) in enumerate((("X", x), ("Y", y), ("Z", z))):
            if abs(v - pos[i]) >= 5e-4:
                words.append(f"{name}{v:.3f}")
                pos[i] = v
        if not words:
            return
        self.p.lines.append("G1 " + " ".join(words) + f" F{60.0 / dt:.4f}")
        self.p.seconds += dt
        self.p.cut_mm += dist


def generate(args, tilt_keys=None):
    """Build the program. With ``--tilt-points``, the first call (``tilt_keys=None``)
    only collects feasible pivot candidates; the second emits pivots at ``tilt_keys``."""
    mesh, config, report = _build_target(args)
    z_floor = float(report["z_floor"])
    hm = heightmap_module.build(mesh, config, z_floor)
    mapper = Mapper(args)
    half = 0.5 * args.block_size
    tool = config["tool"]
    blade_half_n = 0.5 * float(tool["blade_thickness_mm"]) + float(tool["melt_kerf_mm"])
    swing = args.l1 * math.sin(math.radians(args.pitch_amp_s * args.pitch_deg_per_s))
    reach = blade_half_n + swing  # radial half-width of the rocking melt swath
    offsets = np.linspace(-swing, swing, 7) if swing > 0 else np.zeros(1)
    air = args.air_offset

    z_safe_stock = args.block_height + args.clearance
    plinth_z = args.z_base + args.plinth
    env = {
        "X": (args.x_range[0], args.x_range[1]),
        "Y": (args.y_range[0], args.y_range[1]),
        "Z": (max(args.z_soft_floor, plinth_z) + air, -5.0),
    }
    em = Emitter(args, env)
    tilt_tally: Counter = Counter()
    tilt_candidates: list[tuple] = []
    tilt_emitted = 0
    if args.tilt_points:
        from tilt_kinematics import TiltModel, pivot_lines

        tilt_model = TiltModel.load(args.tilt_cal)
        fwd = pivot_lines(tilt_model, 0.0, 0.0, args.servo_s, args.tilt_s, args.tilt_step,
                          args.tilt_seconds)
        tilt_offs = [(cx, cz) for ln, cx, cz, _s in fwd if ln.startswith("G1")]
        tilt_svals = [sv for ln, _x, _z, sv in fwd if ln.startswith("G1")]
        tilt_check_s = sorted(set(tilt_svals[:: max(1, len(tilt_svals) // 12)] + [tilt_svals[-1]]))

    em.p.pos = [math.nan, math.nan, math.nan]

    # Depth levels, top down, ending exactly on the relief floor.
    levels = []
    level = args.block_height - args.stepdown
    while level > z_floor + 1e-9:
        levels.append(level)
        level -= args.stepdown
    levels.append(z_floor)

    r_outer = half * math.sqrt(2.0) + reach
    radii = []
    r = r_outer
    while r > args.r_min + 1e-9:
        radii.append(r)
        r -= args.stepover
    radii.append(args.r_min)
    back_r_max = args.x_center - args.x_range[0] - 0.5  # negative-X reach
    allowance = args.allowance

    x_c = args.x_center
    zc = lambda h: mapper.z(h) + air  # noqa: E731
    z_safe = zc(z_safe_stock)

    em.raw(f"; peel_rough_gcode.py  {'AIR TEST +%.1f mm (cold iron)' % air if air else 'HOT WAX CARVE'}")
    em.raw(f"; slab {args.block_size:g}x{args.block_size:g}x{args.block_height:g} mm, "
           f"X_center={x_c:.3f}, Z_top={args.z_top:.3f} (MPos, $23=3, G54=0)")
    em.raw(f"; target demo_head.stl, relief {args.relief_depth:g} mm"
           + (f" (z-compressed from {args.source_depth:g} mm)" if args.source_depth else " (truncated)")
           + f", chin -> Y{args.chin_deg:g} deg, theta sense {args.theta_sense}")
    em.raw(f"; stepdown {args.stepdown:g}, stepover {args.stepover:g}, feed {args.feed:g} mm/s, "
           f"plunge {args.plunge_feed:g} mm/s, allowance {allowance:g} mm")
    if args.tilt_points:
        em.raw(f"; tilt pivots: up to {args.tilt_points} random (seed {args.tilt_seed}) "
               f"S{args.servo_s}->S{args.tilt_s}, model {tilt_model.source}"
               + ("" if tilt_model.calibrated else " (NOMINAL - air test only)"))
    em.raw(f"; tip {args.tip_width:g} mm along ring x {args.tip_length:g} mm heated; "
           + (f"pitch +-{args.pitch_amp_s} S @ {args.pitch_hz:g} Hz (tip swing +-{swing:.2f} mm)"
              if args.pitch_amp_s else "no pitch"))
    em.raw("G21 G90 G93 G54")
    em.p.pos = [math.nan, math.nan, math.nan]
    em.raw("G0 Z-10.000")
    em.p.pos[2] = -10.0
    em.raw(f"M3 S{args.servo_s}")
    em.raw("G4 P0.400")
    em.p.seconds += 0.4

    stats = []
    def tilt_feasible(x: float, y: float, z: float, level_h: float, prev_h: float) -> str:
        """Why a pivot about this tip pose is refused, or ``ok``."""
        for cx, cz in tilt_offs:
            if not (args.x_range[0] <= x + cx <= args.x_range[1]):
                return "x_travel"
            if not (args.z_soft_floor <= z + cz <= -5.0):
                return "z_travel"
        az = math.radians(float(mapper.stock_az_deg(np.array([y]))[0]))
        h_tip = level_h + air
        for sv in tilt_check_s:
            ux, uz = tilt_model.axis_dir(sv)
            d = np.arange(0.5, 120.0, 1.0)
            pr = (x - x_c) + d * ux
            ph = h_tip + d * uz
            keep = ph <= args.block_height + args.tilt_clearance
            if not keep.any():
                continue
            d, pr, ph = d[keep], pr[keep], ph[keep]
            sx, sy = pr * math.cos(az), pr * math.sin(az)
            inside = np.maximum(np.abs(sx), np.abs(sy)) <= half
            tgt = hm.sample(sx, sy)
            remaining = np.minimum(
                args.block_height, np.maximum(prev_h, tgt + allowance + args.stepdown)
            )
            heated = d <= args.tip_length
            if np.any(inside & heated & (ph < tgt + allowance - 1e-6)):
                return "face"
            if np.any(inside & ~heated & (ph < remaining + args.tilt_clearance)):
                return "shaft"
        return "ok"

    def tilt_emit(x: float, y: float, z: float) -> None:
        em.unpitch()
        em.raw(f"; tilt pivot about tip X{x:.3f} Y{y:.3f} Z{z:.3f}: S{args.servo_s} -> "
               f"S{args.tilt_s} -> S{args.servo_s}, carriage compensates ({tilt_model.source})")
        legs = (
            pivot_lines(tilt_model, x, z, args.servo_s, args.tilt_s, args.tilt_step, args.tilt_seconds),
            pivot_lines(tilt_model, x, z, args.tilt_s, args.servo_s, args.tilt_step, args.tilt_seconds),
        )
        for leg_index, leg in enumerate(legs):
            for ln, cx, cz, _sv in leg:
                em.raw(ln)
                for name, v in (("X", cx), ("Z", cz)):
                    b = em.p.bounds[name]
                    b[0], b[1] = min(b[0], v), max(b[1], v)
            if leg_index == 0:
                em.raw(f"G4 P{args.tilt_dwell:.3f}")
        em.p.seconds += 2.0 * args.tilt_seconds + args.tilt_dwell

    skipped_gate = 0
    first_move = True

    selected = set(args.only_levels or range(1, len(levels) + 1))
    z_center = args.z_top + args.center_height  # absolute: never shifted by --air-offset

    def center_check(label: str) -> None:
        """Hover over the slab centre (r = 0) so drift is visible by eye."""
        nonlocal first_move
        em.raw(f"; center check: {label}")
        if first_move:
            em.rapid(x=x_c)  # at the Z-10 park height, before any descent
            first_move = False
        else:
            em.rapid(z=max(z_safe, z_center))
            em.rapid(x=x_c)
        em.rapid(z=z_center)
        em.raw(f"G4 P{args.center_dwell:.3f}")
        em.p.seconds += args.center_dwell
        em.rapid(z=max(z_safe, z_center))

    for li, L in enumerate(levels):
        if li + 1 not in selected:
            continue
        at_floor = abs(L - z_floor) < 1e-9
        prev_level_h = args.block_height if li == 0 else levels[li - 1]
        z_cut = zc(L)
        z_approach = zc(min(prev_level_h + 0.5, args.block_height + 0.5))
        em.raw(f"; ---- level {li + 1}/{len(levels)}: stock h={L:.2f} -> Z{z_cut:.3f}")
        if args.center_check != "none":
            center_check(f"level {li + 1} start")
        prev_az = np.zeros(0)
        prev_open = np.zeros(0, dtype=bool)
        level_cut_mm0 = em.p.cut_mm
        level_t0 = em.p.seconds
        down = False  # tip at z_cut after the last run
        last_ring = -1
        for ri, rr in enumerate(radii):
            front, back = _ring_samples(rr, args, back_ok=rr <= back_r_max)
            ring_open_az, ring_open = [], []
            branches = [front, back] if back else [front]
            ring_runs = []
            for branch in branches:
                if not branch:
                    continue
                maz = np.array([b[0] for b in branch])
                ycmd = np.array([b[1] for b in branch])
                sign = branch[0][2]
                saz = mapper.stock_az_deg(maz)
                rs = np.full(maz.shape, rr)
                has_wax = _inside_square(rs, saz, half + reach)
                # The rocking tip visits r +- swing: clear the face at every offset.
                drops = np.max(
                    [hm.drop_cut(rs + off, np.radians(saz)) for off in offsets], axis=0
                )
                if at_floor:
                    target_ok = drops <= z_floor + 1e-9
                else:
                    target_ok = drops + allowance <= L + 1e-9
                outer_open = _nearest_open(prev_az, prev_open, maz % 360.0)
                if ri == 0:
                    outer_open = np.ones_like(outer_open)
                cut = has_wax & target_ok & outer_open
                skipped_gate += int(np.sum(has_wax & target_ok & ~outer_open))
                # A run shorter than --min-run-mm is a plunge-and-retract jab
                # with no real cut: skip it, but keep the gate open behind it
                # (the nub left there is under one run long and open tangentially).
                jab = np.zeros_like(cut)
                arc = rr * np.radians(np.abs(np.diff(maz).mean())) if maz.size > 1 else 0.0
                for a, b in _runs(cut):
                    if (b - a) * arc < args.min_run_mm:
                        cut[a : b + 1] = False
                        jab[a : b + 1] = True
                ring_open_az.append(maz % 360.0)
                ring_open.append(cut | ~has_wax | jab)
                for a, b in _runs(cut):
                    ring_runs.append((sign, maz, ycmd, a, b))
            prev_az = np.concatenate(ring_open_az)
            prev_open = np.concatenate(ring_open)
            if not ring_runs:
                continue
            # Serpentine: alternate sweep direction ring to ring.
            if ri % 2 == 1:
                ring_runs = [(s, m, y, a, b) for (s, m, y, a, b) in reversed(ring_runs)]
                reverse = True
            else:
                reverse = False
            for sign, maz, ycmd, a, b in ring_runs:
                idx = list(range(a, b + 1))
                if reverse:
                    idx.reverse()
                x_run = x_c + sign * rr
                y0 = float(ycmd[idx[0]])
                pos = em.p.pos
                radial_step = (
                    down
                    and last_ring == ri - 1
                    and abs(pos[1] - y0) < 1e-6
                    and abs(pos[2] - z_cut) < 1e-6
                    and sign > 0
                    and pos[0] > x_run
                )
                if radial_step:
                    em.cut(x_run, y0, z_cut, args.plunge_feed, x_c)
                else:
                    if first_move:
                        em.rapid(x=x_run, y=y0)
                        em.rapid(z=z_safe)
                        first_move = False
                    else:
                        em.rapid(z=z_safe)
                        em.rapid(x=x_run, y=y0)
                    em.rapid(z=z_approach)
                    em.cut(x_run, y0, z_cut, args.plunge_feed, x_c)
                for i in idx[1:]:
                    em.cut(x_run, float(ycmd[i]), z_cut, args.feed, x_c, pitch=True)
                    if args.tilt_points and i % args.tilt_stride == 0:
                        key = (li, ri, int(sign), int(i))
                        if tilt_keys is None:
                            why = tilt_feasible(x_run, float(ycmd[i]), z_cut, L, prev_level_h)
                            tilt_tally[why] += 1
                            if why == "ok":
                                tilt_candidates.append(key)
                        elif key in tilt_keys:
                            tilt_emit(x_run, float(ycmd[i]), z_cut)
                            tilt_emitted += 1
                em.unpitch()
                down = True
                last_ring = ri
            if args.center_check == "ring":
                center_check(f"level {li + 1} after ring r={rr:.2f}")
                down = False
        if args.center_check != "none":
            center_check(f"level {li + 1} end")
        em.rapid(z=z_safe)
        stats.append(
            {
                "level": li + 1,
                "stock_h": round(L, 3),
                "Z": round(z_cut, 3),
                "cut_m": round((em.p.cut_mm - level_cut_mm0) / 1000.0, 2),
                "minutes": round((em.p.seconds - level_t0) / 60.0, 1),
            }
        )

    em.rapid(z=-10.0 if air == 0 else max(-10.0, z_safe))
    em.raw("M5")
    em.raw("G94")
    em.raw("M2")

    # Wedge report: target surface in the unreachable azimuth gap beyond the back reach.
    lo, hi = args.y_range
    return em.p, stats, report, {
        "tilt": {
            "requested": args.tilt_points,
            "checked_by_reason": dict(tilt_tally),
            "candidates": tilt_candidates,
            "emitted": tilt_emitted,
            "model": (tilt_model.source if args.tilt_points else None),
        },
        "levels": len(levels),
        "rings": len(radii),
        "pitch_swing_mm": round(swing, 3),
        "swath_halfwidth_mm": round(reach, 3),
        "r_outer": round(r_outer, 3),
        "gate_skipped_samples": skipped_gate,
        "dead_wedge_machine_deg": [hi, lo + 360.0],
        "dead_wedge_r_from_mm": round(back_r_max, 2),
        "plinth_floor_Z": plinth_z,
        "relief_floor_Z": round(mapper.z(z_floor), 3),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--air-offset", type=float, default=0.0, help="shift every Z up (mm) for a cold air test")
    ap.add_argument("--relief-depth", type=float, default=17.5)
    ap.add_argument("--source-depth", type=float, default=None, help="z-compress this much face depth into --relief-depth")
    ap.add_argument("--stepdown", type=float, default=2.0)
    ap.add_argument("--stepover", type=float, default=1.75)
    ap.add_argument("--feed", type=float, default=5.0, help="melt feed, mm/s")
    ap.add_argument("--plunge-feed", type=float, default=1.0, help="plunge / radial-step feed, mm/s")
    ap.add_argument("--allowance", type=float, default=1.0, help="wax left above the face on non-floor levels")
    ap.add_argument("--block-size", type=float, default=140.0)
    ap.add_argument("--block-height", type=float, default=38.0)
    ap.add_argument("--x-center", type=float, default=33.0)
    ap.add_argument("--z-top", type=float, default=-116.5)
    ap.add_argument("--z-base", type=float, default=-154.5, help="baseplate MPos Z")
    ap.add_argument("--plinth", type=float, default=8.0)
    ap.add_argument("--z-soft-floor", type=float, default=-151.5)
    ap.add_argument("--x-range", type=float, nargs=2, default=[0.0, 182.0])
    ap.add_argument("--y-range", type=float, nargs=2, default=[0.5, 335.5])
    ap.add_argument("--chin-deg", type=float, default=349.0)
    ap.add_argument("--theta-sense", choices=["ccw", "cw"], default="ccw",
                    help="direction +Y turns the arm, viewed from above")
    ap.add_argument("--theta-rate-deg-s", type=float, default=0.9 * RAPID_Y_DEG_S)
    ap.add_argument("--arc-step", type=float, default=1.0)
    ap.add_argument("--max-step-deg", type=float, default=2.0)
    ap.add_argument("--r-min", type=float, default=2.0)
    ap.add_argument("--center-check", choices=["none", "level", "ring"], default="none",
                    help="hover over the slab centre at each level start/end, or also after every ring")
    ap.add_argument("--center-height", type=float, default=10.0, help="centre-check height above the wax top (mm)")
    ap.add_argument("--center-dwell", type=float, default=1.0, help="centre-check hold (s)")
    ap.add_argument("--tip-width", type=float, default=3.75, help="chisel width along the ring (mm)")
    ap.add_argument("--tip-length", type=float, default=7.0, help="heated chisel depth (mm)")
    ap.add_argument("--pitch-amp-s", type=int, default=0, help="servo rocking amplitude, +-S units (0 = off)")
    ap.add_argument("--pitch-hz", type=float, default=10.0, help="servo rocking frequency (full cycles/s)")
    ap.add_argument("--pitch-deg-per-s", type=float, default=90.0 / 370.0,
                    help="degrees per S unit (820->1560 us = 90 deg, 2 us per S)")
    ap.add_argument("--l1", type=float, default=122.56, help="servo axis to hot tip (mm)")
    ap.add_argument("--tilt-points", type=int, default=0,
                    help="random pivot-in-place tilts to insert (0 = off)")
    ap.add_argument("--tilt-seed", type=int, default=1)
    ap.add_argument("--tilt-s", type=int, default=700, help="tilted servo value (S700 ~ 45 deg inward)")
    ap.add_argument("--tilt-step", type=int, default=2, help="servo S per compensated step")
    ap.add_argument("--tilt-seconds", type=float, default=4.0, help="each pivot direction")
    ap.add_argument("--tilt-dwell", type=float, default=1.0)
    ap.add_argument("--tilt-clearance", type=float, default=4.0,
                    help="cold shaft clearance over remaining wax (mm)")
    ap.add_argument("--tilt-stride", type=int, default=20, help="consider every Nth cut sample")
    ap.add_argument("--tilt-cal", default=None, help="tilt model JSON (default tilt_calibration.json)")
    ap.add_argument("--min-run-mm", type=float, default=1.5, help="skip cut runs shorter than this arc")
    ap.add_argument("--clearance", type=float, default=3.0, help="rapid height above the slab top")
    ap.add_argument("--servo-s", type=int, default=530)
    ap.add_argument("--only-levels", type=int, nargs="+", default=None,
                    help="1-based levels to emit; a hot carve must be a prefix 1..k")
    args = ap.parse_args(argv)
    if args.only_levels and args.air_offset == 0:
        if sorted(args.only_levels) != list(range(1, len(args.only_levels) + 1)):
            raise SystemExit("a hot carve may only run levels 1..k in order (no deep plunges)")
    if args.air_offset and args.air_offset < args.relief_depth + 5.0:
        raise SystemExit(
            f"--air-offset {args.air_offset:g} leaves the deepest level inside the slab; "
            f"use >= relief depth + 5 ({args.relief_depth + 5.0:g})"
        )
    if args.stepdown + 0.5 > args.tip_length:
        raise SystemExit("plunge (stepdown + 0.5 mm) is deeper than the heated tip")
    if args.pitch_amp_s and not (820 <= 500 + 2 * (args.servo_s - args.pitch_amp_s)
                                 and 500 + 2 * (args.servo_s + args.pitch_amp_s) <= 2240):
        raise SystemExit("pitch leaves the 820..2240 us servo clamp")
    if args.tilt_points:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from tilt_kinematics import TiltModel

        if args.air_offset == 0 and not TiltModel.load(args.tilt_cal).calibrated:
            raise SystemExit("hot tilt pivots need a measured tilt_calibration.json "
                             "(scripts/tilt_calibrate.py); the nominal model is air-test only")
        if not (160 <= args.tilt_s <= 870):
            raise SystemExit("--tilt-s outside the 820..2240 us servo clamp")
    if args.relief_depth > args.block_height - args.plinth - 0.5:
        raise SystemExit("relief depth eats into the plinth")

    try:
        prog, stats, report, info = generate(args)
        if args.tilt_points:
            pool = info["tilt"]["candidates"]
            rng = random.Random(args.tilt_seed)
            chosen = rng.sample(pool, min(args.tilt_points, len(pool)))
            checked = info["tilt"]["checked_by_reason"]
            prog, stats, report, info = generate(args, tilt_keys=set(chosen))
            info["tilt"]["checked_by_reason"] = checked
            info["tilt"]["candidates"] = len(pool)
    except EnvelopeError as error:
        print(f"REFUSED: {error}", file=sys.stderr)
        return 2
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(prog.lines) + "\n")
    summary = {
        "out": str(out),
        "lines": len(prog.lines),
        "estimated_hours": round(prog.seconds / 3600.0, 2),
        "cut_length_m": round(prog.cut_mm / 1000.0, 1),
        "bounds_mpos": {k: [round(v[0], 3), round(v[1], 3)] for k, v in prog.bounds.items()},
        "placement": {k: report[k] for k in ("scale", "z_top", "z_floor", "footprint_mm", "source_depth_mm", "relief_depth_mm")},
        **info,
        "levels_detail": stats,
    }
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

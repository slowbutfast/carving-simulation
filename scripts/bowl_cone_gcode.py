"""Face the bowl's dished top into a shallow cone, with the peel mechanics: rocking + tilts.

    .venv/bin/python scripts/bowl_cone_gcode.py                         # logs/cone/bowl_cone_HOT.nc
    .venv/bin/python scripts/bowl_cone_gcode.py --air-offset 15 -o logs/cone/bowl_cone_AIR15.nc

The target is a convex cone: apex on the axis ``--apex-cut`` below the dish
centre, falling ``--cone-deg`` toward the rim, so melt runs outward and off the
outside of the stock. Same thermal rules as ``peel_rough_gcode.py``:

* layer-first: each ``--stepdown`` level is finished before the next, so the wall
  beside the iron is never more than one stepdown;
* rings outside-in, serpentine. The first ring of a level is entered from the air
  outside the rim. Every later ring steps sideways (lift first if the cone rises,
  then a level X step) off the open ring outside it;
* ring cuts rock the servo +-``--pitch-amp-s`` at ``--pitch-hz`` (the tip swings
  radially and widens the melt swath); the cone is kept clear of the full swing;
* ``--tilts`` random pivot-in-place tilts to ``--tilt-s`` (S700 = the "45 deg"
  inward tilt) at ring points where the leaned barrel clears the wax.

The dead theta wedge (Y 335.5..360.5) cannot be cut. Each level stops
``--terrace-mm`` short of the previous one at both ends of every ring, so the
wedge is left as a stepped fin rather than a sheer wall the cold barrel would
drag on.

Anchors: bowl rim MPos Z -83.0, centre -93.0, R 70, orbit X 33.0
(CALIBRATION_LOG section 8). Envelope, floor, clearance-height rapids and
air-only descents are checked before writing.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from polar_patterns import EPS, RATE, Block, Program, tip_len  # noqa: E402
from tilt_kinematics import S0, TiltModel, pivot_lines  # noqa: E402


def plan(a, b: Block, model: TiltModel):
    tan = math.tan(math.radians(a.cone_deg))
    apex = a.center_z - a.apex_cut
    half_t = 0.5 * a.blade_t
    swing = abs(model.comp(S0 + a.pitch_amp_s)[0]) if a.pitch_amp_s else 0.0
    reach = half_t + swing

    if a.shape == "dome":
        # spherical cap: apex on the axis, falling --dome-mm by the rim
        h = a.dome_mm
        sphere = (b.R ** 2 + h * h) / (2.0 * h)

        def cone(r):
            r = min(abs(r), sphere)
            return apex - (sphere - math.sqrt(sphere * sphere - r * r))
    else:
        def cone(r):
            return apex - max(0.0, abs(r)) * tan

    def cone_safe(r):  # highest cone point under the rocking swath
        return cone(max(0.0, r - reach))

    radii, r = [], b.R + a.first_ring_out  # first ring of every level, outside the wall
    while r >= a.r_min - EPS:
        radii.append(r)
        r -= a.stepover
    z_last = cone_safe(radii[0])
    levels, k = [], 1
    while b.top - k * a.stepdown > z_last + 0.3:
        levels.append(b.top - k * a.stepdown)
        k += 1
    levels.append(z_last)
    if len(levels) >= 2 and levels[-2] - levels[-1] < 1.0 and (levels[-3] if len(levels) >= 3 else b.top) - levels[-1] <= 3.0:
        del levels[-2]  # fold a sliver of a last level into the one above (stepdown stays <= 3)

    def z_cut(li, r):
        return max(levels[li], cone_safe(r))

    def top_before(li, rr):
        """Wax top at radius ``rr`` before level ``li`` (ignoring the wedge)."""
        s = b.surface(rr)
        return s if li == 0 else min(s, max(levels[li - 1], cone_safe(rr)))

    level_rings = []
    for li in range(len(levels)):
        active = []
        for r in radii:
            zc = z_cut(li, r)
            rs = [x for x in (r - reach, r - 0.5 * reach, r, r + 0.5 * reach, r + reach) if abs(x) <= b.R]
            if rs and max(top_before(li, x) for x in rs) - zc > 0.1:
                active.append(r)
        if active:
            lo_i, hi_i = radii.index(active[0]), radii.index(active[-1])
            # always start at the outermost ring (it may ride just outside the wall)
            level_rings.append(radii[0:hi_i + 1])
        else:
            level_rings.append([])

    floor = min(levels)
    p = Program(a, b, model, S0, floor_z=floor)
    y0, y1 = a.y_range
    cuts_at = {}  # ring radius -> levels already cut there
    candidates = []  # (move index, x, y, z, level, r)
    for li, rings in enumerate(level_rings):
        first, cur = True, None
        for r in rings:
            n_prev = cuts_at.get(r, 0)
            inset = math.degrees(n_prev * a.terrace_mm / max(r, a.terrace_r_min))
            lo, hi = y0 + inset, y1 - inset
            if hi - lo < 10.0:
                continue
            cuts_at[r] = n_prev + 1
            zc = z_cut(li, r)
            if first:
                here = p.Y if p.Y is not None else lo
                start = lo if abs(here - lo) <= abs(here - hi) else hi
                r_air = max(b.R + half_t + 1.0, r + a.stepover)
                p.goto(a.x_center + r_air, start)
                p.feed(Z=zc, mm_s=a.descend_mm_s, stage="descend-outside")
                y_in = start
                first = False
            else:
                y_in = min(max(cur, lo), hi)
                if abs(y_in - cur) > EPS:  # slide along the open ring outside
                    p.feed(Y=y_in, mm_s=a.feed, stage="reposition")
                if zc > p.Z + EPS:  # the cone rises inward: lift in the open groove first
                    p.feed(Z=zc, mm_s=a.descend_mm_s, stage="lift")
                elif zc < p.Z - EPS:
                    p.problems.append(f"level {li + 1} r{r:.1f}: ring below the ring outside it")
            near, far = (lo, hi) if abs(y_in - lo) <= abs(y_in - hi) else (hi, lo)
            sweep_from = near
            if abs(y_in - near) > EPS or a.blend_deg <= 0:
                # the ring reaches past where we stand (wedge terrace): step in, then out to its end
                p.feed(X=a.x_center + r, mm_s=a.plunge_feed, stage="step-in")
                if abs(y_in - near) > EPS:
                    p.feed(Y=near, mm_s=a.feed, stage="ring")
            else:
                # spiral in: step to the new radius while the drum keeps turning (no X-only stop)
                blend = min(a.blend_deg, 0.25 * abs(far - near))
                sweep_from = near + math.copysign(blend, far - near)
                p.feed(X=a.x_center + r, Y=sweep_from, mm_s=a.feed, stage="ring")
            near = sweep_from
            n = max(1, int(math.ceil(abs(far - near) / a.chunk_deg)))
            for j in range(1, n + 1):
                y = near + (far - near) * j / n
                p.feed(Y=y, mm_s=a.feed, stage="ring")
                if a.tilt_margin_deg <= abs(y - near) and abs(far - y) >= a.tilt_margin_deg:
                    candidates.append((len(p.moves) - 1, p.X, y, zc, li, r))
            cur = far
        p.retract()

    def tilt_why(x, z, li, r):
        for ln, cx, cz, _s in fwd_offsets:
            if not (a.x_range[0] <= x + cx <= a.x_range[1]):
                return "x_travel"
            if not (a.z_floor <= z + cz <= -5.0):
                return "z_travel"
        for sv in check_s:
            ux, uz = model.axis_dir(sv)
            for d in [0.5 + i for i in range(120)]:
                pr, ph = r + d * ux, z + d * uz
                if abs(pr) > b.R or ph > b.top + a.tilt_clearance:
                    continue
                remaining = b.surface(pr) if pr < 0 else top_before(li, pr)
                if d <= a.tip_len and ph < cone(pr) - 1e-6:
                    return "face"
                if d > a.tip_len and ph < remaining + a.tilt_clearance:
                    return "shaft"
        return "ok"

    fwd_offsets = pivot_lines(model, 0.0, 0.0, S0, a.tilt_s, a.tilt_step, a.tilt_seconds)
    s_vals = [s for ln, _x, _z, s in fwd_offsets if ln.startswith("G1")]
    check_s = sorted(set(s_vals[:: max(1, len(s_vals) // 12)] + [s_vals[-1]]))
    tally, ok = {}, []
    for c in candidates[:: max(1, a.tilt_stride)]:
        why = tilt_why(c[1], c[3], c[4], c[5])
        tally[why] = tally.get(why, 0) + 1
        if why == "ok":
            ok.append(c)
    rng = random.Random(a.tilt_seed)
    chosen = sorted(rng.sample(ok, min(a.tilts, len(ok)))) if a.tilts else []

    info = {"cone": {"shape": a.shape, "apex_Z": round(apex, 2), "rim_Z": round(cone(b.R), 2),
                     "deg": a.cone_deg if a.shape == "cone" else None,
                     "dome_radius_mm": round((b.R ** 2 + a.dome_mm ** 2) / (2 * a.dome_mm), 1) if a.shape == "dome" else None,
                     "top_Z": b.top,
                     "removed_at_rim_mm": round(b.top - cone(b.R), 1), "removed_at_centre_mm": a.apex_cut},
            "rocking": {"amp_S": a.pitch_amp_s, "hz": a.pitch_hz, "tip_swing_mm": round(swing, 2)},
            "levels": [{"Z": round(z, 2), "rings": len(rr), "r": [round(rr[-1], 1), round(rr[0], 1)] if rr else None}
                       for z, rr in zip(levels, level_rings)],
            "tilts": {"chosen": [{"level": c[4] + 1, "r": round(c[5], 1), "Y": round(c[2], 1)} for c in chosen],
                      "checked": tally, "model": model.source}}
    return p, {c[0] for c in chosen}, info


def resume_from(a, b: Block, model: TiltModel, p: Program, info: dict) -> Program:
    """Cut the plan at a stop point: a ring move whose path passes (X, Y, Z).

    The tip comes back down ``--resume-back-deg`` behind the stop point, on the
    part of the ring already cut (open groove), then replays the rest of the plan
    from that ring move on.
    """
    x, y, z = a.resume
    for i, (kind, x1, y1, z1, mm_s, stage) in enumerate(p.moves):
        if kind != "feed" or stage != "ring" or i == 0:
            continue
        x0, y0_, z0 = p.moves[i - 1][1:4]
        if abs(x1 - x) > 0.05 or abs(x0 - x) > 0.05 or abs(z1 - z) > 0.05 or abs(z0 - z) > 0.05:
            continue
        lo, hi = min(y0_, y1), max(y0_, y1)
        if not (lo - 1e-6 <= y <= hi + 1e-6):
            continue
        sweep = 1.0 if y1 > y0_ else -1.0
        y_entry = y - sweep * a.resume_back_deg
        # the entry must lie on this ring's already-cut stretch: walk back over earlier ring moves
        j, start_y = i, y0_
        while j - 1 > 0 and p.moves[j - 1][5] == "ring" and abs(p.moves[j - 1][1] - x) < 0.05 \
                and abs(p.moves[j - 1][3] - z) < 0.05:
            j -= 1
            start_y = p.moves[j - 1][2]
        if (y_entry - start_y) * sweep < 0:
            y_entry = start_y
        q = Program(a, b, model, S0, floor_z=p.floor_tip)
        q.goto(x, y_entry)
        q.feed(Z=z, mm_s=a.descend_mm_s, stage="descend-in-cut")
        for kind2, x2, y2, z2, v2, st2 in p.moves[i:]:
            if kind2 == "rapid":
                q.rapid(**{ax: val for ax, val, old in (("X", x2, q.X), ("Y", y2, q.Y), ("Z", z2, q.Z))
                           if abs(val - old) > EPS} or {"Z": z2}, stage=st2)
            else:
                q.feed(X=x2, Y=y2, Z=z2, mm_s=v2, stage=st2)
        info["resume"] = {"at": [x, y, z], "entry_Y": round(y_entry, 3), "sweep": "increasing" if sweep > 0 else "decreasing",
                          "skipped_moves": i, "remaining_moves": len(p.moves) - i}
        return q
    raise SystemExit(f"--resume {a.resume}: no ring move passes through that point")


def b_top_note(a) -> str:
    return f"{a.face_z:g} (faced)" if a.face_z is not None else f"{a.rim_z:g} (rim)"


def emit(a, p: Program, pivots: set, model: TiltModel, info: dict) -> tuple[list[str], float]:
    air = a.air_offset
    lines = [
        f"; bowl_cone_gcode.py -- {'AIR TEST +%g mm, iron cold' % air if air else 'HOT carve'}: shallow {a.shape} "
        + (f"{a.cone_deg:g} deg" if a.shape == "cone" else f"{a.dome_mm:g} mm high")
        + f", apex Z{info['cone']['apex_Z']}, rim Z{info['cone']['rim_Z']}, from top Z{b_top_note(a)}",
        f"; peel: stepdown {a.stepdown:g}, stepover {a.stepover:g}, feed {a.feed:g} mm/s, rocking +-{a.pitch_amp_s} S @ "
        f"{a.pitch_hz:g} Hz, {len(pivots)} pivot tilts to S{a.tilt_s} ({model.source} model)",
        f"; anchors: rim Z{a.rim_z:g}, centre Z{a.center_z:g}, R{a.stock_r:g}, orbit X{a.x_center:g}",
        "G21 G90 G93 G54", f"G0 Z{a.safe_z:.3f}", f"M3 S{S0}", "G4 P0.800",
    ]
    t = 3.0
    first = p.moves[0]
    x, y, z = first[1], first[2], p.clear
    lines += [f"G0 Y{y:.3f}", f"G0 X{x:.3f}", f"G0 Z{z + air:.3f}"]
    pitched, phase = False, 1
    half_period = 0.5 / a.pitch_hz

    def g1(x0, y0, z0, x1, y1, z1, dt):
        words = [f"{n}{v1:.3f}" for n, v0, v1 in (("X", x0, x1), ("Y", y0, y1), ("Z", z0 + air, z1 + air))
                 if abs(v1 - v0) > EPS]
        if words:
            lines.append(f"G1 {' '.join(words)} F{60.0 / dt:.4f}")

    for idx, (kind, x1, y1, z1, mm_s, stage) in enumerate(p.moves):
        if kind == "rapid" or stage != "ring":
            if pitched:
                lines.append(f"M3 S{S0}")
                pitched = False
        if kind == "rapid":
            axis = "Y" if abs(y1 - y) > EPS else ("X" if abs(x1 - x) > EPS else "Z")
            val = {"X": x1, "Y": y1, "Z": z1 + air}[axis]
            lines.append(f"G0 {axis}{val:.3f}")
            t += abs({"X": x1 - x, "Y": y1 - y, "Z": z1 - z}[axis]) / RATE[axis] + 0.15
        else:
            length = tip_len(p, x, y, z, x1, y1, z1)
            if length > 1e-6:
                dt = length / mm_s
                for axis, dist in (("X", abs(x1 - x)), ("Y", abs(y1 - y)), ("Z", abs(z1 - z))):
                    dt = max(dt, dist / (0.9 * RATE[axis]))
                if stage == "ring" and a.pitch_amp_s:
                    n = max(1, int(round(dt / half_period)))
                    for k in range(1, n + 1):
                        f0, f1 = (k - 1) / n, k / n
                        lines.append(f"M3 S{S0 + phase * a.pitch_amp_s}")
                        phase, pitched = -phase, True
                        g1(x + f0 * (x1 - x), y + f0 * (y1 - y), z + f0 * (z1 - z),
                           x + f1 * (x1 - x), y + f1 * (y1 - y), z + f1 * (z1 - z), dt / n)
                else:
                    g1(x, y, z, x1, y1, z1, dt)
                t += dt
        x, y, z = x1, y1, z1
        if idx in pivots:
            if pitched:
                lines.append(f"M3 S{S0}")
                pitched = False
            lines.append(f"; tilt pivot about tip X{x:.3f} Y{y:.3f} Z{z + air:.3f}: S{S0} -> S{a.tilt_s} -> S{S0}")
            for leg, (s_from, s_to) in enumerate(((S0, a.tilt_s), (a.tilt_s, S0))):
                lines += [ln for ln, _cx, _cz, _s in pivot_lines(model, x, z + air, s_from, s_to, a.tilt_step,
                                                                 a.tilt_seconds)]
                if leg == 0:
                    lines.append(f"G4 P{a.tilt_dwell:.3f}")
            t += 2 * a.tilt_seconds + a.tilt_dwell
    if pitched:
        lines.append(f"M3 S{S0}")
    lines += [f"G0 Z{a.safe_z:.3f}", "G4 P0.300", "G94", "M2"]
    return lines, t


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("-o", "--out", default=str(ROOT / "logs/cone/bowl_cone_HOT.nc"))
    ap.add_argument("--air-offset", type=float, default=0.0, help="shift every Z up for a cold air run")
    ap.add_argument("--shape", choices=["cone", "dome"], default="cone")
    ap.add_argument("--cone-deg", type=float, default=3.0, help="cone slope below horizontal (shallow)")
    ap.add_argument("--dome-mm", type=float, default=4.0, help="dome: drop from the apex to the rim")
    ap.add_argument("--face-z", type=float, default=-85.0,
                    help="the top as it stands: faced flat at this MPos Z by cone level 1 (none = the original dish)")
    ap.add_argument("--apex-cut", type=float, default=0.5, help="apex this far below the dish centre")
    ap.add_argument("--stepdown", type=float, default=2.0)
    ap.add_argument("--stepover", type=float, default=3.0,
                    help="rings; under the 3 mm blade plus a part of the rocking swing (the full swing melts less)")
    ap.add_argument("--feed", type=float, default=5.0, help="ring melt feed, mm/s")
    ap.add_argument("--plunge-feed", type=float, default=1.0, help="radial step-in feed when not blended, mm/s")
    ap.add_argument("--first-ring-out", type=float, default=5.5,
                    help="first ring this far outside the stock radius (runs showed 0.5, then 3.5, still inside)")
    ap.add_argument("--resume", type=float, nargs=3, metavar=("X", "Y", "Z"), default=None,
                    help="start from a stop point (vertical iron: MPos) on a ring of this same plan")
    ap.add_argument("--resume-back-deg", type=float, default=2.0, help="come down this far behind it, in the cut")
    ap.add_argument("--blend-deg", type=float, default=6.0,
                    help="spiral each ring's step-in over this much drum turn (0 = stop and step in X)")
    ap.add_argument("--descend-mm-s", type=float, default=4.0)
    ap.add_argument("--lift-mm-s", type=float, default=10.0)
    ap.add_argument("--r-min", type=float, default=2.0)
    ap.add_argument("--blade-t", type=float, default=3.0, help="radial melt width without rocking")
    ap.add_argument("--tip-len", type=float, default=7.0, help="heated length")
    ap.add_argument("--chunk-deg", type=float, default=5.0, help="ring split (tilt candidate spacing)")
    ap.add_argument("--terrace-mm", type=float, default=2.0, help="wedge-end inset per level")
    ap.add_argument("--terrace-r-min", type=float, default=10.0)
    ap.add_argument("--pitch-amp-s", type=int, default=6)
    ap.add_argument("--pitch-hz", type=float, default=10.0)
    ap.add_argument("--tilts", type=int, default=8)
    ap.add_argument("--tilt-seed", type=int, default=1)
    ap.add_argument("--tilt-s", type=int, default=700)
    ap.add_argument("--tilt-step", type=int, default=2)
    ap.add_argument("--tilt-seconds", type=float, default=4.0)
    ap.add_argument("--tilt-dwell", type=float, default=1.0)
    ap.add_argument("--tilt-clearance", type=float, default=2.0)
    ap.add_argument("--tilt-margin-deg", type=float, default=10.0, help="no pivots this close to a ring end")
    ap.add_argument("--tilt-stride", type=int, default=3, help="check every Nth ring point")
    ap.add_argument("--cal", default=str(ROOT / "logs/tilt/model_obs_S700.json"))
    ap.add_argument("--rim-z", type=float, default=-83.0)
    ap.add_argument("--center-z", type=float, default=-93.0)
    ap.add_argument("--stock-r", type=float, default=70.0)
    ap.add_argument("--x-center", type=float, default=33.0)
    ap.add_argument("--clear", type=float, default=3.0)
    ap.add_argument("--safe-z", type=float, default=-10.0)
    ap.add_argument("--z-floor", type=float, default=-151.5)
    ap.add_argument("--x-range", type=float, nargs=2, default=[0.5, 181.5])
    ap.add_argument("--y-range", type=float, nargs=2, default=[0.5, 335.5])
    a = ap.parse_args(argv)
    if a.shape == "dome" and not a.dome_mm > 0:
        raise SystemExit("--dome-mm must be > 0")
    if a.stepdown > 3.0:
        raise SystemExit("stepdowns above 3 mm load the servo; keep <= 3")
    if a.stepdown > a.tip_len - 1.0:
        raise SystemExit("stepdown taller than the heated tip")
    # fields Block / Program expect
    a.stock, a.stock_h, a.theta_sense, a.edge_deg = "bowl", 80.0, "cw", 79.0
    a.melt_width = a.blade_t

    b = Block(a)
    model = TiltModel.load(a.cal)
    p, pivots, info = plan(a, b, model)
    if a.resume:
        if pivots:
            raise SystemExit("--resume is for --tilts 0")
        p = resume_from(a, b, model, p, info)
    lines, seconds = emit(a, p, pivots, model, info)
    info.update({"moves": len(p.moves), "gcode_lines": len(lines), "minutes_est": round(seconds / 60.0, 1),
                 "n_problems": len(p.problems), "problems": p.problems[:12]})
    print(json.dumps(info, indent=1))
    if p.problems:
        print("REFUSED: not written", file=sys.stderr)
        return 2
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

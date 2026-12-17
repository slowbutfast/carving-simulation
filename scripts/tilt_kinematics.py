"""Servo tilt -> carriage (X, Z) compensation that keeps the hot tip on one point.

The iron hangs from the servo shaft. In the vertical pose (``S0`` = S530) the tip
sits at ``v0 = (ax, az)`` from the shaft axis in the radial plane (``+X`` outward,
``+Z`` up; ``az`` ~ -L1). Tilting inward by ``phi`` (larger S) rotates that vector,
so the tip moves toward the orbit axis and up:

    tip(S) = R(phi) v0,  R(phi) = [[cos, sin], [-sin, cos]],  phi = (S - S0) * k

Keeping the tip on a fixed point needs the carriage to move by

    comp(S) = v0 - R(phi) v0            # (dX, dZ), ~ (+86.7, -35.9) at 45 deg

``comp`` comes from a centre calibration (``scripts/tilt_calibrate.py``): at each S
the operator jogs X and Z until the tilted tip is back on the reference point and
the carriage deltas are recorded. One sample fixes ``L`` and ``k`` (with ``ax = 0``);
three or more also fit ``ax``, the tip's radial offset from the shaft axis.

    python scripts/tilt_kinematics.py show [--cal tilt_calibration.json]
    python scripts/tilt_kinematics.py bench --ref-z -100 -o logs/tilt/bench.nc
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CAL = ROOT / "tilt_calibration.json"
S0 = 530
L1_MM = 122.56
DEG_PER_S_NOMINAL = 90.0 / 370.0  # 820 -> 1560 us = 90 deg at 2 us per S unit


@dataclass
class TiltModel:
    s0: float = S0
    deg_per_s: float = DEG_PER_S_NOMINAL
    ax: float = 0.0
    az: float = -L1_MM
    source: str = "nominal"
    samples: list = field(default_factory=list)  # [{"s", "dx", "dz"}]
    rms_mm: float | None = None

    # -- kinematics --------------------------------------------------------
    def phi(self, s: float) -> float:
        return math.radians((s - self.s0) * self.deg_per_s)

    def tip(self, s: float) -> tuple[float, float]:
        """Tip offset from the servo shaft axis at servo value ``s``."""
        p = self.phi(s)
        c, n = math.cos(p), math.sin(p)
        return (self.ax * c + self.az * n, -self.ax * n + self.az * c)

    def comp(self, s: float) -> tuple[float, float]:
        """Carriage (dX, dZ) that holds the tip where it was at ``s0``."""
        tx, tz = self.tip(s)
        return (self.ax - tx, self.az - tz)

    def axis_dir(self, s: float) -> tuple[float, float]:
        """Unit vector from the tip up the iron toward the shaft (X, Z)."""
        tx, tz = self.tip(s)
        length = math.hypot(tx, tz)
        return (-tx / length, -tz / length)

    @property
    def length_mm(self) -> float:
        """Servo axis of rotation -> hot tip."""
        return math.hypot(self.ax, self.az)

    @staticmethod
    def from_reading(dx: float, dz: float) -> tuple[float, float]:
        """Closed form from one reading (tip on the arm line, ax = 0).

        dX = L sin(phi), |dZ| = L (1 - cos(phi))  =>
        L = (dX^2 + dZ^2) / (2 |dZ|),  phi = 2 atan(|dZ| / dX).
        """
        if abs(dz) < 1e-9:
            raise ValueError("dZ = 0: no tilt in this reading")
        length = (dx * dx + dz * dz) / (2.0 * abs(dz))
        return length, math.degrees(2.0 * math.atan2(abs(dz), dx))

    def readings_table(self) -> list[dict]:
        """Per-reading length and true angle, from the closed form."""
        rows = []
        for q in self.samples:
            if "s" not in q:
                continue
            length, phi = self.from_reading(q["dx"], q["dz"])
            rows.append({"s": q["s"], "dx": q["dx"], "dz": q["dz"],
                         "length_mm": round(length, 3), "phi_deg": round(phi, 3),
                         "deg_per_s": round(phi / (q["s"] - self.s0), 5)})
        return rows

    @property
    def calibrated(self) -> bool:
        return self.source == "calibrated"

    # -- fitting -----------------------------------------------------------
    @classmethod
    def fit(cls, samples: list[dict], s0: float = S0) -> "TiltModel":
        if not samples:
            raise ValueError("no calibration samples")
        if len(samples) < 3:
            # ax = 0: dX = L sin(phi), dZ = -L (1 - cos(phi)) -> tan(phi/2) = -dZ/dX
            best = max(samples, key=lambda q: abs(q["s"] - s0))
            dx, dz = float(best["dx"]), float(best["dz"])
            phi = 2.0 * math.atan2(-dz, dx)
            if abs(math.sin(phi)) < 1e-6 or best["s"] == s0:
                raise ValueError("calibration sample is too close to vertical to fit")
            length = dx / math.sin(phi)
            model = cls(s0=s0, deg_per_s=math.degrees(phi) / (best["s"] - s0), ax=0.0,
                        az=-length, source="calibrated", samples=list(samples))
        else:
            import numpy as np
            from scipy.optimize import least_squares

            data = np.array([[q["s"], q["dx"], q["dz"]] for q in samples], dtype=float)

            def resid(p):
                m = cls(s0=s0, deg_per_s=p[0], ax=p[1], az=p[2])
                out = []
                for s, dx, dz in data:
                    cx, cz = m.comp(s)
                    out += [cx - dx, cz - dz]
                return out

            sol = least_squares(resid, [DEG_PER_S_NOMINAL, 0.0, -L1_MM])
            model = cls(s0=s0, deg_per_s=float(sol.x[0]), ax=float(sol.x[1]),
                        az=float(sol.x[2]), source="calibrated", samples=list(samples))
        errs = []
        for q in samples:
            cx, cz = model.comp(q["s"])
            errs.append((cx - q["dx"]) ** 2 + (cz - q["dz"]) ** 2)
        model.rms_mm = math.sqrt(sum(errs) / len(errs))
        return model

    # -- persistence -------------------------------------------------------
    def save(self, path: Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(asdict(self), indent=1) + "\n")

    @classmethod
    def load(cls, path: Path | None = None) -> "TiltModel":
        path = Path(path) if path else DEFAULT_CAL
        if not path.exists():
            return cls()
        return cls(**json.loads(path.read_text()))


def pivot_steps(model: TiltModel, s_from: int, s_to: int, step: int) -> list[int]:
    """Servo values from ``s_from`` to ``s_to`` inclusive, ``step`` S apart."""
    sign = 1 if s_to >= s_from else -1
    values = list(range(int(s_from), int(s_to), sign * abs(step)))
    values.append(int(s_to))
    return values[1:] if values and values[0] == s_from else values


def pivot_lines(model: TiltModel, x: float, z: float, s_from: int, s_to: int,
                step: int, seconds: float) -> list[tuple[str, float, float, int]]:
    """``(line, carriage_x, carriage_z, s)`` that pivot the tip about (x, z).

    The step order keeps the tip at or above the point, never below it. Tilting
    further (S rising) swings the tip up and inward, so the servo steps first and
    the carriage follows. Tilting back (S falling) swings the tip down, so the
    carriage moves first (lifting the tip) and the servo step then lowers it back
    onto the point. The per-step excursion is ~ L * step angle, upward only.
    """
    values = pivot_steps(model, s_from, s_to, step)
    dt = seconds / max(1, len(values))
    rising = s_to >= s_from
    out = []
    current = s_from
    for s in values:
        dx, dz = model.comp(s)
        cx, cz = x + dx, z + dz
        move = (f"G1 X{cx:.3f} Z{cz:.3f} F{60.0 / dt:.4f}", cx, cz, s if rising else current)
        servo = (f"M3 S{s}", cx, cz, s)
        out += [servo, move] if rising else [move, servo]
        current = s
    return out


def _bench(args) -> int:
    model = TiltModel.load(args.cal)
    lines = [
        "; tilt pivot bench test - COLD iron. Tip should stay on each reference point.",
        f"; model: {model.source}, {model.deg_per_s:.5f} deg/S, tip vector ({model.ax:.2f}, {model.az:.2f}) mm",
        "G21 G90 G93 G54", "G0 Z-10.000", f"M3 S{S0}", "G4 P0.400",
    ]
    floor = args.z_floor
    for px in args.points:
        dx, dz = model.comp(args.tilt_s)
        if not (args.x_range[0] <= px + dx <= args.x_range[1]) or args.ref_z + dz < floor:
            print(f"REFUSED point X{px}: tilted carriage X{px + dx:.1f} Z{args.ref_z + dz:.1f} "
                  f"outside X{args.x_range} / Z>={floor}", file=sys.stderr)
            return 2
        lines += [f"; ---- point X{px:.3f} Z{args.ref_z:.3f}: hover, touch, pivot x{args.cycles}",
                  f"G0 X{px:.3f}", f"G0 Z{args.ref_z + args.hover:.3f}", "G4 P1.000",
                  f"G1 Z{args.ref_z:.3f} F{60.0 / (args.hover / 2.0):.4f}", "G4 P2.000"]
        for _ in range(args.cycles):
            lines += [ln for ln, *_ in pivot_lines(model, px, args.ref_z, S0, args.tilt_s,
                                                   args.step, args.seconds)]
            lines.append(f"G4 P{args.dwell:.3f}")
            lines += [ln for ln, *_ in pivot_lines(model, px, args.ref_z, args.tilt_s, S0,
                                                   args.step, args.seconds)]
            lines.append("G4 P1.000")
        lines += [f"G1 Z{args.ref_z + args.hover:.3f} F{60.0 / (args.hover / 2.0):.4f}"]
    lines += ["G0 Z-10.000", "G94", "M2"]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n")
    print(f"wrote {out} ({len(lines)} lines); tilted carriage at S{args.tilt_s}: "
          f"dX {model.comp(args.tilt_s)[0]:+.2f}, dZ {model.comp(args.tilt_s)[1]:+.2f} mm")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    show = sub.add_parser("show", help="print the model and the S -> (dX, dZ) table")
    show.add_argument("--cal", default=None)
    bench = sub.add_parser("bench", help="cold pivot-in-place bench program")
    bench.add_argument("--cal", default=None)
    bench.add_argument("-o", "--out", required=True)
    bench.add_argument("--ref-z", type=float, required=True,
                       help="MPos Z where the vertical tip touches the reference mark")
    bench.add_argument("--points", type=float, nargs="+", default=[33.0],
                       help="carriage X of each reference point (vertical pose)")
    bench.add_argument("--tilt-s", type=int, default=700)
    bench.add_argument("--step", type=int, default=2)
    bench.add_argument("--seconds", type=float, default=4.0, help="each pivot direction")
    bench.add_argument("--dwell", type=float, default=2.0)
    bench.add_argument("--cycles", type=int, default=3)
    bench.add_argument("--hover", type=float, default=5.0)
    bench.add_argument("--z-floor", type=float, default=-151.5)
    bench.add_argument("--x-range", type=float, nargs=2, default=[0.0, 182.0])
    args = ap.parse_args(argv)
    if args.cmd == "show":
        m = TiltModel.load(args.cal)
        print(json.dumps({k: v for k, v in asdict(m).items() if k != "samples"}, indent=1))
        print(f"servo axis -> tip length: {m.length_mm:.3f} mm ({m.source})")
        for row in m.readings_table():
            print(f"  reading S{row['s']}: dX {row['dx']:+.3f} dZ {row['dz']:+.3f} -> "
                  f"L {row['length_mm']:.3f} mm, phi {row['phi_deg']:.2f} deg "
                  f"({row['deg_per_s']:.5f} deg/S)")
        for s in (530, 560, 600, 650, 700):
            dx, dz = m.comp(s)
            print(f"S{s}: phi {math.degrees(m.phi(s)):6.2f} deg  carriage dX {dx:+8.2f}  dZ {dz:+8.2f}")
        return 0
    return _bench(args)


if __name__ == "__main__":
    raise SystemExit(main())

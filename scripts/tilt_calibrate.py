"""Centre tilt calibration: record the X/Z carriage moves that hold the tip on a mark.

    .venv/bin/python scripts/tilt_calibrate.py --ref-z -100 --dry-run
    .venv/bin/python scripts/tilt_calibrate.py --ref-z -100 --s 600 650 700

Procedure (COLD iron, machine homed, G54 = 0):

1. Put a reference mark at the slab centre, raised so a tilted pose stays above the
   Z soft floor: the carriage drops ~31-36 mm at S700, so the mark must sit at
   ``Z_ref >= floor + 36 + hover`` (about -110 or higher with ``$132 = 151.5``).
   A wax offcut or block with a pen dot on the slab centre works.
2. The tool parks the vertical (S530) tip ``--hover`` above the mark; jog it until
   it just touches the dot, then type ``done``. That pose is the reference.
3. For each ``--s`` value it lifts, tilts, moves to the predicted compensated pose
   ``--hover`` above the mark (prediction refined after every sample), and you jog
   until the tilted tip is back on the dot. ``done`` records ``dx, dz``.
4. After the last sample the tip returns vertical over the mark for a repeatability
   check, the model is fitted (``scripts/tilt_kinematics.py``) and written to
   ``tilt_calibration.json`` (untracked, like ``machine_calibration.json``).

Jog commands: ``x+0.5``, ``z-1``, ``x-0.1 z+0.2`` (mm, incremental); ``done``;
``skip`` (this S); ``abort``. Ctrl-C sends feed-hold + soft reset (``!`` + 0x18).
"""

from __future__ import annotations

import argparse
import datetime as _dt
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tilt_kinematics import DEFAULT_CAL, S0, TiltModel  # noqa: E402

STATUS_RE = re.compile(r"MPos:([-\d.]+),([-\d.]+),([-\d.]+)")
G54_RE = re.compile(r"\[G54:([-\d.]+),([-\d.]+),([-\d.]+)\]")
JOG_RE = re.compile(r"^([xz])([+-]\d*\.?\d+)$")


class Machine:
    def __init__(self, port: str | None, dry: bool, x_range, z_floor: float) -> None:
        self.dry = dry
        self.x_range = x_range
        self.z_floor = z_floor
        self.pos = [33.0, 0.0, -10.0]
        self.ser = None
        if not dry:
            import serial

            self.ser = serial.Serial(port, 115200, timeout=0.25)
            time.sleep(0.4)
            self.ser.reset_input_buffer()

    def _read(self, timeout: float) -> tuple[str, list[str]]:
        deadline = time.monotonic() + timeout
        info: list[str] = []
        while time.monotonic() < deadline:
            raw = self.ser.readline()
            if not raw:
                continue
            line = raw.decode("ascii", "replace").strip()
            if not line:
                continue
            if line == "ok" or line.startswith(("error:", "ALARM:")):
                return line, info
            info.append(line)
        return "TIMEOUT", info

    def send(self, cmd: str, timeout: float = 60.0) -> list[str]:
        print(f"  > {cmd}")
        if self.dry:
            return []
        self.ser.write((cmd + "\n").encode("ascii"))
        self.ser.flush()
        term, info = self._read(timeout)
        if term != "ok":
            raise RuntimeError(f"{cmd!r} -> {term} {info}")
        return info

    def status(self) -> list[float]:
        if self.dry:
            return list(self.pos)
        for line in self.send("?", timeout=3.0):
            m = STATUS_RE.search(line)
            if m:
                self.pos = [float(v) for v in m.groups()]
                return list(self.pos)
        raise RuntimeError("no MPos in status report")

    def wait_idle(self) -> list[float]:
        if not self.dry:
            self.send("G4 P0.01")  # queued behind motion; M2-free idle wait
            for _ in range(600):
                info = self.send("?", timeout=3.0)
                if any("Idle" in line for line in info):
                    break
                time.sleep(0.1)
        return self.status()

    def check(self, x: float | None, z: float | None) -> None:
        if x is not None and not (self.x_range[0] <= x <= self.x_range[1]):
            raise ValueError(f"X{x:.3f} outside {self.x_range}")
        if z is not None and not (self.z_floor <= z <= -5.0):
            raise ValueError(f"Z{z:.3f} outside [{self.z_floor}, -5]")

    def rapid(self, x: float | None = None, z: float | None = None) -> None:
        self.check(x, z)
        words = (f" X{x:.3f}" if x is not None else "") + (f" Z{z:.3f}" if z is not None else "")
        self.send("G90 G94 G0" + words)
        if x is not None:
            self.pos[0] = x
        if z is not None:
            self.pos[2] = z
        self.wait_idle()

    def jog(self, dx: float, dz: float) -> None:
        self.check(self.pos[0] + dx, self.pos[2] + dz)
        self.send(f"$J=G91 X{dx:.3f} Z{dz:.3f} F300")
        self.pos[0] += dx
        self.pos[2] += dz
        p = self.wait_idle()
        print(f"    MPos X{p[0]:.3f} Z{p[2]:.3f}")

    def estop(self) -> None:
        if self.ser is not None:
            try:
                self.ser.write(b"!\x18")
                self.ser.flush()
            except Exception:
                pass


def _jog_until_done(m: Machine, prompt: str, scripted: list[str] | None) -> str:
    print(prompt)
    while True:
        raw = scripted.pop(0) if scripted else input("  jog> ").strip().lower()
        if raw in ("done", "skip", "abort"):
            return raw
        moves = {"x": 0.0, "z": 0.0}
        ok = True
        for tok in raw.split():
            hit = JOG_RE.match(tok)
            if not hit:
                print(f"    ? {tok!r}  (use x+0.5, z-1, done, skip, abort)")
                ok = False
                break
            moves[hit.group(1)] += float(hit.group(2))
        if ok and (moves["x"] or moves["z"]):
            if abs(moves["x"]) > 10 or abs(moves["z"]) > 10:
                print("    refusing a jog over 10 mm; split it")
                continue
            try:
                m.jog(moves["x"], moves["z"])
            except ValueError as error:
                print(f"    refused: {error}")


def run(args) -> int:
    m = Machine(args.port, args.dry_run, args.x_range, args.z_floor)
    scripted = ["done"] * 64 if args.dry_run else None
    model = TiltModel.load(args.cal) if Path(args.cal).exists() else TiltModel()
    s_max = max(args.s)
    need = args.ref_z + model.comp(s_max)[1] + args.hover
    if need < args.z_floor or args.ref_z + model.comp(s_max)[1] < args.z_floor:
        print(f"REFUSED: at S{s_max} the carriage would reach Z{args.ref_z + model.comp(s_max)[1]:.1f} "
              f"(floor {args.z_floor}); raise the reference mark above "
              f"Z{args.z_floor - model.comp(s_max)[1] + args.hover:.1f}", file=sys.stderr)
        return 2
    try:
        if not args.dry_run:
            print("Connected:", " | ".join(m.send("$I", timeout=3.0)))
            g54 = [G54_RE.search(line) for line in m.send("$#", timeout=3.0)]
            g54 = [g for g in g54 if g]
            if not g54 or any(abs(float(v)) > 1e-3 for v in g54[0].groups()):
                print("REFUSED: G54 is not 0,0,0 - run $# and fix the offset first", file=sys.stderr)
                return 2
            m.status()
            answer = input("Iron COLD, machine homed, reference mark placed at centre? [yes/no] ")
            if answer.strip().lower() != "yes":
                return 1
        m.send(f"M3 S{S0}")
        m.send("G4 P0.500")
        m.rapid(z=-10.0)
        m.rapid(x=args.ref_x)
        m.rapid(z=args.ref_z + args.hover)
        if _jog_until_done(m, f"Vertical S{S0}: jog the tip DOWN onto the mark, then 'done'.",
                           scripted) != "done":
            return 1
        x0, _, z0 = m.status()
        print(f"  reference: X{x0:.3f} Z{z0:.3f}")
        samples: list[dict] = []
        lift = args.hover + 5.0
        for s in args.s:
            dx_p, dz_p = model.comp(s)
            print(f"\n-- S{s}: predicted carriage dX {dx_p:+.2f} dZ {dz_p:+.2f} ({model.source})")
            m.rapid(z=z0 + lift)
            m.send(f"M3 S{s}")
            m.send("G4 P0.500")
            m.rapid(x=x0 + dx_p)
            m.rapid(z=z0 + dz_p + args.hover)
            verdict = _jog_until_done(m, f"Tilted S{s}: jog until the tip is back ON the mark.",
                                      scripted)
            if verdict == "abort":
                break
            if verdict == "done":
                x, _, z = m.status()
                if args.dry_run:
                    x, z = x0 + dx_p, z0 + dz_p
                samples.append({"s": s, "dx": round(x - x0, 3), "dz": round(z - z0, 3)})
                print(f"  recorded S{s}: dx {x - x0:+.3f} dz {z - z0:+.3f}")
                model = TiltModel.fit(samples)
            # exit the tilted pose: carriage up, back over the mark, then vertical
            m.rapid(z=max(m.pos[2], z0 + lift))
            m.rapid(x=x0)
            m.send(f"M3 S{S0}")
            m.send("G4 P0.500")
        m.rapid(z=z0 + args.hover)
        m.rapid(z=z0)
        if not args.dry_run:
            print("Repeatability: the vertical tip is back at the reference pose.")
            drift = input("  Is it on the mark? [yes / no + estimate mm] ").strip()
        else:
            drift = "dry-run"
        m.rapid(z=z0 + lift)
        if not samples:
            print("no samples recorded")
            return 1
        model = TiltModel.fit(samples)
        model.samples = samples + [{"reference": {"x": x0, "z": z0}, "repeatability": drift,
                                    "at": _dt.datetime.now().isoformat(timespec="seconds")}]
        out = Path(args.out)
        if args.dry_run:
            out = Path(args.out).with_suffix(".dryrun.json")
        model.save(out)
        print(f"\nwrote {out}: servo axis -> tip L = {model.length_mm:.3f} mm, "
              f"{model.deg_per_s:.5f} deg/S, tip vector ({model.ax:+.2f}, {model.az:+.2f}) mm, "
              f"fit rms {model.rms_mm:.3f} mm")
        for row in model.readings_table():
            print(f"  reading S{row['s']}: dX(r) {row['dx']:+.3f}  dZ {row['dz']:+.3f}  ->  "
                  f"L {row['length_mm']:.3f} mm, true tilt {row['phi_deg']:.2f} deg")
        for s in sorted({S0, *args.s}):
            dx, dz = model.comp(s)
            print(f"  S{s}: carriage dX {dx:+8.3f}  dZ {dz:+8.3f}")
        return 0
    except KeyboardInterrupt:
        print("\nCtrl-C -> E-STOP", file=sys.stderr)
        m.estop()
        return 130
    except (RuntimeError, ValueError) as error:
        print(f"\nSTOPPED: {error}", file=sys.stderr)
        m.estop()
        return 2


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--port", default="/dev/cu.usbmodemF0F5BD52BC702")
    ap.add_argument("--ref-x", type=float, default=33.0, help="carriage X over the mark (slab centre)")
    ap.add_argument("--ref-z", type=float, required=True,
                    help="approx MPos Z of the vertical tip on the mark (fine-jogged at the start)")
    ap.add_argument("--s", type=int, nargs="+", default=[600, 650, 700])
    ap.add_argument("--hover", type=float, default=5.0)
    ap.add_argument("--z-floor", type=float, default=-151.5)
    ap.add_argument("--x-range", type=float, nargs=2, default=[0.0, 182.0])
    ap.add_argument("--cal", default=str(DEFAULT_CAL), help="prior model for the first prediction")
    ap.add_argument("--out", default=str(DEFAULT_CAL))
    ap.add_argument("--dry-run", action="store_true", help="print the command plan, no serial")
    args = ap.parse_args(argv)
    if any(not (160 <= s <= 870) for s in args.s):
        raise SystemExit("S outside the 820..2240 us servo clamp (S160..S870)")
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())

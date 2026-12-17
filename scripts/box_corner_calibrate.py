"""Corner-to-corner box calibration at 90 deg (vertical S530) and 45 deg outward (S360).

Designed for a clamped/manual-index Theta drum: NEVER sends any Y commands.
For each corner (default 4 corners of the 140x140 mm wax block):
  1. Parks at Z-10, S530 and waits while you index & clamp the corner under the rail.
  2. Moves near the corner at vertical S530; you jog X/Z until the tip touches the corner.
  3. Lifts safely, tilts outward to S360 (configurable via --tilt-s), moves to the
     predicted compensated X/Z above the wax, and you jog X/Z onto the exact same corner.
  4. Records (X_90, Z_90), (X_45, Z_45), and per-corner (dX, dZ).

At the end, prints:
  - Box centering & flatness across corners (implied X_center from 140x140 mm geometry)
  - Mean & spread of outward-tilt (dX, dZ) across corners
  - Exact closed-form 3-parameter tilt fit (deg_per_s, ax, az) combining the measured
    outward S360 sample with an optional inward S700 reference (--inward-s / --inward-dx / --inward-dz).

Usage:
    .venv/bin/python scripts/box_corner_calibrate.py --dry-run
    .venv/bin/python scripts/box_corner_calibrate.py
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tilt_calibrate import G54_RE, JOG_RE, Machine  # noqa: E402
from tilt_kinematics import S0, TiltModel  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PRIOR = ROOT / "logs" / "tilt" / "model_obs_S700_z2.json"
DEFAULT_OUT = ROOT / "logs" / "tilt" / "box_corner_calibration.json"
DEFAULT_MODEL_OUT = ROOT / "logs" / "tilt" / "model_box_calibrated.json"


def solve_symmetric_pair(
    s_out: float,
    dx_out: float,
    dz_out: float,
    s_in: float,
    dx_in: float,
    dz_in: float,
    s0: float = S0,
) -> TiltModel:
    """Exact closed-form (deg_per_s, ax, az) from symmetric outward/inward readings.

    When |s_in - s0| == |s_out - s0| = ds, let phi = ds * deg_per_s > 0:
      dX_in  = ax*(1 - c) - az*s       dZ_in  = az*(1 - c) + ax*s
      dX_out = ax*(1 - c) + az*s       dZ_out = az*(1 - c) - ax*s
    Hence:
      dX_in - dX_out = -2 * az * s     dZ_in + dZ_out = 2 * az * (1 - c)
      => tan(phi / 2) = (1 - c) / s = -(dZ_in + dZ_out) / (dX_in - dX_out)
    """
    ds_in = s_in - s0
    ds_out = s0 - s_out
    if abs(ds_in - ds_out) > 1e-6 or ds_in <= 0:
        raise ValueError("symmetric solver requires s_in - s0 == s0 - s_out > 0")
    denom = dx_in - dx_out
    if abs(denom) < 1e-6:
        raise ValueError("dX_in - dX_out is too small to solve tilt angle")
    # Note: az < 0, s > 0 => dX_in - dX_out = -2*az*s > 0, and dZ_in + dZ_out = 2*az*(1-c) < 0
    tan_half = -(dz_in + dz_out) / denom
    if tan_half <= 0:
        raise ValueError(f"non-physical symmetric readings (tan(phi/2)={tan_half:.4f})")
    phi = 2.0 * math.atan(tan_half)
    c, s = math.cos(phi), math.sin(phi)
    az = -denom / (2.0 * s)
    ax_from_z = (dz_in - dz_out) / (2.0 * s)
    ax_from_x = (dx_in + dx_out) / (2.0 * (1.0 - c))
    # Weighted least-squares blend for ax (sin(phi) has ~3-4x higher leverage than 1-cos(phi))
    w_z = s * s
    w_x = (1.0 - c) ** 2
    ax = (w_z * ax_from_z + w_x * ax_from_x) / (w_z + w_x)
    deg_per_s = math.degrees(phi) / ds_in

    samples = [
        {"s": float(s_out), "dx": round(dx_out, 3), "dz": round(dz_out, 3)},
        {"s": float(s_in), "dx": round(dx_in, 3), "dz": round(dz_in, 3)},
    ]
    model = TiltModel(
        s0=s0,
        deg_per_s=deg_per_s,
        ax=ax,
        az=az,
        source=f"calibrated from box outward S{int(s_out)} + inward S{int(s_in)}",
        samples=samples,
    )
    errs = []
    for q in samples:
        cx, cz = model.comp(q["s"])
        errs.append((cx - q["dx"]) ** 2 + (cz - q["dz"]) ** 2)
    model.rms_mm = math.sqrt(sum(errs) / len(errs))
    return model


def _jog_until_done(m: Machine, prompt: str, scripted: list[str] | None) -> str:
    print(prompt)
    print("    commands: x+2 z-1 (mm, <=15mm each), pos, done, skip, abort")
    while True:
        raw = scripted.pop(0) if scripted else input("  jog> ").strip().lower()
        if raw in ("done", "skip", "abort"):
            return raw
        if raw in ("pos", "?"):
            p = m.status()
            print(f"    MPos X{p[0]:.3f} Y{p[1]:.3f} Z{p[2]:.3f}")
            continue
        moves = {"x": 0.0, "z": 0.0}
        ok = True
        for tok in raw.split():
            hit = JOG_RE.match(tok)
            if not hit:
                print(f"    ? {tok!r}  (use x+0.5, z-1, pos, done, skip, abort)")
                ok = False
                break
            moves[hit.group(1)] += float(hit.group(2))
        if ok and (moves["x"] or moves["z"]):
            if abs(moves["x"]) > 15.0 or abs(moves["z"]) > 15.0:
                print("    refusing a single jog over 15 mm; split it")
                continue
            try:
                m.jog(moves["x"], moves["z"])
            except ValueError as error:
                print(f"    refused: {error}")


def _safe_park(m: Machine, park_z: float) -> None:
    m.rapid(z=park_z)
    m.send(f"M3 S{S0}")
    m.send("G4 P0.500")


def run(args) -> int:
    m = Machine(args.port, args.dry_run, args.x_range, args.z_floor)
    scripted = ["done"] * 64 if args.dry_run else None
    prior_path = Path(args.cal) if args.cal else None
    model = TiltModel.load(prior_path) if (prior_path and prior_path.exists()) else TiltModel()

    dx_pred, dz_pred = model.comp(args.tilt_s)
    print(f"Prior model ({model.source}):")
    print(f"  S{args.tilt_s} predicted comp: dX {dx_pred:+.2f} mm, dZ {dz_pred:+.2f} mm")
    print("  NOTE: zero Y commands will be sent (drum stays clamped during every move).")

    try:
        if not args.dry_run:
            print("Connected:", " | ".join(m.send("$I", timeout=3.0)))
            g54 = [G54_RE.search(line) for line in m.send("$#", timeout=3.0)]
            g54 = [g for g in g54 if g]
            if not g54 or any(abs(float(v)) > 1e-3 for v in g54[0].groups()):
                print("REFUSED: G54 is not 0,0,0 - fix coordinate offset before calibrating", file=sys.stderr)
                return 2
            pos = m.status()
            print(f"Current MPos: X{pos[0]:.3f} Y{pos[1]:.3f} Z{pos[2]:.3f}")
            ans = input("Iron COLD, machine homed, Corner 1 aligned under rail & drum CLAMPED? [yes/no] ")
            if ans.strip().lower() != "yes":
                return 1

        _safe_park(m, args.park_z)

        corners: list[dict] = []
        last_x90 = args.corner_x
        last_z90 = args.z_top
        running_dx: list[float] = []
        running_dz: list[float] = []

        for idx in range(1, args.corners + 1):
            print(f"\n================ CORNER {idx}/{args.corners} ================")
            if idx > 1 and not args.dry_run:
                _safe_park(m, args.park_z)
                resp = input(
                    f"Unclamp drum, rotate Corner {idx} under rail, RE-CLAMP drum, "
                    "then press Enter (or type 'finish' / 'abort'): "
                ).strip().lower()
                if resp == "finish":
                    break
                if resp == "abort":
                    return 1

            # --- Pass 1: 90 deg vertical (S530) ---
            m.rapid(z=args.park_z)
            m.send(f"M3 S{S0}")
            m.send("G4 P0.400")
            m.rapid(x=last_x90)
            approach_z90 = min(args.park_z, last_z90 + args.hover)
            m.rapid(z=approach_z90)

            verdict = _jog_until_done(
                m,
                f"[Corner {idx} | 90 deg S{S0}] Jog tip onto exact corner, then 'done'.",
                scripted,
            )
            if verdict == "abort":
                break
            if verdict == "skip":
                continue
            x90, y90, z90 = m.status()
            if args.dry_run:
                x90, z90 = last_x90, last_z90
            last_x90, last_z90 = x90, z90
            print(f"  Recorded 90 deg (S{S0}): X{x90:.3f} Z{z90:.3f}")

            # --- Pass 2: 45 deg outward (S360) ---
            if running_dx:
                cur_dx = statistics.fmean(running_dx)
                cur_dz = statistics.fmean(running_dz)
                pred_src = f"running mean ({len(running_dx)} corner(s))"
            else:
                cur_dx, cur_dz = dx_pred, dz_pred
                pred_src = "prior model"

            target_x45 = max(args.x_range[0] + 1.0, min(args.x_range[1] - 1.0, x90 + cur_dx))
            # On Corner 1 (before S360 dZ is measured), hover safely at z90 + hover;
            # on Corners 2..4 use the measured running mean dZ + hover.
            safe_dz_approach = cur_dz if running_dz else 0.0
            target_z45_hover = max(args.z_floor + 2.0, min(args.park_z, z90 + safe_dz_approach + args.hover))
            clear_z = max(z90 + 25.0, -95.0)

            print(
                f"  Moving to 45 deg (S{args.tilt_s}) approach via {pred_src}: "
                f"X{target_x45:.2f}, hover Z{target_z45_hover:.2f} "
                f"(predicted dX {cur_dx:+.2f}, dZ {cur_dz:+.2f})"
            )
            m.rapid(z=min(args.park_z, clear_z))
            m.send(f"M3 S{args.tilt_s}")
            m.send("G4 P0.500")
            m.rapid(x=target_x45)
            m.rapid(z=target_z45_hover)

            verdict = _jog_until_done(
                m,
                f"[Corner {idx} | 45 deg S{args.tilt_s}] Jog tip onto the SAME Corner {idx}, then 'done'.",
                scripted,
            )
            if verdict == "abort":
                _safe_park(m, args.park_z)
                break
            entry = {
                "corner": idx,
                "y_mpos": round(y90, 3),
                "vertical_s": S0,
                "x_90": round(x90, 3),
                "z_90": round(z90, 3),
            }
            if verdict == "done":
                x45, _, z45 = m.status()
                if args.dry_run:
                    x45, z45 = x90 + cur_dx, z90 + cur_dz
                dx = x45 - x90
                dz = z45 - z90
                running_dx.append(dx)
                running_dz.append(dz)
                entry.update({
                    "tilt_s": args.tilt_s,
                    "x_45": round(x45, 3),
                    "z_45": round(z45, 3),
                    "dx": round(dx, 3),
                    "dz": round(dz, 3),
                })
                print(f"  Recorded 45 deg (S{args.tilt_s}): X{x45:.3f} Z{z45:.3f} -> dX {dx:+.3f}, dZ {dz:+.3f}")

            corners.append(entry)
            _safe_park(m, args.park_z)

        if not corners:
            print("No corners recorded.")
            return 1

        # --- Summarize box geometry & tilt kinematics ---
        xs90 = [c["x_90"] for c in corners]
        zs90 = [c["z_90"] for c in corners]
        box_half_diag = args.box_mm * math.sqrt(0.5)
        mean_x90 = statistics.fmean(xs90)
        mean_z90 = statistics.fmean(zs90)
        implied_x_center = mean_x90 - box_half_diag

        summary: dict = {
            "at": _dt.datetime.now().isoformat(timespec="seconds"),
            "box_mm": args.box_mm,
            "box_half_diag_mm": round(box_half_diag, 3),
            "vertical_s": S0,
            "tilt_s": args.tilt_s,
            "corners": corners,
            "box_90": {
                "count": len(corners),
                "mean_x90": round(mean_x90, 3),
                "spread_x90": round(max(xs90) - min(xs90), 3),
                "implied_x_center": round(implied_x_center, 3),
                "mean_z90": round(mean_z90, 3),
                "spread_z90": round(max(zs90) - min(zs90), 3),
            },
        }

        print("\n================ CALIBRATION SUMMARY ================")
        print(
            f"90 deg (S{S0}) across {len(corners)} corner(s): "
            f"mean X={mean_x90:.3f} mm (spread {max(xs90)-min(xs90):.3f}), "
            f"implied X_center={implied_x_center:.3f} mm (for {args.box_mm:.1f}mm box)"
        )
        print(f"  mean Z_top={mean_z90:.3f} mm (flatness spread {max(zs90)-min(zs90):.3f} mm)")

        tilted_pairs = [c for c in corners if "dx" in c]
        fitted_model: TiltModel | None = None
        if tilted_pairs:
            dxs = [c["dx"] for c in tilted_pairs]
            dzs = [c["dz"] for c in tilted_pairs]
            mean_dx = statistics.fmean(dxs)
            mean_dz = statistics.fmean(dzs)
            summary["tilt_outward"] = {
                "count": len(tilted_pairs),
                "s": args.tilt_s,
                "mean_dx": round(mean_dx, 3),
                "spread_dx": round(max(dxs) - min(dxs), 3),
                "mean_dz": round(mean_dz, 3),
                "spread_dz": round(max(dzs) - min(dzs), 3),
            }
            print(
                f"45 deg (S{args.tilt_s}) across {len(tilted_pairs)} corner(s): "
                f"mean dX={mean_dx:+.3f} mm (spread {max(dxs)-min(dxs):.3f}), "
                f"mean dZ={mean_dz:+.3f} mm (spread {max(dzs)-min(dzs):.3f})"
            )

            # Symmetric combined fit with inward S700 reference if available
            if args.inward_dx is not None and args.inward_dz is not None:
                try:
                    fitted_model = solve_symmetric_pair(
                        args.tilt_s, mean_dx, mean_dz,
                        args.inward_s, args.inward_dx, args.inward_dz,
                    )
                    summary["combined_tilt_model"] = {
                        "deg_per_s": round(fitted_model.deg_per_s, 6),
                        "phi_170s_deg": round(fitted_model.deg_per_s * 170.0, 3),
                        "ax_mm": round(fitted_model.ax, 3),
                        "az_mm": round(fitted_model.az, 3),
                        "length_mm": round(fitted_model.length_mm, 3),
                        "rms_mm": round(fitted_model.rms_mm or 0.0, 4),
                    }
                    print(
                        f"\nCombined symmetric fit (S{args.tilt_s} + S{args.inward_s}):\n"
                        f"  L = {fitted_model.length_mm:.2f} mm, tip vector ({fitted_model.ax:+.2f}, {fitted_model.az:+.2f}) mm\n"
                        f"  deg/S = {fitted_model.deg_per_s:.5f} (+/-170 S -> +/-{fitted_model.deg_per_s*170:.2f} deg), "
                        f"fit RMS = {fitted_model.rms_mm:.3f} mm"
                    )
                except ValueError as err:
                    print(f"  (skipped combined symmetric fit: {err})")

        out_path = Path(args.out)
        model_out = Path(args.model_out)
        if args.dry_run:
            out_path = out_path.with_suffix(".dryrun.json")
            model_out = model_out.with_suffix(".dryrun.json")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(summary, indent=2) + "\n")
        print(f"\nWrote corner report: {out_path}")
        if fitted_model is not None:
            fitted_model.save(model_out)
            print(f"Wrote fitted TiltModel: {model_out}")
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
    ap.add_argument("--corners", type=int, default=4, help="number of corners to calibrate (default 4)")
    ap.add_argument("--box-mm", type=float, default=140.0, help="square wax block side length (mm)")
    ap.add_argument("--corner-x", type=float, default=132.0, help="initial vertical S530 X over Corner 1")
    ap.add_argument("--z-top", type=float, default=-127.0, help="approx MPos Z of wax top at S530")
    ap.add_argument("--tilt-s", type=int, default=360, help="outward tilt servo value (default S360)")
    ap.add_argument("--hover", type=float, default=8.0, help="hover clearance above corner before jogging")
    ap.add_argument("--park-z", type=float, default=-10.0)
    ap.add_argument("--z-floor", type=float, default=-156.5, help="Z floor guard (EEPROM $132=157, plate -163)")
    ap.add_argument("--x-range", type=float, nargs=2, default=[0.0, 182.0])
    ap.add_argument("--cal", default=str(DEFAULT_PRIOR), help="prior TiltModel JSON for Corner 1 prediction")
    ap.add_argument("--inward-s", type=int, default=700, help="inward tilt S paired with --tilt-s for 3-param fit")
    ap.add_argument("--inward-dx", type=float, default=60.971, help="inward S700 observed dX (mm)")
    ap.add_argument("--inward-dz", type=float, default=-28.557, help="inward S700 observed dZ (mm)")
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--model-out", default=str(DEFAULT_MODEL_OUT))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    if not (160 <= args.tilt_s <= 870):
        raise SystemExit("tilt-s outside 820..2240 us clamp (S160..S870)")
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())

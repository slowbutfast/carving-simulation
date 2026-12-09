"""Convert a capture bundle into a normalised, face-up preset.

The same pipeline the upload endpoint runs, without a server, so a bundle that
was AirDropped rather than posted can be imported and the geometry can be
validated before any Swift exists.

Usage::

    .venv/bin/python scripts/scan_to_preset.py tests/fixtures/scan_bundle_golden.bin \\
        --out-dir presets/ --z-gain 1.2

Exit codes: ``0`` success, ``2`` a bundle or parameter error, ``3`` a quality
failure (also printed with its code and both numbers).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import scan_relief  # noqa: E402
from scan_bundle import BundleError  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Turn a face-scan capture bundle into a preset STL."
    )
    parser.add_argument("bundle", type=Path, help="the capture bundle (.bin)")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=ROOT / "presets",
        help="output directory (default: presets/)",
    )
    parser.add_argument(
        "--z-gain",
        type=float,
        default=1.0,
        help="scale face heights about the median, within 0.5-2.0 (default: 1.0)",
    )
    parser.add_argument("--pitch-mm", type=float, default=0.75)
    parser.add_argument("--base-thickness-mm", type=float, default=90.0)
    parser.add_argument("--taper-mm", type=float, default=8.0)
    parser.add_argument("--mask-margin-mm", type=float, default=6.0)
    parser.add_argument(
        "--name",
        default=None,
        help="override the derived scan_<timestamp>_<hash> preset stem",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        params = scan_relief.ReliefParams(
            pitch_mm=args.pitch_mm,
            z_gain=args.z_gain,
            base_thickness_mm=args.base_thickness_mm,
            taper_mm=args.taper_mm,
            mask_margin_mm=args.mask_margin_mm,
        )
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    try:
        payload = args.bundle.read_bytes()
    except OSError as error:
        print(f"error: cannot read {args.bundle}: {error}", file=sys.stderr)
        return 2

    try:
        scan_relief.read_bundle(payload)
    except BundleError as error:
        print(f"error: {error.code}: {error}", file=sys.stderr)
        return 2

    try:
        preset_id, metrics = scan_relief.write_scan_preset(
            payload, args.out_dir, params=params, name=args.name
        )
    except scan_relief.QualityError as error:
        print(
            f"error: {error.code}: measured {error.value:.6g}, "
            f"threshold {error.threshold:.6g}",
            file=sys.stderr,
        )
        return 3
    except (BundleError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    print(preset_id)
    print(
        "metrics: "
        f"coverage {metrics['coverage']:.4f}, "
        f"relief {metrics['relief_mm']:.3f} mm, "
        f"frames {metrics['frames']}, "
        f"faces {metrics['faces']}, "
        f"Hausdorff {metrics['hausdorff_max_mm']:.4f} mm"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

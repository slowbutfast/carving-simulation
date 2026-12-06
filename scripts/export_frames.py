"""Export a trajectory as float64 frames JSON for ``machine.postprocess``.

    python scripts/export_frames.py -o frames.json

The default target is ``demo_head_box``, the committed default demo: the placed
``presets/demo_head.stl`` on the 100 x 120 x 56 box stock, ``demo`` preset.

The server's ``/result`` payload stores ``t`` as float32, which is too coarse for
inverse-time (G93) feed. This script writes the frames the generator produced,
unchanged in Python ``float`` (IEEE double), with exactly the keys the
post-processor reads: ``t, r, theta, h, phi, z_s, is_rapid, stage``.

It is a script, so it may import the generator; nothing under ``machine/`` does.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import face_sculpt  # noqa: E402
import kinematics  # noqa: E402
import toolpath_sim  # noqa: E402
from tests import _fixtures  # noqa: E402

FRAME_KEYS = ("t", "r", "theta", "h", "phi", "z_s", "is_rapid", "stage")
DEFAULT_TARGET = "demo_head_box"
TARGETS = ("demo_head_box", "head_2", "base_head", "short_stock", "config")


def _build_target(target: str, config_path: str | None):
    if target == "config":
        if not config_path:
            raise SystemExit("--target config requires --config <path>")
        config = kinematics.load_config(config_path)
        return face_sculpt.load_base_head(config), config
    if target == "demo_head_box":
        # Built exactly as `tests/_phase_probe.py` builds it: the committed
        # default configuration, the placed face-up bust on the box stock.
        config = _fixtures.legacy_cylinder_config()
        placed = dict(config.get("target_mesh") or {})
        placed["path"] = "presets/demo_head.stl"
        config["target_mesh"] = placed
        config["stock"] = _fixtures.box_stock()
        config = kinematics.load_config(config)
        return face_sculpt.load_base_head(config), config
    if target == "base_head":
        config = _fixtures.legacy_cylinder_config()
        config["target_mesh"] = None
        config = kinematics.load_config(config)
        base = face_sculpt.load_base_head(config)
        mesh = face_sculpt.apply_facial_modifications(
            base, _fixtures.SLIDERS_DEMO, config
        ).mesh
        assert mesh is not None
        return mesh, config
    if target == "head_2":
        config = _fixtures.legacy_cylinder_config()
        return face_sculpt.load_base_head(config), config
    if target == "short_stock":
        config = _fixtures.short_stock_config()
        return _fixtures.short_stock_target(config, _fixtures.SLIDERS_DEMO), config
    raise SystemExit(f"unknown target {target!r}; choose from {TARGETS}")


def _export(frames):
    exported = []
    for frame in frames:
        exported.append(
            {
                "t": float(frame["t"]),
                "r": float(frame["r"]),
                "theta": float(frame["theta"]),
                "h": float(frame["h"]),
                "phi": float(frame["phi"]),
                "z_s": float(frame["z_s"]),
                "is_rapid": bool(frame.get("is_rapid", False)),
                "stage": str(frame.get("stage", "")),
            }
        )
    return exported


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--target", choices=TARGETS, default=DEFAULT_TARGET)
    parser.add_argument("--config", default=None)
    parser.add_argument("--preset", default="demo")
    parser.add_argument("-o", "--out", required=True)
    args = parser.parse_args(argv)

    mesh, config = _build_target(args.target, args.config)
    result = toolpath_sim.generate_synthetic_carve_path(
        mesh, config, preset=args.preset
    )
    frames = _export(result.frames)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(frames), encoding="utf-8")

    duration = frames[-1]["t"] if frames else 0.0
    rapid = sum(1 for frame in frames if frame["is_rapid"])
    print(
        f"export_frames: {args.target} ({args.preset}) -> {out}  "
        f"frames {len(frames)}  duration {duration:.3f} s  rapid {rapid}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

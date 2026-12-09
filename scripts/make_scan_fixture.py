"""Regenerate the golden capture bundle and its expected-fields document.

The bundle is synthetic: ``tests/_scan_synth.py`` renders it from the analytic
face-space height field with a pinned seed, a pinned capture time and float16
payloads. Nothing here needs a phone, and the output is byte-reproducible, so a
format change must update both the checked-in fixture and the spec together.

Usage::

    .venv/bin/python scripts/make_scan_fixture.py
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import scan_bundle  # noqa: E402
from tests import _scan_synth  # noqa: E402

FIXTURE_DIR = ROOT / "tests" / "fixtures"
GOLDEN_BIN = FIXTURE_DIR / "scan_bundle_golden.bin"
GOLDEN_JSON = FIXTURE_DIR / "scan_bundle_golden.json"


def build_bundle() -> bytes:
    """The golden bundle bytes (pinned options live in ``_scan_synth``)."""

    return _scan_synth.make_bundle(**_scan_synth.golden_options())


def describe(data: bytes) -> dict:
    """The expected parsed fields, read back through the real reader."""

    bundle = scan_bundle.read_bundle(data)
    vertices = np.asarray(bundle.vertices, dtype=np.float64) * 1000.0
    frames = []
    for index, frame in enumerate(bundle.frames):
        payload = frame.depth.astype(
            "<f2" if frame.dtype_code == _scan_synth.DTYPE_FLOAT16 else "<f4"
        )
        depth = np.asarray(frame.depth, dtype=np.float64)
        valid = np.isfinite(depth) & (depth >= 0.15) & (depth <= 1.0)
        frames.append(
            {
                "index": index,
                "width": int(frame.width),
                "height": int(frame.height),
                "dtype": int(frame.dtype_code),
                "ref_width": int(frame.ref_width),
                "ref_height": int(frame.ref_height),
                "intrinsics": np.asarray(frame.intrinsics).round(6).tolist(),
                "anchor": np.asarray(frame.anchor).round(6).tolist(),
                "camera": np.asarray(frame.camera).round(6).tolist(),
                "depth_sha256": hashlib.sha256(payload.tobytes()).hexdigest(),
                "observed_pixels": int(valid.sum()),
                "depth_min_m": round(
                    float(depth[valid].min()) if valid.any() else 0.0, 6
                ),
                "depth_max_m": round(
                    float(depth[valid].max()) if valid.any() else 0.0, 6
                ),
            }
        )
    return {
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
        "version": int(bundle.version),
        "reserved": int(bundle.reserved),
        "metadata": dict(bundle.meta),
        "vertex_count": int(len(vertices)),
        "vertex_bounds_mm": [
            [round(float(value), 6) for value in vertices.min(axis=0)],
            [round(float(value), 6) for value in vertices.max(axis=0)],
        ],
        "frames": frames,
    }


def main() -> int:
    data = build_bundle()
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)
    GOLDEN_BIN.write_bytes(data)
    GOLDEN_JSON.write_text(
        json.dumps(describe(data), indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"wrote {GOLDEN_BIN.relative_to(ROOT)} ({len(data)} bytes, "
        f"sha256 {hashlib.sha256(data).hexdigest()})"
    )
    print(f"wrote {GOLDEN_JSON.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

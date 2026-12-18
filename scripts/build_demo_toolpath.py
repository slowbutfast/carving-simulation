"""Build and compress a pre-baked static demo toolpath artifact.

Usage
-----
Generate the default ``demo_head`` artifact::

    .venv/bin/python scripts/build_demo_toolpath.py

Generate another bundled STL preset::

    .venv/bin/python scripts/build_demo_toolpath.py --mesh head_2.stl --label "Head 2"

Pack an existing studio simulation JSON payload (for example, one emitted by
``scripts/polar_patterns.py --sim static/toolpaths/bowl_sunburst.json``)::

    .venv/bin/python scripts/build_demo_toolpath.py \\
        --from-sim static/toolpaths/bowl_sunburst.json \\
        --id bowl_sunburst --label "Bowl Sunburst"

Each artifact is written atomically as deterministic gzip-9 UTF-8 JSON to
``static/demo/<id>_toolpath.bin`` and automatically discovered by
``server_support/static_demo.py`` on ``GET /api/health``.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server_support import static_demo  # noqa: E402

#: Keep every artifact comfortably under Vercel's 4.5 MB serverless payload cap
#: even after AWS Lambda's base64 binary response expansion (~4/3x).
MAX_COMPRESSED_BYTES = 3_000_000


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _validate_and_normalize_payload(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("toolpath payload must be a JSON object")
    if payload.get("status") not in (None, "ok"):
        raise ValueError(f"toolpath payload status is {payload.get('status')!r}, expected 'ok'")
    trajectory = payload.get("trajectory")
    if not isinstance(trajectory, dict) or int(trajectory.get("frame_count") or 0) <= 0:
        raise ValueError("toolpath payload must contain a positive trajectory.frame_count")
    fatal = [
        diag
        for diag in (payload.get("diagnostics") or [])
        if isinstance(diag, dict) and diag.get("severity") == "error"
    ]
    if fatal:
        codes = [str(diag.get("code") or "ERROR") for diag in fatal]
        raise ValueError(f"refusing to cache toolpath with fatal diagnostics: {codes}")

    normalized = dict(payload)
    normalized.setdefault("status", "ok")
    summary = dict(normalized.get("summary") or {})
    summary["cached"] = True
    summary["generation_ms"] = 0.0
    normalized["summary"] = summary
    return normalized


def _generate_from_preset(mesh: str, preset: str) -> dict[str, Any]:
    import server
    from server_support.models import SimulationRequest

    request = SimulationRequest(sliders={}, preset=preset, mesh_path=mesh)
    return server._run_sculpt_and_sim(request)


def _update_manifest(
    directory: Path,
    *,
    entry_id: str,
    label: str | None,
    is_default: bool,
) -> None:
    manifest_path = directory / static_demo.MANIFEST_NAME
    entries: list[dict[str, Any]] = []
    if manifest_path.is_file():
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("entries"), list):
            entries = [dict(item) for item in raw["entries"] if isinstance(item, dict)]

    existing = next((item for item in entries if item.get("id") == entry_id), None)
    if existing is None:
        existing = {"id": entry_id}
        entries.append(existing)
    if label is not None:
        existing["label"] = label
    if is_default:
        for item in entries:
            item["default"] = item.get("id") == entry_id

    data = (json.dumps({"entries": entries}, indent=2) + "\n").encode("utf-8")
    _atomic_write_bytes(manifest_path, data)


def build_artifact(
    *,
    mesh: str = "demo_head.stl",
    preset: str = "demo",
    from_sim: Path | None = None,
    entry_id: str | None = None,
    out: Path | None = None,
    label: str | None = None,
    is_default: bool = False,
    max_bytes: int = MAX_COMPRESSED_BYTES,
) -> tuple[Path, int, int, int]:
    """Generate or pack one cached demo toolpath and return ``(path, frames, raw_bytes, gz_bytes)``."""

    if from_sim is not None:
        payload = json.loads(Path(from_sim).read_text(encoding="utf-8"))
        resolved_id = entry_id or Path(from_sim).stem
    else:
        payload = _generate_from_preset(mesh, preset)
        resolved_id = entry_id or Path(mesh).stem

    normalized = _validate_and_normalize_payload(payload)
    raw = json.dumps(normalized, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    compressed = gzip.compress(raw, compresslevel=9, mtime=0)
    if len(compressed) > max_bytes:
        raise ValueError(
            f"compressed artifact is {len(compressed):,} bytes, exceeding cap {max_bytes:,} bytes"
        )

    target = out if out is not None else static_demo.artifact_path(preset_id=resolved_id)
    _atomic_write_bytes(target, compressed)
    if label is not None or is_default:
        _update_manifest(target.parent, entry_id=resolved_id, label=label, is_default=is_default)

    frames = int(normalized["trajectory"]["frame_count"])
    return target, frames, len(raw), len(compressed)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--mesh",
        default="demo_head.stl",
        help="Preset mesh file inside presets/ (default: demo_head.stl)",
    )
    parser.add_argument(
        "--preset",
        default="demo",
        choices=("demo", "standard"),
        help="Toolpath density preset when generating from --mesh (default: demo)",
    )
    parser.add_argument(
        "--from-sim",
        type=Path,
        default=None,
        help="Pack an existing studio simulation JSON instead of running generation",
    )
    parser.add_argument(
        "--id",
        dest="entry_id",
        default=None,
        help="Catalog id for the artifact (default: stem of --mesh or --from-sim)",
    )
    parser.add_argument(
        "--label",
        default=None,
        help="Optional display label written to static/demo/manifest.json",
    )
    parser.add_argument(
        "--default",
        dest="is_default",
        action="store_true",
        help="Mark this entry as the default demo in static/demo/manifest.json",
    )
    parser.add_argument(
        "-o",
        "--out",
        type=Path,
        default=None,
        help="Explicit output path (default: static/demo/<id>_toolpath.bin)",
    )
    args = parser.parse_args(argv)

    target, frames, raw_bytes, gz_bytes = build_artifact(
        mesh=args.mesh,
        preset=args.preset,
        from_sim=args.from_sim,
        entry_id=args.entry_id,
        out=args.out,
        label=args.label,
        is_default=args.is_default,
    )
    print(
        f"build_demo_toolpath: wrote {target} "
        f"({frames:,} frames, {raw_bytes / 1e6:.2f} MB raw -> {gz_bytes / 1e6:.2f} MB gzip)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

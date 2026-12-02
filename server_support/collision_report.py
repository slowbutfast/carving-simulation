"""The collision report payload and its atomic on-disk log."""

from __future__ import annotations

import copy
import json
import os
import tempfile
from pathlib import Path
from typing import Any

import toolpath_sim

from . import ROOT, SERVICE_NAME, VERSION

def _collision_log_target(config: dict[str, Any]) -> Path | None:
    configured = (config.get("logging") or {}).get("collision_log_path")
    if not configured:
        return None
    path = Path(str(configured))
    return path if path.is_absolute() else ROOT / path


def _collision_report(
    path: toolpath_sim.ToolpathResult, *, status: str, preset: str
) -> dict[str, Any]:
    """The collision report returned to the client and written to disk."""

    report: dict[str, Any] = {
        "status": status,
        "service": SERVICE_NAME,
        "version": VERSION,
        "preset": preset,
        "frames": len(path.frames),
        "diagnostics": [d.as_dict() for d in path.diagnostics],
    }
    report.update(copy.deepcopy(path.collision_log or {}))
    return report


def _write_collision_log(
    config: dict[str, Any], report: dict[str, Any]
) -> Path | None:
    """Write ``report`` atomically (temp file + ``os.replace``) and return it."""

    target = _collision_log_target(config)
    if target is None:
        return None
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(
        dir=str(target.parent), prefix=f".{target.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(report, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return target

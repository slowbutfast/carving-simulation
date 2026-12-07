"""The collision report payload and its atomic on-disk log."""

from __future__ import annotations

import copy
import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any

import toolpath_sim

from . import ROOT, SERVICE_NAME, VERSION

LOGGER = logging.getLogger(__name__)


def _collision_log_target(config: dict[str, Any]) -> Path | None:
    """Where the report goes; ``None`` when logging is off.

    A relative path resolves under the repository root, except on Vercel, where
    the deployed code (``/var/task``) is read-only and only the temp directory
    is writable.
    """

    configured = (config.get("logging") or {}).get("collision_log_path")
    if not configured:
        return None
    path = Path(str(configured))
    if path.is_absolute():
        return path
    if os.environ.get("VERCEL"):
        return Path(tempfile.gettempdir()) / path
    return ROOT / path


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
    # The on-disk copy is a debugging aid; the same report is returned to the
    # client. A read-only or full filesystem must not fail the generation.
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(
            dir=str(target.parent), prefix=f".{target.name}.", suffix=".tmp"
        )
    except OSError as exc:
        LOGGER.warning("collision log not written to %s: %s", target, exc)
        return None
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(report, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    except OSError as exc:
        Path(temporary).unlink(missing_ok=True)
        LOGGER.warning("collision log not written to %s: %s", target, exc)
        return None
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return target

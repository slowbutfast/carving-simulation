"""``POST /api/scans``: gate, auth, body caps, single-flight lock, error mapping.

The route in ``server.py`` is five lines; everything here runs before and around
the relief pipeline. The order is fixed by
``openspec/changes/add-face-scan-relief-pipeline/specs/scan-upload-endpoint/spec.md``:
flag (404), token configured (503), constant-time token check (401), declared
``Content-Length`` (413), lock (429), streamed body (413), empty body (422).
Nothing reads the body before the gate and the auth check have passed, so a
hosted deployment with the flag unset never buffers an upload.

``scan_relief`` (scipy + trimesh) and ``scripts._import_stl`` are imported inside
the worker function, never at module import time: a hosted bundle may not ship
``scripts/``, and the route must still start.

The token is never logged and never echoed: no message below includes either the
supplied or the configured header value.
"""

from __future__ import annotations

import hmac
import logging
import os
import threading
from pathlib import Path
from typing import Any

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from scan_bundle import MAX_BUNDLE_BYTES

from . import SERVICE_NAME, auto_carve

__all__ = ["CARVE_BUSY_RETRY_AFTER_S", "MAX_UPLOAD_BYTES", "handle", "is_configured"]

#: Kept equal to ``scan_bundle.MAX_BUNDLE_BYTES`` and ``server.MAX_UPLOAD_BYTES``.
MAX_UPLOAD_BYTES = MAX_BUNDLE_BYTES

#: One scan at a time, independent of ``server._GEN_SEMAPHORE``.
_SCAN_LOCK = threading.Lock()

#: ``Retry-After`` sent with the contention response, in seconds.
_RETRY_AFTER_S = "1"

#: ``Retry-After`` sent when an armed Auto-Carve studio is still busy, in seconds.
CARVE_BUSY_RETRY_AFTER_S = "5"

LOGGER = logging.getLogger(f"{SERVICE_NAME}.scan_upload")


def is_configured() -> bool:
    """True when scan uploads are enabled and a token is configured."""

    return (
        os.environ.get("CARVER_ALLOW_SCAN_UPLOAD") == "1"
        and bool(os.environ.get("CARVER_SCAN_TOKEN"))
    )


def _error(
    status_code: int,
    code: str,
    message: str,
    *,
    headers: dict[str, str] | None = None,
    **extra: Any,
) -> JSONResponse:
    return JSONResponse(
        {"code": code, "message": message, **extra},
        status_code=status_code,
        headers=headers,
    )


def _too_large() -> JSONResponse:
    return _error(
        413,
        "too_large",
        f"the capture bundle may not exceed {MAX_UPLOAD_BYTES} bytes",
    )


def _declared_length(request: Request) -> int | None:
    """``Content-Length`` as an int, or ``None`` when absent or unparseable."""

    raw = request.headers.get("content-length")
    if raw is None:
        return None
    try:
        return int(float(raw))
    except (TypeError, ValueError):
        # A malformed header is not trusted either way; the stream cap decides.
        return None


async def _read_body(request: Request) -> bytes | None:
    """Assemble the body, or return ``None`` as soon as it passes the cap."""

    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_UPLOAD_BYTES:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


def _label(preset_id: str) -> str:
    stem = preset_id.removeprefix("scan_").replace("_", " ").title()
    return f"Scan {stem}"


def _process(body: bytes, preset_dir: Path) -> dict[str, Any]:
    """Run the relief pipeline in a worker thread.

    ``BundleError`` and ``QualityError`` propagate to :func:`handle`, which maps
    them. ``write_scan_preset`` imports ``scripts._import_stl`` at call time.
    """

    from scan_relief import write_scan_preset

    preset_id, metrics = write_scan_preset(body, preset_dir)
    return {
        "id": preset_id,
        "slug": preset_id,
        "label": _label(preset_id),
        "path": f"/presets/{preset_id}.stl",
        "metrics": metrics,
    }


def _map_error(error: Exception) -> JSONResponse:
    """A 422 for a rejected capture; a 500 that names no secret otherwise."""

    from scan_bundle import BundleError
    from scan_relief import QualityError

    if isinstance(error, BundleError):
        return _error(422, error.code, str(error))
    if isinstance(error, QualityError):
        return _error(
            422,
            error.code,
            str(error),
            value=error.value,
            threshold=error.threshold,
        )
    # ``exception()`` logs the traceback and the fixed message only, never the
    # request headers, so neither token can reach the log.
    LOGGER.exception("scan processing failed")
    return _error(
        500,
        "internal_error",
        "the scan could not be processed; see the server log",
    )


async def handle(request: Request, preset_dir: str | Path) -> JSONResponse:
    """Gate, authenticate, cap, lock, stream, process and map one upload."""

    if os.environ.get("CARVER_ALLOW_SCAN_UPLOAD") != "1":
        return _error(404, "disabled", "scan upload is disabled")

    configured = os.environ.get("CARVER_SCAN_TOKEN") or ""
    if not configured:
        return _error(
            503,
            "token_not_configured",
            "CARVER_SCAN_TOKEN is not set; the upload route refuses to run open",
        )

    supplied = request.headers.get("x-scan-token") or ""
    if not hmac.compare_digest(
        supplied.encode("utf-8"), configured.encode("utf-8")
    ):
        return _error(401, "unauthorized", "X-Scan-Token is missing or wrong")

    declared = _declared_length(request)
    if declared is not None and declared > MAX_UPLOAD_BYTES:
        return _too_large()

    busy, phase = auto_carve.is_busy()
    if busy:
        return _error(
            429,
            "carve_in_progress",
            "a carve is already in progress in the studio; wait for it to finish before sending another scan",
            headers={"Retry-After": CARVE_BUSY_RETRY_AFTER_S},
            phase=phase,
        )

    if not _SCAN_LOCK.acquire(blocking=False):
        return _error(
            429,
            "busy",
            "a scan is already running; try again in a moment",
            headers={"Retry-After": _RETRY_AFTER_S},
        )
    try:
        body = await _read_body(request)
        if body is None:
            return _too_large()
        if not body:
            return _error(422, "empty_body", "the request body is empty")
        try:
            payload = await run_in_threadpool(_process, body, Path(preset_dir))
        except Exception as error:  # noqa: BLE001 - mapped to a response below
            return _map_error(error)
        auto_carve.record_scan(payload)
        return JSONResponse(payload, status_code=201)
    finally:
        _SCAN_LOCK.release()

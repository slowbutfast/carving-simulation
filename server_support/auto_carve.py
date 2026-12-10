"""In-memory Autonomous Scan-to-Carve session leases and latest-scan cursor.

Kept isolated (stdlib only) so ``tests/test_module_structure.py`` can import it
under ``python -I``. One FastAPI process (``--workers 1``) owns this state:

* ``record_scan`` bumps a monotonic ``seq`` when ``POST /api/scans`` creates a
  new preset. If at least one armed browser studio is currently listening, it
  also sets a short ``pending_pickup`` reservation (``PICKUP_TTL_S``) so a
  second phone upload arriving before the studio's next poll is rejected.
* ``update_session`` records a studio tab's heartbeat (``listening``,
  ``generating``, ``carving``, or ``off``) under a self-healing lease
  (``LEASE_TTL_S``). A crashed or closed tab expires automatically instead of
  deadlocking future phone uploads.
* ``is_busy`` reports whether an autonomous carve is currently in progress
  (``pending_pickup``, ``generating``, or ``carving``). When Auto-Carve is OFF
  in all browsers, ``is_busy`` returns ``(False, None)`` so manual uploads stay
  unaffected.
"""

from __future__ import annotations

import threading
import time
from typing import Any

__all__ = [
    "LEASE_TTL_S",
    "PICKUP_TTL_S",
    "VALID_STATES",
    "is_busy",
    "latest_scan",
    "record_scan",
    "reset",
    "update_session",
]

#: Armed browser sessions expire if not heartbeated within this window.
LEASE_TTL_S = 10.0

#: Handoff window after a 201 scan while an armed studio is waiting to pick it up.
PICKUP_TTL_S = 15.0

VALID_STATES = ("off", "listening", "generating", "carving")
_BUSY_STATES = ("generating", "carving")

_LOCK = threading.Lock()
_SEQ = 0
_LATEST_SCAN: dict[str, Any] | None = None
_SESSIONS: dict[str, dict[str, Any]] = {}
_PENDING_PICKUP: dict[str, Any] | None = None


def _monotonic() -> float:
    """Clock seam for TTL tests."""

    return time.monotonic()


def _prune_locked(now: float) -> None:
    """Drop expired browser leases and an expired pickup reservation."""

    global _PENDING_PICKUP
    for client_id, record in list(_SESSIONS.items()):
        if now - float(record["updated_at"]) > LEASE_TTL_S:
            del _SESSIONS[client_id]
    if _PENDING_PICKUP is not None and now >= float(_PENDING_PICKUP["expires_at"]):
        _PENDING_PICKUP = None
    if not _SESSIONS:
        _PENDING_PICKUP = None


def _busy_locked() -> tuple[bool, str | None]:
    if _PENDING_PICKUP is not None:
        return True, "pending_pickup"
    for record in _SESSIONS.values():
        state = str(record["state"])
        if state in _BUSY_STATES:
            return True, state
    return False, None


def latest_scan() -> dict[str, Any] | None:
    """Return a copy of the most recently uploaded scan metadata, or ``None``."""

    with _LOCK:
        return dict(_LATEST_SCAN) if _LATEST_SCAN is not None else None


def is_busy() -> tuple[bool, str | None]:
    """Return ``(True, phase)`` while an autonomous carve owns the studio."""

    with _LOCK:
        _prune_locked(_monotonic())
        return _busy_locked()


def record_scan(payload: dict[str, Any]) -> dict[str, Any]:
    """Advance the scan cursor and reserve pickup if an armed studio is listening."""

    global _SEQ, _LATEST_SCAN, _PENDING_PICKUP
    with _LOCK:
        now = _monotonic()
        _prune_locked(now)
        _SEQ += 1
        scan_id = str(payload.get("id") or "")
        record = {
            "seq": _SEQ,
            "id": scan_id,
            "slug": str(payload.get("slug") or scan_id),
            "label": str(payload.get("label") or scan_id),
            "path": str(payload.get("path") or ""),
            "received_at": round(time.time(), 3),
        }
        _LATEST_SCAN = record
        if _SESSIONS:
            _PENDING_PICKUP = {
                "scan_id": scan_id,
                "expires_at": now + PICKUP_TTL_S,
            }
        return dict(record)


def update_session(
    client_id: str,
    state: str,
    scan_id: str | None = None,
) -> dict[str, Any]:
    """Record a browser tab's Auto-Carve state and return the current cursor."""

    global _PENDING_PICKUP
    if state not in VALID_STATES:
        raise ValueError(f"invalid auto-carve state: {state!r}")
    with _LOCK:
        now = _monotonic()
        _prune_locked(now)
        if state == "off":
            _SESSIONS.pop(client_id, None)
            if not _SESSIONS:
                _PENDING_PICKUP = None
        else:
            _SESSIONS[client_id] = {
                "state": state,
                "scan_id": scan_id,
                "updated_at": now,
            }
            if state in _BUSY_STATES:
                _PENDING_PICKUP = None
            elif (
                _PENDING_PICKUP is not None
                and scan_id is not None
                and _PENDING_PICKUP.get("scan_id") == scan_id
            ):
                _PENDING_PICKUP = None
        busy, reason = _busy_locked()
        latest = dict(_LATEST_SCAN) if _LATEST_SCAN is not None else None
        return {
            "status": "ok",
            "busy": busy,
            "busy_reason": reason,
            "latest_scan": latest,
        }


def reset() -> None:
    """Clear all in-memory state (for test isolation)."""

    global _SEQ, _LATEST_SCAN, _PENDING_PICKUP
    with _LOCK:
        _SEQ = 0
        _LATEST_SCAN = None
        _SESSIONS.clear()
        _PENDING_PICKUP = None

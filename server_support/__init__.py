"""Pure helpers for ``server.py``: request models, payload encoding, collision log.

``ROOT``, ``SERVICE_NAME`` and ``VERSION`` live here because both ``server.py``
and ``collision_report.py`` need them and this package is the lower layer.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVICE_NAME = "carver-sim"
VERSION = "0.1.0"

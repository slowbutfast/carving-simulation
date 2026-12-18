"""Static demo mode and preloaded toolpath catalog for hosted deployments.

When ``VERCEL`` is set (or ``CARVER_STATIC_DEMO=1``), dynamic toolpath
generation is disabled and the studio loads pre-baked toolpath payloads from
``static/demo/*_toolpath.bin``. Setting ``CARVER_STATIC_DEMO=0`` disables
static demo mode even if ``VERCEL`` is set.

Adding more preloaded patterns (e.g. face presets or ``scripts/polar_patterns.py``
outputs) only requires writing ``static/demo/<id>_toolpath.bin`` (and optional
label/order metadata in ``static/demo/manifest.json``) via
``scripts/build_demo_toolpath.py``; no server or client code changes are needed.

Kept isolated (stdlib + ``fastapi.HTTPException`` only) so
``tests/test_module_structure.py`` imports it cleanly under ``python -I``.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from . import ROOT

DEMO_DIR_NAME = "demo"
ARTIFACT_SUFFIX = "_toolpath.bin"
MANIFEST_NAME = "manifest.json"
DEFAULT_DEMO_PRESET_ID = "demo_head"
ARTIFACT_URL = f"/{DEMO_DIR_NAME}/{DEFAULT_DEMO_PRESET_ID}{ARTIFACT_SUFFIX}"
DEFAULT_LABELS: dict[str, str] = {
    "demo_head": "Demo Head (face-up)",
}

__all__ = [
    "ARTIFACT_SUFFIX",
    "ARTIFACT_URL",
    "DEFAULT_DEMO_PRESET_ID",
    "DEFAULT_LABELS",
    "DEMO_DIR_NAME",
    "MANIFEST_NAME",
    "artifact_path",
    "artifact_url",
    "demo_dir",
    "is_enabled",
    "list_toolpaths",
    "reject_if_enabled",
]


def is_enabled() -> bool:
    """True on Vercel or when ``CARVER_STATIC_DEMO=1``; False when ``=0`` or locally."""

    explicit = os.environ.get("CARVER_STATIC_DEMO")
    if explicit is not None and explicit != "":
        return explicit == "1"
    return bool(os.environ.get("VERCEL"))


def demo_dir(static_dir: Path | None = None) -> Path:
    """Directory holding pre-baked ``*_toolpath.bin`` demo artifacts."""

    base = static_dir if static_dir is not None else (ROOT / "static")
    return base / DEMO_DIR_NAME


def artifact_path(
    static_dir: Path | None = None,
    preset_id: str = DEFAULT_DEMO_PRESET_ID,
) -> Path:
    """Filesystem path to one pre-baked gzipped toolpath artifact."""

    return demo_dir(static_dir) / f"{preset_id}{ARTIFACT_SUFFIX}"


def _read_manifest(directory: Path) -> list[dict[str, Any]]:
    manifest = directory / MANIFEST_NAME
    if not manifest.is_file():
        return []
    try:
        raw = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if isinstance(raw, dict) and isinstance(raw.get("entries"), list):
        return [item for item in raw["entries"] if isinstance(item, dict)]
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    return []


def _default_label(slug: str) -> str:
    if slug in DEFAULT_LABELS:
        return DEFAULT_LABELS[slug]
    return slug.replace("_", " ").title()


def list_toolpaths(static_dir: Path | None = None) -> list[dict[str, Any]]:
    """Discover pre-baked toolpath artifacts in ``static/demo/``.

    Manifest entries (when present in ``static/demo/manifest.json``) determine
    display labels and ordering; any additional ``*_toolpath.bin`` files in the
    directory are appended alphabetically. Exactly one entry is marked
    ``default: True`` when the catalog is non-empty.
    """

    directory = demo_dir(static_dir)
    if not directory.is_dir():
        return []

    files_by_id: dict[str, Path] = {}
    for path in sorted(directory.glob(f"*{ARTIFACT_SUFFIX}")):
        if not path.is_file():
            continue
        slug = path.name[: -len(ARTIFACT_SUFFIX)]
        if slug:
            files_by_id[slug] = path
    if not files_by_id:
        return []

    ordered_ids: list[str] = []
    meta_by_id: dict[str, dict[str, Any]] = {}
    for item in _read_manifest(directory):
        slug = str(item.get("id") or "").strip()
        if slug in files_by_id and slug not in meta_by_id:
            ordered_ids.append(slug)
            meta_by_id[slug] = item

    for slug in sorted(files_by_id):
        if slug not in meta_by_id:
            ordered_ids.append(slug)

    default_id = next(
        (slug for slug in ordered_ids if bool(meta_by_id.get(slug, {}).get("default"))),
        None,
    )
    if default_id is None:
        default_id = (
            DEFAULT_DEMO_PRESET_ID
            if DEFAULT_DEMO_PRESET_ID in files_by_id
            else ordered_ids[0]
        )

    entries: list[dict[str, Any]] = []
    for slug in ordered_ids:
        meta = meta_by_id.get(slug, {})
        raw_label = meta.get("label")
        label = (
            raw_label.strip()
            if isinstance(raw_label, str) and raw_label.strip()
            else _default_label(slug)
        )
        entries.append(
            {
                "id": slug,
                "slug": slug,
                "label": label,
                "url": f"/{DEMO_DIR_NAME}/{files_by_id[slug].name}",
                "default": slug == default_id,
                "category": "preset",
                "mutable": False,
            }
        )
    return entries


def artifact_url(
    static_dir: Path | None = None,
    preset_id: str | None = None,
) -> str | None:
    """Public URL for ``preset_id`` (or the default pre-baked demo toolpath)."""

    entries = list_toolpaths(static_dir)
    if not entries:
        return None
    if preset_id is not None:
        for entry in entries:
            if entry["id"] == preset_id:
                return str(entry["url"])
        return None
    default_entry = next((entry for entry in entries if entry["default"]), entries[0])
    return str(default_entry["url"])


def reject_if_enabled() -> None:
    """Raise HTTP 403 when dynamic toolpath generation is disabled."""

    if not is_enabled():
        return
    raise HTTPException(
        status_code=403,
        detail={
            "status": "error",
            "diagnostics": [
                {
                    "code": "STATIC_DEMO_ONLY",
                    "severity": "error",
                    "message": (
                        "Dynamic toolpath generation is disabled in the hosted demo; "
                        f"load a pre-computed toolpath from /{DEMO_DIR_NAME}/ instead."
                    ),
                    "count": 1,
                }
            ],
            "collision_log": None,
        },
    )

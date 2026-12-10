"""Model library management: classification, listing, import, rename, and delete.

Separates committed bundled presets (``category="preset"``, read-only) from
user-owned face scans (``scan_*``, ``category="scan"``) and web-imported models
(``import_*``, ``category="imported"``). All files remain under ``presets/`` so
existing ``/presets/*.stl`` serving, ``_resolve_preset_mesh``, and the 3D Model
Viewer stay 100% compatible without path changes.

Kept isolated (stdlib at import time; ``trimesh`` / ``mesh_formats`` imported
lazily inside ``import_uploaded_mesh``) so ``tests/test_module_structure.py``
imports it cleanly under ``python -I``.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Collection, Mapping

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import SERVICE_NAME

__all__ = [
    "ACCEPTED_EXTENSIONS",
    "ModelLibraryError",
    "category_of",
    "delete_model",
    "handle_delete",
    "handle_rename",
    "handle_upload",
    "import_uploaded_mesh",
    "is_mutable",
    "is_writable",
    "list_models",
    "rename_model",
]

ACCEPTED_EXTENSIONS = frozenset({".stl", ".obj", ".3mf"})
_SAFE_SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_NON_SLUG_CHARS = re.compile(r"[^a-z0-9]+")

LOGGER = logging.getLogger(f"{SERVICE_NAME}.model_library")


class ModelLibraryError(Exception):
    """Structured HTTP error raised by model library operations."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = int(status_code)
        self.code = code
        self.message = message

    def as_response(self) -> JSONResponse:
        return JSONResponse(
            {"code": self.code, "message": self.message},
            status_code=self.status_code,
        )


def is_writable() -> bool:
    """True on local workstations; False on Vercel or ``CARVER_READ_ONLY=1``."""

    if os.environ.get("VERCEL"):
        return False
    if os.environ.get("CARVER_READ_ONLY") == "1":
        return False
    return True


def category_of(slug: str) -> str:
    """Classify a model stem into ``'scan'``, ``'imported'``, or ``'preset'``."""

    if slug.startswith("scan_"):
        return "scan"
    if slug.startswith("import_"):
        return "imported"
    return "preset"


def is_mutable(slug: str, hidden_presets: Collection[str] = ()) -> bool:
    """Only user-owned face scans and imported models can be renamed or deleted."""

    return category_of(slug) in ("scan", "imported") and slug not in hidden_presets


def _default_label(slug: str, preset_labels: Mapping[str, str]) -> str:
    if slug in preset_labels:
        return preset_labels[slug]
    if slug.startswith("scan_"):
        stem = slug.removeprefix("scan_").replace("_", " ").title()
        return f"Scan {stem}"
    if slug.startswith("import_"):
        stem = slug.removeprefix("import_").replace("_", " ").title()
        return stem
    return slug.replace("_", " ").title()


def _read_sidecar(stl_path: Path) -> dict[str, Any]:
    sidecar = stl_path.with_suffix(".json")
    if not sidecar.is_file():
        return {}
    try:
        data = json.loads(sidecar.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _iso_from_mtime(path: Path) -> str:
    try:
        ts = path.stat().st_mtime
    except OSError:
        ts = 0.0
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat().replace("+00:00", "Z")


def _entry_for(
    stl_path: Path,
    *,
    default_slug: str | None,
    preset_labels: Mapping[str, str],
    hidden_presets: Collection[str],
) -> dict[str, Any]:
    slug = stl_path.stem
    category = category_of(slug)
    sidecar = _read_sidecar(stl_path)
    raw_name = sidecar.get("display_name")
    label = (
        raw_name.strip()
        if isinstance(raw_name, str) and raw_name.strip()
        else _default_label(slug, preset_labels)
    )
    created_at = sidecar.get("created_at")
    if not isinstance(created_at, str) or not created_at.strip():
        created_at = _iso_from_mtime(stl_path)
    return {
        "id": slug,
        "slug": slug,
        "label": label,
        "path": f"/presets/{stl_path.name}",
        "default": slug == default_slug,
        "category": category,
        "mutable": is_mutable(slug, hidden_presets),
        "created_at": created_at,
    }


def list_models(
    presets_dir: Path,
    *,
    default_slug: str | None,
    preset_labels: Mapping[str, str],
    hidden_presets: Collection[str],
) -> list[dict[str, Any]]:
    """List bundled presets (A-Z), then face scans (newest first), then imports."""

    bundled: list[dict[str, Any]] = []
    scans: list[dict[str, Any]] = []
    imported: list[dict[str, Any]] = []
    if presets_dir.exists():
        for path in sorted(p for p in presets_dir.glob("*.stl") if p.stem not in hidden_presets):
            entry = _entry_for(
                path,
                default_slug=default_slug,
                preset_labels=preset_labels,
                hidden_presets=hidden_presets,
            )
            cat = entry["category"]
            if cat == "scan":
                scans.append(entry)
            elif cat == "imported":
                imported.append(entry)
            else:
                bundled.append(entry)

    scans.sort(key=lambda item: (item["created_at"], item["id"]), reverse=True)
    imported.sort(key=lambda item: (item["created_at"], item["id"]), reverse=True)
    entries = bundled + scans + imported
    if not entries:
        entries.append(
            {
                "id": "demo_head",
                "slug": "demo_head",
                "label": preset_labels.get("demo_head", "Demo Head (face-up)"),
                "path": "/presets/demo_head.stl",
                "default": default_slug == "demo_head",
                "category": "preset",
                "mutable": False,
                "created_at": "",
            }
        )
    return entries


def _validate_target(
    model_id: str,
    presets_dir: Path,
    hidden_presets: Collection[str],
) -> Path:
    if not is_writable():
        raise ModelLibraryError(403, "read_only", "model management is disabled in read-only mode")
    if not _SAFE_SLUG.match(model_id):
        raise ModelLibraryError(422, "invalid_model_id", f"invalid model id {model_id!r}")
    root = presets_dir.resolve()
    stl_path = (root / f"{model_id}.stl").resolve()
    if not stl_path.is_relative_to(root) or stl_path.parent != root:
        raise ModelLibraryError(422, "invalid_model_id", f"invalid model id {model_id!r}")
    if not is_mutable(model_id, hidden_presets):
        raise ModelLibraryError(
            403,
            "immutable_preset",
            f"bundled preset {model_id!r} cannot be modified or deleted",
        )
    if not stl_path.is_file():
        raise ModelLibraryError(404, "not_found", f"model {model_id!r} does not exist")
    return stl_path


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


def rename_model(
    model_id: str,
    label: str,
    presets_dir: Path,
    *,
    default_slug: str | None = None,
    preset_labels: Mapping[str, str] = (),
    hidden_presets: Collection[str] = (),
) -> dict[str, Any]:
    """Update ``display_name`` in ``<model_id>.json`` without renaming the STL."""

    stl_path = _validate_target(model_id, presets_dir, hidden_presets)
    cleaned = label.strip()
    if not cleaned:
        raise ModelLibraryError(422, "invalid_label", "label must not be empty")
    if len(cleaned) > 80:
        raise ModelLibraryError(422, "invalid_label", "label may not exceed 80 characters")

    sidecar = _read_sidecar(stl_path)
    sidecar["display_name"] = cleaned
    sidecar.setdefault("category", category_of(model_id))
    sidecar.setdefault("created_at", _iso_from_mtime(stl_path))
    _atomic_write_bytes(
        stl_path.with_suffix(".json"),
        (json.dumps(sidecar, indent=2, sort_keys=True) + "\n").encode("utf-8"),
    )
    return _entry_for(
        stl_path,
        default_slug=default_slug,
        preset_labels=dict(preset_labels),
        hidden_presets=hidden_presets,
    )


def delete_model(
    model_id: str,
    presets_dir: Path,
    *,
    hidden_presets: Collection[str] = (),
) -> dict[str, Any]:
    """Delete a mutable user model (``scan_*`` or ``import_*``) and its sidecars."""

    stl_path = _validate_target(model_id, presets_dir, hidden_presets)
    stl_path.unlink()
    stl_path.with_suffix(".json").unlink(missing_ok=True)
    (stl_path.parent / f"{model_id}.source.json").unlink(missing_ok=True)
    return {"deleted": model_id}


def _load_mesh(raw_bytes: bytes, ext: str):
    import trimesh

    if ext == ".3mf":
        import mesh_formats

        return mesh_formats.load_3mf(io.BytesIO(raw_bytes))
    loaded = trimesh.load(io.BytesIO(raw_bytes), file_type=ext.lstrip("."), force="mesh")
    if isinstance(loaded, trimesh.Scene):
        geoms = [g for g in loaded.geometry.values() if isinstance(g, trimesh.Trimesh)]
        if not geoms:
            raise ModelLibraryError(422, "empty_mesh", "the uploaded file contains no triangle mesh")
        return trimesh.util.concatenate(geoms)
    if not isinstance(loaded, trimesh.Trimesh):
        raise ModelLibraryError(422, "invalid_mesh", "the uploaded file could not be read as a mesh")
    return loaded


def import_uploaded_mesh(
    filename: str,
    raw_bytes: bytes,
    presets_dir: Path,
    *,
    max_bytes: int,
    default_slug: str | None = None,
    preset_labels: Mapping[str, str] = (),
    hidden_presets: Collection[str] = (),
    now: datetime | None = None,
) -> dict[str, Any]:
    """Validate, normalise, and persist a user-uploaded STL/OBJ/3MF as ``import_*``."""

    if not is_writable():
        raise ModelLibraryError(403, "read_only", "model import is disabled in read-only mode")
    if not raw_bytes:
        raise ModelLibraryError(422, "empty_body", "the uploaded file is empty")
    if len(raw_bytes) > max_bytes:
        raise ModelLibraryError(413, "too_large", f"upload exceeds {max_bytes} bytes")

    base_name = Path(filename or "model.stl").name
    ext = Path(base_name).suffix.lower()
    if ext not in ACCEPTED_EXTENSIONS:
        raise ModelLibraryError(
            422,
            "unsupported_format",
            f"unsupported model format {ext!r}; accepted: {', '.join(sorted(ACCEPTED_EXTENSIONS))}",
        )

    try:
        mesh = _load_mesh(raw_bytes, ext)
    except ModelLibraryError:
        raise
    except Exception as error:  # noqa: BLE001 - map untrusted mesh parse errors to 422
        raise ModelLibraryError(422, "invalid_mesh", f"could not read {base_name}: {error}") from error

    if len(mesh.faces) == 0 or len(mesh.vertices) == 0:
        raise ModelLibraryError(422, "empty_mesh", f"{base_name} contains no geometry")
    if not bool(mesh.is_watertight):
        raise ModelLibraryError(
            422,
            "not_watertight",
            f"{base_name} is not watertight; repair holes before importing for carving",
        )

    # Normalise like bundled presets: XY bbox centred at (0, 0), min z = 0.
    bounds = mesh.bounds
    cx = 0.5 * (float(bounds[0][0]) + float(bounds[1][0]))
    cy = 0.5 * (float(bounds[0][1]) + float(bounds[1][1]))
    min_z = float(bounds[0][2])
    mesh = mesh.copy()
    mesh.apply_translation([-cx, -cy, -min_z])

    moment = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    digest = hashlib.sha256(raw_bytes).hexdigest()
    raw_stem = Path(base_name).stem
    clean_slug = _NON_SLUG_CHARS.sub("_", raw_stem.lower()).strip("_")[:32] or "model"
    model_id = f"import_{moment.strftime('%Y%m%d_%H%M%S')}_{clean_slug}_{digest[:6]}"
    display_name = raw_stem.replace("_", " ").strip()[:80] or clean_slug
    created_at = moment.isoformat().replace("+00:00", "Z")

    stl_bytes = mesh.export(file_type="stl")
    if isinstance(stl_bytes, str):
        stl_bytes = stl_bytes.encode("utf-8")
    sidecar = {
        "category": "imported",
        "display_name": display_name,
        "created_at": created_at,
        "source": {
            "filename": base_name,
            "sha256": digest,
            "faces": int(len(mesh.faces)),
            "vertices": int(len(mesh.vertices)),
        },
    }
    stl_path = Path(presets_dir) / f"{model_id}.stl"
    _atomic_write_bytes(stl_path, bytes(stl_bytes))
    _atomic_write_bytes(
        stl_path.with_suffix(".json"),
        (json.dumps(sidecar, indent=2, sort_keys=True) + "\n").encode("utf-8"),
    )
    return _entry_for(
        stl_path,
        default_slug=default_slug,
        preset_labels=dict(preset_labels),
        hidden_presets=hidden_presets,
    )


async def handle_upload(
    request: Request,
    presets_dir: Path,
    *,
    max_bytes: int,
    default_slug: str | None = None,
    preset_labels: Mapping[str, str] = (),
    hidden_presets: Collection[str] = (),
) -> JSONResponse:
    """Stream, cap, validate, and import one user mesh upload."""

    if not is_writable():
        return ModelLibraryError(403, "read_only", "model import is disabled in read-only mode").as_response()

    declared_raw = request.headers.get("content-length")
    if declared_raw is not None:
        try:
            if int(float(declared_raw)) > max_bytes:
                return ModelLibraryError(413, "too_large", f"upload exceeds {max_bytes} bytes").as_response()
        except (TypeError, ValueError):
            pass

    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > max_bytes:
            return ModelLibraryError(413, "too_large", f"upload exceeds {max_bytes} bytes").as_response()
        chunks.append(chunk)

    filename = request.headers.get("x-filename") or "model.stl"
    try:
        entry = await run_in_threadpool(
            import_uploaded_mesh,
            filename,
            b"".join(chunks),
            presets_dir,
            max_bytes=max_bytes,
            default_slug=default_slug,
            preset_labels=preset_labels,
            hidden_presets=hidden_presets,
        )
    except ModelLibraryError as error:
        return error.as_response()
    except Exception:  # noqa: BLE001 - safe 500
        LOGGER.exception("model import failed")
        return JSONResponse(
            {"code": "internal_error", "message": "model import failed; see the server log"},
            status_code=500,
        )
    return JSONResponse(entry, status_code=201)


def handle_rename(
    model_id: str,
    label: str,
    presets_dir: Path,
    *,
    default_slug: str | None = None,
    preset_labels: Mapping[str, str] = (),
    hidden_presets: Collection[str] = (),
) -> JSONResponse:
    try:
        entry = rename_model(
            model_id,
            label,
            presets_dir,
            default_slug=default_slug,
            preset_labels=preset_labels,
            hidden_presets=hidden_presets,
        )
    except ModelLibraryError as error:
        return error.as_response()
    return JSONResponse(entry, status_code=200)


def handle_delete(
    model_id: str,
    presets_dir: Path,
    *,
    hidden_presets: Collection[str] = (),
) -> JSONResponse:
    try:
        payload = delete_model(model_id, presets_dir, hidden_presets=hidden_presets)
    except ModelLibraryError as error:
        return error.as_response()
    return JSONResponse(payload, status_code=200)

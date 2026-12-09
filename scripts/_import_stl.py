"""STL import path for ``scripts/import_head_mesh.py``.

Split out so ``import_head_mesh.py`` stays under the 700-line source budget.
The source is decimated once with ``fast_simplification`` (through trimesh),
verified against the source with a seeded symmetric Hausdorff estimate, then
normalised (XY footprint bbox centred, min z = 0, no rotation). Writes are
atomic and happen only after every check passes.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[1]

#: Keys ``--source-meta`` may contribute to the sidecar's ``source`` block.
#: Anything else is a typo or an unvetted provenance field, so the importer
#: refuses it before writing anything.
ALLOWED_SOURCE_META_KEYS = (
    "generator",
    "generator_commit",
    "generator_evidence",
    "subject",
    "consent",
    "expression",
    "device",
    "licence",
    "licence_notes",
)


def validate_source_meta(source_meta: Mapping[str, Any] | None) -> dict[str, Any]:
    """Return ``source_meta`` as a dict, refusing unknown keys."""

    if source_meta is None:
        return {}
    if not isinstance(source_meta, Mapping):
        raise ValueError("--source-meta must be a JSON object")
    unknown = sorted(set(source_meta) - set(ALLOWED_SOURCE_META_KEYS))
    if unknown:
        raise ValueError(
            f"--source-meta key {unknown[0]!r} is not allowed; allowed keys are "
            + ", ".join(ALLOWED_SOURCE_META_KEYS)
        )
    return dict(source_meta)


_SOURCE_OVERRIDE_KEYS = ("path", "sha256")


def validate_source_override(
    source_override: Mapping[str, Any] | None,
) -> dict[str, str] | None:
    """Validate the optional ``source`` override: exactly ``path`` and ``sha256``."""

    if source_override is None:
        return None
    if not isinstance(source_override, Mapping):
        raise ValueError("source_override must be a mapping with path and sha256")
    keys = set(source_override)
    missing = sorted(set(_SOURCE_OVERRIDE_KEYS) - keys)
    extra = sorted(keys - set(_SOURCE_OVERRIDE_KEYS))
    if missing or extra:
        raise ValueError(
            "source_override must hold exactly path and sha256"
            + (f"; missing {missing}" if missing else "")
            + (f"; unexpected {extra}" if extra else "")
        )
    path = source_override["path"]
    sha256 = source_override["sha256"]
    if not isinstance(path, str) or not path.strip():
        raise ValueError("source_override['path'] must be a non-empty string")
    if not isinstance(sha256, str) or len(sha256) != 64:
        raise ValueError("source_override['sha256'] must be a 64-character hex digest")
    if any(character not in "0123456789abcdef" for character in sha256.lower()):
        raise ValueError("source_override['sha256'] must be hexadecimal")
    return {"path": path, "sha256": sha256.lower()}

#: 10k faces is about 300x lighter than the 77,886-face source, and this import
#: verifies the deviation instead of trusting the face budget alone.
DEFAULT_TARGET_FACES = 10_000
MIN_HAUSDORFF_SAMPLES = 20_000
MAX_HAUSDORFF_MM = 0.3

#: Defaults recorded in every STL preset sidecar. The runtime
#: ``target_placement.place_target`` merges ``config.target_mesh.placement``
#: over these key by key.
DEFAULT_PLACEMENT = {
    "mode": "top_anchored",
    "relief_depth_mm": 35,
    "top_margin_mm": 0.5,
    "axis_xy_mm": [0, 0],
    "fit_margin_mm": None,
}


def _atomic_write_text(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` via a sibling temp file and ``os.replace``."""

    handle, temporary = tempfile.mkstemp(
        dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _atomic_export(mesh: trimesh.Trimesh, path: Path) -> None:
    """Export ``mesh`` to ``path`` via a sibling temp file and ``os.replace``."""

    handle, temporary = tempfile.mkstemp(
        dir=str(path.parent), prefix=f".{path.name}.", suffix=".stl"
    )
    os.close(handle)
    try:
        mesh.export(temporary, file_type="stl")
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _require_solid(mesh: trimesh.Trimesh, label: str) -> None:
    """Refuse a mesh that is not a closed, outward-wound solid."""

    if not mesh.is_watertight:
        raise ValueError(f"{label} is not watertight")
    if not mesh.is_winding_consistent:
        raise ValueError(f"{label} winding is inconsistent")
    if float(mesh.volume) <= 0.0:
        raise ValueError(f"{label} does not enclose a positive volume")


#: fast_simplification aggressions tried in order. 7 is its default; the quadric
#: collapse does not promise a manifold result, and on a real TrueDepth relief
#: it can fold two flaps onto one rim edge. A gentler pass that still reaches
#: the face budget usually stays closed, so each is tried before giving up.
DECIMATION_AGGRESSIONS = (7, 6, 5, 4)


def decimate_solid(mesh: trimesh.Trimesh, face_count: int) -> trimesh.Trimesh:
    """Decimate to at most ``face_count`` faces, keeping a closed solid.

    Returns the first aggression's result that is watertight, consistently
    wound and within the budget; raises ``ValueError`` when none is.
    """

    for aggression in DECIMATION_AGGRESSIONS:
        reduced = mesh.simplify_quadric_decimation(
            face_count=int(face_count), aggression=aggression
        )
        reduced = trimesh.Trimesh(
            vertices=np.asarray(reduced.vertices, dtype=np.float64),
            faces=np.asarray(reduced.faces, dtype=np.int64),
            process=False,
        )
        if (
            reduced.is_watertight
            and reduced.is_winding_consistent
            and len(reduced.faces) <= int(face_count)
        ):
            return reduced
    raise ValueError(
        f"no decimation to {int(face_count)} faces stayed watertight "
        f"(aggressions tried: {', '.join(map(str, DECIMATION_AGGRESSIONS))})"
    )


def load_stl_mesh(source: Path) -> trimesh.Trimesh:
    """Load a single ``.stl`` mesh, refusing an unusable source."""

    if not source.is_file():
        raise FileNotFoundError(f"STL source not found: {source}")
    loaded = trimesh.load(source, force="mesh")
    if isinstance(loaded, trimesh.Scene):
        loaded = loaded.to_mesh()
    mesh = trimesh.Trimesh(
        vertices=np.asarray(loaded.vertices, dtype=np.float64),
        faces=np.asarray(loaded.faces, dtype=np.int64),
        process=False,
    )
    _require_solid(mesh, "source mesh")
    return mesh


def symmetric_hausdorff(
    source: trimesh.Trimesh,
    decimated: trimesh.Trimesh,
    *,
    samples: int = MIN_HAUSDORFF_SAMPLES,
) -> dict[str, float]:
    """Symmetric Hausdorff estimate over seeded surface samples.

    Metric distances are translation-invariant, so this runs on the raw source
    and the decimated mesh before normalisation; the seeds make the estimate
    (and therefore the written sidecar) reproducible.
    """

    if samples < MIN_HAUSDORFF_SAMPLES:
        raise ValueError(
            f"Hausdorff estimate needs at least {MIN_HAUSDORFF_SAMPLES} samples "
            f"per side, got {samples}"
        )
    source_points = np.asarray(source.sample(samples, seed=0), dtype=np.float64)
    decimated_points = np.asarray(
        decimated.sample(samples, seed=1), dtype=np.float64
    )
    source_to_decimated = np.asarray(
        decimated.nearest.on_surface(source_points)[1], dtype=np.float64
    )
    decimated_to_source = np.asarray(
        source.nearest.on_surface(decimated_points)[1], dtype=np.float64
    )
    return {
        "hausdorff_max_mm": float(
            max(source_to_decimated.max(), decimated_to_source.max())
        ),
        "hausdorff_mean_mm": float(
            np.concatenate([source_to_decimated, decimated_to_source]).mean()
        ),
    }


def normalize_stl(
    mesh: trimesh.Trimesh,
) -> tuple[trimesh.Trimesh, list[float]]:
    """Centre the XY footprint bbox, seat min z on 0, and rotate nothing."""

    vertices = np.array(mesh.vertices, dtype=np.float64, copy=True)
    low = vertices.min(axis=0)
    high = vertices.max(axis=0)
    translation = np.array(
        [
            -(float(low[0]) + float(high[0])) / 2.0,
            -(float(low[1]) + float(high[1])) / 2.0,
            -float(low[2]),
        ],
        dtype=np.float64,
    )
    vertices += translation
    normalised = trimesh.Trimesh(
        vertices=vertices,
        faces=np.array(mesh.faces, dtype=np.int64),
        process=False,
    )
    return normalised, [float(value) for value in translation]


def _source_label(source: Path) -> str:
    """The source path as recorded in the sidecar (repo-relative when possible)."""

    try:
        return source.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return source.as_posix()


def import_stl(
    source_path: Path,
    out_dir: Path,
    *,
    name: str | None = None,
    target_faces: int = DEFAULT_TARGET_FACES,
    max_hausdorff_mm: float = MAX_HAUSDORFF_MM,
    samples: int = MIN_HAUSDORFF_SAMPLES,
    source_meta: Mapping[str, Any] | None = None,
    source_override: Mapping[str, Any] | None = None,
) -> tuple[Path, Path]:
    """Decimate ``source_path``, verify it, and write ``<name>.stl`` + sidecar.

    Nothing is written unless every check passes, and both outputs are replaced
    atomically after the decimation has been verified. ``source_meta`` is merged
    into the sidecar's ``source`` block; its keys are allow-listed and an
    unknown key aborts before any work. ``source_override`` replaces exactly the
    ``path`` and ``sha256`` of that block (a scan names its bundle, not the
    temporary STL); when it is ``None`` the output is unchanged.
    """

    meta = validate_source_meta(source_meta)
    override = validate_source_override(source_override)
    if target_faces <= 0:
        raise ValueError("--target-faces must be a positive integer")
    source = Path(source_path)
    raw = load_stl_mesh(source)
    faces_before = len(raw.faces)

    decimated = decimate_solid(raw, int(target_faces))
    _require_solid(decimated, "decimated mesh")
    if len(decimated.faces) > target_faces:
        raise ValueError(
            f"decimation produced {len(decimated.faces)} faces, over the "
            f"{target_faces}-face target"
        )

    deviation = symmetric_hausdorff(raw, decimated, samples=samples)
    if deviation["hausdorff_max_mm"] > float(max_hausdorff_mm):
        raise ValueError(
            f"decimation Hausdorff deviation "
            f"{deviation['hausdorff_max_mm']:.4f} mm exceeds the "
            f"{float(max_hausdorff_mm)} mm bound at {target_faces} faces "
            f"(mean {deviation['hausdorff_mean_mm']:.4f} mm)"
        )

    mesh, translation = normalize_stl(decimated)
    _require_solid(mesh, "normalised mesh")

    stem = name or source.stem
    out_dir.mkdir(parents=True, exist_ok=True)
    stl_path = out_dir / f"{stem}.stl"
    sidecar_path = out_dir / f"{stem}.json"
    source_block: dict[str, Any] = {
        "path": _source_label(source),
        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "licence": meta.get("licence", "unverified"),
    }
    if override is not None:
        source_block["path"] = override["path"]
        source_block["sha256"] = override["sha256"]
    for key in ALLOWED_SOURCE_META_KEYS:
        if key in meta:
            source_block[key] = meta[key]
    sidecar: dict[str, Any] = {
        "mesh": stl_path.name,
        "source": source_block,
        "decimation": {
            "faces_before": int(faces_before),
            "faces_after": int(len(mesh.faces)),
            "hausdorff_max_mm": round(deviation["hausdorff_max_mm"], 6),
            "hausdorff_mean_mm": round(deviation["hausdorff_mean_mm"], 6),
        },
        "transform": {
            "translation_mm": [round(value, 6) for value in translation],
        },
        "placement": {
            **DEFAULT_PLACEMENT,
            "axis_xy_mm": list(DEFAULT_PLACEMENT["axis_xy_mm"]),
        },
    }
    _atomic_export(mesh, stl_path)
    _atomic_write_text(sidecar_path, json.dumps(sidecar, indent=2) + "\n")
    return stl_path, sidecar_path

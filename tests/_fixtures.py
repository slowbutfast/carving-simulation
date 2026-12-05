"""Small default-tier fixtures.

The default tier must not generate a toolpath on a full-size target. These
helpers build a 40 mm-tall stock and a sculpted analytic head scaled and seated
to fit it, so the toolpath invariants run on the same shape at a fraction of the
cost.

They are plain functions, not a module-level cache: a process-wide fixture would
bring back the "never freed" problem this change removes.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

import numpy as np
import trimesh

import face_sculpt
import kinematics

ROOT = Path(__file__).resolve().parents[1]
#: Committed golden digests and hardware fixtures live beside this module.
GOLDEN_DIR = ROOT / "tests" / "fixtures"

SHORT_STOCK_H_MM = 40.0
#: Keep the scaled crown below the stock top so no cutter pose clips it.
SHORT_STOCK_TOP_CLEARANCE_MM = 1.0
#: The analytic base head's natural seating height (used while sculpting only).
_NATURAL_STOCK_H_MM = 120.0

#: The cylinder stock and target the committed goldens were captured with.
LEGACY_TARGET_MESH = "presets/head_2.stl"
LEGACY_CYLINDER_R_MM = 40.0
LEGACY_CYLINDER_H_MM = 120.0


def _apply_overrides(config: dict[str, Any], overrides: Mapping[str, Any]) -> dict[str, Any]:
    """Apply ``{"toolpath.tilt_check": False}`` style overrides in place."""

    for dotted, value in overrides.items():
        node = config
        parts = dotted.split(".")
        for part in parts[:-1]:
            node = node[part]
        node[parts[-1]] = value
    return config


def legacy_cylinder_config(**overrides: Any) -> dict[str, Any]:
    """The committed cylinder ``head_2`` configuration, pinned explicitly.

    ``machine_config.json`` is configuration, not a constant: later changes flip
    the default target and stock shape. A test whose assertions are about *this*
    cylinder and *this* mesh pins both here instead of following the defaults,
    so the committed goldens stay a valid regression baseline.
    """

    config = kinematics.load_config()
    target = dict(config.get("target_mesh") or {})
    target["path"] = LEGACY_TARGET_MESH
    config["target_mesh"] = target
    config["stock"] = {
        **config["stock"],
        "shape": "cylinder",
        "R_stock_mm": LEGACY_CYLINDER_R_MM,
        "H_stock_mm": LEGACY_CYLINDER_H_MM,
    }
    return kinematics.load_config(_apply_overrides(config, overrides))


def short_stock_config(**overrides: Any) -> dict[str, Any]:
    """The analytic head in a 40 mm stock, with optional dotted overrides."""

    config = legacy_cylinder_config()
    config["target_mesh"] = None
    config["stock"]["H_stock_mm"] = SHORT_STOCK_H_MM
    return kinematics.load_config(_apply_overrides(config, overrides))


def box_stock(**overrides: Any) -> dict[str, Any]:
    """A box stock (the physical block dimensions are unverified, see research)."""

    stock: dict[str, Any] = {
        "shape": "box",
        "X_stock_mm": 100.0,
        "Y_stock_mm": 120.0,
        "H_stock_mm": 56.0,
        "z_plinth_mm": 10.0,
        "finish_allowance_mm": 1.5,
        "retract_clearance_mm": 6.0,
    }
    stock.update(overrides)
    return stock


def box_config(**overrides: Any) -> dict[str, Any]:
    """The pinned legacy config with a box stock (``box_stock`` overrides)."""

    config = legacy_cylinder_config()
    config["stock"] = box_stock(**overrides)
    return kinematics.load_config(config)


def short_stock_target(
    config: Mapping[str, Any],
    sliders: Mapping[str, float] | None = None,
) -> trimesh.Trimesh:
    """Sculpt the analytic head, then scale and seat it inside ``config``'s stock."""

    # Sculpt at the natural height so the landmark centres and the stock bounds
    # check both refer to the un-scaled head.
    sculpt_config = kinematics.load_config(dict(config))
    sculpt_config["stock"]["H_stock_mm"] = _NATURAL_STOCK_H_MM

    base = face_sculpt.build_base_head(sculpt_config)
    if sliders:
        sculpted = face_sculpt.apply_facial_modifications(
            base, dict(sliders), sculpt_config
        ).mesh
    else:
        sculpted = base
    assert sculpted is not None

    vertices = np.asarray(sculpted.vertices, dtype=np.float64).copy()
    stock = config["stock"]
    z_plinth = float(stock["z_plinth_mm"])
    radial_limit = float(stock["R_stock_mm"]) - float(stock["finish_allowance_mm"])
    height_limit = (
        float(stock["H_stock_mm"]) - z_plinth - SHORT_STOCK_TOP_CLEARANCE_MM
    )

    bottom = float(vertices[:, 2].min())
    height = float(vertices[:, 2].max()) - bottom
    radius = float(np.linalg.norm(vertices[:, :2], axis=1).max())
    scale = min(height_limit / height, radial_limit / radius)

    vertices[:, :2] *= scale
    vertices[:, 2] = (vertices[:, 2] - bottom) * scale + z_plinth
    return trimesh.Trimesh(
        vertices=vertices, faces=np.asarray(sculpted.faces).copy(), process=False
    )


def load_config(**overrides):
    cfg = kinematics.load_config()
    for dotted, value in overrides.items():
        node = cfg
        parts = dotted.split(".")
        for part in parts[:-1]:
            node = node[part]
        node[parts[-1]] = value
    return cfg


class _FakeNeedle(trimesh.Trimesh):
    """Probe mesh: a vertical spike whose side panels share the section plane.

    Only planar slicing sees the spike; an azimuthal vertex wedge (the old
    implementation) would miss it entirely.
    """

    @classmethod
    def build(cls) -> "_FakeNeedle":
        body = trimesh.creation.box(extents=(30.0, 30.0, 40.0))
        body.apply_translation([0.0, 0.0, 30.0])
        needle = trimesh.creation.box(extents=(1.6, 1.6, 16.0))
        needle.apply_translation([20.0, 0.0, 48.0])
        mesh = trimesh.util.concatenate([body, needle])
        mesh = cls(vertices=mesh.vertices, faces=mesh.faces, process=False)
        return mesh


# ---------------------------------------------------------------------------
# toolpath-performance: equivalence with the pre-optimisation implementations
# ---------------------------------------------------------------------------

SLIDERS_DEMO = {"nose": 1.0, "chin": 0.6, "brow": 0.4}


def _demo_params(config):
    params = dict(config["toolpath"])
    params.update(config["presets"]["demo"])
    params["rapid_clearance_mm"] = float(
        config["stock"].get("retract_clearance_mm", params.get("rapid_clearance_mm", 6.0))
    )
    return params

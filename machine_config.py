"""Machine configuration: load, merge the CAD geometry, validate."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Mapping

CONFIG_PATH = Path(__file__).resolve().with_name("machine_config.json")


GEOMETRY_PATH = Path(__file__).resolve().with_name("machine_geometry.json")


REMOVED_TOOL_KEYS = (
    "tip_radius_mm",
    "cone_half_angle_deg",
    "engaged_length_mm",
    "tip_width_mm",
    "shank_radius_mm",
    "shank_length_mm",
)


GEOMETRY_TOOL_KEYS = (
    "blade_thickness_mm",
    "blade_width_mm",
    "blade_length_mm",
    "shaft_radius_mm",
    "shaft_span_mm",
    "body_radius_mm",
    "body_span_mm",
    "head_clearance_mm",
    "head_envelope",
)


class ConfigError(ValueError):
    """Raised when machine configuration cannot produce a physical machine."""


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------


def _read_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _merge_limits(
    limits: dict[str, Any], geometry: Mapping[str, Any]
) -> dict[str, Any]:
    """Intersect configured limits with CAD travel; never widen past CAD.

    A null CAD limit is unknown physical travel, not unlimited. It requires an
    explicit configured fallback that is labelled unverified; otherwise the
    configuration is rejected.
    """

    merged = dict(limits)
    fallbacks = dict(merged.get("fallbacks", {}))
    cad_pairs = (
        ("r_limits_mm", geometry.get("r_travel_mm")),
        ("h_limits_mm", geometry.get("h_travel_mm")),
        ("theta_limits_deg", geometry.get("theta_travel_deg")),
    )
    for key, cad in cad_pairs:
        configured = merged.get(key)
        if cad is None:
            if configured is None:
                raise ConfigError(
                    f"{key}: CAD travel is unknown and no explicit configured "
                    "fallback is present; refusing to treat it as unlimited"
                )
            label = fallbacks.get(key)
            if not isinstance(label, Mapping) or label.get("verified") is not False:
                raise ConfigError(
                    f"{key}: configured fallback must be labelled "
                    "verified: false until measured or computed from CAD"
                )
            merged[key] = [float(v) for v in configured]
            continue
        cad_limits = [float(v) for v in cad]
        if configured is None:
            merged[key] = cad_limits
            continue
        narrowed = [
            max(float(configured[0]), cad_limits[0]),
            min(float(configured[1]), cad_limits[1]),
        ]
        if narrowed[0] > narrowed[1]:
            raise ConfigError(f"{key}: configured limits do not overlap CAD travel")
        merged[key] = narrowed
    if fallbacks:
        merged["fallbacks"] = fallbacks
    return merged


def merge_geometry(
    config: Mapping[str, Any], geometry: Mapping[str, Any]
) -> dict[str, Any]:
    """Merge CAD-derived geometry under the machine configuration."""

    merged: dict[str, Any] = json.loads(json.dumps(config))
    merged["geometry"] = json.loads(json.dumps(geometry))

    tool = merged.setdefault("tool", {})
    removed = [key for key in REMOVED_TOOL_KEYS if key in tool]
    if removed:
        raise ConfigError(
            "removed cone tool keys are not configurable: " + ", ".join(removed)
        )
    geometry_tool = geometry.get("tool", {})
    for key in GEOMETRY_TOOL_KEYS:
        if key in geometry_tool:
            tool[key] = json.loads(json.dumps(geometry_tool[key]))

    merged["pivot_to_tip_mm"] = float(geometry["pivot_to_tip_mm"])
    merged["arm_radial_offset_mm"] = float(geometry["pivot_radial_offset_mm"])
    merged["arm_to_pivot_z_mm"] = 0.0
    merged["cad_reference_pose"] = dict(geometry["cad_reference_pose"])
    merged["limits"] = _merge_limits(merged.get("limits", {}), geometry)
    merged["geometry_provenance"] = {
        "step_sha256": geometry.get("step_sha256"),
        "ocp_version": geometry.get("ocp_version"),
        "source_length_unit": geometry.get("source_length_unit"),
        "unassigned_parts": list(geometry.get("unassigned_parts", [])),
        "stock_placeholder_parts": list(geometry.get("stock_placeholder_parts", [])),
        "home_pose": geometry.get("home_pose"),
        "cad_reference_pose": geometry.get("cad_reference_pose"),
        "theta_limits_from_cad": geometry.get("theta_travel_deg") is not None,
        "unverified_limits": sorted(
            key
            for key, label in merged["limits"].get("fallbacks", {}).items()
            if label.get("verified") is False
        ),
    }
    return merged


def _validate_stock(config: Mapping[str, Any]) -> None:
    """Reject an unknown stock shape or a missing/non-positive dimension.

    Stock is a cylinder (``R_stock_mm``) or a box (``X_stock_mm`` x
    ``Y_stock_mm``); ``H_stock_mm`` is shared and always required. This module
    may name the dimension keys: it is one of the three allowed by the
    single-branching-point rule in ``stock_geometry``.
    """

    stock = config.get("stock")
    if not isinstance(stock, Mapping):
        raise ConfigError("config.stock is missing")
    shape = stock.get("shape", "cylinder")
    if shape not in ("cylinder", "box"):
        raise ConfigError(
            "config.stock.shape must be 'cylinder' or 'box'; "
            f"got {shape!r}"
        )
    required = ("X_stock_mm", "Y_stock_mm") if shape == "box" else ("R_stock_mm",)
    for key in (*required, "H_stock_mm"):
        if key not in stock:
            raise ConfigError(
                f"config.stock.{key} is missing for stock shape {shape!r}"
            )
        try:
            value = float(stock[key])
        except (TypeError, ValueError):
            raise ConfigError(
                f"config.stock.{key} must be a positive number"
            ) from None
        if not math.isfinite(value) or value <= 0.0:
            raise ConfigError(f"config.stock.{key} must be positive")


def validate_config(config: Mapping[str, Any]) -> dict[str, Any]:
    """Validate a merged configuration and return it unchanged."""

    _validate_stock(config)
    tool = config.get("tool")
    if not isinstance(tool, Mapping):
        raise ConfigError("config.tool is missing")
    for key in ("blade_thickness_mm", "blade_width_mm", "blade_length_mm"):
        if key not in tool:
            raise ConfigError(f"config.tool.{key} is missing (blade dimensions are CAD-derived)")
        if float(tool[key]) <= 0.0:
            raise ConfigError(f"config.tool.{key} must be positive")
    kerf = float(tool.get("melt_kerf_mm", -1.0))
    if kerf < 0.0:
        raise ConfigError("config.tool.melt_kerf_mm must be zero or positive")
    heated = float(tool.get("heated_length_mm", tool["blade_length_mm"]))
    if heated <= 0.0 or heated > float(tool["blade_length_mm"]) + 1e-9:
        raise ConfigError(
            "config.tool.heated_length_mm must be positive and no longer than the blade"
        )
    limits = config.get("limits")
    if not isinstance(limits, Mapping):
        raise ConfigError("config.limits is missing")
    for key in ("r_limits_mm", "h_limits_mm", "phi_limits_deg", "theta_limits_deg"):
        value = limits.get(key)
        if value is None:
            raise ConfigError(
                f"config.limits.{key} is required; unknown travel is never unlimited"
            )
        lo, hi = (float(v) for v in value)
        if not (math.isfinite(lo) and math.isfinite(hi)) or lo > hi:
            raise ConfigError(f"config.limits.{key} is not an ordered finite range")
    toolpath = config.get("toolpath")
    if toolpath is not None:
        if not isinstance(toolpath, Mapping):
            raise ConfigError("config.toolpath must be an object")
        tilt_check = toolpath.get("tilt_check", True)
        if not isinstance(tilt_check, bool):
            raise ConfigError("config.toolpath.tilt_check must be a boolean")
        step = toolpath.get("tilt_check_step_deg", 5.0)
        try:
            step_value = float(step)
        except (TypeError, ValueError):
            raise ConfigError(
                "config.toolpath.tilt_check_step_deg must be a positive finite number"
            ) from None
        if not math.isfinite(step_value) or step_value <= 0.0:
            raise ConfigError(
                "config.toolpath.tilt_check_step_deg must be a positive finite number"
            )
    logging_config = config.get("logging")
    if logging_config is not None:
        if not isinstance(logging_config, Mapping):
            raise ConfigError("config.logging must be an object")
        verbose_errors = logging_config.get("verbose_errors", True)
        if not isinstance(verbose_errors, bool):
            raise ConfigError("config.logging.verbose_errors must be a boolean")
    return dict(config)


def load_config(path: str | Path | Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Load, merge and validate the machine configuration.

    A mapping that already carries ``geometry`` is treated as merged and only
    validated. Otherwise ``machine_geometry.json`` is merged under the raw
    machine configuration. The config may narrow CAD travel but never widen it.
    """

    if isinstance(path, Mapping):
        data = json.loads(json.dumps(path))
        if "geometry" in data:
            return validate_config(data)
        config_path = CONFIG_PATH
    else:
        config_path = Path(path) if path is not None else CONFIG_PATH
        data = _read_json(config_path)

    geometry_path = Path(data.get("geometry_path", GEOMETRY_PATH.name))
    if not geometry_path.is_absolute():
        geometry_path = config_path.parent / geometry_path
    geometry = _read_json(geometry_path)
    return validate_config(merge_geometry(data, geometry))

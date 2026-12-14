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


#: Config keys removed with the wrist axis. A stale config fails loudly by name
#: instead of silently keeping a setting the generator ignores.
REMOVED_CONFIG_KEYS = {
    "limits": ("phi_limits_deg",),
    "v_max": ("phi_deg_s",),
    "toolpath": (
        "tilt_check",
        "tilt_check_step_deg",
        "finish_phi_search_step_deg",
    ),
}


def _reject_removed_keys(config: Mapping[str, Any]) -> None:
    for section, keys in REMOVED_CONFIG_KEYS.items():
        node = config.get(section)
        if not isinstance(node, Mapping):
            continue
        for key in keys:
            if key in node:
                raise ConfigError(
                    f"config.{section}.{key} was removed with the fixed wrist "
                    "(phi is locked at 0); delete it from the configuration"
                )
    limits = config.get("limits")
    if isinstance(limits, Mapping):
        fallbacks = limits.get("fallbacks")
        if isinstance(fallbacks, Mapping) and "phi_limits_deg" in fallbacks:
            raise ConfigError(
                "config.limits.fallbacks.phi_limits_deg was removed with the "
                "fixed wrist; delete it from the configuration"
            )


def _non_negative(
    node: Mapping[str, Any], key: str, section: str, default: float
) -> float:
    value = node.get(key, default)
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ConfigError(
            f"config.{section}.{key} must be zero or positive"
        ) from None
    if not math.isfinite(number) or number < 0.0:
        raise ConfigError(f"config.{section}.{key} must be zero or positive")
    return number


def _validate_stepover(
    node: Mapping[str, Any],
    section: str,
    tool: Mapping[str, Any],
    ring_overlap: float,
) -> None:
    """Reject a stepover that leaves a radial ridge between rings.

    The blade is ``blade_thickness + 2 * kerf`` wide radially; adjacent rings
    must overlap by at least ``ring_overlap_mm`` (default 0.25), so the stepover
    may not exceed ``blade_thickness + 2 * kerf - ring_overlap``.
    """

    if "rough_stepover_mm" not in node:
        return
    stepover = _positive_number(node, "rough_stepover_mm", section)
    limit = (
        float(tool["blade_thickness_mm"])
        + 2.0 * float(tool.get("melt_kerf_mm", 0.0))
        - float(ring_overlap)
    )
    if stepover > limit + 1e-9:
        raise ConfigError(
            f"config.{section}.rough_stepover_mm must be <= "
            f"blade_thickness_mm + 2*melt_kerf_mm - ring_overlap_mm "
            f"({limit:g} mm); a larger stepover leaves ridges the shaft meets"
        )


def _positive_number(node: Mapping[str, Any], key: str, section: str) -> float:
    value = node.get(key)
    if value is None:
        raise ConfigError(f"config.{section}.{key} is required")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ConfigError(f"config.{section}.{key} must be a positive number") from None
    if not math.isfinite(number) or number <= 0.0:
        raise ConfigError(f"config.{section}.{key} must be a positive number")
    return number



def _leaf(path: str, leaf: Any) -> Any:
    """A provenance-carrying leaf: ``{value, verified, source}``."""

    if not isinstance(leaf, Mapping):
        raise ConfigError(
            f"{path} must be an object with value, verified and source"
        )
    for key in ("value", "verified", "source"):
        if key not in leaf:
            raise ConfigError(f"{path}.{key} is missing")
    if not isinstance(leaf["verified"], bool):
        raise ConfigError(f"{path}.verified must be a boolean")
    source = leaf["source"]
    if not isinstance(source, str) or not source.strip():
        raise ConfigError(f"{path}.source must be a non-empty string")
    return leaf["value"]


def _leaf_number(
    path: str,
    leaf: Any,
    *,
    minimum: float | None = None,
    maximum: float | None = None,
    integer: bool = False,
) -> float:
    value = _leaf(path, leaf)
    if isinstance(value, bool) or (integer and not isinstance(value, int)):
        raise ConfigError(f"{path}.value must be an integer")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ConfigError(f"{path}.value must be a number") from None
    if not math.isfinite(number):
        raise ConfigError(f"{path}.value must be finite")
    if minimum is not None and number < minimum:
        raise ConfigError(f"{path}.value must be >= {minimum}")
    if maximum is not None and number > maximum:
        raise ConfigError(f"{path}.value must be <= {maximum}")
    return number


def _validate_machine(config: Mapping[str, Any]) -> None:
    """Validate the ``machine`` control block, naming every failing key path."""

    machine = config.get("machine")
    if not isinstance(machine, Mapping):
        raise ConfigError("config.machine is missing")

    controller = machine.get("controller")
    if not isinstance(controller, Mapping):
        raise ConfigError("config.machine.controller is missing")
    firmware = controller.get("firmware")
    if not isinstance(firmware, str) or not firmware.strip():
        raise ConfigError("config.machine.controller.firmware must be a non-empty string")
    for key in ("baud", "max_step_rate_hz", "rx_buffer_bytes"):
        value = controller.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ConfigError(f"config.machine.controller.{key} must be a positive integer")
    note = controller.get("note")
    if not isinstance(note, str) or not note.strip():
        raise ConfigError("config.machine.controller.note must be a non-empty string")

    drivetrain = machine.get("drivetrain")
    if not isinstance(drivetrain, Mapping):
        raise ConfigError("config.machine.drivetrain is missing")
    for axis in ("r", "theta", "h"):
        entry = drivetrain.get(axis)
        if not isinstance(entry, Mapping):
            raise ConfigError(f"config.machine.drivetrain.{axis} is missing")
        prefix = f"config.machine.drivetrain.{axis}"
        _leaf_number(f"{prefix}.steps_per_rev", entry.get("steps_per_rev"), minimum=1, integer=True)
        _leaf_number(f"{prefix}.microsteps", entry.get("microsteps"), minimum=1, integer=True)
        _leaf_number(f"{prefix}.accel", entry.get("accel"), minimum=0.0)
        if float(_leaf(f"{prefix}.accel", entry.get("accel"))) <= 0.0:
            raise ConfigError(f"{prefix}.accel must be positive")
        if axis in ("r", "theta"):
            _leaf_number(f"{prefix}.belt_pitch_mm", entry.get("belt_pitch_mm"), minimum=0.0)
            if float(_leaf(f"{prefix}.belt_pitch_mm", entry.get("belt_pitch_mm"))) <= 0.0:
                raise ConfigError(f"{prefix}.belt_pitch_mm must be positive")
            _leaf_number(f"{prefix}.pulley_teeth", entry.get("pulley_teeth"), minimum=1, integer=True)
            if axis == "theta":
                _leaf_number(f"{prefix}.driven_teeth", entry.get("driven_teeth"), minimum=1, integer=True)
        else:
            _leaf_number(f"{prefix}.lead_mm", entry.get("lead_mm"), minimum=0.0)
            if float(_leaf(f"{prefix}.lead_mm", entry.get("lead_mm"))) <= 0.0:
                raise ConfigError(f"{prefix}.lead_mm must be positive")

    homing = machine.get("homing")
    if not isinstance(homing, Mapping):
        raise ConfigError("config.machine.homing is missing")
    for key in ("seek_rate", "feed_rate", "pull_off"):
        value = homing.get(key)
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ConfigError(f"config.machine.homing.{key} must be a positive number") from None
        if not math.isfinite(number) or number <= 0.0:
            raise ConfigError(f"config.machine.homing.{key} must be a positive number")
    debounce = homing.get("debounce_ms")
    if isinstance(debounce, bool) or not isinstance(debounce, int) or debounce < 0:
        raise ConfigError("config.machine.homing.debounce_ms must be a non-negative integer")
    allowed_methods = {"r": {"switch"}, "h": {"switch"}, "theta": {"switch", "stall"}}
    for axis in ("r", "theta", "h"):
        entry = homing.get(axis)
        if not isinstance(entry, Mapping):
            raise ConfigError(f"config.machine.homing.{axis} is missing")
        method = entry.get("method")
        if method not in allowed_methods[axis]:
            raise ConfigError(
                f"config.machine.homing.{axis}.method must be one of "
                f"{sorted(allowed_methods[axis])}; got {method!r}"
            )
        direction = entry.get("direction")
        if direction not in ("min", "max"):
            raise ConfigError(
                f"config.machine.homing.{axis}.direction must be 'min' or 'max'; "
                f"got {direction!r}"
            )
    if homing["theta"]["method"] == "stall" and "tmc2209" not in machine:
        raise ConfigError(
            "config.machine.tmc2209 is required when "
            "config.machine.homing.theta.method is 'stall'"
        )

    tmc = machine.get("tmc2209")
    if tmc is not None:
        if not isinstance(tmc, Mapping):
            raise ConfigError("config.machine.tmc2209 must be an object")
        uart_port = _leaf("config.machine.tmc2209.uart_port", tmc.get("uart_port"))
        if uart_port is not None and not isinstance(uart_port, str):
            raise ConfigError("config.machine.tmc2209.uart_port must be null or a string")
        _leaf_number("config.machine.tmc2209.address", tmc.get("address"), minimum=0, maximum=3, integer=True)
        _leaf_number("config.machine.tmc2209.homing_irun", tmc.get("homing_irun"), minimum=0, maximum=31, integer=True)
        _leaf_number("config.machine.tmc2209.run_irun", tmc.get("run_irun"), minimum=0, maximum=31, integer=True)
        _leaf_number("config.machine.tmc2209.sgthrs", tmc.get("sgthrs"), minimum=0, maximum=255, integer=True)
        _leaf_number("config.machine.tmc2209.tcoolthrs", tmc.get("tcoolthrs"), minimum=0, maximum=1048575, integer=True)
        if "sg_trip_threshold" in tmc:
            _leaf_number("config.machine.tmc2209.sg_trip_threshold", tmc.get("sg_trip_threshold"), minimum=0, maximum=510, integer=True)
        if "stall_speed_steps_s" in tmc:
            _leaf_number("config.machine.tmc2209.stall_speed_steps_s", tmc.get("stall_speed_steps_s"), minimum=100, maximum=10000)
        if "homing_rms_ma" in tmc:
            _leaf_number("config.machine.tmc2209.homing_rms_ma", tmc.get("homing_rms_ma"), minimum=100, maximum=2000, integer=True)
        if "run_rms_ma" in tmc:
            _leaf_number("config.machine.tmc2209.run_rms_ma", tmc.get("run_rms_ma"), minimum=100, maximum=2000, integer=True)

    servo = machine.get("servo")
    if not isinstance(servo, Mapping):
        raise ConfigError("config.machine.servo is missing")
    model = servo.get("model")
    if not isinstance(model, str) or not model.strip():
        raise ConfigError("config.machine.servo.model must be a non-empty string")
    for key in ("range_deg", "pulse_min_us", "pulse_max_us", "s_max"):
        value = servo.get(key)
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ConfigError(f"config.machine.servo.{key} must be a positive number") from None
        if not math.isfinite(number) or number <= 0.0:
            raise ConfigError(f"config.machine.servo.{key} must be a positive number")
    if float(servo["pulse_max_us"]) <= float(servo["pulse_min_us"]):
        raise ConfigError(
            "config.machine.servo.pulse_max_us must exceed pulse_min_us"
        )
    neutral = servo.get("neutral_s")
    if neutral is not None:
        try:
            neutral_value = float(neutral)
        except (TypeError, ValueError):
            raise ConfigError("config.machine.servo.neutral_s must be null or a number") from None
        if not math.isfinite(neutral_value) or not (
            0.0 <= neutral_value <= float(servo["s_max"])
        ):
            raise ConfigError(
                "config.machine.servo.neutral_s must be null or within 0..s_max"
            )


def validate_config(config: Mapping[str, Any]) -> dict[str, Any]:
    """Validate a merged configuration and return it unchanged."""

    _validate_stock(config)
    _reject_removed_keys(config)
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
    for key in ("r_limits_mm", "h_limits_mm", "theta_limits_deg"):
        value = limits.get(key)
        if value is None:
            raise ConfigError(
                f"config.limits.{key} is required; unknown travel is never unlimited"
            )
        lo, hi = (float(v) for v in value)
        if not (math.isfinite(lo) and math.isfinite(hi)) or lo > hi:
            raise ConfigError(f"config.limits.{key} is not an ordered finite range")
    v_max = config.get("v_max")
    if not isinstance(v_max, Mapping):
        raise ConfigError("config.v_max is missing")
    for key in ("r_mm_s", "theta_rad_s", "h_mm_s"):
        _positive_number(v_max, key, "v_max")
    toolpath = config.get("toolpath")
    ring_overlap = 0.25
    if isinstance(toolpath, Mapping):
        ring_overlap = _non_negative(
            toolpath, "ring_overlap_mm", "toolpath", ring_overlap
        )
        _non_negative(toolpath, "shaft_clearance_tol_mm", "toolpath", 0.25)
        _non_negative(toolpath, "shaft_lateral_margin_mm", "toolpath", 0.0)
    if toolpath is not None:
        if not isinstance(toolpath, Mapping):
            raise ConfigError("config.toolpath must be an object")
        cell = _positive_number(toolpath, "heightmap_cell_mm", "toolpath")
        _positive_number(toolpath, "finish_arc_step_mm", "toolpath")
        _positive_number(toolpath, "finish_bridge_mm", "toolpath")
        fraction = float(toolpath.get("slow_feed_fraction", 0.5))
        if not math.isfinite(fraction) or not (0.0 < fraction <= 1.0):
            raise ConfigError(
                "config.toolpath.slow_feed_fraction must be in (0, 1]"
            )
        stepdown = _positive_number(toolpath, "rough_stepdown_mm", "toolpath")
        limit = heated - 2.0
        if stepdown > limit + 1e-9:
            raise ConfigError(
                "config.toolpath.rough_stepdown_mm must be <= heated_length_mm - 2 "
                f"({limit:g} mm); a deeper plunge buries the shaft"
            )
        _validate_stepover(toolpath, "toolpath", tool, ring_overlap)
        if cell <= 0.0:  # pragma: no cover - _positive_number already rejects it
            raise ConfigError("config.toolpath.heightmap_cell_mm must be positive")
    presets = config.get("presets", {})
    if isinstance(presets, Mapping):
        for name, preset in presets.items():
            if not isinstance(preset, Mapping):
                continue
            _positive_number(preset, "finish_stepover_mm", f"presets.{name}")
            _validate_stepover(preset, f"presets.{name}", tool, ring_overlap)
            if "rough_stepdown_mm" in preset:
                stepdown = float(preset["rough_stepdown_mm"])
                if stepdown > heated - 2.0 + 1e-9:
                    raise ConfigError(
                        f"config.presets.{name}.rough_stepdown_mm must be "
                        f"<= heated_length_mm - 2 ({heated - 2.0:g} mm)"
                    )
    logging_config = config.get("logging")
    if logging_config is not None:
        if not isinstance(logging_config, Mapping):
            raise ConfigError("config.logging must be an object")
        verbose_errors = logging_config.get("verbose_errors", True)
        if not isinstance(verbose_errors, bool):
            raise ConfigError("config.logging.verbose_errors must be a boolean")
    _validate_machine(config)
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

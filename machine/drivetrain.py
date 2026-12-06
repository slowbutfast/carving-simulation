"""Steps per unit derived from the drivetrain description, with provenance.

The committed numbers are estimates: every participating leaf carries
``verified``/``source`` in ``machine_config.json``. ``machine_calibration.json``
(measured on the machine) overlays a derived value and reports itself as the
source. Nothing here imports the generation stack or the server.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

CALIBRATION_PATH = Path(__file__).resolve().parent.parent / "machine_calibration.json"

AXES = ("r", "theta", "h")


@dataclass(frozen=True)
class AxisSteps:
    """One axis's steps per unit, where it came from, and whether it is measured."""

    axis: str
    steps_per_unit: float
    source: str
    verified: bool


def _value(leaf: Any) -> Any:
    """A provenance leaf's value, or a plain value passed through."""

    if isinstance(leaf, Mapping):
        return leaf["value"]
    return leaf


def load_calibration(path: str | Path | None = None) -> dict[str, Any]:
    """Read ``machine_calibration.json``; an absent file is an empty overlay."""

    location = Path(path) if path is not None else CALIBRATION_PATH
    if not location.exists():
        return {}
    with location.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    return data if isinstance(data, dict) else {}


def _calibration_entry(calibration: Mapping[str, Any] | None, axis: str) -> Mapping[str, Any] | None:
    if not calibration:
        return None
    entry = calibration.get(axis)
    if isinstance(entry, Mapping) and "steps_per_unit" in entry:
        return entry
    nested = calibration.get("axes")
    if isinstance(nested, Mapping):
        entry = nested.get(axis)
        if isinstance(entry, Mapping) and "steps_per_unit" in entry:
            return entry
    return None


def _derived(config: Mapping[str, Any], axis: str) -> tuple[float, str, bool]:
    drivetrain = config["machine"]["drivetrain"][axis]
    steps_per_rev = float(_value(drivetrain["steps_per_rev"]))
    microsteps = float(_value(drivetrain["microsteps"]))
    if axis == "h":
        value = steps_per_rev * microsteps / float(_value(drivetrain["lead_mm"]))
        parts = ("steps_per_rev", "microsteps", "lead_mm")
    elif axis == "r":
        per_rev = float(_value(drivetrain["belt_pitch_mm"])) * float(
            _value(drivetrain["pulley_teeth"])
        )
        value = steps_per_rev * microsteps / per_rev
        parts = ("steps_per_rev", "microsteps", "belt_pitch_mm", "pulley_teeth")
    else:
        ratio = float(_value(drivetrain["driven_teeth"])) / float(
            _value(drivetrain["pulley_teeth"])
        )
        value = steps_per_rev * microsteps * ratio / 360.0
        parts = (
            "steps_per_rev",
            "microsteps",
            "belt_pitch_mm",
            "pulley_teeth",
            "driven_teeth",
        )
    verified = all(bool(drivetrain[key].get("verified")) for key in parts)
    source = f"derived from machine.drivetrain.{axis}"
    return value, source, verified


def steps_per_unit(
    config: Mapping[str, Any],
    calibration: Mapping[str, Any] | str | Path | None = None,
) -> dict[str, AxisSteps]:
    """Steps per mm (r, h) or per degree (theta) for every axis."""

    if calibration is None:
        overlay = load_calibration()
    elif isinstance(calibration, Mapping):
        overlay = calibration
    else:
        overlay = load_calibration(calibration)

    result: dict[str, AxisSteps] = {}
    for axis in AXES:
        value, source, verified = _derived(config, axis)
        entry = _calibration_entry(overlay, axis)
        if entry is not None:
            value = float(entry["steps_per_unit"])
            verified = bool(entry.get("verified", False))
            source = "machine_calibration.json (measured)"
        result[axis] = AxisSteps(axis, value, source, verified)
    return result

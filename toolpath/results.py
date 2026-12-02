"""Result and report dataclasses returned by the pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from kinematics import Diagnostic


@dataclass
class ToolpathResult:
    frames: list[dict[str, Any]]
    diagnostics: list[Diagnostic] = field(default_factory=list)
    preset: str = "demo"
    roughing_frames: int = 0
    finishing_frames: int = 0
    unreachable_percent: float = 0.0
    rapid_frames: int = 0
    collision_events: list[dict[str, Any]] = field(default_factory=list)
    #: The whole :class:`CollisionEventLog` payload (``codes``/``events``).
    collision_log: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class GougeReport:
    """Run-grouped GOUGE events plus the single worst-depth diagnostic."""

    diagnostics: list[Diagnostic] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)

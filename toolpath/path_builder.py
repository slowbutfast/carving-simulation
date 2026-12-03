"""One emission API for a stage's parallel joint, rapid and stage lists."""

from __future__ import annotations

import math
from typing import Any, Iterable, Mapping

import numpy as np

import kinematics

from .joints import _joint, _tip_joint, validate_joint


class PathBuilder:
    """Owns a stage's ``joints``, ``rapid`` and ``stages`` lists.

    Every generated move appends to all three lists at once, so a stage can no
    longer let them drift apart.  ``move`` goes through :func:`_joint` and
    ``move_tip`` through :func:`_tip_joint`, which keeps the shared
    :class:`~kinematics.DiagnosticCollector` validation exactly where it is
    today.

    ``last_theta`` and ``last_sign`` mirror the serpentine state ``roughing``
    used to keep in local variables: the unwrapped angle and side of the last
    emitted move (``+1`` for ``rs >= 0``, ``-1`` otherwise).
    """

    def __init__(
        self,
        config: Mapping[str, Any],
        collector: kinematics.DiagnosticCollector | None = None,
    ) -> None:
        self.config = config
        self.collector = collector
        self.joints: list[dict[str, float]] = []
        self.rapid: list[bool] = []
        self.stages: list[str] = []
        self.last_theta = 0.0
        self.last_sign = 1.0

    def move(
        self,
        rs: float,
        theta: float,
        zs: float,
        phi: float,
        *,
        stage: str,
        rapid: bool,
    ) -> dict[str, float]:
        """Validate and append one wax-frame move; returns its joint."""

        joint = _joint(rs, theta, zs, phi, self.config, self.collector)
        self._append(joint, theta=theta, rs=rs, stage=stage, rapid=rapid)
        return joint

    def move_tip(
        self,
        tip: np.ndarray,
        phi: float,
        theta: float,
        *,
        stage: str,
        rapid: bool,
    ) -> dict[str, float]:
        """Validate and append one tip-pose move; returns its joint."""

        joint = _tip_joint(tip, phi, theta, self.config, self.collector)
        cos_t, sin_t = math.cos(theta), math.sin(theta)
        rs = float(tip[0]) * cos_t + float(tip[1]) * sin_t
        self._append(joint, theta=theta, rs=rs, stage=stage, rapid=rapid)
        return joint

    def move_joint(
        self,
        joint: Mapping[str, float],
        *,
        stage: str,
        rapid: bool,
    ) -> dict[str, float]:
        """Validate and append one raw machine joint; returns the appended copy.

        ``move`` and ``move_tip`` take wax poses; a caller that already holds a
        machine joint (the tilt-check sweep holds one pose and varies only
        ``phi``) passes it here. It is validated through the shared collector
        exactly like :func:`_joint`, with no wax-pose conversion.
        """

        copied = {key: float(joint[key]) for key in ("r", "theta", "h", "phi")}
        if self.collector is not None:
            self.collector.extend(validate_joint(self.collector, copied, self.config))
        self._append(
            copied,
            theta=copied["theta"],
            rs=self._wax_rs(copied),
            stage=stage,
            rapid=rapid,
        )
        return copied

    def extend_joints(
        self,
        joints: Iterable[Mapping[str, float]],
        *,
        stage: str,
        rapid: bool,
    ) -> None:
        """Append already-built joints (such as ``entry_moves``) without re-validating.

        The link helpers validated their joints when they built them; validating
        again would double the collector's counts and move the goldens.
        """

        for joint in joints:
            copied = dict(joint)
            self._append(
                copied,
                theta=copied["theta"],
                rs=self._wax_rs(copied),
                stage=stage,
                rapid=rapid,
            )

    def pop_last(self) -> dict[str, float]:
        """Remove the last move from all three lists; returns its joint.

        ``last_theta`` / ``last_sign`` are rewound to the previous move, so a
        caller that drops a move (finishing drops the end point of a run it
        cannot leave) leaves the builder in a consistent state.
        """

        joint = self.joints.pop()
        self.rapid.pop()
        self.stages.pop()
        if self.joints:
            previous = self.joints[-1]
            self.last_theta = previous["theta"]
            self.last_sign = 1.0 if self._wax_rs(previous) >= 0.0 else -1.0
        else:
            self.last_theta, self.last_sign = 0.0, 1.0
        return joint

    def as_lists(
        self,
    ) -> tuple[list[dict[str, float]], list[bool], list[str]]:
        """The three parallel lists the pipeline consumes today."""

        return self.joints, self.rapid, self.stages

    def _append(
        self,
        joint: dict[str, float],
        *,
        theta: float,
        rs: float,
        stage: str,
        rapid: bool,
    ) -> None:
        self.joints.append(joint)
        self.rapid.append(bool(rapid))
        self.stages.append(stage)
        self.last_theta = theta
        self.last_sign = 1.0 if rs >= 0.0 else -1.0

    def _wax_rs(self, joint: Mapping[str, float]) -> float:
        """Invert :func:`_joint`'s radial translation for an already-built joint."""

        offset = float(self.config["arm_radial_offset_mm"])
        pivot = float(self.config["pivot_to_tip_mm"])
        return float(joint["r"]) - offset - pivot * math.sin(float(joint["phi"]))

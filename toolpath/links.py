"""Vertical link moves shared by the toolpath stages.

With the wrist fixed at phi = 0 there are no radial or pitch-outside-stock
retracts: every transition is a vertical link. ``vertical_link`` lifts at the
current position to the safe plane, traverses there and descends onto the run.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .path_builder import PathBuilder


def _pose(values: Sequence[float]) -> tuple[float, float, float]:
    if isinstance(values, Mapping):  # pragma: no cover - convenience for callers
        return (float(values["rs"]), float(values["theta"]), float(values["zs"]))
    rs, theta, zs = values
    return (float(rs), float(theta), float(zs))


def vertical_link(
    builder: PathBuilder,
    start: Sequence[float],
    end: Sequence[float],
    *,
    z_safe: float,
    stage: str,
) -> None:
    """Append a lift, a rapid traverse and a descent, split at ``H_stock``.

    ``start`` and ``end`` are ``(r_s, theta, z_s)`` wax-frame poses. A segment
    whose tip is below ``H_stock`` is *inside the stock*: it is emitted
    non-rapid, because a rapid there would sweep the blade through wax (the
    blocked attempt's 401 ``RAPID_COLLISION`` runs). Only the parts at or above
    ``H_stock`` are rapid. The descent's destination is gated by the caller's
    shaft-clearance test; ``W`` only decreases, so checking it at the lowest
    pose covers the whole descent.
    """

    start_rs, start_theta, start_z = _pose(start)
    end_rs, end_theta, end_z = _pose(end)
    height = float(builder.config["stock"]["H_stock_mm"])

    # 1. Lift at the current (r, theta): the below-stock part is non-rapid.
    if float(start_z) < height - 1e-9:
        builder.move(start_rs, start_theta, height, 0.0, stage=stage, rapid=False)
    builder.move(start_rs, start_theta, float(z_safe), 0.0, stage=stage, rapid=True)

    # 2. Traverse in (r, theta) at the safe plane (above the stock).
    builder.move(end_rs, end_theta, float(z_safe), 0.0, stage=stage, rapid=True)

    # 3. Descend: rapid to the stock top, then non-rapid onto the run.
    if float(end_z) < height - 1e-9:
        builder.move(end_rs, end_theta, height, 0.0, stage=stage, rapid=True)
        builder.move(end_rs, end_theta, float(end_z), 0.0, stage=stage, rapid=False)
    else:
        builder.move(end_rs, end_theta, float(end_z), 0.0, stage=stage, rapid=False)


__all__ = ["vertical_link"]

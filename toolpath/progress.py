"""Phase weights and the per-phase progress reporter."""

from __future__ import annotations

from typing import Callable


#: Global weight of every phase that reports progress, measured by the
#: ``test-memory-scoping`` D7 probe on the sculpted ``base_head`` ``demo``
#: target (~246 s total): roughing 0.4%, finishing 75.0%, resample 12.8%,
#: trajectory 0.5%, gouges 11.4% and the post-gouge feed-direction pass.
#: ``sculpt`` (0.00 -> 0.01) and ``encode`` (0.98 -> 1.00) are emitted by
#: ``server.py``. This is the single table every local fraction maps through.
_PHASE_WEIGHTS: dict[str, tuple[float, float]] = {
    "roughing": (0.01, 0.02),
    "finishing": (0.02, 0.77),
    "resample": (0.77, 0.90),
    "trajectory": (0.90, 0.91),
    "gouges": (0.91, 0.97),
    "feed_class": (0.97, 0.98),
}


def _local_reporter(
    on_progress: Callable[[float, str], None] | None, message: str
) -> Callable[[float], None]:
    """Reporter for one phase's local ``[0.0, 1.0]`` progress.

    Clamps to the unit interval and drops repeated fractions, so a phase that
    reports at its loop boundaries always emits a ``0.0`` start and a ``1.0``
    end even when its loop never runs. A ``JobCancelled`` raised by the sink
    propagates unchanged: this is the cancellation boundary.
    """
    last = -1.0

    def report(fraction: float) -> None:
        nonlocal last
        if on_progress is None:
            return
        value = min(max(float(fraction), 0.0), 1.0)
        if value <= last:
            return
        last = value
        on_progress(value, message)

    return report

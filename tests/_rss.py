"""Peak-RSS sampler for tests that assert a memory budget.

``RssSampler`` polls ``/proc/self/statm`` every 10 ms on a daemon thread and keeps
the maximum. It deliberately does **not** reset ``VmHWM`` through
``/proc/self/clear_refs``: that also resets ``ru_maxrss``, which is what
``scripts/safe-test.sh`` reports as ``peak_rss_mb``, so a test that reset it would
blind the runner's budget gate for the rest of the process.

The phase probe (``tests/_phase_probe.py``) does use ``clear_refs``; it is a
measurement tool whose runner summary is documented as unreliable.
"""

from __future__ import annotations

import os
import threading
from types import TracebackType

_PAGE = os.sysconf("SC_PAGE_SIZE")


def rss_mb() -> float:
    with open("/proc/self/statm", encoding="ascii") as stream:
        return int(stream.read().split()[1]) * _PAGE / (1024 * 1024)


class RssSampler:
    """Context manager: ``peak_mb`` is the largest RSS seen while it was active."""

    def __init__(self, interval_s: float = 0.01) -> None:
        self.interval_s = interval_s
        self.start_mb = 0.0
        self.peak_mb = 0.0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _run(self) -> None:
        while not self._stop.wait(self.interval_s):
            self.peak_mb = max(self.peak_mb, rss_mb())

    def __enter__(self) -> "RssSampler":
        self.start_mb = self.peak_mb = rss_mb()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
        self.peak_mb = max(self.peak_mb, rss_mb())

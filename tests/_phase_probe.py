"""Runtime metrics probe for toolpath generation (toolpath-performance).

Not part of discovery (the module name does not match ``test*.py``) and skipped
unless ``RUN_PHASE_PROBE=1``. Run it through the guarded runner, which takes the
flock, applies the memory floor and caps the address space:

    RUN_PHASE_PROBE=1 PROBE_TARGET=base_head PROBE_LABEL=before \
        SAFE_TEST_AS_KB=6291456 scripts/safe-test.sh tests/_phase_probe.py

Environment:

``PROBE_TARGET``    ``base_head`` (default) | ``head_2`` | ``short_stock``
``PROBE_LABEL``     ``before`` | ``after`` | free text; part of the default output name
``PROBE_RUN``       run index, appended to the default output name (default ``1``)
``PROBE_COUNTERS``  ``1`` installs the workload-counter shim (wall times of such a run
                    are *not* comparable; take timings from a clean run)
``PROBE_ENGINE``    ``trimesh`` | ``bucketed``: force ``inside_test.ENGINE`` (the rollback
                    capture; the default is the module's own setting)
``PHASE_PROBE_OUT`` output JSON (default ``openspec/changes/toolpath-memory/
                    metrics-<label>-<target>-<run>.json``)

One full ``generate_synthetic_carve_path`` runs, and its progress callbacks mark the
phase boundaries (``roughing``, ``finishing``, ``resample``, ``trajectory``,
``gouges``, ``feed_class`` -- the weight table's phases). Each phase records wall
time, RSS before/after, **per-phase peak RSS** (``VmHWM`` reset at phase start via
``/proc/self/clear_refs``; a 10 ms sampler when that is unavailable), the progress
cadence and the workload-counter deltas from ``tests/_probe_shim.py``. The result's
golden digest (``tests/_golden.py``) is written alongside.
"""

from __future__ import annotations

import contextlib
import datetime
import importlib.metadata
import json
import os
import resource
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import face_sculpt  # noqa: E402
import kinematics  # noqa: E402
import toolpath_sim  # noqa: E402
from tests import _golden, _probe_shim  # noqa: E402
from tests._fixtures import legacy_cylinder_config  # noqa: E402

SLIDERS = {"nose": 1.0, "chin": 0.6, "brow": 0.4}
PRESET = "demo"
SCHEMA = "toolpath-performance-metrics/1"
PHASES = ("roughing", "finishing", "resample", "trajectory", "gouges", "feed_class")


def rss_mb() -> float:
    with open("/proc/self/statm", encoding="ascii") as stream:
        pages = int(stream.read().split()[1])
    return pages * os.sysconf("SC_PAGE_SIZE") / (1024 * 1024)


def hwm_mb() -> float:
    with open("/proc/self/status", encoding="ascii") as stream:
        for line in stream:
            if line.startswith("VmHWM:"):
                return int(line.split()[1]) / 1024
    return rss_mb()


def lifetime_peak_mb() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


class PeakMeter:
    """Per-phase peak RSS: ``clear_refs`` + ``VmHWM``, else a 10 ms sampler."""

    def __init__(self) -> None:
        self.method = "clear_refs"
        self._sampled = 0.0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        try:
            self.reset()
            if hwm_mb() > rss_mb() + 64:  # reset did not take effect
                raise OSError("VmHWM did not reset")
        except OSError:
            self.method = "sampler_10ms"
            self._thread = threading.Thread(target=self._sample, daemon=True)
            self._thread.start()

    def _sample(self) -> None:
        while not self._stop.wait(0.01):
            self._sampled = max(self._sampled, rss_mb())

    def reset(self) -> None:
        if self.method == "clear_refs":
            with open("/proc/self/clear_refs", "w", encoding="ascii") as stream:
                stream.write("5")
        else:
            self._sampled = rss_mb()

    def peak(self) -> float:
        if self.method == "clear_refs":
            return hwm_mb()
        return max(self._sampled, rss_mb())

    def close(self) -> None:
        self._stop.set()


class PhaseRecorder:
    """Turns ``on_progress(phase, fraction, message)`` into per-phase metrics."""

    def __init__(self, meter: PeakMeter) -> None:
        self.meter = meter
        self.phases: list[dict[str, Any]] = []
        self._open: dict[str, Any] | None = None
        self._stamps: list[float] = []
        self._counters_at_open: dict[str, dict[str, float]] = {}

    def __call__(self, phase: str, fraction: float, message: str) -> None:
        now = time.perf_counter()
        if self._open is None or self._open["phase"] != phase:
            self._close(now)
            self._begin(phase, now)
        self._stamps.append(now)

    def _begin(self, phase: str, now: float) -> None:
        _probe_shim.begin_phase()
        self.meter.reset()
        self._counters_at_open = _probe_shim.snapshot()
        self._stamps = []
        self._open = {"phase": phase, "start": now, "rss_before_mb": rss_mb()}

    def _close(self, now: float) -> None:
        if self._open is None:
            return
        opened = self._open
        stamps = self._stamps
        gaps = [b - a for a, b in zip(stamps, stamps[1:])]
        if stamps:
            gaps.append(now - stamps[-1])  # last callback -> phase end
        gaps.sort()
        p95 = gaps[min(len(gaps) - 1, int(0.95 * len(gaps)))] if gaps else 0.0
        self.phases.append(
            {
                "phase": opened["phase"],
                "wall_s": round(now - opened["start"], 3),
                "rss_before_mb": round(opened["rss_before_mb"], 1),
                "rss_after_mb": round(rss_mb(), 1),
                "peak_mb": round(self.meter.peak(), 1),
                "progress": {
                    "callbacks": len(stamps),
                    "max_gap_s": round(gaps[-1], 3) if gaps else 0.0,
                    "p95_gap_s": round(p95, 3),
                },
                "counters": _probe_shim.delta(
                    _probe_shim.snapshot(), self._counters_at_open
                ),
            }
        )
        self._open = None

    def finish(self) -> None:
        self._close(time.perf_counter())


def _git(*args: str) -> str:
    try:
        return subprocess.run(
            ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def _mem_limit_mb() -> float | None:
    for path in (
        "/sys/fs/cgroup/memory.max",
        "/sys/fs/cgroup/memory/memory.limit_in_bytes",
    ):
        try:
            raw = Path(path).read_text(encoding="ascii").strip()
        except OSError:
            continue
        if raw.isdigit() and int(raw) < 1 << 60:
            return round(int(raw) / (1024 * 1024), 1)
    return None


def _mem_available_mb() -> float | None:
    try:
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            if line.startswith("MemAvailable:"):
                return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        return None
    return None


def _version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def environment(mesh: Any, meter: PeakMeter) -> dict[str, Any]:
    try:
        import inside_test

        engine = str(getattr(inside_test, "ENGINE", "trimesh"))
    except ImportError:
        engine = "trimesh"
    return {
        "git_commit": _git("rev-parse", "HEAD"),
        "git_dirty": bool(_git("status", "--porcelain", "--untracked-files=no")),
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(
            timespec="seconds"
        ),
        "cpu_count": os.cpu_count(),
        "mem_limit_mb": _mem_limit_mb(),
        "mem_available_start_mb": _mem_available_mb(),
        "python": sys.version.split()[0],
        "numpy": _version("numpy"),
        "trimesh": _version("trimesh"),
        "rtree": _version("rtree"),
        "mesh_faces": int(len(mesh.faces)),
        "mesh_vertices": int(len(mesh.vertices)),
        "peak_method": meter.method,
        "inside_engine": engine,
        "address_space_cap_kb": os.environ.get("SAFE_TEST_AS_KB"),
    }


def build_target(name: str) -> tuple[Any, dict[str, Any], str]:
    """``(mesh, config, description)`` for one probe target."""

    if name == "base_head":
        # Pinned (`legacy_cylinder_config`): the goldens must not follow a later
        # change to the default stock shape or target mesh.
        config = legacy_cylinder_config()
        config["target_mesh"] = None
        config = kinematics.load_config(config)
        base = face_sculpt.load_base_head(config)
        mesh = face_sculpt.apply_facial_modifications(base, SLIDERS, config).mesh
        assert mesh is not None
        return mesh, config, "presets/base_head.stl (sculpted)"
    if name == "head_2":
        config = legacy_cylinder_config()
        return face_sculpt.load_base_head(config), config, "presets/head_2.stl"
    if name == "short_stock":
        from tests._fixtures import short_stock_config, short_stock_target

        config = short_stock_config()
        return short_stock_target(config, SLIDERS), config, "40 mm short-stock fixture"
    if name == "demo_head_box":
        # The committed default configuration: the placed face-up bust on the
        # 100 x 120 x 56 box stock, `demo` preset.
        from tests._fixtures import box_stock

        config = legacy_cylinder_config()
        target = dict(config.get("target_mesh") or {})
        target["path"] = "presets/demo_head.stl"
        config["target_mesh"] = target
        config["stock"] = box_stock()
        config = kinematics.load_config(config)
        return face_sculpt.load_base_head(config), config, "presets/demo_head.stl (placed)"
    raise ValueError(f"unknown PROBE_TARGET {name!r}")


@unittest.skipUnless(
    os.environ.get("RUN_PHASE_PROBE") == "1", "set RUN_PHASE_PROBE=1"
)
class PhaseProbe(unittest.TestCase):
    def test_phase_probe(self):
        target = os.environ.get("PROBE_TARGET", "base_head")
        label = os.environ.get("PROBE_LABEL", "unlabelled")
        run = os.environ.get("PROBE_RUN", "1")
        suffix = "-counters" if os.environ.get("PROBE_COUNTERS") == "1" else ""
        out = Path(
            os.environ.get(
                "PHASE_PROBE_OUT",
                ROOT
                / "openspec"
                / "changes"
                / "toolpath-memory"
                / f"metrics-{label}-{target}-{run}{suffix}.json",
            )
        )

        mesh, config, description = build_target(target)
        forced_engine = os.environ.get("PROBE_ENGINE")
        if forced_engine:
            import inside_test

            inside_test.ENGINE = forced_engine  # process-local; the rollback capture
        meter = PeakMeter()
        recorder = PhaseRecorder(meter)
        env = environment(mesh, meter)
        start_rss = rss_mb()

        # Wall times are only comparable between *clean* runs: the shim's sampled
        # broad-phase replay does real work on the full-size head. Counters are
        # therefore taken in a separate PROBE_COUNTERS=1 run, flagged below.
        instrumented = os.environ.get("PROBE_COUNTERS") == "1"
        env["instrumented"] = instrumented
        with _probe_shim.install() if instrumented else contextlib.nullcontext():
            started = time.perf_counter()
            result = toolpath_sim.generate_synthetic_carve_path(
                mesh, config, preset=PRESET, on_progress=recorder
            )
            total = time.perf_counter() - started
            recorder.finish()
        meter.close()

        phases = recorder.phases
        wall_sum = sum(phase["wall_s"] for phase in phases) or 1.0
        for phase in phases:
            phase["share_pct"] = round(100.0 * phase["wall_s"] / wall_sum, 1)

        digest = _golden.digest_result(result)
        payload = {
            "schema": SCHEMA,
            "label": label,
            "run": run,
            "target": target,
            "mesh": description,
            "sliders": SLIDERS if target in ("base_head", "short_stock") else None,
            "preset": PRESET,
            "environment": env,
            "totals": {
                "wall_s": round(total, 3),
                "phase_wall_sum_s": round(wall_sum, 3),
                "frames": len(result.frames),
                "unreachable_percent": result.unreachable_percent,
                "rss_at_start_mb": round(start_rss, 1),
                # The true process peak is the largest per-phase VmHWM peak.
                # ru_maxrss (and so the runner's peak_rss_mb) is derived from the
                # same high-water mark that clear_refs resets per phase, so after
                # the last reset it only covers the final phase: informational.
                "process_peak_mb": max(phase["peak_mb"] for phase in phases),
                "ru_maxrss_after_resets_mb": round(lifetime_peak_mb(), 1),
                "collision_events": len(result.collision_events),
            },
            "phases": phases,
            "digest": digest,
        }
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

        print(f"\nphase probe [{label}/{target}#{run}] -> {out}")
        print(f"digest {digest['sha256'][:16]}  frames {digest['frame_count']}  engine {env['inside_engine']}")
        print(
            f"{'phase':<12}{'wall_s':>9}{'share%':>8}{'rss_before':>12}"
            f"{'rss_after':>11}{'peak_mb':>10}{'max_gap_s':>11}"
        )
        for phase in phases:
            print(
                f"{phase['phase']:<12}{phase['wall_s']:>9}{phase['share_pct']:>8}"
                f"{phase['rss_before_mb']:>12}{phase['rss_after_mb']:>11}"
                f"{phase['peak_mb']:>10}{phase['progress']['max_gap_s']:>11}"
            )
        print(
            f"total {payload['totals']['wall_s']} s, process peak "
            f"{payload['totals']['process_peak_mb']} MiB (max phase VmHWM; the "
            "runner's peak_rss_mb is unreliable after per-phase resets)"
        )

        # Every non-baseline capture is also a regression check against the
        # committed golden, which was taken on the unmodified code.
        golden_path = ROOT / "tests" / "fixtures" / f"golden_{target}.json"
        if label != "before" and golden_path.exists():
            golden = json.loads(golden_path.read_text(encoding="utf-8"))
            problems = _golden.compare(digest, golden)
            print("golden: " + ("IDENTICAL to the pre-change output" if not problems else "MISMATCH"))
            for problem in problems:
                print("  " + problem)
            self.assertEqual(problems, [], "toolpath differs from the golden digest")


if __name__ == "__main__":
    unittest.main()

"""cProfile of one full toolpath generation (toolpath-performance, task 1.4).

Not part of discovery; skipped unless ``RUN_PROFILE_PROBE=1``. Run it through the
runner::

    RUN_PROFILE_PROBE=1 PROBE_TARGET=head_2 PROFILE_OUT=<file.txt> \
        scripts/safe-test.sh tests/_profile_probe.py

It answers "where does the time go" with measurements instead of reading the
source: the report lists the top functions by own time and by cumulative time,
and the share of total time spent in the inside test (``Trimesh.contains``), in
trimesh's ray broad phase (``ray_triangle_candidates``) and in ``rtree``.
cProfile slows pure-Python code, so shares are indicative; wall times belong to
``tests/_phase_probe.py``.
"""

from __future__ import annotations

import cProfile
import io
import os
import pstats
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import toolpath_sim  # noqa: E402
from tests._phase_probe import build_target  # noqa: E402

WATCH = (
    ("inside test (Trimesh.contains)", "contains_points"),
    ("trimesh ray broad phase", "ray_triangle_candidates"),
    ("trimesh ray narrow phase", "ray_triangle_id"),
    ("rtree intersection", "intersection"),
    ("resample: _subdivide_segment", "_subdivide_segment"),
    ("resample: max_engaged_displacement", "max_engaged_displacement"),
    ("tool_model.body_penetrates", "body_penetrates"),
    ("tool_model._pose_body_points", "_pose_body_points"),
    ("tool_model._head_points", "_head_points"),
    ("toolpath_sim.place_on_contact", "place_on_contact"),
    ("kinematics.validate_joints", "validate_joints"),
    ("toolpath_sim.section_polylines", "section_polylines"),
    ("toolpath_sim.exit_moves", "exit_moves"),
    ("toolpath_sim._gouge_at_pose", "_gouge_at_pose"),
)


@unittest.skipUnless(
    os.environ.get("RUN_PROFILE_PROBE") == "1", "set RUN_PROFILE_PROBE=1"
)
class ProfileProbe(unittest.TestCase):
    def test_profile(self):
        target = os.environ.get("PROBE_TARGET", "head_2")
        out = Path(
            os.environ.get(
                "PROFILE_OUT",
                ROOT / "openspec" / "changes" / "toolpath-memory" / f"profile-before-{target}.txt",
            )
        )
        mesh, config, description = build_target(target)

        profiler = cProfile.Profile()
        profiler.enable()
        result = toolpath_sim.generate_synthetic_carve_path(mesh, config, preset="demo")
        profiler.disable()

        stats = pstats.Stats(profiler)
        total = stats.total_tt
        lines = [
            f"profile of {target} ({description}), preset demo",
            f"frames {len(result.frames)}, profiled total {total:.1f} s (cProfile overhead included)",
            "",
            "watched functions (cumulative seconds / share of profiled total / calls):",
        ]
        by_name: dict[str, tuple[float, int]] = {}
        for (filename, _line, name), (cc, nc, tt, ct, _callers) in stats.stats.items():
            best = by_name.get(name, (0.0, 0))
            if ct > best[0]:
                by_name[name] = (ct, nc)
        for label, name in WATCH:
            ct, calls = by_name.get(name, (0.0, 0))
            lines.append(f"  {label:<40}{ct:>9.1f} s{100.0 * ct / total:>7.1f} %{calls:>12} calls")
        for title, sort in (("by own time", "tottime"), ("by cumulative time", "cumulative")):
            buffer = io.StringIO()
            pstats.Stats(profiler, stream=buffer).strip_dirs().sort_stats(sort).print_stats(28)
            lines += ["", f"top 28 {title}:", buffer.getvalue()]
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("\n".join(lines[:22]))
        print(f"\nfull report -> {out}")


if __name__ == "__main__":
    unittest.main()

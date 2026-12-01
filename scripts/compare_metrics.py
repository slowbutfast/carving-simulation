"""Before/after runtime-metrics comparison for the toolpath-performance change.

    python scripts/compare_metrics.py > comparison.md

Reads the metrics JSON written by ``tests/_phase_probe.py`` and ``tests/_inside_bench.py``
under ``openspec/changes/toolpath-memory/`` and prints the Markdown tables for
``verification.md``: end-to-end (E), per-phase (P), workload counters (W) and the
inside-test micro-benchmark (B). Nothing here is hand-typed: every cell is computed from
a committed JSON file, and the table says which files it used.

Conventions: ``before`` is the unmodified code (clean runs, no counter shim); ``after``
is the final code; several runs are summarised as ``median (min-max)``.
"""

from __future__ import annotations

import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHANGE = ROOT / "openspec" / "changes" / "toolpath-memory"
PHASES = ("roughing", "finishing", "resample", "trajectory", "gouges", "feed_class")
BEFORE_ENGINE_LABEL = "trimesh (unchunked)"


def load(name: str) -> dict:
    return json.loads((CHANGE / name).read_text(encoding="utf-8"))


def runs(label: str, target: str, count: int, suffix: str = "") -> list[dict]:
    found = []
    for index in range(1, count + 1):
        path = CHANGE / f"metrics-{label}-{target}-{index}{suffix}.json"
        if path.exists():
            found.append(json.loads(path.read_text(encoding="utf-8")))
    return found


def phase(run: dict, name: str) -> dict:
    return next(item for item in run["phases"] if item["phase"] == name)


def process_peak(run: dict) -> float:
    totals = run["totals"]
    # The first baseline run was captured when ``process_peak_mb`` still meant the
    # lifetime ru_maxrss (unreliable after per-phase resets); its max_phase_peak_mb is
    # the same quantity the later runs call process_peak_mb.
    if "max_phase_peak_mb" in totals:
        return totals["max_phase_peak_mb"]
    return totals["process_peak_mb"]


def summary(values: list[float], digits: int = 2) -> str:
    if len(values) == 1:
        return f"{values[0]:.{digits}f}"
    return (
        f"{statistics.median(values):.{digits}f} "
        f"({min(values):.{digits}f}-{max(values):.{digits}f})"
    )


def ratio(before: list[float], after: list[float]) -> str:
    low, high = statistics.median(after), statistics.median(before)
    if low <= 0:
        return "n/a"
    return f"{high / low:.1f}x" if high >= low else f"{low / high:.2f}x slower"


def row(*cells: object) -> str:
    return "| " + " | ".join(str(cell) for cell in cells) + " |"


def main() -> None:
    before = runs("before", "base_head", 2)
    after = runs("after", "base_head", 3)
    before_counters = load("metrics-before-base_head-1-counters.json")
    after_counters = load("metrics-after-base_head-1-counters.json")
    rollback = load("metrics-after-rollback-base_head-1.json")
    out: list[str] = []

    digest_before = {run["digest"]["sha256"] for run in before}
    digest_after = {run["digest"]["sha256"] for run in after}
    golden = json.loads((ROOT / "tests/fixtures/golden_base_head.json").read_text())["sha256"]
    out += [
        "### Output identity (base_head `demo`)",
        "",
        row("Check", "Result"),
        row("---", "---"),
        row("Two **before** runs produce the same digest", "yes" if len(digest_before) == 1 else "NO"),
        row("All **after** runs equal the before digest", "yes" if digest_after == digest_before else "NO"),
        row("Digest", f"`{next(iter(digest_after))[:16]}…` (golden `{golden[:16]}…`)"),
        row("Instrumented (counter) runs equal it", "yes" if before_counters["digest"]["sha256"] == after_counters["digest"]["sha256"] == golden else "NO"),
        row("`ENGINE = \"trimesh\"` rollback run equals it", "yes" if rollback["digest"]["sha256"] == golden else "NO"),
        row("Frames / unreachable %", f"{after[0]['totals']['frames']} / {after[0]['totals']['unreachable_percent']:.6f}"),
        "",
        f"Sources: before `metrics-before-base_head-{{1,2}}.json` ({len(before)} runs), after `metrics-after-base_head-{{1,2,3}}.json` ({len(after)} runs), "
        "counters `metrics-{before,after}-base_head-1-counters.json`, rollback `metrics-after-rollback-base_head-1.json`.",
        "",
        "### E. End to end (base_head `demo`, clean runs)",
        "",
        row("ID", "Metric", "Before", "After", "Ratio", "Gate / expectation", "Result"),
        row("---", "---", "---", "---", "---", "---", "---"),
    ]
    totals_b = [r["totals"]["wall_s"] for r in before]
    totals_a = [r["totals"]["wall_s"] for r in after]
    out.append(row("E1", "Total wall (s)", summary(totals_b), summary(totals_a), ratio(totals_b, totals_a), "reported", "—"))
    peaks_b = [process_peak(r) for r in before]
    peaks_a = [process_peak(r) for r in after]
    out.append(
        row("E2", "Process peak RSS (MiB, max per-phase VmHWM)", summary(peaks_b, 1), summary(peaks_a, 1), ratio(peaks_b, peaks_a),
            "<= 1,536", "PASS" if max(peaks_a) <= 1536 else "FAIL")
    )
    out.append(row("E3", "Output digest", "`" + next(iter(digest_before))[:12] + "…`", "`" + next(iter(digest_after))[:12] + "…`", "—", "identical",
                   "PASS" if digest_before == digest_after else "FAIL"))
    summary_equal = all(a["digest"]["summary"] == before[0]["digest"]["summary"] and a["digest"]["collision_events_per_code"] == before[0]["digest"]["collision_events_per_code"] and a["digest"]["diagnostic_codes"] == before[0]["digest"]["diagnostic_codes"] for a in after)
    out.append(row("E4", "Frames, unreachable %, diagnostics, collision events per code", "recorded", "equal" if summary_equal else "DIFFERENT", "—", "equal", "PASS" if summary_equal else "FAIL"))

    out += ["", "### P. Per phase (base_head `demo`, clean runs)", "",
            row("ID", "Phase", "Before", "After", "Ratio", "Gate / expectation", "Result"),
            row("---", "---", "---", "---", "---", "---", "---")]
    expectation = {"finishing": 3.0, "resample": 5.0, "gouges": 10.0}
    for name in PHASES:
        wb = [phase(r, name)["wall_s"] for r in before]
        wa = [phase(r, name)["wall_s"] for r in after]
        want = expectation.get(name)
        verdict = "—"
        note = "reported"
        if want is not None:
            note = f">= {want:.0f}x faster (expectation)"
            verdict = "met" if statistics.median(wb) / statistics.median(wa) >= want else "MISSED"
        out.append(row("P1", f"{name} wall (s)", summary(wb), summary(wa), ratio(wb, wa), note, verdict))
    for name in PHASES:
        pb = [phase(r, name)["peak_mb"] for r in before]
        pa = [phase(r, name)["peak_mb"] for r in after]
        gate = "<= 512" if name == "finishing" else "reported"
        verdict = ("PASS" if max(pa) <= 512 else "FAIL") if name == "finishing" else "—"
        out.append(row("P2", f"{name} peak RSS (MiB)", summary(pb, 1), summary(pa, 1), ratio(pb, pa), gate, verdict))
    for name in PHASES:
        sb = [phase(r, name)["share_pct"] for r in before]
        sa = [phase(r, name)["share_pct"] for r in after]
        out.append(row("P4", f"{name} share of wall (%)", summary(sb, 1), summary(sa, 1), "—", "feeds `_PHASE_WEIGHTS` follow-up", "—"))
    for name in PHASES:
        gb = [phase(r, name)["progress"]["max_gap_s"] for r in before]
        ga = [phase(r, name)["progress"]["max_gap_s"] for r in after]
        if name == "finishing":
            gate, verdict = "<= before", "PASS" if max(ga) <= min(gb) else "FAIL"
        elif name in ("resample", "gouges"):
            gate, verdict = "<= 2 s", "PASS" if max(ga) <= 2.0 else "FAIL"
        else:
            gate, verdict = "reported", "—"
        out.append(row("P5", f"{name} longest gap between progress callbacks (s)", summary(gb, 3), summary(ga, 3), ratio(gb, ga), gate, verdict))
    rss_b = [(phase(r, "finishing")["rss_before_mb"], phase(r, "finishing")["rss_after_mb"]) for r in before]
    rss_a = [(phase(r, "finishing")["rss_before_mb"], phase(r, "finishing")["rss_after_mb"]) for r in after]
    out.append(row("P3", "finishing RSS before -> after (MiB)", "; ".join(f"{a:.0f}->{b:.0f}" for a, b in rss_b), "; ".join(f"{a:.0f}->{b:.0f}" for a, b in rss_a), "—", "reported", "—"))

    out += ["", "### W. Workload counters (base_head `demo`, one instrumented run each)", "",
            "Before: probe shim around `Trimesh.contains` (candidate pairs sampled from 10 of 184 finishing calls and scaled). After: `inside_test`'s own counters (exact).", "",
            row("ID", "Counter", "Phase", "Before", "After"), row("---", "---", "---", "---", "---")]

    def counter(run: dict, name: str, group: str, key: str) -> float:
        return phase(run, name)["counters"][group][key]

    for name in ("finishing", "gouges"):
        for wid, label, key in (("W1", "inside-test calls", "calls"), ("W2", "points queried", "points"), ("W2", "points inside the AABB", "in_aabb_points"),
                                ("W3", "max points in one call", "max_points_in_call"), ("W4", "candidate (ray, triangle) pairs", "candidate_pairs_est"),
                                ("W4", "max pairs in one call", "max_pairs_in_call_est"), ("W5", "points delegated to trimesh", "degenerate_points")):
            b = counter(before_counters, name, "inside_test", key)
            a = counter(after_counters, name, "inside_test", key)
            out.append(row(wid, label, name, f"{b:,.0f}", f"{a:,.0f}"))
    fin_a = counter(after_counters, "finishing", "inside_test", "in_aabb_points") + counter(after_counters, "gouges", "inside_test", "in_aabb_points")
    deg_a = counter(after_counters, "finishing", "inside_test", "degenerate_points") + counter(after_counters, "gouges", "inside_test", "degenerate_points")
    out.append(row("W5", "delegation rate (%) of in-AABB points", "both", "n/a", f"{100.0 * deg_a / max(fin_a, 1):.4f}"))
    out.append(row("W6", "index builds (whole run)", "—", "n/a", f"{sum(counter(after_counters, n, 'inside_test', 'index_builds') for n in PHASES):.0f}"))
    for key, label in (("input_segments", "input segments"), ("endpoint_fk_evaluations", "endpoint FK evaluations"), ("max_depth", "max bisection depth"), ("segments_at_depth_cap", "nodes at the depth cap")):
        out.append(row("W7", label, "resample", f"{counter(before_counters, 'resample', 'resample', key):,.0f}", f"{counter(after_counters, 'resample', 'resample', key):,.0f}"))
    out.append(row("W8", "exact signed_distance calls", "gouges", f"{counter(before_counters, 'gouges', 'gouge', 'exact_distance_calls'):,.0f}", f"{counter(after_counters, 'gouges', 'gouge', 'exact_distance_calls'):,.0f}"))

    bench_b, bench_a = load("bench-before.json"), load("bench-after.json")
    out += ["", "### B. Inside-test micro-benchmark (sculpted base_head, 20,000 uniform points)", "",
            row("ID", "Metric", "Before", "After", "Gate / expectation", "Result"), row("---", "---", "---", "---", "---", "---")]
    t, bk = bench_a["B1_trimesh"], bench_a["B1_bucketed"]
    out.append(row("B1", "Throughput (points/s)", f"{bench_b['B1_trimesh']['points_per_s']:,.0f} (trimesh)", f"{bk['points_per_s']:,.0f} (bucketed)", ">= 50x", f"{bk['speedup_vs_trimesh']}x " + ("PASS" if bk["speedup_vs_trimesh"] >= 50 else "FAIL")))
    a2 = bench_a["B2_bucketed_alloc"]
    flat = (a2["200000"]["peak_alloc_mib"] - a2["10000"]["peak_alloc_mib"]) * (1 << 20) <= 200000 + (32 << 20)
    out.append(row("B2", "Per-call allocation, bucketed at 10k / 200k points (MiB)", "n/a", f"{a2['10000']['peak_alloc_mib']} / {a2['200000']['peak_alloc_mib']}", "flat (spec)", "PASS" if flat else "FAIL"))
    tri = bench_b["B2_trimesh_unchunked_alloc"]
    out.append(row("B2", "Per-call allocation, trimesh unchunked at 250 / 500 / 1,000 / 2,000 points (MiB)", " / ".join(str(tri[k]["peak_alloc_mib"]) for k in ("250", "500", "1000", "2000")), "—", "documents the spike", f"{tri['2000']['bytes_per_pair']} B per candidate pair"))
    c3 = bench_b["B3_trimesh_candidates_per_ray"]
    out.append(row("B3", "Candidates per ray: trimesh broad phase mean / p95 / max", f"{c3['mean']} / {c3['p95']:.0f} / {c3['max']}", "—", "recorded", "—"))
    out.append(row("B3", "Candidate pairs per in-AABB point: trimesh / bucketed", f"{c3['pairs'] / (c3['rays'] / 2):.0f}", f"{bk['candidate_pairs'] / bench_a['points_in_aabb']:.1f}", "recorded", "—"))
    b4 = bench_a["B4_index"]
    out.append(row("B4", "Bucket index: build ms / bytes / cells / mean & max triangles per non-empty cell", "n/a", f"{b4['build_ms']} / {b4['bytes']:,} / {b4['cells']} / {b4['mean_triangles_per_nonempty_cell']} & {b4['max_triangles_per_cell']}", "< 1 MiB", "PASS" if b4["bytes"] < 1 << 20 else "FAIL"))
    out.append(row("B5", "Mismatches vs trimesh", "—", bench_a["B5_mismatches"], "0", "PASS" if bench_a["B5_mismatches"] == 0 else "FAIL"))

    out += ["", "### Other targets (clean runs, one each)", "",
            row("Target", "Total before (s)", "Total after (s)", "Ratio", "Finishing peak before -> after (MiB)", "Digest"), row("---", "---", "---", "---", "---", "---")]
    for target in ("head_2", "short_stock"):
        b = runs("before", target, 1)[0]
        a = runs("after", target, 1)[0]
        out.append(row(target, b["totals"]["wall_s"], a["totals"]["wall_s"], ratio([b["totals"]["wall_s"]], [a["totals"]["wall_s"]]),
                       f"{phase(b, 'finishing')['peak_mb']} -> {phase(a, 'finishing')['peak_mb']}",
                       "identical" if a["digest"]["sha256"] == b["digest"]["sha256"] else "DIFFERENT"))

    out += ["", "### Rollback path (`ENGINE = \"trimesh\"`, base_head `demo`, all other optimisations active)", "",
            row("Phase", "Wall (s)", "Peak RSS (MiB)", "Longest progress gap (s)"), row("---", "---", "---", "---")]
    for name in PHASES:
        p = phase(rollback, name)
        out.append(row(name, p["wall_s"], p["peak_mb"], p["progress"]["max_gap_s"]))
    out.append(row("**total**", rollback["totals"]["wall_s"], rollback["totals"]["process_peak_mb"], "—"))
    print("\n".join(out))


if __name__ == "__main__":
    main()

"""Extract committed golden digest records from probe metrics files.

    python scripts/extract_golden.py <label> [--change <name>] [--reason <text>]

Reads ``openspec/changes/<name>/metrics-<label>-<target>-1.json`` for each target
and writes ``tests/fixtures/golden_<target>.json`` with provenance. `<name>`
defaults to ``toolpath-memory``, the change that first captured the digests
(now archived).

A change that intentionally alters the toolpath re-captures the goldens with
``label=after`` and ``--change <its-name>``; each record then names the change
and why the output moved. A change that does not declare an output change must
never run this. Run it once, on the unmodified code (``label=before``), only for
a fresh baseline.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHANGES_ROOT = ROOT / "openspec" / "changes"
FIXTURE_DIR = ROOT / "tests" / "fixtures"
TARGETS = ("base_head", "head_2", "short_stock", "demo_head_box")
DEFAULT_CHANGE = "toolpath-memory"


def _sources(change: str, label: str) -> list[tuple[str, Path]]:
    directory = CHANGES_ROOT / change
    return [
        (target, directory / f"metrics-{label}-{target}-1.json")
        for target in TARGETS
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("label", nargs="?", default="before")
    parser.add_argument(
        "--change",
        default=DEFAULT_CHANGE,
        help="change directory under openspec/changes (default: %(default)s)",
    )
    parser.add_argument(
        "--reason",
        default=None,
        help="why the output changed; default names the change",
    )
    args = parser.parse_args(argv)

    sources = _sources(args.change, args.label)
    missing = [source for _target, source in sources if not source.exists()]
    if missing:
        for source in missing:
            print(f"extract_golden: missing source file {source}", file=sys.stderr)
        return 1

    reason = args.reason or f"intentional output change: {args.change}"
    for target, source in sources:
        data = json.loads(source.read_text(encoding="utf-8"))
        record = dict(data["digest"])
        record["captured_from"] = {
            "target": target,
            "source": source.name,
            "label": data["label"],
            "change": args.change,
            "reason": reason,
            "git_commit": data["environment"]["git_commit"],
            "timestamp_utc": data["environment"]["timestamp_utc"],
            "inside_engine": data["environment"]["inside_engine"],
        }
        out = FIXTURE_DIR / f"golden_{target}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(record, indent=1, sort_keys=True) + "\n", encoding="utf-8"
        )
        try:
            shown = out.relative_to(ROOT)
        except ValueError:
            shown = out
        print(
            f"{target:<12}{record['sha256'][:16]}  frames {record['frame_count']:>6}  "
            f"{out.stat().st_size // 1024} KiB -> {shown}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

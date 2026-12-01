"""Extract committed golden digest records from probe metrics files.

    python scripts/extract_golden.py <label>

Reads ``openspec/changes/toolpath-memory/metrics-<label>-<target>-1.json`` for each
target and writes ``tests/fixtures/golden_<target>.json`` with provenance. Run it
once, on the unmodified code (``label=before``): the goldens are the pre-change
output every later step is compared against, so they must never be regenerated
from optimised code.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHANGE = ROOT / "openspec" / "changes" / "toolpath-memory"
TARGETS = ("base_head", "head_2", "short_stock")


def main(label: str) -> None:
    for target in TARGETS:
        source = CHANGE / f"metrics-{label}-{target}-1.json"
        data = json.loads(source.read_text(encoding="utf-8"))
        record = dict(data["digest"])
        record["captured_from"] = {
            "target": target,
            "source": source.name,
            "label": data["label"],
            "git_commit": data["environment"]["git_commit"],
            "timestamp_utc": data["environment"]["timestamp_utc"],
            "inside_engine": data["environment"]["inside_engine"],
        }
        out = ROOT / "tests" / "fixtures" / f"golden_{target}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(record, indent=1, sort_keys=True) + "\n", encoding="utf-8"
        )
        print(
            f"{target:<12}{record['sha256'][:16]}  frames {record['frame_count']:>6}  "
            f"{out.stat().st_size // 1024} KiB -> {out.relative_to(ROOT)}"
        )


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "before")

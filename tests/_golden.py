"""Canonical digests of a ``ToolpathResult`` (toolpath-performance, task 1.3).

The optimisation work must leave the generated toolpath byte-identical. This
module turns a result into a small JSON-able record that can be committed and
compared without storing every frame:

* ``sha256`` -- one hash over every section, in a fixed order;
* ``sections`` -- a hash per section (``summary``, ``diagnostics``,
  ``collision_log``, ``frames``) so a mismatch names *what* differs;
* ``frame_blocks`` -- a hash per ``FRAME_BLOCK`` consecutive frames, so a
  mismatch in ``frames`` names the first differing frame range.

Frames are hashed one at a time (``json.dumps`` of a single dict) because the
full serialisation of an 85k-frame result is hundreds of MiB.

Floats serialise through ``json`` (``float.__repr__``), which round-trips an
IEEE double exactly, so equal digests mean bit-equal numbers.

Bump ``CANONICAL_VERSION`` only when this serialisation changes; a golden record
with another version is rejected rather than compared.

Platform. The committed goldens were captured on aarch64 (Linux 5.15, NumPy 2.4, trimesh
5.2). Digests compare IEEE doubles bit for bit, and NumPy's SIMD ``sin``/``cos`` and
BLAS ``dot`` rounding can differ on another CPU or build, so a red golden test on a new
machine is not by itself a regression: run ``test_numpy_trig_matches_libm_on_this_machine``
first. If that is red too, recapture the goldens *from the unmodified code* on that
platform (``scripts/extract_golden.py``); never from the optimised code.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import math
from typing import Any, Iterable

import numpy as np

CANONICAL_VERSION = 1
#: Frames per ``frame_blocks`` entry.
FRAME_BLOCK = 64


def _plain(value: Any) -> Any:
    """Reduce numpy/dataclass values to plain JSON types, deterministically."""

    if isinstance(value, np.ndarray):
        return [_plain(item) for item in value.tolist()]
    if isinstance(value, np.generic):
        return _plain(value.item())
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return _plain(dataclasses.asdict(value))
    if hasattr(value, "as_dict") and callable(value.as_dict):
        return _plain(value.as_dict())
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, float) and not math.isfinite(value):
        # JSON has no NaN/inf; keep them distinguishable and stable.
        return {"__nonfinite__": repr(value)}
    return value


def canonical_json(value: Any) -> str:
    """One canonical line: sorted keys, no whitespace, plain types."""

    return json.dumps(_plain(value), sort_keys=True, separators=(",", ":"))


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _summary(result: Any) -> dict[str, Any]:
    return {
        "preset": result.preset,
        "frames": len(result.frames),
        "roughing_frames": result.roughing_frames,
        "finishing_frames": result.finishing_frames,
        "unreachable_percent": result.unreachable_percent,
        "rapid_frames": result.rapid_frames,
    }


def _frame_hashes(frames: Iterable[Any]) -> tuple[str, list[str], int]:
    """Whole-frames hash, per-block hashes and the frame count."""

    whole = hashlib.sha256()
    blocks: list[str] = []
    block = hashlib.sha256()
    in_block = 0
    count = 0
    for frame in frames:
        line = canonical_json(frame).encode("utf-8")
        whole.update(line)
        whole.update(b"\n")
        block.update(line)
        block.update(b"\n")
        in_block += 1
        count += 1
        if in_block == FRAME_BLOCK:
            blocks.append(block.hexdigest())
            block = hashlib.sha256()
            in_block = 0
    if in_block:
        blocks.append(block.hexdigest())
    return whole.hexdigest(), blocks, count


def digest_result(result: Any) -> dict[str, Any]:
    """The committed record for one ``ToolpathResult``."""

    summary = _summary(result)
    diagnostics = [_plain(item) for item in result.diagnostics]
    collision_log = _plain(result.collision_log)
    frames_sha, blocks, count = _frame_hashes(result.frames)
    sections = {
        "summary": _sha(canonical_json(summary)),
        "diagnostics": _sha(canonical_json(diagnostics)),
        "collision_log": _sha(canonical_json(collision_log)),
        "frames": frames_sha,
    }
    overall = _sha(
        "\n".join(f"{name}={sections[name]}" for name in sorted(sections))
    )
    events_per_code: dict[str, int] = {}
    for event in collision_log.get("events", []) if isinstance(collision_log, dict) else []:
        code = str(event.get("code"))
        events_per_code[code] = events_per_code.get(code, 0) + 1
    return {
        "canonical_version": CANONICAL_VERSION,
        "sha256": overall,
        "sections": sections,
        "frame_block": FRAME_BLOCK,
        "frame_blocks": blocks,
        "frame_count": count,
        "summary": summary,
        "diagnostic_codes": sorted(item["code"] for item in diagnostics),
        "collision_events_per_code": dict(sorted(events_per_code.items())),
    }


def compare(actual: dict[str, Any], golden: dict[str, Any]) -> list[str]:
    """Human-readable differences; an empty list means byte-identical."""

    if golden.get("canonical_version") != actual.get("canonical_version"):
        return [
            "canonical version differs: "
            f"{golden.get('canonical_version')} vs {actual.get('canonical_version')}"
        ]
    if actual["sha256"] == golden["sha256"]:
        return []
    problems = [f"sha256 differs: {actual['sha256'][:16]} vs golden {golden['sha256'][:16]}"]
    for name in sorted(golden["sections"]):
        if actual["sections"].get(name) != golden["sections"][name]:
            problems.append(f"section {name!r} differs")
    for key in ("summary", "diagnostic_codes", "collision_events_per_code"):
        if actual.get(key) != golden.get(key):
            problems.append(f"{key}: {actual.get(key)!r} vs golden {golden.get(key)!r}")
    block = golden.get("frame_block", FRAME_BLOCK)
    for index, (a, g) in enumerate(
        zip(actual["frame_blocks"], golden["frame_blocks"])
    ):
        if a != g:
            problems.append(
                f"first differing frame block: frames {index * block}.."
                f"{(index + 1) * block - 1}"
            )
            break
    else:
        if actual["frame_count"] != golden["frame_count"]:
            problems.append(
                f"frame count {actual['frame_count']} vs golden {golden['frame_count']}"
            )
    return problems


def assert_matches(actual: dict[str, Any], golden: dict[str, Any]) -> None:
    problems = compare(actual, golden)
    if problems:
        raise AssertionError("toolpath differs from golden:\n  " + "\n  ".join(problems))

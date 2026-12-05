## ADDED Requirements

### Requirement: Golden digests are re-captured only by an output-changing change
A change whose specs intentionally alter toolpath output SHALL re-capture all three golden digests (`base_head`, `head_2`, `short_stock`) with `scripts/extract_golden.py`, which SHALL accept `--change <name>` (default `toolpath-memory`, for archived provenance) and read `openspec/changes/<name>/metrics-<label>-<target>-1.json`. Each re-captured `tests/fixtures/golden_<target>.json` SHALL record `captured_from.change` and `captured_from.reason`. The re-capture SHALL happen only after the change's behaviour tests pass. A change that does not declare an output change SHALL NOT modify any golden fixture.

#### Scenario: Re-captured golden names its change
- **WHEN** `tilt-check-sweep` re-captures the goldens
- **THEN** each `tests/fixtures/golden_<target>.json` has `captured_from.change == "tilt-check-sweep"` and a non-empty `captured_from.reason`, and the default and heavy tiers pass against the new digests

#### Scenario: Default provenance still resolves
- **WHEN** `scripts/extract_golden.py before` runs with no `--change`
- **THEN** it reads from the `toolpath-memory` location as before, or exits non-zero naming the missing file if that directory has been archived

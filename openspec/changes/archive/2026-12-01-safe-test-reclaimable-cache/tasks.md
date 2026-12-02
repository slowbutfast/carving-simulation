## 1. Test Scaffolding (TDD)

- [x] 1.1 Extend the `write_cgroup_v1` / `write_cgroup_v2` fixtures with optional `active` and `mapped` GiB arguments (omitted keys stay absent)
- [x] 1.2 Add failing tests for unmapped active cache (v1 and v2, expecting 5120 MiB) and for the mapped > active clamp

## 2. Runner

- [x] 2.1 In `scripts/safe-test.sh`, compute `reclaimable = inactive + max(0, active − mapped)` for v1 (`total_*`) and v2 (`active_file`, `file_mapped`), and use it in place of `inactive`
- [x] 2.2 Update the header comment of `scripts/safe-test.sh` to name the reclaimable-cache rule

## 3. Verification & Empirical Audit

- [x] 3.1 Run `scripts/safe-test.sh tests/test_safe_test_runner.py` and the default tier; confirm clean passes and record the live `available_mb` against a hand computation
  - Done 2026-12-01 (from PR #7): `tests/test_safe_test_runner.py` 18 OK; default tier 238 OK through the patched runner. Hand computation from `memory.stat` (limit 12,288, usage 9,113, inactive_file 1,616, active_file 3,929, mapped_file 616 MiB): reclaimable = 1,616 + max(0, 3,929 - 616) = 4,928; available = 12,288 - (9,113 - 4,928) = **8,103 MiB**, against the runner's `available_mb=8098` (hand computations 8,103 before and 8,110 after the run: live drift; the old inactive-only formula gives ~4,790).
- [x] 3.2 Populate verification.md with the Requirement Adherence Matrix, resolved assumptions and verbatim execution logs

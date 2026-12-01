## 1. Test Scaffolding (TDD)

- [x] 1.1 Extend the `write_cgroup_v1` / `write_cgroup_v2` fixtures with optional `active` and `mapped` GiB arguments (omitted keys stay absent)
- [x] 1.2 Add failing tests for unmapped active cache (v1 and v2, expecting 5120 MiB) and for the mapped > active clamp

## 2. Runner

- [x] 2.1 In `scripts/safe-test.sh`, compute `reclaimable = inactive + max(0, active − mapped)` for v1 (`total_*`) and v2 (`active_file`, `file_mapped`), and use it in place of `inactive`
- [x] 2.2 Update the header comment of `scripts/safe-test.sh` to name the reclaimable-cache rule

## 3. Verification & Empirical Audit

- [ ] 3.1 Run `scripts/safe-test.sh tests/test_safe_test_runner.py` and the default tier; confirm clean passes and record the live `available_mb` against a hand computation
- [x] 3.2 Populate verification.md with the Requirement Adherence Matrix, resolved assumptions and verbatim execution logs

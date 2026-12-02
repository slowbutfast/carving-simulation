## Requirement Adherence Audit Matrix

| Requirement / Scenario | Evidence | Result |
| :--- | :--- | :--- |
| Item 2: `reclaimable = inactive + max(0, active − mapped)`, v1 keys | `scripts/safe-test.sh` `reclaimable()` with `total_*` keys; `test_cgroup_v1_credits_unmapped_active_page_cache` → `available_mb=5120` | PASS |
| Item 2: v2 keys (`active_file`, `file_mapped`) | `test_cgroup_v2_credits_unmapped_active_page_cache` → `available_mb=5120` | PASS |
| Item 2: missing keys count as 0 | Existing `test_cgroup_v1_subtracts_reclaimable_page_cache` / `_v2_` (fixtures without active/mapped) still give `available_mb=9216` | PASS |
| Scenario: Page cache is not counted as used | As above | PASS |
| Scenario: Unmapped active file cache is not counted as used | The two new tests above | PASS |
| Scenario: Mapped pages exceeding active pages credit nothing extra | `test_mapped_pages_beyond_active_credit_nothing_extra` → `available_mb=5120` | PASS |
| Scenarios: lock, low memory, runaway allocation, targeted runs, `MemAvailable` fallback, cap-coupled floor, budget, summary line | Existing cases in `tests/test_safe_test_runner.py`, unchanged and passing | PASS |
| Default-tier run before a PR | Not run in this session; the change touches only the runner, and its suite is above | PENDING (run before opening the PR) |

## Resolved assumptions

- The live runner reading matches a hand computation from `memory.stat`: hand 7,721 MiB
  vs runner 7,725 MiB, with drift between the two reads (2026-11-30).
- The `MemAvailable` minimum did not bind (host `MemAvailable` was above the cgroup
  figure).

## Execution log (verbatim)

Old runner, before the change (same container, minutes earlier):

```text
safe-test: available_mb=4522 threshold_mb=4608
```

Hand computation and patched runner:

```text
hand: old=4569 new=7721
safe-test: available_mb=7725 threshold_mb=4608
Ran 18 tests in 6.407s
OK
safe-test: status=0 peak_rss_mb=83 wall_s=6 tier=default
```

TDD note: the old runner refused to start (4,522 < 4,608), so the new tests could not
be observed failing against the old formula through the mandated runner. They were run
only against the patched runner.

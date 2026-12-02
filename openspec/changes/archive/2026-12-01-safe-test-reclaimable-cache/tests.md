## Automated Tests

- `scripts/safe-test.sh tests/test_safe_test_runner.py`:
  - **New, v1:** with `limit 12, usage 11, inactive 1, active 4, mapped 1` (GiB), the
    runner prints `available_mb=5120`.
  - **New, v2:** the same figures through `memory.max` / `memory.current` / `inactive_file`
    / `active_file` / `file_mapped` print `available_mb=5120`.
  - **New, mapped > active:** `limit 12, usage 9, inactive 2, active 1, mapped 2` prints
    `available_mb=5120`, so the active term is clamped at 0.
  - **Unchanged:** the existing v1/v2 cases (`available_mb=9216`) still pass with
    fixtures that omit the active/mapped keys. So do the `MemAvailable` fallback, the
    cap-coupled floor, the low-memory exit 75, the lock, the budget and the summary-line
    cases.
- `scripts/safe-test.sh` (default tier, once before the PR): must pass with
  `peak_rss_mb <= 1536` and `wall_s <= 600`.

## Manual Verification

- **Live container reading:**
  - **WHEN** `scripts/safe-test.sh tests/test_safe_test_runner.py` runs on this container
  - **THEN** the printed `available_mb` matches a hand computation from
    `/sys/fs/cgroup/memory/memory.{limit_in_bytes,usage_in_bytes,stat}` using the new
    formula, within the drift between the two reads (tens of MiB)

## MODIFIED Requirements

### Requirement: Serialised, memory-guarded test runner
`scripts/safe-test.sh` SHALL be executable and SHALL:
1. take an exclusive `flock` on `/tmp/carving-sim-test.lock` (override `SAFE_TEST_LOCK`), waiting up to `SAFE_TEST_LOCK_WAIT_S` (default 3600) and printing a waiting message, then exit 75 if it never gets the lock;
2. after acquiring the lock, compute available memory as `limit − (usage − reclaimable)`, where `reclaimable = inactive_file + max(0, active_file − mapped_file)`: cgroup v1 uses `memory.limit_in_bytes`, `memory.usage_in_bytes`, `total_inactive_file`, `total_active_file` and `total_mapped_file`; cgroup v2 uses `memory.max`, `memory.current`, `inactive_file`, `active_file` and `file_mapped`; a missing `memory.stat` key counts as 0. Without a cgroup limit, fall back to `/proc/meminfo` `MemAvailable`. Take the minimum with `MemAvailable` when a cgroup limit exists, and refuse to start (exit 75) below `SAFE_TEST_MIN_AVAIL_MB` (default 4608);
3. run Python tests with `ulimit -v ${SAFE_TEST_AS_KB:-4194304}`, `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1` and `MALLOC_ARENA_MAX=2`, through `.venv/bin/python -m unittest`;
4. accept zero or more test targets: `tests/<file>.py` paths become dotted module names, and dotted `module.Class.test` names pass through; with no targets it discovers `tests/`;
5. accept `--node` to run `npm run test:node` under the same lock and memory check, without `ulimit -v` and with `NODE_OPTIONS=--max-old-space-size=2048`;
6. print one summary line `safe-test: status=<rc> peak_rss_mb=<n> wall_s=<n> tier=<default|heavy>`.

#### Scenario: Concurrent runs queue instead of overlapping
- **WHEN** two `scripts/safe-test.sh` invocations start together
- **THEN** the second prints `waiting for /tmp/carving-sim-test.lock` and starts only after the first exits, with no overlap in their run windows

#### Scenario: Low memory refuses to start
- **WHEN** available memory is below `SAFE_TEST_MIN_AVAIL_MB`
- **THEN** the runner prints the measured available MiB and the threshold, runs no tests, releases the lock and exits 75

#### Scenario: Page cache is not counted as used
- **WHEN** a cgroup v1 fixture reports `limit = 12 GiB`, `usage = 9 GiB` and `total_inactive_file = 6 GiB`
- **THEN** available memory is computed as 9 GiB, not 3 GiB

#### Scenario: Unmapped active file cache is not counted as used
- **WHEN** a cgroup v1 fixture reports `limit = 12 GiB`, `usage = 11 GiB`, `total_inactive_file = 1 GiB`, `total_active_file = 4 GiB` and `total_mapped_file = 1 GiB`
- **THEN** available memory is computed as 5 GiB (`12 − (11 − (1 + 3))`), not 2 GiB
- **AND** the same figures under cgroup v2 (`inactive_file`, `active_file`, `file_mapped`) also give 5 GiB

#### Scenario: Mapped pages exceeding active pages credit nothing extra
- **WHEN** a cgroup v1 fixture reports `total_active_file = 1 GiB` and `total_mapped_file = 2 GiB`
- **THEN** the active term contributes 0 and only `total_inactive_file` is credited

#### Scenario: A runaway allocation fails the test, not the container
- **WHEN** a Python test allocates past `SAFE_TEST_AS_KB`
- **THEN** that test errors with `MemoryError`, the runner exits non-zero, and no process outside the runner is OOM-killed

#### Scenario: Targeted file runs
- **WHEN** `scripts/safe-test.sh tests/test_tool_model.py` runs
- **THEN** only `test_tool_model` executes under the lock and caps

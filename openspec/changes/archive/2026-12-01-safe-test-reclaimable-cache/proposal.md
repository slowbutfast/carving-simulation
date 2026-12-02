## Why

`scripts/safe-test.sh` counts *active* file cache as used memory. On the shared 12 GiB
container that is about 3–4 GiB of pages the kernel would reclaim the moment a test
allocates. The `toolpath-memory` baseline probe needs 6,656 MiB available and was
refused at 2,266 MiB, while about 3.3 GiB of unmapped active cache sat in the cgroup
(research.md, Verified facts). Raising the container limit was rejected for host-safety
reasons, so the runner's measurement has to be accurate instead.

## What Changes

- The runner's available-memory calculation treats **reclaimable file cache**
  (`inactive_file + max(0, active_file − mapped_file)`) as free, for both cgroup v1 and
  v2. Today it credits only `inactive_file`.
- Missing `memory.stat` keys still read as 0, so environments that report no
  active/mapped figures behave exactly as before.
- Unchanged: the floor (`SAFE_TEST_MIN_AVAIL_MB`, default 4608), the cap-coupled floor,
  the `MemAvailable` minimum, exit codes, and the output lines.

## Capabilities

### New Capabilities
- None.

### Modified Capabilities
- `test-resource-budget`: item 2 of the requirement "Serialised, memory-guarded test
  runner" changes its available-memory formula. A scenario is added for unmapped active
  cache.

## Impact

- **Code:** the Python block in `scripts/safe-test.sh`.
- **Tests:** `tests/test_safe_test_runner.py` gets active/mapped fixture support and two
  new cases (v1 and v2). The existing cases are unchanged.
- **Behaviour:** on this container, available memory rises from 5,141 to about
  8,453 MiB at the time of writing. Other sessions may see their cold file cache evicted
  during heavy runs (a performance cost only).
- **Docs:** none. AGENTS.md's "less than 4.5 GiB available" stays true.

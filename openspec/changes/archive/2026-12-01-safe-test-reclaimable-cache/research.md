## Source material

### 2026-11-30 — Blocked baseline capture (`toolpath-memory`, worktree session)

The implementing session reported, verbatim: "`scripts/safe-test.sh` exits 75: `only
2339 MiB available (< 4608 MiB)`. … The runner treats active page cache as used, so the
4.5 GiB of it counts against us. It's stable, so waiting won't help."

### 2026-11-30 — Developer decisions

- Raising the 12 GiB container limit was rejected. `.devcontainer/devcontainer.json`
  (lines 32–46) records why: the host needs about 1.7 GiB, and a 14 GiB cap would leave
  it less than that, so the host itself would start OOM-killing sshd/dockerd.
- The developer approved closing stale processes, then said: "do this and option 2",
  where Option 2 is counting unmapped active file cache as reclaimable in the runner.

### Raised but not acted on

| Item | Why not |
| :--- | :--- |
| Lowering `SAFE_TEST_MIN_AVAIL_MB` | Forbidden by AGENTS.md; the floor is unchanged here |
| `drop_caches` | Needs root; the container user is uid 1001 with no sudo |
| Raising the container memory limit | Host-safety reasons above |
| Shrinking the heavy tier's 8 GiB address-space cap | Belongs after `toolpath-memory` lands, once peak RSS is measured |

## Glossary

| Term | Means | Does NOT mean |
| :--- | :--- | :--- |
| reclaimable file cache | Page-cache pages the kernel can drop without writing anything or unmapping a live process: inactive file pages plus active file pages not mapped by any process | All of `cache`; anonymous memory; `shmem` |
| mapped file pages | File pages currently mapped into some process (binaries, shared libraries, mmapped files): `total_mapped_file` (v1), `file_mapped` (v2) | Pages that are only cached |
| available (runner) | `limit − (usage − reclaimable)`, capped at `MemAvailable` | Free memory (`MemFree`) |

## External research

| Source | What it establishes | Licence | Accessed |
| :--- | :--- | :--- | :--- |
| Linux kernel docs, `Documentation/admin-guide/cgroup-v1/memory.rst` | `memory.stat` exposes `total_active_file`, `total_inactive_file` and `total_mapped_file`; active pages are moved to the inactive list under reclaim pressure | GPL-2.0 (docs, study only) | 2026-11-30 |
| Linux kernel docs, `Documentation/admin-guide/cgroup-v2.rst` | v2 `memory.stat` exposes `active_file`, `inactive_file` and `file_mapped` | GPL-2.0 (docs, study only) | 2026-11-30 |

## Candidate tech

| Option | Decision | Reason | Date |
| :--- | :--- | :--- | :--- |
| `inactive + max(0, active − mapped)` | **Adopted** | Credits only pages reclaimable without unmapping a live process. Subtracting *all* mapped pages (including inactive mapped ones) from active under-credits, which errs safe | 2026-11-30 |
| `inactive + active` (all file cache) | Rejected | Would credit binaries and libraries that running sessions need; evicting them causes refault storms | 2026-11-30 |
| A fraction of active (e.g. 50%) | Rejected | Arbitrary; no kernel basis | 2026-11-30 |
| A balloon allocation to force reclaim before measuring | Rejected | Games the measurement and evicts other sessions' cache whether or not a run needs the room | 2026-11-30 |

## Patterns adopted

- The "available = limit − (usage − reclaimable)" shape already used by the runner,
  widened to the same unmapped-file-cache notion the kernel uses for reclaim. Lands in the
  Python block of `scripts/safe-test.sh`.

## Verified facts

| Claim | Value | How verified | Date | Volatility |
| :--- | :--- | :--- | :--- | :--- |
| Container is cgroup v1 with a 12 GiB limit | `memory.limit_in_bytes = 12884901888` | Read `/sys/fs/cgroup/memory/` | 2026-11-30 | stable |
| v1 `memory.stat` exposes the needed keys | `total_active_file`, `total_inactive_file`, `total_mapped_file` present | Read `memory.stat` | 2026-11-30 | stable |
| Active file cache dominated the shortfall | Before the process cleanup: active 4,325 MiB, mapped 994 MiB, inactive 1,816 MiB, runner available 2,266 MiB | Read `memory.stat` and computed the runner formula by hand | 2026-11-30 | decays |
| After the stale-process cleanup | runner available 5,141 MiB; under the new formula 8,453 MiB (active 3,914, mapped 602, inactive 1,586) | Same method | 2026-11-30 | decays |
| Current spec pins the old formula | `test-resource-budget`, Requirement "Serialised, memory-guarded test runner", item 2 and scenario "Page cache is not counted as used" | Read the spec | 2026-11-30 | stable |
| Existing runner fixtures omit the active/mapped keys | `write_cgroup_v1` / `write_cgroup_v2` write only `cache`/`anon` and inactive | Read `tests/test_safe_test_runner.py:72-101` | 2026-11-30 | stable |
| The `MemAvailable` minimum stays in force | host `MemAvailable` ≈ 11.4 GB > 8.4 GB, so the cgroup figure binds today | Read `/proc/meminfo` | 2026-11-30 | decays |

## Unverified assumptions

- Reclaiming ~3 GiB of other sessions' unmapped cache causes no user-visible slowdown
  beyond some re-reads. Checking would mean timing another session's workload during a
  heavy run, which isn't worth it: the cost is performance only, never an OOM.

## Superseded claims

| Belief | Why wrong | Replaced by |
| :--- | :--- | :--- |
| "Page cache excluded" (spec scenario title) means the runner excludes all reclaimable cache | It excluded only the inactive list; active unmapped cache counted as used | Requirement item 2 as modified by this change |

## Links out

- `openspec/specs/test-resource-budget/spec.md`
- `.devcontainer/devcontainer.json` (container memory rationale; outside this repo)
- `openspec/changes/toolpath-memory/` (the blocked consumer)

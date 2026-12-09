# Verification: fix-floating-rig-parts-and-wax-islands

## Executive Summary & Environment

Slices B (ghosts hidden by default) and C (wax island culling) are implemented and verified. Slice A (switch link data) has its rule change and tests committed, but the generated artifacts (`static/models/*.glb`, `machine_geometry.json`) could not be regenerated: `.venv/bin/python -c "import OCP"` fails with `ModuleNotFoundError`. Nothing was hand-edited and nothing was installed. Three tests that read the regenerated data remain red by design (see matrix); the one browser-lane rig test that depends on regenerated GLBs is red for the same reason.

Environment: Linux container, `.venv` Python without OCP, Node lane with cached Chromium rev 1255 (browser smoke test passed). Heavy tier was refused by the runner (exit 75, 5.3 GB available, floor 9.2 GB), not run.

## Requirement Adherence Audit Matrix

### machine-cad-model

| Scenario | Verifying test | Status |
|---|---|---|
| Unknown and placeholder parts are reported | `test_machine_cad.test_unknown_and_placeholder_parts_are_reported_by_name`, `test_link_counts_sum_to_295` | pass (unchanged) |
| New CAD part without a rule surfaces as unassigned | `test_machine_cad_extract.TestSwitchRoleRules.test_unpinned_switch_instance_is_unassigned_and_reported`; OCP-gated `test_unmatched_part_surfaces_as_unassigned` | pass / skipped (OCP) |
| Limit switches follow the link they are mounted on | `test_machine_cad.test_limit_switches_follow_the_link_they_are_mounted_on` | RED, blocked on OCP regeneration |
| Mounted parts sit with their mounting part | `test_machine_cad_extract.TestMountedPartsPlacement` (GLB bounds) | RED, blocked on OCP regeneration |
| A generic prefix rule cannot reassign a pinned instance | `TestSwitchRoleRules.test_no_generic_switch_prefix_rule`, `test_pinned_instance_rules_resolve_first` | pass |
| Per-link counts still sum to the STEP total | `test_per_link_counts_match_the_switch_reassignment`, `test_link_counts_sum_to_295`, `test_cold_tool_shank_stays_unassigned` | counts test RED (OCP); other two pass |

### volumetric-wax-viewer

| Scenario | Verifying test | Status |
|---|---|---|
| Unassigned ghosts hidden by default | `test_cad_rig.mjs` "unassigned ghosts are hidden by default..." (aria-pressed follows `!ghostsVisible` in `studio/scene.js`, checked by reading) | pass |
| Clicking the note shows and hides ghosts | same test (`setGhostVisible` true/false, ghost material) | pass |
| Switches move with their link | `test_cad_rig.mjs` "each Switch_SS-5GL mesh moves with the link..." | RED, blocked on OCP regeneration (fails: `Switch_SS-5GL:1 did not follow the z link`) |
| Severed pocket disappears | `test_wax_islands.mjs` "an enclosed pocket is culled..." | pass |
| Attached material untouched | "attached-only carving reports no islands..." | pass |
| Severing in one chunk updates a different chunk | "severing in one chunk re-meshes a different chunk", "an island that empties a whole chunk still ships an empty payload" | pass |
| Scrub back restores the pocket | "scrubbing back to a snapshot restores the pocket", "restoring a snapshot that already contains an island culls it again" | pass |
| Default demo carved to the end has no islands in the mesh | headless audit below (9 islands, `data` unchanged) | pass (ad-hoc script, not a committed test) |
| No base voxel disables culling | "nothing is culled when no base voxel is solid" | pass |
| (design) normals parity, meshAll == incremental, voxel() unchanged, 60 ms budget | corresponding tests in `test_wax_islands.mjs` | pass |

## Resolved Assumptions & Empirical Proof

- Headless audit on the `head_2` demo response (grid 128): viewer semantics (`auditAll: false`) halts at frame 19349 of 96577, 0 islands. `auditAll: true`: 9 islands / 28 voxels omitted, `core.data` bit-identical before and after refresh and `meshAll`, 317194 triangles (325440 without full path).
- `refreshConnectivity()` timing on the demo-carved 128^3 grid: 41, 25, 21, 20.5, 20.5 ms (cold first call to steady state), budget 60 ms. The coarsened fallback was not needed. In the unit test (synthetic spiral carve, 661k solid voxels): 28 to 59 ms across lane runs on a loaded box, so the test takes the best of three.
- Worker backward seek: `wax_worker.js` only meshes through `core.meshDirtyChunks()` and rewinds with `core.restore()`; `wax_sdf.js` only applies payloads. No bypass found; no change needed. `resetCarve()` goes through `_initialize()`, which resets the mask.
- `Dowel_3x37` left unassigned (open question for the maintainer).
- Island cause (missed overlaps vs genuine severing) remains unproven; the cull is correct either way.

## Nomenclature & Code Symbol Audit

- link: `static|orbit|z|radial|tilt` role; `unassigned` ghosts hang under `static` (`unassignedGroup`).
- ghost (`CadCarverRig.ghostsVisible`, unassigned parts) is distinct from `#showGhost` (target-face ghost); only the former changed.
- island: solid component (SDF < 0) not 6-connected to base voxels; `islandStats() -> { islands, voxels }`.
- base voxels: solid voxels of the lowest stock layer.
- Symbols added: `ISLAND_EPSILON`, `cullIslands`, `_attached`, `refreshConnectivity`, `meshVoxel`, `_meshQuery`, `_sample`, `_floodSolid`, `_markDirtyWide`, `islandStats`, `_emittedChunks`.

## Deviations from the specs / architecture

1. Seed layer: the grid is usually aligned so a layer lies exactly at z = 0, where the initial SDF is `0 + 1e-3` (not solid). "First layer with z >= 0" would therefore have no seeds and silently disable culling. The seed layer is the first layer with `z > 1e-3` (first layer whose stock SDF can be negative).
2. `meshDirtyChunks()` now ships an empty payload for a chunk that previously had triangles and now has none; otherwise a chunk whose only surface was an island kept its stale mesh in the renderer. Chunks never emitted are still skipped, so existing output is unchanged.
3. Mask-diff dirtying uses a wider neighbourhood than `_markDirty` (normals sample two voxels beyond the cell) and leaves `_allDirty` untouched so a `restore()` still meshes everything.
4. `_gradient` reads through a shared `_sample(x,y,z,masked)` (also used by `query`) instead of calling `query`, so normals see the same effective values.
5. A raw `node --test tests/test_cad_rig.mjs` was run once while diagnosing a test (outside `safe-test.sh`); every recorded result below is from `safe-test.sh`.

## Verbatim Execution Logs

```
$ scripts/safe-test.sh tests/test_machine_cad.py tests/test_machine_cad_extract.py   (red phase, before rule edit)
FAILED (failures=6, skipped=4)
safe-test: status=1 peak_rss_mb=90 wall_s=1 tier=default

$ scripts/safe-test.sh tests/test_machine_cad.py tests/test_machine_cad_extract.py   (after rule edit)
FAIL: test_limit_switches_follow_the_link_they_are_mounted_on
FAIL: test_per_link_counts_match_the_switch_reassignment
FAIL: test_switches_and_stops_sit_with_their_mounting_link
Ran 33 tests in 0.579s
FAILED (failures=3, skipped=4)
safe-test: status=1 peak_rss_mb=90 wall_s=1 tier=default

$ scripts/safe-test.sh --node   (red phase: before ghost default and core changes)
# tests 80  # pass 76  # fail 3   (ghost test, switch test, tests/test_wax_islands.mjs import failure)
safe-test: status=1 peak_rss_mb=804 wall_s=315 tier=default

$ scripts/safe-test.sh --node   (final)
not ok 8 - each Switch_SS-5GL mesh moves with the link it is mounted on
# refreshConnectivity 128^3: 30.8 ms (budget 60 ms)
# tests 90
# pass 88
# fail 1
safe-test: status=1 peak_rss_mb=798 wall_s=319 tier=default

$ scripts/safe-test.sh   (default tier)
FAIL: test_limit_switches_follow_the_link_they_are_mounted_on
FAIL: test_per_link_counts_match_the_switch_reassignment
FAIL: test_switches_and_stops_sit_with_their_mounting_link
Ran 471 tests in 343.063s
FAILED (failures=3, skipped=26)
safe-test: status=1 peak_rss_mb=749 wall_s=344 tier=default

$ RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=8388608 SAFE_TEST_MIN_AVAIL_MB=9216 SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh
safe-test: available_mb=5374 threshold_mb=9216
safe-test: only 5374 MiB available (< 9216 MiB); refusing to run     (exit 75, not a test failure)
```

Default tier: peak_rss_mb 749 <= 1536; wall_s 344 <= 600. Golden fixtures untouched (no planner/Python runtime change).

## Outstanding

- Task 2.2/2.3/2.4: run `python scripts/extract_machine.py` on a machine with `requirements-cad.txt`, commit regenerated artifacts; this turns the four red tests green.
- Heavy tier on a machine with >= 9.2 GB available.
- Task 5.2 screenshots (frame 0 vs end at 3x, ghost toggle): manual maintainer review.

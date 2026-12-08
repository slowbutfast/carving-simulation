## 1. Test Scaffolding (TDD)

- [x] 1.1 In `tests/test_machine_cad.py`, add failing tests: `Switch_SS-5GL:1/:2` in `z`, `:3` in `orbit`, none in `static`; `link_counts` = static 95 / orbit 116 / z 56 / radial 17 / tilt 8 / unassigned 2 / stock_placeholder 1 (sum 295); `Cold_Tool_6mm_Shank:1` still unassigned
- [x] 1.2 In `tests/test_machine_cad_extract.py`, add failing tests: no rule with prefix exactly `Switch_SS-5GL`; pinned instance rules resolve first; an un-pinned `Switch_SS-5GL:4` becomes `unassigned` and is reported by name; placement-invariant test (every `Switch_*` / `*_Stop*` occurrence's link equals the moving link whose parts its bbox overlaps)
- [x] 1.3 In `tests/test_cad_rig.mjs`, add failing tests: `ghostsVisible` is `false` and `unassignedGroup.visible` is `false` after load; `setGhostVisible(true)` shows the ghost material; each `Switch_SS-5GL` mesh moves by exactly its link's translation when `h` / `theta` change
- [x] 1.4 Add `tests/test_wax_islands.mjs` (and register it in the `test:node` lane in `package.json` without disturbing the user's uncommitted edits there) with failing tests for: enclosed pocket culled from mesh with `core.data` untouched; attached-only carve identical to culling disabled; cross-chunk severing re-meshes the other chunk; snapshot → sever → restore brings the pocket back; no solid base voxel ⇒ no cull; culled mesh (incl. normals) equals mesh of an SDF with the island explicitly removed; `meshAll` equals incremental `meshDirtyChunks`; `refreshConnectivity()` within the 60 ms budget on a demo-carved 128³ grid
- [x] 1.5 Run only the touched files through `scripts/safe-test.sh` (e.g. `scripts/safe-test.sh tests/test_machine_cad.py tests/test_machine_cad_extract.py`, then `scripts/safe-test.sh --node`) and record that each new test fails for the intended reason before any implementation

## 2. Switch link assignment (data)

- [x] 2.1 Edit `cad_part_roles.json`: add `Switch_SS-5GL:1 → z`, `Switch_SS-5GL:2 → z`, `Switch_SS-5GL:3 → orbit` above all other rules; delete the generic `Switch_SS-5GL → static` rule; update the file's `description` if it lists the static switch rule
- [ ] 2.2 On a machine with `requirements-cad.txt` installed and `assets/Wax+Face+Carver+v2.stp`, run `python scripts/extract_machine.py` to regenerate `static/models/{static,orbit,z}.glb` and `machine_geometry.json`; confirm the output summary shows link counts static 95 / orbit 116 / z 56 and `unassigned` still lists exactly the two known parts **BLOCKED: `OCP` (cadquery-ocp) is not installed in `.venv` here; GLBs and `machine_geometry.json` must be regenerated on the CAD machine.**
- [ ] 2.3 Confirm the regenerated `machine_geometry.json` diff is limited to link counts, `models` byte sizes and any regenerated hashes; confirm `step_sha256` is unchanged and the model byte budget in the spec still holds **BLOCKED by 2.2.**
- [ ] 2.4 Commit the rule change and the regenerated artifacts together; run `scripts/safe-test.sh tests/test_machine_cad.py tests/test_machine_cad_extract.py` until green **BLOCKED by 2.2 (rule change committed; regenerated artifacts pending; the two `test_machine_cad` link tests and the placement test stay red until then).**

## 3. Unassigned ghosts hidden by default (viewer)

- [x] 3.1 In `static/cad_rig.js`, set the `ghostsVisible` constructor default to `false`; confirm `_refreshVisibility` and `setGhostVisible` still drive `unassignedGroup.visible`
- [x] 3.2 In `static/studio/scene.js` / `shell.js`, confirm the note's `aria-pressed` and click handler already follow the new default; adjust only if the initial state is wrong
- [x] 3.3 Update `README.md` / `DESIGN.md` wording about ghosts if they claim they are shown by default (do not touch unrelated uncommitted README edits)
- [ ] 3.4 Run `scripts/safe-test.sh --node` until the §1.3 ghost and switch tests are green **PARTIAL: ghost test green; the switch-follows-link rig test stays red until 2.2.**

## 4. Wax island culling (core)

- [x] 4.1 In `static/wax_sdf_core.js`, add the `_attached` mask, `cullIslands` constructor option (default on), and `refreshConnectivity()` (base-layer seeds, iterative 6-neighbour flood fill on a preallocated typed-array stack, mask diff, mark changed voxels' chunks dirty via the existing `_markDirty` neighbourhood, record island stats; no solid seed ⇒ all attached)
- [x] 4.2 Add a `meshVoxel(i, j, k)` helper returning the effective value (`attached ? data : max(data, +ε)`) and use it at both mesher read sites: the corner values in `_meshChunkWithMap` and the central-difference `_gradient` used for normals; do not write to `data`, and leave `voxel()` (used by carving and collision) untouched
- [x] 4.3 Call `refreshConnectivity()` at the start of `meshDirtyChunks()` (only when material was removed since the last refresh) and unconditionally in `meshAll()`; reset the mask to all-attached with `_allDirty` in `restore()` and `_initialize()`
- [x] 4.4 Add `islandStats()` returning `{ islands, voxels }`; optionally print it from `scripts/audit_collisions.mjs` as an additive field without changing existing output keys
- [x] 4.5 Check `static/wax_worker.js` and `static/wax_sdf.js` for any second meshing path or chunk cache that bypasses the mask; fix if found
- [x] 4.6 Run `scripts/safe-test.sh --node` until the §1.4 tests are green; record the measured `refreshConnectivity()` time; if it exceeds 60 ms, implement the coarsened-labelling fallback before continuing

## 5. Verification & Empirical Audit

- [ ] 5.1 Run the default tier once (`scripts/safe-test.sh`): must pass with `peak_rss_mb <= 1536` and `wall_s <= 600`; run `scripts/safe-test.sh --node` including the browser smoke test; run the heavy tier once (`RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=8388608 SAFE_TEST_MIN_AVAIL_MB=9216 SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh`); verify no golden fixture changed **PARTIAL: default tier ran (only the 3 OCP-blocked tests fail), node lane ran; heavy tier refused (exit 75: 5.3 GB available < 9.2 GB floor).**
- [ ] 5.2 Re-run the investigation reproduction on the default `head_2` demo: frame-0 vs end-of-playback screenshots at 3× scale confirm the switches move with their links and no purple rods show by default; click the note to confirm the ghosts appear; headless `auditAll` carve + mesh confirms the 9 islands are omitted and `core.data` is unchanged **PARTIAL: headless auditAll carve confirms 9 islands omitted and `data` unchanged; screenshots left for manual maintainer review.**
- [ ] 5.3 Populate `verification.md` with the Requirement Adherence Audit Matrix (every scenario in both delta specs), resolved assumptions (island cause still unproven, worker backward-seek behaviour confirmed or not, `Dowel_3x37` link left open, occurrence numbering stable), measured cull timing, before/after screenshots, and verbatim `safe-test.sh` logs including `peak_rss_mb` and `wall_s` **PARTIAL: written without screenshots and without heavy-tier log.**

# OpenCode Orchestration Handoff: OpenSpec Change 'fix-floating-rig-parts-and-wax-islands'

You are the orchestration agent for OpenSpec change 'fix-floating-rig-parts-and-wax-islands' running in OpenCode.
Your primary directive is to execute this change using the **`openspec-apply-sub`** skill, which delegates task implementation to the `spec-coder-sub` subagent.

## 1. Orchestration Directive
- **Change Name**: fix-floating-rig-parts-and-wax-islands
- **Change Dir**: `openspec/changes/fix-floating-rig-parts-and-wax-islands/`
- **Target Skill**: `openspec-apply-sub` (or `/opsx:apply-sub fix-floating-rig-parts-and-wax-islands`)
- **Architecture Paradigm**: Vertical Slice Architecture (VSA). Maintain strict isolation between feature compartments and avoid horizontal abstractions. Three independent slices: (A) switch link data, (B) ghost default, (C) wax island culling.
- **Read first** (all under the change dir): `research.md` (glossary, verified facts, superseded claims), `proposal.md`, `specs/machine-cad-model/spec.md`, `specs/volumetric-wax-viewer/spec.md`, `architecture.md`, `design.md`, `tests.md`, `tasks.md`.
- **Branch**: work on `feat/fix-floating-rig-parts-and-wax-islands` (currently on `plan/relief-3dof`; do not commit to `main`).

## 2. Target Context Map
| File Path (relative to repo root) | Target Lines | Modification Summary |
|---|---|---|
| `cad_part_roles.json` | `L3`, `L20` | Delete `{"prefix": "Switch_SS-5GL", "link": "static"}` (L20). Add, above all other rules, `Switch_SS-5GL:1 → z`, `Switch_SS-5GL:2 → z`, `Switch_SS-5GL:3 → orbit`. Update `description` (L3) only if needed. `Orbit_Limit_Switches` (L14, static) is correct: do not touch |
| `static/models/static.glb`, `orbit.glb`, `z.glb`, `machine_geometry.json` | `[REGENERATED]` | Output of `python scripts/extract_machine.py`. Needs OCP (`requirements-cad.txt`) and `assets/Wax+Face+Carver+v2.stp`; OCP is NOT installed in `.venv` on the dev box. See §3 |
| `scripts/extract_machine.py` | no change | `_prefix_link` (L280-284) is `startswith` over ordered rules on names that include `:N`; instance-pinned rules work as is |
| `static/cad_rig.js` | `L129` | `this.ghostsVisible = true` → `false`. `_refreshVisibility` (~L537) and `setGhostVisible` (L493) already drive `unassignedGroup.visible` |
| `static/studio/scene.js` / `static/studio/shell.js` | `scene.js ~L135-150`, `shell.js ~L151` | Verify `updateUnassignedNote` sets `aria-pressed = !ghostsVisible` on load and the click handler toggles; change only if the initial state is wrong |
| `static/wax_sdf_core.js` | constructor/`_initialize` `~L203-250`; `_markDirty` `L442`; `_gradient` use `~L723`; `meshAll` `L817`; `_meshChunkWithMap` `L827` (corner read `~L849`); `meshDirtyChunks` `L863`; `restore` `L552` | Add `_attached` Uint8Array mask, `cullIslands` option (default on), `refreshConnectivity()` (base-layer seeds, iterative 6-neighbour flood fill on a preallocated Int32Array stack, mask diff → mark changed voxels' chunks dirty via the `_markDirty` neighbourhood, record stats), `meshVoxel(i,j,k)` helper (`attached ? data : max(data,+ε)`) used by BOTH mesher reads (corner values in `_meshChunkWithMap` and `_gradient`), `islandStats()`. Call refresh at the start of `meshDirtyChunks()` (only if material removed since last refresh) and in `meshAll()`; reset mask to all-attached + `_allDirty` in `restore()` and `_initialize()`. Never write `data`; leave `voxel()` untouched (carving/collision use it) |
| `static/wax_worker.js` | `meshPayload ~L58`; `snapshotAt`/`restoreNearest ~L69-95` | Read-only check (task 4.5): confirm meshing only goes through `core.meshDirtyChunks()`; backward seek restores via `core.restore()`. Fix only if a bypass exists |
| `static/wax_sdf.js` | `[CHECK]` | Check for a second meshing path or chunk cache that would bypass the mask |
| `scripts/audit_collisions.mjs` | `~L86-106` (`audit()` result) | Optional: add `islands: core.islandStats()` as an ADDITIVE field after the carve; existing keys unchanged |
| `tests/test_machine_cad.py` | `~L76` (`test_link_counts_sum_to_295`) and new tests | Failing-first tests for switch links and per-link counts (static 97 / orbit 114 / z 56 / radial 17 / tilt 8 / unassigned 2 / stock_placeholder 1) |
| `tests/test_machine_cad_extract.py` | new tests | No rule with prefix exactly `Switch_SS-5GL`; pinned rules win; un-pinned `Switch_SS-5GL:4` → unassigned and reported; placement-invariant test (switch/stop link = link of the moving part its bbox overlaps) using committed placed bboxes, not OCP |
| `tests/test_cad_rig.mjs` | new tests (`MODELS` at L19) | `ghostsVisible` false after load; `setGhostVisible(true)` shows ghost material; switch meshes move by their link's translation when `h`/`theta` change |
| `tests/test_wax_islands.mjs` | `[NEW]` | Core tests listed in `tests.md` (pocket culled/`data` untouched; attached-only identical; cross-chunk; snapshot/restore; no base voxel; normals parity; `meshAll` = incremental; 60 ms budget) |
| `package.json` | `L11` (`test:node`) | Append `tests/test_wax_islands.mjs` to the explicit file list. **The working tree has the user's UNCOMMITTED edits to `package.json` and `README.md`: make a minimal edit to that one line, never revert or reformat the rest, and do not stage those files' unrelated hunks** |
| `README.md` / `DESIGN.md` | `[CHECK]` | Only if they claim ghosts are shown by default. `README.md` has uncommitted user edits: touch only the relevant line |

## 3. Technical & Architectural Boundaries
- **In-Scope Decisions** (from `architecture.md`):
  1. Pin the three switch instances by full occurrence name; delete the generic rule so a renumbered export lands in `unassigned` (visible) rather than silently on `static`.
  2. Ghosts default OFF; the on-screen note stays and remains the toggle. `Cold_Tool_6mm_Shank` stays `unassigned` and excluded from collision/wax subtraction (spec-mandated). `Dowel_3x37` stays `unassigned` (open question for the user: do not assign it).
  3. Island handling is a DERIVED MASK applied at meshing time. It must not mutate `WaxSDFCore.data`, snapshots, collision tests or carve results. Solid = SDF `< 0`; 6-neighbour connectivity; seeds = solid voxels of the lowest stock layer (first layer with `z >= 0`); no solid seed ⇒ no culling.
  4. Refresh only per mesh payload and only when material was removed; budget ≤ 60 ms per refresh at N = 128. If exceeded, implement the coarsened (2× downsampled) labelling fallback before continuing.
  5. The mask diff MUST mark chunks of changed voxels dirty (plus the neighbours `_markDirty` marks), otherwise a pocket severed from another chunk keeps a stale mesh.
- **Regeneration caveat**: task 2.2 needs OCP + the STEP. If OCP is unavailable in this environment, do NOT hand-edit GLBs or `machine_geometry.json`. Complete everything else, leave 2.2/2.3 unchecked with a note in `tasks.md`, and report the blocker (the §1.1 data tests stay red until regeneration is committed). Do not install packages without approval.
- **Hard Exclusions / No-Go**:
  - Do NOT modify `.env`, `.env.*`, or credential files.
  - Do NOT introduce unapproved external dependencies (no `scipy`, no npm packages).
  - Do NOT perform code modifications outside the Target Context Map without prior task coverage.
  - Do NOT change the carve-halts-at-first-collision behaviour, planner diagnostics, the Python API/schema, or `kinematics`/golden fixtures. `tests/fixtures/golden_*.json` must be byte-identical.
  - Do NOT stage `assets/head_2.zip`, `scripts/tunnel.sh`, or unrelated hunks of `README.md` / `package.json`.

## 4. Visual & UI Design Specifications & Vision Verification
- **Status: Non-visual / Backend change** (with one default-state change in the 3D viewport; `design.md`). No new components, tokens, layout or styling. Do NOT generate UI components or CSS rules. Ghost colour `#a78bfa` at opacity 0.35 and the note's wording are unchanged; `aria-pressed` is `true` while ghosts are hidden.
- **Optional vision check** (task 5.2): a throwaway Playwright script that boots the real server on an ephemeral port and loads the default `head_2` target, as `tests/test_browser_smoke.mjs` does (`spawnServer`, `launchBrowser`, `chromium.executablePath()`, revision 1255). Capture frame-0 and end-of-playback screenshots at 3× scale and inspect them: the two grey blocks beside the radial rail must travel with the carriage; no purple rod visible by default. Keep scripts and images in the scratchpad or `<changeDir>/evidence/`, not in `tests/`. If this cannot be run, leave that single check marked for manual maintainer review and finish all automated work.

## 5. Test Scaffolding & Verification Commands
- **Primary Test Runner**: this repo mandates `scripts/safe-test.sh` (see `AGENTS.md`); use it wherever the generic template says `safe-test`.
  - Python files: `scripts/safe-test.sh tests/test_machine_cad.py tests/test_machine_cad_extract.py`
  - Node lane (lint + `node --test` incl. real-browser smoke): `scripts/safe-test.sh --node`
  - Default tier, once before the PR: `scripts/safe-test.sh` (must pass with `peak_rss_mb <= 1536`, `wall_s <= 600`)
  - Heavy tier, once during verification: `RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=8388608 SAFE_TEST_MIN_AVAIL_MB=9216 SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh`
  - Exit `4` = peak-RSS budget exceeded; `75` = lock/memory floor said "come back later" (retry, not a test failure).
- **TDD Requirement**: Task group `## 1` MUST scaffold failing tests before any implementation code is touched. Run them and record that each fails for the intended reason.
- **Resource & Concurrency Rules**:
  - During implementation run ONLY the narrowest touched test files through `scripts/safe-test.sh`, in the foreground.
  - NEVER: raw `python -m unittest`, raw `npm run test:node`, or backgrounded / `nohup` / `setsid` / `&` test runs; never lower `SAFE_TEST_MIN_AVAIL_MB` below the cap-coupled floor.
  - Python for ad-hoc scripts is `.venv/bin/python` (system `python3` lacks fastapi/numpy).
  - Reference numbers from the investigation (default `head_2` demo, grid 128, voxel 0.968 mm): viewer-semantics carve halts at frame 19,349 of 96,577 (`SHANK_COLLISION`), 1 component, 0 islands; `auditAll` full-path carve gives 1 main component (317,861 voxels) + 9 islands of 1–8 voxels at r 28–36 mm, z 36–86 mm.

## 6. Implementation Task Checklist
Copy of `tasks.md` (the file is the source of truth; tick boxes there only when the work genuinely ran and passed):

## 1. Test Scaffolding (TDD)
- [ ] 1.1 In `tests/test_machine_cad.py`, add failing tests: `Switch_SS-5GL:1/:2` in `z`, `:3` in `orbit`, none in `static`; `link_counts` = static 97 / orbit 114 / z 56 / radial 17 / tilt 8 / unassigned 2 / stock_placeholder 1 (sum 295); `Cold_Tool_6mm_Shank:1` still unassigned
- [ ] 1.2 In `tests/test_machine_cad_extract.py`, add failing tests: no rule with prefix exactly `Switch_SS-5GL`; pinned instance rules resolve first; an un-pinned `Switch_SS-5GL:4` becomes `unassigned` and is reported by name; placement-invariant test
- [ ] 1.3 In `tests/test_cad_rig.mjs`, add failing tests: `ghostsVisible` false and `unassignedGroup.visible` false after load; `setGhostVisible(true)` shows the ghost material; each `Switch_SS-5GL` mesh moves by exactly its link's translation when `h` / `theta` change
- [ ] 1.4 Add `tests/test_wax_islands.mjs` (register in `test:node` without disturbing the user's uncommitted edits) with failing tests for: enclosed pocket culled with `core.data` untouched; attached-only identical to culling disabled; cross-chunk severing; snapshot → sever → restore; no solid base voxel; culled mesh incl. normals equals mesh of explicitly-removed-island SDF; `meshAll` equals incremental `meshDirtyChunks`; `refreshConnectivity()` within 60 ms
- [ ] 1.5 Run only the touched files through `scripts/safe-test.sh` and record that each new test fails for the intended reason before any implementation

## 2. Switch link assignment (data)
- [ ] 2.1 Edit `cad_part_roles.json`: add `Switch_SS-5GL:1 → z`, `:2 → z`, `:3 → orbit` above all other rules; delete the generic `Switch_SS-5GL → static` rule; update `description` if needed
- [ ] 2.2 On a machine with `requirements-cad.txt` and the STEP, run `python scripts/extract_machine.py` to regenerate `static/models/{static,orbit,z}.glb` and `machine_geometry.json`; confirm counts static 97 / orbit 114 / z 56 and `unassigned` lists exactly the two known parts
- [ ] 2.3 Confirm the regenerated `machine_geometry.json` diff is limited to link counts, `models` byte sizes and regenerated hashes; `step_sha256` unchanged; model byte budget still holds
- [ ] 2.4 Commit the rule change and regenerated artifacts together; run `scripts/safe-test.sh tests/test_machine_cad.py tests/test_machine_cad_extract.py` until green

## 3. Unassigned ghosts hidden by default (viewer)
- [ ] 3.1 In `static/cad_rig.js`, set the `ghostsVisible` default to `false`; confirm `_refreshVisibility` and `setGhostVisible` still drive `unassignedGroup.visible`
- [ ] 3.2 In `static/studio/scene.js` / `shell.js`, confirm the note's `aria-pressed` and click handler follow the new default; adjust only if the initial state is wrong
- [ ] 3.3 Update `README.md` / `DESIGN.md` wording if they claim ghosts are shown by default (do not touch unrelated uncommitted README edits)
- [ ] 3.4 Run `scripts/safe-test.sh --node` until the §1.3 tests are green

## 4. Wax island culling (core)
- [ ] 4.1 In `static/wax_sdf_core.js`, add the `_attached` mask, `cullIslands` option (default on), and `refreshConnectivity()` (base-layer seeds, iterative 6-neighbour flood fill on a preallocated typed-array stack, mask diff, mark changed voxels' chunks dirty, record island stats; no solid seed ⇒ all attached)
- [ ] 4.2 Add a `meshVoxel(i, j, k)` helper returning the effective value and use it at both mesher read sites (corner values in `_meshChunkWithMap` and `_gradient`); do not write to `data`; leave `voxel()` untouched
- [ ] 4.3 Call `refreshConnectivity()` at the start of `meshDirtyChunks()` (only when material was removed since the last refresh) and unconditionally in `meshAll()`; reset the mask to all-attached with `_allDirty` in `restore()` and `_initialize()`
- [ ] 4.4 Add `islandStats()` returning `{ islands, voxels }`; optionally print it from `scripts/audit_collisions.mjs` as an additive field
- [ ] 4.5 Check `static/wax_worker.js` and `static/wax_sdf.js` for any second meshing path or chunk cache that bypasses the mask; fix if found
- [ ] 4.6 Run `scripts/safe-test.sh --node` until the §1.4 tests are green; record the measured `refreshConnectivity()` time; if > 60 ms implement the coarsened-labelling fallback before continuing

## 5. Verification & Empirical Audit
- [ ] 5.1 Run the default tier once (`scripts/safe-test.sh`, `peak_rss_mb <= 1536`, `wall_s <= 600`); run `scripts/safe-test.sh --node` incl. the browser smoke test; run the heavy tier once; verify no golden fixture changed
- [ ] 5.2 Re-run the investigation reproduction on the default `head_2` demo: frame-0 vs end screenshots at 3× confirm switches move with their links and no purple rods by default; click the note to confirm ghosts appear; headless `auditAll` carve + mesh confirms the 9 islands are omitted and `core.data` unchanged
- [ ] 5.3 Populate `verification.md` with the Requirement Adherence Audit Matrix (every scenario in both delta specs), resolved assumptions (island cause still unproven, worker backward-seek behaviour, `Dowel_3x37` left open, occurrence numbering stable), measured cull timing, before/after screenshots, and verbatim `safe-test.sh` logs including `peak_rss_mb` and `wall_s`

## 7. Post-Implementation & Verification Obligations
When `spec-coder-sub` finishes:
1. Verify all checkboxes in `tasks.md` are marked `- [x]`. Only tick boxes that genuinely ran and passed. A box blocked by missing OCP (2.2, 2.3, and the data tests that depend on it) stays unchecked with the blocker written next to it.
2. Data preservation: confirm `link_counts` sum is still 295, `step_sha256` unchanged, golden fixtures byte-identical, and `audit_collisions.mjs` existing keys/runs unchanged for the `head_2` response.
3. Ensure `openspec/changes/fix-floating-rig-parts-and-wax-islands/verification.md` is populated with:
   - Executive Summary & Environment
   - Requirement Adherence Audit Matrix (every scenario in `specs/machine-cad-model/spec.md` and `specs/volumetric-wax-viewer/spec.md` mapped to its verifying test)
   - Resolved Assumptions & Empirical Proof
   - Nomenclature & Code Symbol Audit (glossary terms from `research.md`: link, unassigned, ghost vs `#showGhost`, island, solid voxel, base voxels)
   - Verbatim Execution Logs
4. Automatically run verification via `openspec-verify-change`.

## 8. Verification Review & Single-Pass Automated Repair (Max Retries = 1)
- **If verification succeeds with zero critical issues**:
  1. Sync delta specs via the `openspec-sync-specs` skill for `fix-floating-rig-parts-and-wax-islands`.
  2. **Open a Pull Request**:
     - Ensure your work is on a dedicated feature branch (create/switch to `feat/fix-floating-rig-parts-and-wax-islands` if currently on `main`/`master`).
     - Stage and commit all implementation code and every artifact within the change directory (`git add openspec/changes/fix-floating-rig-parts-and-wax-islands openspec/specs <implementation-files>`), naming implementation files explicitly (never `git add -A`; leave `assets/head_2.zip`, `scripts/tunnel.sh` and unrelated `README.md`/`package.json` hunks out), then push the branch (`git push -u origin HEAD`).
     - Open a Pull Request using `gh pr create --fill` (or with a concise title and a body summarizing `proposal.md` and `verification.md`) and report the PR URL.
- **If CRITICAL issues or failed test verification errors are detected on initial pass**:
  1. Announce: "Verification failed on initial pass. Attempting a single bounded repair pass via subagent..."
  2. Delegate a single-pass repair task to `spec-coder-sub` with the verification failure context:
     > "Fix the specific verification failures and test errors reported for change 'fix-floating-rig-parts-and-wax-islands'. Refer to the error log, make minimal targeted patches to resolve the failures, run verification commands, and update tasks.md."
  3. Re-run verification via `openspec-verify-change`.
  4. **If verification passes after repair**:
     - Sync delta specs via the `openspec-sync-specs` skill for `fix-floating-rig-parts-and-wax-islands`.
     - Stage, commit, push branch, and open PR via `gh pr create --fill`.
  5. **If verification STILL fails after the single repair pass**:
     - **HALT**: Do NOT loop or re-run again. Present the Verification Report and remaining blockers to the user for manual guidance.
- **Expected partial outcome**: if OCP is unavailable, verification cannot fully pass (§2.2/2.3). In that case do NOT open a PR: report that slices B and C are complete and verified, slice A needs regeneration on the CAD machine, and stop.

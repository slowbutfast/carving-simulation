# OpenCode Orchestration Handoff: OpenSpec Change 'fixed-wrist-3dof'

You are the orchestration agent for OpenSpec change 'fixed-wrist-3dof' running in OpenCode.
Your primary directive is to execute this change using the **`openspec-apply-sub`** skill, which delegates task implementation to the `spec-coder-sub` subagent.

> **This is a replanned change (PR #14, `cfcd610`).** A first implementation passed every automated tier but failed the collision audit: 401 blade `RAPID_COLLISION`s and 86 `SHANK_COLLISION`s on the default demo. That work is **staged, uncommitted**, in the batch worktree `bold-yak`. Task group 0 reuses it. The new work is the in-process stock model, ring overlap, non-rapid lifts inside the stock, the automated audit gate, and the demo_head provenance. Read `research.md` ("Blocked attempt" facts, "Superseded claims") before delegating.

## 1. Orchestration Directive
- **Change Name**: fixed-wrist-3dof
- **Target Skill**: `openspec-apply-sub` (or `/opsx:apply-sub fixed-wrist-3dof`)
- **Architecture Paradigm**: Vertical Slice Architecture (VSA). Keep the generator stages separate: `toolpath/heightmap.py`, `toolpath/stock_model.py`, `toolpath/roughing.py`, `toolpath/finishing.py`, `toolpath/links.py`. Each consumes the shared heightmap and `W`; there is no new cross-cutting helper layer.
- **Branch**: create `feat/fixed-wrist-3dof` from `origin/plan/fixed-wrist-3dof-handoff` (`main` at `cfcd610` plus this handoff). Open the PR against `main`.
- **Batch worktree `bold-yak` is read-only for you**: `/home/node/.local/share/opencode/worktree/e2bca1842f570b9a1bfc074160409febdbcc36fa/bold-yak`. Only run `git -C <bold-yak> diff --cached …` against it. Never commit, stash, reset, checkout or edit inside it.
- **Owner files in the main checkout** (`README.md`, `package.json`, `assets/head_2.zip`, `scripts/tunnel.sh`) are not yours. Never `git add -A`; stage explicit paths. `assets/demo_head.stl` is gitignored and must stay uncommitted (it is the importer's *source*, read in task 3.8).

## 2. Target Context Map
Line ranges are against `cfcd610`. "(staged)" means the `bold-yak` tree already changes the file, and task 0.1 brings that change in.

| File Path (relative to repo root) | Target Lines | Modification Summary |
|---|---|---|
| `kinematics.py` | `L92-L208` (FK, batch FK), `L209-L281` (`validate_joints`), `L282-L426` (delete `_project_normal`, `phi_selection_policy`, `inverse_kinematics_with_policy`), `L427-L478` (`segment_timing`), `L479+` (`build_trajectory`) | (staged) 3-DOF FK and closed-form IK; frames keep `phi = 0.0`; non-zero φ rejected; no φ timing term; `SLOW_FEED_NEAR_AXIS` |
| `machine_config.json` | `L5-L16` target, `L17-L29` stock, `L30-L35` v_max, `L36-L63` limits, `L64-L75` toolpath, `L76+` presets | (staged) demo_head target; box 100 × 120 × 56 (note it as an owner-approved estimate); drop `phi_deg_s`, `phi_limits_deg`, `tilt_check*`, `finish_phi_search_step_deg`. **New:** `rough_stepover_mm` 1.75 in the base default and the `demo` preset; `shaft_clearance_tol_mm` 0.25; `ring_overlap_mm` 0.25 |
| `machine_config.py` | `L144-L177` `_validate_stock`, `L178+` `validate_config` | (staged) reject the removed keys by name. **New:** `rough_stepover_mm ≤ blade_thickness + 2·melt_kerf − ring_overlap_mm` (names the key and the 1.75 mm limit) |
| `toolpath/heightmap.py` | `[NEW]` (staged) | heightmap, silhouette, chunked `drop_cut`, `UNREACHABLE_UNDERCUT_AREA` |
| `toolpath/stock_model.py` | `[NEW]` | `W` on the heightmap grid (`H_stock` inside the footprint, `−inf` outside); `stamp` (kerf-inflated blade rectangle rotated by θ); chunked `clears` over the unheated silhouette (`z_offset ≥ heated_length_mm`); chunk tunable lives in this module |
| `toolpath/roughing.py` | whole file (406 lines; staged rewrite) | relief roughing. **New:** gate each run on `clears` against the current `W` (emit the clearing prefix, stamp, re-test the remainder once); stamp every emitted cut |
| `toolpath/finishing.py` | whole file (287 lines; staged rewrite) | polar finishing. **New:** skip samples that fail `clears`, splitting with a vertical link; accumulate and emit `SHAFT_BLOCKED_AREA` (warning, %); stamp every emitted cut |
| `toolpath/links.py` | whole file (313 lines; staged) | `vertical_link` only. **New:** lift and descent segments with the tip below `H_stock` are non-rapid `<stage>_link`; rapid only at or above `H_stock`; the destination pose must pass `clears` |
| `toolpath/pipeline.py` | whole file (330 lines; staged) | no tilt-check; `z_floor` from the placement report; **new:** build one `W` and pass it through roughing then finishing |
| `toolpath/{sections,gouges,joints,path_builder,resample,collision_log}.py`, `toolpath_sim.py` | (staged) | section-slicing removal, stage tuples, facade pruning |
| `toolpath/tilt_check.py`, `toolpath/placement.py` | (staged) DELETE | |
| `static/studio/context.js` | `L59` | (staged) drop `PHI_POLICY_CLAMPED`. **Conflict**: keep `main`'s `presetsReady: true` in `state` (PATCH-02) |
| `static/index.html` | (staged) | **Conflict**: keep `main`'s `<option value="" selected>Configured default</option>` (PATCH-02); keep whatever φ/tilt removal the staged diff makes |
| `scripts/import_head_mesh.py` | `L447+` (`main`) | **New:** `--source-meta PATH`; allow-listed keys `generator`, `generator_commit`, `generator_evidence`, `subject`, `consent`, `licence`, `licence_notes`; unknown key → non-zero exit before writing |
| `scripts/_import_stl.py` | `~L220-L240` (sidecar `source` block, `"licence": "unverified"` at L229) | merge the `--source-meta` object into `source`; `licence` defaults to `"unverified"` only when not supplied |
| `presets/demo_head.source.json` | `[NEW]` | the exact JSON in tasks.md 3.8 |
| `presets/demo_head.json` | regenerated | re-import from `assets/demo_head.stl` (sha256 `4a00f71c…`) with `--source-meta presets/demo_head.source.json`; `presets/demo_head.stl` must stay byte-identical |
| `server.py` | `L175` `presets()` | no code change: the default marking is already config-driven (PATCH-01). Only the expected id in tests becomes `demo_head` |
| `scripts/extract_golden.py` | `L27` `TARGETS` | (staged) add `demo_head_box` |
| `tests/_phase_probe.py` | `L243` `build_target` | (staged) `demo_head_box` target; `head_2` from `legacy_cylinder_config()` |
| `tests/test_stock_model.py` | `[NEW]` | `W` init, `stamp` at 0/45/90°, `clears` before/after a neighbour stamp, chunk parity, and the **independent replay oracle** (coded in the test; short-stock demo_head in the default tier, the default box heavy-gated) |
| `tests/test_roughing_relief.py`, `tests/test_finishing_polar.py`, `tests/test_heightmap.py`, `tests/test_fixed_wrist_defaults.py` | (staged) + new cases | add: stepover validation, no-ridge slab, 2 mm groove, shaft-cleared descents, `SHAFT_BLOCKED_AREA` (synthetic pocket; ≤ 5 % on the default demo, heavy-gated), rapids only at `z_s ≥ H_stock` |
| `tests/test_import_head_mesh.py` | append | `--source-meta` merge, unknown-key rejection, committed demo_head provenance |
| `tests/test_browser_smoke.mjs` | `L218` (test, `timeout: 120_000`), `L304-L340` (real `/result` capture) | (staged) + **new audit gate**: after the real `/result` is captured, decode it with the studio decoder and run `carveRange` (`static/wax_sdf_core.js` L931; `toolFromConfig` L53) at grid 128 with `auditAll: true`; assert zero `RAPID_COLLISION`/`SHANK_COLLISION` runs, naming the first run's frame, body and worst SDF. Raise the test timeout to cover the ~51 s generation plus the carve, and record the measured time |
| `tests/test_kinematics.py`, `test_toolpath_pipeline.py`, `test_head2.py`, `test_gouges.py`, `test_golden.py`, `test_collision_log.py`, `test_path_builder.py`, `test_cad_rig.mjs`, `_inside_corpus.py`, `_profile_probe.py`, `fixtures/{facade_inventory,cad_rig_frames}.json` | (staged) | as staged; `test_tilt_check.py` and `test_finishing.py` are deleted |
| `tests/fixtures/golden_{base_head,head_2,short_stock,demo_head_box}.json` | re-captured in 5.3 only | **Do not import the staged goldens.** Re-capture after the audit gate passes |
| `openspec/changes/fixed-wrist-3dof/{tasks,verification}.md` | | tick tasks, write verification |

## 3. Technical & Architectural Boundaries
- **In-Scope Decisions** (architecture.md 6, 7, 8, 12, 13):
  - Clearance is checked against the **remaining wax `W`**, not only the target. Every cutting and link pose must keep its unheated silhouette at `W(xy) ≤ z_tip + z_offset − 0.25`. `W` only decreases: check a descent at its lowest pose; a lift from a clear pose stays clear.
  - One `W`, shared by roughing then finishing, in emission order. Roughing narrows with depth on its own; there is **no** separate broadside pass.
  - `rough_stepover ≤ 1.75 mm` so rings overlap radially.
  - Rapids only at `z_s ≥ H_stock`. Everything inside the stock is non-rapid.
  - The collision audit is a node-lane gate inside the browser smoke test, backed by the Python replay oracle.
  - demo_head provenance goes through `--source-meta`, never a hand-edited sidecar.
- **Stop rules (halt and report; do not tune around them):**
  - The audit gate still reports runs after task 3.7 → report the first run (frame, body, worst SDF) and `W`'s margin at that pose.
  - `SHAFT_BLOCKED_AREA` on the default demo > 5 % → report the value and where it is concentrated.
  - `assets/demo_head.stl` is missing or its sha256 is not `4a00f71c…` → report; do not edit `presets/demo_head.json` by hand.
  - Task 0.1's `git apply --3way` leaves conflicts outside `static/index.html` / `static/studio/context.js` → report them; do not resolve by dropping staged hunks silently.
- **Hard Exclusions / No-Go**:
  - Do NOT modify `.env`, `.env.*`, or credential files.
  - Do NOT introduce unapproved external dependencies (`requirements*.txt` unchanged; `fast_simplification` stays only in `requirements-cad.txt`).
  - Do NOT perform code modifications outside the Target Context Map without prior task coverage.
  - Do NOT coarsen the audit grid below 128, raise `shaft_clearance_tol_mm` above 0.25, reduce `relief_depth_mm`, or skip the smoke test to pass the gate. A `SKIP_BROWSER_TESTS=1` run does not satisfy the gate.
  - Do NOT reintroduce any φ path, wrist switch, or radial retract.
  - Do NOT re-capture goldens before the audit gate passes.
  - Do NOT force-push.

## 4. Visual & UI Design Specifications & Vision Verification
- **Status: Non-visual / Backend change.** No user-facing components, layout, or styling affected. Do NOT generate UI components or CSS rules. The only client edits are removing `PHI_POLICY_CLAMPED` and keeping `main`'s PATCH-02 preset fallback through the merge.
- Manual check in tests.md ("Face-up carve end to end"): the carved face's recognisability needs an owner look. Capture a screenshot of the carved result at `Carve to End`, inspect it, record it in verification.md, and mark recognisability **pending owner**. The hardware reference-pose measurement is also **pending owner**.

## 5. Test Scaffolding & Verification Commands
**Test policy (`AGENTS.md`, overrides any generic wrapper):** every test run goes through `scripts/safe-test.sh`, in the foreground. Never use raw `unittest`, `python -m unittest discover`, `npm run test:node`, or backgrounded/`nohup`/`setsid`/`&` runs. Never lower `SAFE_TEST_MIN_AVAIL_MB` below `max(MIN_AVAIL_MB, AS_KB/1024 + 512)`. Exit `75` means the lock or memory floor said "come back later": retry, don't treat it as a test failure. Exit `4` means the peak-RSS budget was exceeded.

- **During implementation**, run only the files you touched:
  ```bash
  scripts/safe-test.sh tests/test_stock_model.py
  scripts/safe-test.sh tests/test_roughing_relief.py tests/test_finishing_polar.py
  scripts/safe-test.sh tests/test_kinematics.py tests/test_heightmap.py
  scripts/safe-test.sh tests/test_import_head_mesh.py
  ```
- **Node lane** (static lint + `node --test`, including the browser smoke test and the audit gate; needs `npm ci` and the cached Playwright Chromium 1255):
  ```bash
  scripts/safe-test.sh --node
  ```
- **Before the PR**, run the default tier once (`peak_rss_mb ≤ 1536`, `wall_s ≤ 600`):
  ```bash
  scripts/safe-test.sh
  ```
- **Heavy tier**, once, during verification (four goldens, the `demo_head_box` replay oracle and `SHAFT_BLOCKED_AREA ≤ 5 %`):
  ```bash
  RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=8388608 SAFE_TEST_MIN_AVAIL_MB=9216 \
    SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh
  ```
  If it exits `75` for container headroom (it did in both previous batches), the one allowed fallback is the policy minimum, which must be recorded in verification.md:
  ```bash
  RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=6291456 SAFE_TEST_MIN_AVAIL_MB=6656 \
    SAFE_TEST_BUDGET_MB=6144 scripts/safe-test.sh
  ```
- **Golden re-capture** (task 5.3 only, after the audit gate passes): `.venv/bin/python scripts/extract_golden.py --change fixed-wrist-3dof`.
- **TDD Requirement**: task group 1 MUST scaffold failing tests before implementation code. The staged tests already exist, so for 1.2–1.5 "failing first" means: confirm the *new* replan cases fail on the 0.1 tree. 1.7's audit gate must fail on the staged path with the 487-run signature (401 blade rapid, 85 shaft, 1 shaft rapid) before section 3's replan tasks.
- **Resource & Concurrency Rules**: during task implementation run ONLY the narrowest test file for the modified code. Run the node lane (browser smoke) only at 1.7, after 3.7, and in 6.1, not on every checkbox.

## 6. Implementation Task Checklist
## 0. Resume from the blocked attempt (replan, 2026-12-05)

- [ ] 0.1 From a fresh branch off `main`, export the staged code with `git -C <bold-yak> diff --cached --binary -- . ':!openspec/changes' ':!tests/fixtures/golden_*.json' > "$JOB_TMP/fixed-wrist-staged.patch"` and apply it with `git apply --3way`. Resolve conflicts in `static/index.html` and `static/studio/context.js` in favour of `main`'s PATCH-02 behaviour (keep `presetsReady` and the empty-value `Configured default` option); keep the staged removal of `PHI_POLICY_CLAMPED`. Record the conflict list in verification.md.
- [ ] 0.2 Leave the staged goldens out (excluded above). They were captured from the path the audit rejected and are re-captured in 5.3. Ignore the staged `openspec/changes/fixed-wrist-3dof/{tasks,verification}.md` and `metrics-*.json`; copy only the metrics into research notes if useful.
- [ ] 0.3 Run the targeted suites for the staged work (`tests/test_kinematics.py`, `tests/test_heightmap.py`, `tests/test_roughing_relief.py`, `tests/test_finishing_polar.py`, `tests/test_toolpath_pipeline.py`) through `scripts/safe-test.sh` and record which original tasks they already satisfy. Tick a task below only after its tests pass on this branch; "staged" is not "done".

## 1. Test Scaffolding (TDD)

- [ ] 1.1 Record the baseline: frame count, duration and peak RSS of the current default `demo` (head_2) and of demo_head on box stock under the current generator, via `tests/_phase_probe.py`, for verification.md (the blocked attempt's 72,961 frames / 50.8 s is the 3-DOF reference)
- [ ] 1.2 Write failing tests in `tests/test_kinematics.py` for "Fixed-wrist 3-DOF forward kinematics and coordinate datums", "Closed-form 3-DOF inverse kinematics and soft limits", and `SLOW_FEED_NEAR_AXIS` (staged)
- [ ] 1.3 Write failing tests in `tests/test_heightmap.py` for "Target heightmap and drop-cut tool placement" (including the `body_penetrates` oracle) (staged)
- [ ] 1.4 Write failing tests in `tests/test_roughing_relief.py` and `tests/test_finishing_polar.py` for "Fixed-wrist relief roughing", "Fixed-wrist polar finishing" and "Vertical links only", including the replan scenarios: stepover validation (1.75 mm), no ridge on a flat slab, the 2 mm groove, shaft-cleared descents, `SHAFT_BLOCKED_AREA`, and rapids only at `z_s ≥ H_stock`
- [ ] 1.5 Write failing pipeline, API, module-structure and node tests for the default-target, preset-default, facade-inventory and rig scenarios (staged)
- [ ] 1.6 Write failing tests in `tests/test_stock_model.py` for "Unheated tool bodies clear the in-process stock": `W` initialisation, `stamp` geometry at θ = 0/45°/90°, `clears` before/after a neighbour stamp, chunk parity, and the independent replay oracle (short-stock demo_head in the default tier; the default box in the heavy tier)
- [ ] 1.7 Add the audit gate to `tests/test_browser_smoke.mjs`: decode the captured real default `/result`, run `carveRange` at grid 128 with `auditAll: true`, assert zero `SHANK_COLLISION`/`RAPID_COLLISION` runs, and on failure name the first run's frame, body and worst SDF. Confirm it fails on the staged path (expect the 487-run signature) before section 3's replan tasks.
- [ ] 1.8 Write failing tests in `tests/test_import_head_mesh.py` for `--source-meta` (merge, unknown-key rejection with nothing written) and for the committed demo_head provenance

## 2. Kinematics

- [ ] 2.1 Remove φ from `forward_kinematics`, `forward_kinematics_batch`, `segment_timing` and `build_trajectory` (frames keep `phi = 0.0`); write the closed-form IK; reject non-zero φ in `validate_joints`; update every `forward_kinematics(` call site (grep gate) (staged)
- [ ] 2.2 Add `SLOW_FEED_NEAR_AXIS` (with the `slow_feed_fraction` config) to the trajectory diagnostics (staged)

## 3. Heightmap and generator

- [ ] 3.1 Implement `toolpath/heightmap.py` (heightmap, silhouette, chunked `drop_cut`, the `UNREACHABLE_UNDERCUT_AREA` measure) (staged)
- [ ] 3.2 Add `vertical_link` to `toolpath/links.py`, with the part of the lift and descent below `H_stock` non-rapid and only moves at or above `H_stock` rapid
- [ ] 3.3 Rewrite `toolpath/roughing.py` as relief roughing (levels down to `z_floor`, cuttable mask through `_emit_ring_runs`, pole pass, stepdown validation) (staged; extended in 3.7)
- [ ] 3.4 Rewrite `toolpath/finishing.py` as polar finishing (serpentine rings, bridges, back wedge, pole pass, `POLE_RESIDUAL`, `BACK_WEDGE_UNREACHED`) (staged; extended in 3.7)
- [ ] 3.5 Rewire `toolpath/pipeline.py` (no tilt-check; `z_floor` from the placement report, or `z_plinth` when unplaced; stage tuples); keep the `GOUGE` and feed checks (staged)
- [ ] 3.6 Implement `toolpath/stock_model.py` (`W` on the heightmap grid, `stamp`, chunked `clears` against the unheated silhouette, `shaft_clearance_tol_mm` default 0.25, chunk tunable in the module)
- [ ] 3.7 Wire `W` through the generator: one `W` shared by roughing then finishing in emission order; roughing gates every run on `clears` (emit the clearing prefix, stamp, re-test the remainder once); finishing skips blocked samples with a vertical link and reports `SHAFT_BLOCKED_AREA`; add `rough_stepover` validation (`≤ blade_thickness + 2·kerf − ring_overlap_mm`, `ring_overlap_mm` 0.25) and set the base default and `demo` preset `rough_stepover_mm` to 1.75. **Stop rule:** if `SHAFT_BLOCKED_AREA` on the default demo exceeds 5 %, or the audit gate still reports runs after this task, stop and report the numbers and the first run's `W` margin. Do not coarsen the audit grid, loosen `shaft_clearance_tol_mm` above 0.25, or reduce `relief_depth_mm`.
- [ ] 3.8 Add `--source-meta PATH` to `scripts/import_head_mesh.py` and commit `presets/demo_head.source.json` (exact content in `openspec/changes/fixed-wrist-3dof/tasks.md` 3.8). Re-import `presets/demo_head.json` from `assets/demo_head.stl` with it, and confirm `presets/demo_head.stl` is byte-identical to `main`'s. If `assets/demo_head.stl` is missing or its sha256 is not `4a00f71c…`, stop and report; do not hand-edit the sidecar.

## 4. Deletions

- [ ] 4.1 Delete `toolpath/tilt_check.py`, `toolpath/placement.py`, the section-slicing functions in `toolpath/sections.py`, `entry_moves`/`exit_moves`/`_safe_radius` and their helpers in `toolpath/links.py`, and `kinematics.phi_selection_policy`/`inverse_kinematics_with_policy`/`_project_normal` (staged)
- [ ] 4.2 Prune the `toolpath_sim.py` facade and `tests/fixtures/facade_inventory.json`; delete `tests/test_tilt_check.py`; replace `tests/test_finishing.py` with `tests/test_finishing_polar.py`; drop `PHI_POLICY_CLAMPED` from `static/studio/context.js`; update `tests/_profile_probe.py` (staged)
- [ ] 4.3 Remove the config keys (`phi_limits_deg` with its fallback entry, `v_max.phi_deg_s`, `tilt_check`, `tilt_check_step_deg`, `finish_phi_search_step_deg`, and `broadside_threshold_deg` if unused) and their validation; make validation reject them by name (staged)

## 5. Defaults and goldens

- [ ] 5.1 Flip the `machine_config.json` defaults (demo_head target; box 100 × 120 × 56, noted as an owner-approved estimate; preset `finish_stepover_mm`; `rough_stepover_mm` 1.75; `heightmap_cell_mm`, `finish_arc_step_mm`, `finish_bridge_mm`, `shaft_clearance_tol_mm`, `ring_overlap_mm`); re-audit the default-dependent tests against `legacy_cylinder_config()`
- [ ] 5.2 Confirm `/api/presets` marks `demo_head` as the default once the config flips. The marking itself already exists (`generate-on-demand` PATCH-01, config-driven); only the scenario's expected id changes
- [ ] 5.3 Add `demo_head_box` to `tests/_phase_probe.py` and `scripts/extract_golden.py` `TARGETS`; after sections 0–5.2 pass **and the audit gate (1.7) passes**, re-capture all four goldens with `--change fixed-wrist-3dof`

## 6. Verification & Empirical Audit

- [ ] 6.1 Run `scripts/safe-test.sh` (default tier, `peak_rss_mb ≤ 1536`, `wall_s ≤ 600`), `scripts/safe-test.sh --node` (including the audit gate; a `SKIP_BROWSER_TESTS=1` run does not satisfy it), and the heavy tier once
- [ ] 6.2 Do the manual verification in tests.md; record the diagnostics (including `SHAFT_BLOCKED_AREA`) and the material/time comparison against the 1.1 baseline and the blocked attempt; mark the hardware reference-pose measurement **pending owner** if it isn't measured
- [ ] 6.3 Populate verification.md with the Requirement Adherence Matrix, resolved assumptions (frame budget, gouge tolerance, pole residual, near-axis heat, `SHAFT_BLOCKED_AREA`, `W` vs voxel-audit agreement), the deletion inventory, the 0.1 conflict list, and verbatim execution logs including the audit gate output

## 7. Post-Implementation & Verification Obligations
When `spec-coder-sub` finishes:
1. Verify all checkboxes in `tasks.md` are marked `- [x]`. Only tick boxes that genuinely ran and passed. Owner-only items (face recognisability, the hardware reference pose) are marked **pending owner** in verification.md, not ticked as measured.
2. Data preservation: `presets/demo_head.stl` is byte-identical to `main`; `presets/head_2.*` and `presets/base_head*` are untouched; `head_2` still generates with zero errors under `legacy_cylinder_config()`.
3. Ensure `openspec/changes/fixed-wrist-3dof/verification.md` is populated with:
   - Executive Summary & Environment
   - Requirement Adherence Audit Matrix (mapping every spec scenario to its verifying test, including "Every emitted pose clears the replayed stock" and "A face-up carve emits no shank or rapid collisions")
   - Resolved Assumptions & Empirical Proof (frames vs 72,961, `SHAFT_BLOCKED_AREA`, `W` vs voxel-audit agreement, smoke-test duration)
   - Nomenclature & Code Symbol Audit
   - Verbatim Execution Logs (all three tiers, the audit gate output, the 0.1 conflict list, the golden re-capture)
4. Automatically run verification via `openspec-verify-change`.

## 8. Verification Review & Single-Pass Automated Repair (Max Retries = 1)
- **If verification succeeds with zero critical issues**:
  1. Sync delta specs via the `openspec-sync-specs` skill for `fixed-wrist-3dof`.
  2. **Open a Pull Request**:
     - Work on `feat/fixed-wrist-3dof` (created from `origin/plan/fixed-wrist-3dof-handoff`).
     - Stage explicit paths only: `git add openspec/changes/fixed-wrist-3dof openspec/specs <implementation and test files from the Target Context Map> presets/demo_head.json presets/demo_head.source.json tests/fixtures/golden_*.json`. Never `git add -A`. Confirm none of the owner's files or `assets/demo_head.stl` are staged.
     - Commit as `feat(fixed-wrist-3dof): implement and verify change`, push with `git push -u origin HEAD`, and open the PR against `main` with `gh pr create`. Use a body summarising `proposal.md` and `verification.md` that names the audit-gate result and `SHAFT_BLOCKED_AREA`, and ends with `🤖 Generated with [Claude Code](https://claude.com/claude-code)`. Report the PR URL.
- **If CRITICAL issues or failed test verification errors are detected on initial pass**:
  1. Announce: "Verification failed on initial pass. Attempting a single bounded repair pass via subagent..."
  2. Delegate a single-pass repair task to `spec-coder-sub` with the verification failure context:
     > "Fix the specific verification failures and test errors reported for change 'fixed-wrist-3dof'. Refer to the error log, make minimal targeted patches to resolve the failures, run verification commands, and update tasks.md. The No-Go list and stop rules in handoff.md section 3 still apply."
  3. Re-run verification via `openspec-verify-change`.
  4. **If verification passes after repair**:
     - Sync delta specs via the `openspec-sync-specs` skill for `fixed-wrist-3dof`.
     - Stage explicit paths, commit, push the branch, and open the PR as above.
  5. **If verification STILL fails after the single repair pass**:
     - **HALT**: Do NOT loop or re-run again. Commit nothing that fails the audit gate. Leave the tree in the `feat/fixed-wrist-3dof` worktree and present the Verification Report and remaining blockers to the user for manual guidance.

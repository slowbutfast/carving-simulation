# Surgical Patch Handoff: OpenSpec Change 'fixed-wrist-3dof' [PATCH-01]

## 0. Where to work
- Work in the existing worktree that has `feat/fixed-wrist-3dof` checked out (`.claude/worktrees/patch-02`, HEAD `c00d22c`). Keep its untracked `.scratch/` as evidence; don't commit it.
- First run `git merge --ff-only patch/fixed-wrist-3dof-01`. That fast-forwards the branch onto the commit carrying this handoff, `patch.md`, the patch tasks and the spec clarification. If it isn't a fast-forward, stop and report.
- Don't touch `main`, `plan/machine-control-grbl`, or any `~/.local/share/opencode/worktree/*` tree.

## 1. Executive Objective & Diagnostic Feedback
- **Change Name**: fixed-wrist-3dof
- **Patch ID**: PATCH-01
- **Objective**: Get the audit gate to 0 collision runs and the replay oracle to 0 violations. Close the shaft-clearance gaps; don't loosen what measures them.
- **Feedback & Diagnostic Trace**:
  ```
  not ok 1 - the default toolpath loads in a headless browser
    the default carve emits 33 rapid/shank runs at grid 128; first SHANK_COLLISION body=shaft frame=41934 worst_sdf=-1.0667785397347553
  # audit gate: 88276 frames, 33 collision runs, 180.1 s at grid 128
  safe-test: status=1 peak_rss_mb=798 wall_s=280 tier=default

  FAIL: test_default_box_demo_head_path_clears_the_replayed_stock (tests/test_stock_model.py:348)
  AssertionError: 5 poses fail the replayed-stock clearance
    70461 finishing 0.134 | 70602 finishing 0.416 | 73741 finishing 0.164 | 77856 finishing 0.531 | 86410 finishing 0.761  (all non-rapid)
  safe-test: status=1 peak_rss_mb=754 wall_s=63 tier=heavy

  FAIL: test_vertical_link_emits_lift_traverse_and_descent (tests/test_path_builder.py:223)
  FAIL: test_non_zero_sliders_on_demo_head_emit_sculpt_sliders_ignored (tests/test_fixed_wrist_defaults.py:85)
    AssertionError: 'SCULPT_SLIDERS_IGNORED' not found in set()

  SHAFT_BLOCKED_AREA = 1.8185680817127259 % (stop threshold 5 %)
  ```
- **Root Cause Analysis**:
  1. **The gate checks poses, not segments.** This is confirmed by reading the code.
     - `_emit_gated_run` (`toolpath/roughing.py:113`) and `_emit_ring` (`toolpath/finishing.py:57`) call `StockModel.clears` only at run samples.
     - The machine sweeps between samples, and `resample` inserts frames on those segments.
     - Finishing samples are 0.5 mm apart but change `z_tip` on steep slopes, so the swept shaft can dip below `W` between two samples that each clear.
     - The 5 oracle violations (finishing, non-rapid, 0.13–0.76 mm, reproduced on the generator's grid) fit this exactly.
  2. **The audit-only runs (~28, including the first at frame 41934) have no established cause.** The oracle, which replays the generator's own `W` model, says frame 41934 clears; the voxel audit says the shaft is 1.07 mm into wax. Both carve the same kerf-inflated blade (`stock_model.stamp` uses a sharp box; `wax_sdf_core.js:216` a rounded box). At grid 128 a voxel is ~0.94 mm and the melt slot is 2.0 mm, so a ~1 mm sliver is one voxel. Either:
     - **(a)** the audit's resolution manufactures slivers that physically melted, or
     - **(b)** the JS tool bodies and the Python unheated silhouette disagree.

     **The "W margin −4.25 mm" in the stop report came from an ad-hoc `.scratch/diag*.py` rebuild that the oracle doesn't reproduce. Don't build on it.**
  3. **Two unit tests fail, and either side may be wrong.** `test_path_builder.py` was edited at 13:04–13:06, just before the stop. `SCULPT_SLIDERS_IGNORED` is still emitted by `face_sculpt.apply_facial_modifications` (`face_sculpt.py:378`) but doesn't reach the API body.

## 2. Strict Target Context Map
| File Path (relative to repo root) | Target Lines | Modification Summary |
|---|---|---|
| `toolpath/roughing.py` | `L113-L166` (`_emit_gated_run`) | Densify each run's clearance test: from the previous emitted sample (or the descent pose) to each candidate, test interpolated poses ≤ `heightmap_cell_mm` apart in arc length (`|r|·Δθ`), with `z_tip` constant at the level. A sample is clear only if it and its incoming segment clear. Keep the prefix / stamp / retest-once structure. |
| `toolpath/finishing.py` | `L57-L120` (`_emit_ring`) | Same densification with `z_tip` interpolated linearly between `max(drop, z_floor)` values. A blocked segment ends the prefix; the existing "skip to the next clear sample with a vertical link" logic handles the rest. |
| `toolpath/stock_model.py` | `L94-L131` (`clears`) | Only if needed: a helper `clears_path(rs, thetas, zs, max_step)` returning per-sample "this sample and its incoming segment clear", built on the existing vectorised `clears`. No change to `stamp`, tolerance or the silhouette. |
| `tests/test_roughing_relief.py`, `tests/test_finishing_polar.py` | append | The new spec scenario: a synthetic `W` ridge between two clear samples blocks the second one (P01.3). |
| `tests/test_stock_model.py` | `L159-L184` (oracle) | **Read-only** unless P01.2 proves the oracle mis-models a pose; any change needs the evidence in verification.md. The oracle must not be weakened. |
| `tests/test_browser_smoke.mjs` | `L145` (`gridN = 128`), `L285` (test timeout `300_000`), `L422-L428` (messages) | **Only under decision B1** (§5): raise the audit grid and the timeout to fit. Nothing else. |
| `static/wax_sdf_core.js` / `toolpath/heightmap.py` | tool-body definitions (`wax_sdf_core.js` `toolFromConfig`, L60-L80; `heightmap.silhouette`, L69-L127) | **Only under decision B2** (§5): fix whichever side disagrees with `machine_geometry.json` `tool`. |
| `toolpath/links.py` **or** `tests/test_path_builder.py` | `links.py L22-L58` / test `L223-L241` | Make code and test agree with "Vertical links only" (spec `face-sculpt-sim`, L108–L122). |
| `server.py` **or** `tests/test_fixed_wrist_defaults.py` | `server.py L284-L329` / test `L85-L93` | Make `SCULPT_SLIDERS_IGNORED` reach the `/api/sculpt-and-sim` body on demo_head with `{"nose": 0.8}`, per the spec scenario (`face-sculpt-sim` L141–L143). |
| `openspec/changes/fixed-wrist-3dof/{verification,tasks,patch,research}.md` | append / tick | Evidence, decision taken, ticks, PATCH-01 → RESOLVED. |

## 3. Blast Radius & Invariant Guardrails
- **STRICT BLAST RADIUS**: Modify ONLY the lines and files in the Target Context Map. The rows marked B1/B2 are only in play under that decision.
- **FORBIDDEN**:
  - Do NOT refactor surrounding working code.
  - Do NOT modify `.env` or credential files.
  - Do NOT modify existing passing tests unless the assertion itself is shown to be wrong against the spec.
  - Do NOT change any of these: `shaft_clearance_tol_mm` (0.25), `rough_stepover_mm` (1.75), `ring_overlap_mm`, `relief_depth_mm`, `heightmap_cell_mm`, `finish_arc_step_mm`, `stamp`'s footprint, the silhouette's sample set (outside B2), or the oracle's tolerance or footprint.
  - Do NOT audit at a grid **coarser** than 128.
  - Do NOT re-capture goldens until P01.7 passes (then task 5.3 as written).
  - Do NOT commit `.scratch/` or the owner's files (`README.md`, `package.json`, `assets/head_2.zip`, `scripts/tunnel.sh`, `assets/demo_head.stl`).
  - **No new diagnostic scripts beyond P01.2.** The previous run wrote 14 `diag*.py` scripts without converging. P01.2 is one classification script plus one grid-256 audit. If its output doesn't fit a row of the §5 table, stop and report the table instead of writing another script.
- **INVARIANTS TO PRESERVE**: every currently passing test keeps passing. `SHAFT_BLOCKED_AREA ≤ 5 %` (the 3.7 stop rule still holds). No `error` diagnostics on the default demo. Frame count stays ≤ 250,000.

## 4. Visual & UI Impact (if applicable)
- Status: Non-visual patch. No styling or layout modifications permitted. (`tests/test_browser_smoke.mjs` is a headless audit, not UI.)

## 5. Reproduction & Verification Protocol
1. **Reproduce first (P01.1):**
   - `scripts/safe-test.sh tests/test_path_builder.py tests/test_fixed_wrist_defaults.py`
   - `RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=8388608 SAFE_TEST_MIN_AVAIL_MB=9216 SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh test_stock_model.TestReplayOracle`

     If the heavy run exits `75` (memory floor), wait and retry later. Don't lower `SAFE_TEST_MIN_AVAIL_MB` below `max(MIN_AVAIL_MB, AS_KB/1024 + 512)`.
   - Confirm the failures match §1. Don't re-run the node lane just to reproduce.
2. **Classify (P01.2), once, foreground:**
   1. Save the default response to `.scratch/default-result.json`.
   2. Run `node scripts/audit_collisions.mjs .scratch/default-result.json --grid 128`, and the oracle replay over the same float64 frames.
   3. Tabulate every run and violation, with class A (the oracle fails too) or class B (audit only).
   4. Then run `node scripts/audit_collisions.mjs .scratch/default-result.json --grid 256` once, and record runs, wall time and peak RSS.
3. **Fix class A (P01.3–P01.4):**
   1. Failing segment-coverage tests first.
   2. Then densified gating in both emitters.
   3. The heavy oracle must report **0** violations.
4. **Resolve class B (P01.5) with the post-fix path** (re-save the result, re-audit at 128 and 256):

   | Observation at grid 256 (post-fix path) | Decision | Action |
   | :--- | :--- | :--- |
   | 0 runs (all class-B runs at 128 vanish) | **B1: voxel artifacts** | Raise the smoke gate's grid (`test_browser_smoke.mjs` L145, L422–L428) to the smallest of {192, 256} at which the post-fix path audits 0 runs, **if** that audit's wall time ≤ 600 s here. Raise the L285 timeout to fit. Record the timing. If > 600 s, **stop and report**: the owner chooses between a slower gate and a more conservative stamp. |
   | Class-B runs persist at the same frames with worst SDF ≤ −0.47 mm (half a 256 voxel) | **B2: geometry mismatch** | Add a test that compares the JS tool bodies (`toolFromConfig`: shaft radius and start station, head envelope, body radius and station) with `heightmap.silhouette`'s unheated samples, plus a pose test at frame 41934 (shaft placement from `tip_xyz_wax`/`tool_axis_wax` vs from `(r_s, θ_s, z_s)`). Fix the side that disagrees with `machine_geometry.json` `tool`. If both agree, **stop and report**. |
   | Anything else (mixed, new frames, class-A runs left) | — | **Stop and report** the P01.2 table and the 256 result. |

5. **Fix the two unit tests (P01.6)** against the spec. State in verification.md whether code or test was wrong.
6. **Gate (P01.7):**
   - `scripts/safe-test.sh --node` → `pass` with **0** audit runs. A `SKIP_BROWSER_TESTS=1` run doesn't count.
   - The heavy oracle → 0.
   - `SHAFT_BLOCKED_AREA ≤ 5 %`.
   - Then tick 3.7 and continue tasks 5.3 (goldens) and 6.1–6.3 exactly as written.
7. **Full regression:** `scripts/safe-test.sh` (default tier, `peak_rss_mb ≤ 1536`, `wall_s ≤ 600`), `scripts/safe-test.sh --node`, and the heavy tier once.

Never use raw `unittest`/`discover`, raw `npm run test:node`, or backgrounded/`nohup`/`setsid`/`&` test runs. Exit `4` means the RSS budget was exceeded; `75` means come back later.

## 6. Surgical Patch Checklist
- [ ] P01.1 Run the reproducing tests (§5.1) and confirm the failures match §1.
- [ ] P01.2 Classify every audit run and oracle violation (class A/B) and run the one-off grid-256 audit; record the table.
- [ ] P01.3 Write the failing segment-coverage tests in `tests/test_roughing_relief.py` and `tests/test_finishing_polar.py`.
- [ ] P01.4 Implement segment-densified gating in `toolpath/roughing.py` (L113–L166) and `toolpath/finishing.py` (L57–L120), plus `stock_model.py` if needed; confirm the heavy oracle reports 0.
- [ ] P01.5 Resolve class B per the §5 table (B1 or B2), or stop and report.
- [ ] P01.6 Fix the vertical-link and sliders tests against the spec.
- [ ] P01.7 Pass the audit gate with 0 runs and `SHAFT_BLOCKED_AREA ≤ 5 %`; tick 3.7; do 5.3 and 6.1–6.3.
- [ ] P01.8 Run the full suites, update verification.md, mark PATCH-01 RESOLVED in `patch.md`, and tick the `tasks.md` checkboxes.

## 7. Finish
- **If P01.7 and the full suites pass:**
  1. Commit to `feat/fixed-wrist-3dof` (code, tests, goldens from 5.3, the change directory).
  2. Sync the delta specs (`openspec-sync-specs fixed-wrist-3dof`).
  3. Push the branch and open a PR against `main` with `gh pr create`. The body summarises the patch, the class A/B outcome and the audit numbers. Don't merge it.
- **If any stop rule fires:** commit the work-in-progress to `feat/fixed-wrist-3dof` (no push, no PR), write the stop section in verification.md with the P01.2 table, and halt.

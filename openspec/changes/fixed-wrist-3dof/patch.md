# Patches: fixed-wrist-3dof

### [PATCH-01] Close the shaft-clearance gaps behind the 3.7 stop rule
- **Date**: 2026-12-05
- **Feedback Source**: Verification Audit (the task 3.7 stop rule, `c00d22c`) and Unit Test Failure.
- **Feedback Summary**:
  - **Overview.** Wiring `W` through the generator (3.7) took the browser audit from 487 to 33 collision runs over 88,276 frames. The gate requires 0. The independent Python replay oracle reports 5 violations. The agent stopped as the rule required. Before stopping, it spent about 20 minutes and 14 `.scratch/diag*.py` scripts trying to reconcile the two models. This patch replaces that open-ended diagnosis with one bounded classification step and a decision table.
  - **Defects:**
    1. **The gate checks poses, not the segments between them** (Logic Bug, Critical).
       - `toolpath/roughing.py:_emit_gated_run` (L113) and `toolpath/finishing.py:_emit_ring` (L57) call `StockModel.clears` at each run sample. The machine, and `resample`, sweep the segment between consecutive samples.
       - Finishing samples are 0.5 mm apart (`finish_arc_step_mm`) and change `z_tip` along steep facial slopes, so the swept shaft can dip below `W` between two samples that each clear.
       - The 5 oracle violations are all finishing, non-rapid, with small margins (0.13–0.76 mm), and they reproduce on the generator's exact grid. That signature fits this defect.
    2. **~28 runs are flagged by the audit but not by the oracle** (Spec / Invariant Mismatch, Important; cause not yet established).
       - The first audit run (frame 41934, roughing cut, shaft, SDF −1.07 mm) is **not** among the oracle's 5. The generator's `W` model, replayed independently, says that pose clears; the JS voxel audit says the shaft is ~1 mm into wax.
       - The stop report's "generator W margin −4.25 mm" came from an ad-hoc `.scratch/diag*.py` rebuild that the oracle does not reproduce. Treat it as unverified until the oracle reproduces it.
       - The two models carve the same kerf-inflated blade: a sharp box in `stock_model.stamp`, and a rounded box (corner radius = kerf) in `wax_sdf_core.js:216`. The audit's grid is 128 cells, about 0.94 mm on the 120 mm box, against a 2.0 mm melt slot. A ~1 mm sliver is one voxel.
       - Two explanations fit, and they need different fixes:
         - **(a) voxel resolution**: the audit can't represent the overlapping 2 mm slots, so it reports slivers that physically melted
         - **(b) a geometry mismatch**: the JS tool bodies and the Python unheated silhouette disagree
    3. **`test_vertical_link_emits_lift_traverse_and_descent` fails** (`tests/test_path_builder.py:223`; Logic Bug or test error, Minor). It expects five link moves, rapid flags `[False, True, True, True, False]` and `h` values per "Vertical links only". The 13:06 run reported a mismatch, and the test file was edited by the agent at 13:04–13:06, so either side may be wrong.
    4. **`test_non_zero_sliders_on_demo_head_emit_sculpt_sliders_ignored` fails** (`tests/test_fixed_wrist_defaults.py:85`; Regression, Minor). `face_sculpt.apply_facial_modifications` still emits `SCULPT_SLIDERS_IGNORED` (`face_sculpt.py:378`), but the API body's `diagnostics` set is empty. Either the request shape (`"sliders"`) isn't what `/api/sculpt-and-sim` reads, or the sculpt diagnostics aren't merged into the success body (`server.py` L284–L329).
  - **Suspected targets:** `toolpath/roughing.py`, `toolpath/finishing.py`, `toolpath/stock_model.py`, `tests/test_stock_model.py`, `tests/test_browser_smoke.mjs` (audit grid, L145/L285/L422–L428), `toolpath/links.py` or `tests/test_path_builder.py`, `server.py` or `tests/test_fixed_wrist_defaults.py`. Not the heightmap, kinematics, defaults or goldens.
  - **Root cause:**
    - #1: segment sweep isn't covered by a pose-only gate. The spec wording allowed it; the spec now requires segment coverage.
    - #2: undetermined between (a) and (b). The classification step decides which.
    - #3 and #4: undetermined between code and test, decided against the spec.
  - **Resolution strategy:**
    1. One classification run that sorts every audit run and oracle violation into:
       - **class A**: the oracle also fails it (a gate miss)
       - **class B**: audit-only

       Plus a single one-off audit at grid 256 on the same result.
    2. Fix class A with segment-interpolated clearance in both emitters.
    3. Resolve class B by the decision table in `handoff-patch.md`. Never loosen `shaft_clearance_tol_mm`, coarsen the audit grid, reduce `relief_depth_mm`, or shrink the oracle.
    4. Fix #3 and #4 against the spec.
- **Reported Issue / Raw Trace**:
  ```
  not ok 1 - the default toolpath loads in a headless browser
    the default carve emits 33 rapid/shank runs at grid 128; first SHANK_COLLISION body=shaft frame=41934 worst_sdf=-1.0667785397347553
  # audit gate: 88276 frames, 33 collision runs, 180.1 s at grid 128
  safe-test: status=1 peak_rss_mb=798 wall_s=280 tier=default

  FAIL: test_default_box_demo_head_path_clears_the_replayed_stock (tests/test_stock_model.py:348)
  AssertionError: 5 poses fail the replayed-stock clearance
    first {'frame': 70461, 'stage': 'finishing', 'margin': 0.13376203510753726, 'rapid': False}
    others: 70602 (0.416), 73741 (0.164), 77856 (0.531), 86410 (0.761)
  safe-test: status=1 peak_rss_mb=754 wall_s=63 tier=heavy

  FAIL: test_vertical_link_emits_lift_traverse_and_descent (test_path_builder.LinksModuleTest)
  FAIL: test_non_zero_sliders_on_demo_head_emit_sculpt_sliders_ignored (test_fixed_wrist_defaults.TestFixedWristDefaults)
  AssertionError: 'SCULPT_SLIDERS_IGNORED' not found in set()

  SHAFT_BLOCKED_AREA = 1.8185680817127259 % (limit 5 %)
  ```
- **Root Cause**: see the summary (#1 confirmed by code reading; #2–#4 decided by P01.2–P01.5).
- **Target Files**: `toolpath/roughing.py`, `toolpath/finishing.py`, `toolpath/stock_model.py`, `tests/test_stock_model.py`, `tests/test_roughing_relief.py`, `tests/test_finishing_polar.py`, `tests/test_browser_smoke.mjs`, `toolpath/links.py` | `tests/test_path_builder.py`, `server.py` | `tests/test_fixed_wrist_defaults.py`, `openspec/changes/fixed-wrist-3dof/{verification,research,tasks,patch}.md`
- **Resolution Strategy**: as above; the full protocol is in `handoff-patch.md`.
- **Status**: RESOLVED (see verification.md, "PATCH-01 resolution"; segment gating was superseded by the clearance sign fix plus `shaft_lateral_margin_mm`)

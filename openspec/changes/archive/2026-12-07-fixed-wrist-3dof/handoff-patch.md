# Surgical Patch Handoff: OpenSpec Change 'fixed-wrist-3dof' [PATCH-02]

(The PATCH-01 handoff this file replaced is in git history at `7a11c3d`.)

## 0. Where to work
- Work in the worktree that has `exec/fixed-wrist-patch-01` checked out (`.claude/worktrees/fw-patch-01`, HEAD `68edbb8`, PR #15).
- First run `git merge --ff-only patch/fixed-wrist-3dof-02`. It fast-forwards onto the commit carrying this handoff, the PATCH-02 record, its tasks and the spec clarification (in both the delta and the synced `openspec/specs/face-sculpt-sim/spec.md`). If it isn't a fast-forward, stop and report.
- Push to the same branch so PR #15 updates. Don't open a new PR, and don't merge.
- Don't touch `main`, `feat/fixed-wrist-3dof`, `feat/machine-control-grbl`, the `.claude/worktrees/machine-control-grbl` or `patch-02` worktrees, or any `~/.local/share/opencode/worktree/*` tree.

## 1. Executive Objective & Diagnostic Feedback
- **Change Name**: fixed-wrist-3dof
- **Patch ID**: PATCH-02
- **Objective**: Make finishing gate the segment it sweeps between samples, not just the samples. Pin the guard band's coverage of roughing. Record why the margin is 0.75. Finish tasks 6.2 and 6.3 so PR #15 can leave draft.
- **Feedback & Diagnostic Trace**:
  ```
  PR #15 review (68edbb8), Important:
    spec L44: dropping the swept-segment scenario relies on sample spacing staying inside the guard band.
    roughing (constant z_tip): need d <= 2*sqrt(2*R*m + m^2) = 4.15 mm (R 2.5, m 0.75); 2 deg step = 2.15 mm at r = 61.6 -> holds
    finishing (z_tip varies): need d <= m = 0.75 mm; _ring_passes (roughing.py:53-55) clamps the step to >= 2 deg:
      r = 21.5 -> 0.75 mm, r = 45 -> 1.57 mm, r = 61.6 -> 2.15 mm -> does NOT hold beyond r ~ 21.5 mm
  verification.md margin sweep: 0.5 -> 2 violations / 4.11 %; 0.75 -> 0 / 4.64 %; 1.0 -> 0 / 5.65 % (over 5 %)
  tasks.md: 6.2, 6.3 unchecked
  ```
- **Root Cause Analysis**:
  - `_emit_ring` (`toolpath/finishing.py:57`) calls `StockModel.clears` only at the run's samples (L89).
  - Those samples come from `roughing._ring_passes` (`finishing.py:217`). Its 2° minimum step overrides `finish_arc_step_mm` beyond r ≈ 14 mm.
  - Along a finishing run `z_tip` follows the drop-cut height, so a pose between two samples sits lower than the higher endpoint. The guard band only extends the *lower* endpoint's check by 0.75 mm laterally. Past r ≈ 21.5 mm, part of each segment is checked by neither endpoint.
  - The default demo is clean because the oracle and the voxel audit test the resampled frames, which happen to clear. That's evidence for one target, not a property of the generator.

## 2. Strict Target Context Map
| File Path (relative to repo root) | Target Lines | Modification Summary |
|---|---|---|
| `toolpath/finishing.py` | `L57-L120` (`_emit_ring`; the gate call at `L89`) | Before accepting the leading clear prefix, also test each candidate's incoming segment: poses interpolated linearly in `(θ, z_tip)` from the previous emitted sample (or the run's first sample), no more than `shaft_lateral_margin_mm` apart in arc length. A sample whose segment fails ends the prefix, exactly like a failing sample; the existing skip-ahead + vertical-link logic handles the rest. No other behaviour change. |
| `toolpath/stock_model.py` | after `clears` (`~L158-L165`) | Optional: `clears_segments(rs, thetas, zs, max_step)`, returning per sample "this sample and its incoming segment clear". Built on `_violation` with densified arrays, vectorised and chunked like `clears`. Don't change `stamp`, `_with_guard_band`, the tolerance or the sign. |
| `tests/test_finishing_polar.py` | append | The scenario "A finishing segment that dips into wax between two clear samples is not emitted": a synthetic `W` with a ridge under the midpoint of two samples 2 mm apart whose own poses clear (the midpoint `z_tip` lower than the higher endpoint's). Assert the second sample isn't emitted without a vertical link. It must fail before P02.2. |
| `tests/test_roughing_relief.py` | append | The scenario "Roughing sample spacing stays inside the guard band's coverage": `_ring_passes` at the committed stock circumradius, max arc spacing ≤ `2·√(2·R·m + m²)`. Expected to pass before and after; record it. |
| `tests/fixtures/golden_*.json` | regenerated | Only if P02.3 shows the default path changed: re-capture all four with `--change fixed-wrist-3dof --reason "PATCH-02 finishing segment gate"`. |
| `openspec/changes/fixed-wrist-3dof/research.md` | append (Verified facts / a decision entry) | The `shaft_lateral_margin_mm` = 0.75 decision: sweep table, 0.36-point headroom, deviation from the PATCH-01 handoff, the trade-off; and the fact that `_ring_passes`'s 2° clamp governs finishing spacing beyond r ≈ 14 mm. |
| `openspec/changes/fixed-wrist-3dof/verification.md` | append | PATCH-02 section; task 6.2 manual results; task 6.3 matrix and resolved assumptions; logs. |
| `openspec/changes/fixed-wrist-3dof/{tasks,patch}.md` | tick / status | P02.x and 6.2/6.3 ticks; PATCH-02 → RESOLVED. |

## 3. Blast Radius & Invariant Guardrails
- **STRICT BLAST RADIUS**: Modify ONLY the lines and files in the Target Context Map.
- **FORBIDDEN**:
  - Do NOT refactor surrounding working code.
  - Do NOT modify `.env` or credential files.
  - Do NOT modify existing passing tests unless the assertion itself is shown wrong against the spec.
  - Do NOT change `shaft_lateral_margin_mm`, `shaft_clearance_tol_mm`, `rough_stepover_mm`, `ring_overlap_mm`, `relief_depth_mm`, `heightmap_cell_mm`, `finish_arc_step_mm`, `_ring_passes` (including its 2° clamp), the stamp, or the oracle. A finer finishing step would be a separate change.
  - Do NOT touch roughing's gate; the guard band already covers it, and the invariant test pins that.
  - Do NOT commit `.scratch/` or the owner's files (`README.md`, `package.json`, `assets/head_2.zip`, `scripts/tunnel.sh`, `assets/demo_head.stl`).
  - No ad-hoc diagnostic scripts. The tests and the existing probes are the instruments.
- **Stop rules**:
  - `SHAFT_BLOCKED_AREA > 5 %` on the default demo after P02.2 → stop and report the value. Don't loosen anything to get under it.
  - The audit gate reports any run after P02.2 → stop and report the first run.
  - Default tier over `peak_rss_mb 1536` or `wall_s 600` → stop and report.
- **INVARIANTS TO PRESERVE**: every currently passing test keeps passing; the audit gate is 0 runs at grid 128; the full-scale oracle is 0; no `error` diagnostics on the default demo; frames ≤ 250,000.

## 4. Visual & UI Impact (if applicable)
- Status: Non-visual patch. No styling or layout modifications permitted.

## 5. Reproduction & Verification Protocol
1. **Reproduce first:** add the P02.1 tests, then run `scripts/safe-test.sh tests/test_finishing_polar.py tests/test_roughing_relief.py`. The finishing scenario must **fail** and the roughing invariant should pass; record both.
2. **Apply the minimal fix** (P02.2) in `toolpath/finishing.py`, plus the optional `stock_model.py` helper.
3. **Verify the fix:** re-run `scripts/safe-test.sh tests/test_finishing_polar.py tests/test_roughing_relief.py tests/test_stock_model.py` → pass.
4. **Default demo (P02.3):** generate it and record frames, `SHAFT_BLOCKED_AREA`, `POLE_RESIDUAL` and generation time against PATCH-01 (86,680 frames, 4.64 %). Run the full-scale oracle:

   `RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=8388608 SAFE_TEST_MIN_AVAIL_MB=9216 SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh test_stock_model.TestReplayOracle`

   If it exits `75`, use the cap-coupled fallback from PATCH-01: `SAFE_TEST_AS_KB=4718592 SAFE_TEST_MIN_AVAIL_MB=5120 SAFE_TEST_BUDGET_MB=4096`. Never set the floor below `max(MIN_AVAIL_MB, AS_KB/1024 + 512)`.

   If the path changed, re-capture the goldens, then run `scripts/safe-test.sh --node` (audit gate 0 runs).
5. **Tasks 6.2/6.3 (P02.4–P02.5):** do the research entry, the tests.md manual verification, and the full Requirement Adherence Matrix.
6. **Full regression (P02.6):** `scripts/safe-test.sh` (default tier ≤ 1536 MB / ≤ 600 s), `scripts/safe-test.sh --node`, and the heavy tier once.

Never use raw `unittest`/`discover`, raw `npm run test:node`, or backgrounded/`nohup`/`setsid`/`&` runs. Exit `4` means over the RSS budget; `75` means come back later.

## 6. Surgical Patch Checklist
- [ ] P02.1 Add the two tests; run `scripts/safe-test.sh tests/test_finishing_polar.py tests/test_roughing_relief.py`. Confirm the finishing scenario fails and the roughing invariant passes.
- [ ] P02.2 Implement the segment gate in `toolpath/finishing.py:_emit_ring` (L57–L120), plus the optional `stock_model.py` helper.
- [ ] P02.3 Re-run the targeted tests (pass). Record the default-demo numbers and the full-scale oracle (0). If the path changed, re-capture the goldens and get the audit gate to 0 runs.
- [ ] P02.4 Add the research.md margin decision entry.
- [ ] P02.5 Do tasks 6.2 and 6.3 in verification.md.
- [ ] P02.6 Run the full suites, tick `tasks.md`, mark PATCH-02 RESOLVED, push to `exec/fixed-wrist-patch-01`, and take PR #15 out of draft (`gh pr ready 15`). Don't merge.

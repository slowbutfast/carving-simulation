# OpenCode Orchestration Handoff: OpenSpec Change 'machine-control-grbl' (resume)

You are the orchestration agent for OpenSpec change 'machine-control-grbl', running in OpenCode. Sections 0–5 are **implemented, committed and passing**. Your job is the remainder: tasks R.1, R.2, 6.1, 6.2, 7.1, 7.2 and 7.3. Then verify, sync specs and open the PR.

The original full-change handoff is in git history at `8e09a24`. Don't re-run anything it covered.

Read these before starting. They are the contract:
- `openspec/changes/machine-control-grbl/specs/machine-control/spec.md`
- `architecture.md` (decisions 1–16; 12 and 16 cover the fixed-wrist interaction)
- `tasks.md`: sections 6 and 7, and group R at the bottom
- `verification.md`: what is already recorded. Extend it; don't rewrite it
- `revisions.md`: the last entry explains this resume

## 0. Resume protocol (read first)

The previous run was killed by its 30-minute limit partway through 7.1, and nothing was committed. This run must survive the same cut-off.

- **Branch.** Create `exec/machine-control-grbl` from `origin/feat/machine-control-grbl` (`44aa5b1` or later), in your own worktree:

  `git switch -c exec/machine-control-grbl origin/feat/machine-control-grbl`

  `feat/machine-control-grbl` is checked out in another worktree, so don't check it out directly. If `exec/machine-control-grbl` already exists, you are resuming: `git switch exec/machine-control-grbl` and continue.
- **Base check.** `git merge-base --is-ancestor e1fbaf0 HEAD` must succeed; that's PR #15's merge, the 3-DOF `main`. If it doesn't, stop and report.
- **Commit and push after every task.** After each task's checkbox is ticked and its verification.md section written, commit (`wip(machine-control-grbl): <task id> …`) and `git push -u origin exec/machine-control-grbl`. A cut-off then loses at most one task.
- **Resume rule.** On start, read `tasks.md` and begin at the first unticked task among R.1, R.2, 6.1, 6.2, 7.1, 7.2, 7.3. Never redo a ticked one.
- **Do the work directly.** These tasks are mostly running commands and recording results. Delegating each one to `spec-coder-sub` costs time this run doesn't have. Use a subagent only for the single repair pass in §8.

## 1. Orchestration Directive
- **Change Name**: machine-control-grbl
- **State**: sections 0–5 ticked. Rebased onto `main` @ `e1fbaf0`. The machine, config and module-structure suites pass: 97 tests on 2026-12-06 after the rebase fix `44aa5b1`.
- **Architecture Paradigm**: Vertical Slice Architecture. `machine/` never imports `toolpath`, `toolpath_sim`, `face_sculpt` or `server`. Generation code never imports `machine`.
- **What changed underneath.** `fixed-wrist-3dof` is merged:
  - φ is locked at 0, and frames still carry a `phi` column, always 0.
  - `v_max.phi_deg_s` and `limits.phi_limits_deg` are gone. `machine_config.py` rejects them by name.
  - The default demo is `demo_head` on the 100 × 120 × 56 box (golden `demo_head_box`, 87,810 frames).
  - There are four goldens: `base_head`, `head_2`, `short_stock`, `demo_head_box`.

## 2. Target Context Map

| File Path (relative to repo root) | Target Lines | Modification Summary |
|---|---|---|
| `openspec/changes/machine-control-grbl/verification.md` | §"0.1", §"0.2" (L11–L25), then append | **R.1:** add a "0.1 (resume)" paragraph for the merged case, and a new 0.2 table for all four targets at `h_mm_s` = 60 (frames, simulated duration, rapid frames). Mark the old table superseded. Then add 6.2, 7.x and the PR-level sections |
| `scripts/export_frames.py` | `TARGETS` (L30), `_build_target` (L33–L55), `--target` default (L78) | **R.2:** add `demo_head_box`, built exactly like `tests/_phase_probe.py` `build_target("demo_head_box")` (L264+). Make it the default. Don't change `FRAME_KEYS` or the float64 export |
| `tests/test_machine_postprocess.py` (or a new `tests/test_export_frames.py`) | append | **R.2:** exporting `short_stock` (cheap) gives float64 frames with every `phi == 0.0`, with a count equal to the probe's. The `demo_head_box` target resolves without error (build only, or `@heavy` if it generates) |
| `machine_config.json` | `v_max.h_mm_s` (≈L33) | **6.1:** 60.0 → 15.0. `machine.controller.note` already states the rationale; don't edit it |
| `tests/fixtures/golden_*.json` (4) | regenerated | **6.2:** `scripts/extract_golden.py after --change machine-control-grbl --reason "v_max.h_mm_s 60→15 (step-rate ceiling)"` |
| `openspec/changes/machine-control-grbl/metrics-after-*.json` | `[NEW]`, written by extract_golden | **6.2:** commit them, as earlier changes did |
| any test asserting `h_mm_s == 60` | as found | **6.1:** only if a test pins the old value. Change the assertion to 15 and list it in verification.md |
| `openspec/changes/machine-control-grbl/tasks.md` | ticks | tick R.1, R.2 and 6.1–7.3 as each one genuinely passes |

## 3. Technical & Architectural Boundaries
- **In-Scope Decisions**: unchanged from architecture.md. In particular:
  - `v_max.h_mm_s` 60 → 15 is the **only** change to generation behaviour.
  - It changes timing only. `kinematics.segment_timing` sets `dt`, while resampling is spatial. So **frame counts must equal the new R.1 baseline**, and only durations grow.
- **Hard Exclusions / No-Go**:
  - Do NOT modify `.env`, `.env.*`, or credential files.
  - Do NOT touch `machine/` modules except to fix a defect a test exposes in 7.x (say so in verification.md), and don't touch `toolpath/`, `kinematics.py`, `server.py`, `server_support/`, `static/`, or presets' geometry.
  - Do NOT re-implement, refactor or re-verify sections 1–5. Their TDD logs are already in verification.md.
  - Do NOT commit the owner's files: `README.md`, `package.json`, `assets/head_2.zip`, `scripts/tunnel.sh`, `assets/demo_head.stl`. Check `git status` before every `git add`, and stage paths explicitly (never `git add -A`).
  - Do NOT write `machine_calibration.json`.
  - Do NOT touch `main`, `feat/machine-control-grbl`, `plan/machine-control-grbl`, other `exec/*` branches, the `.claude/worktrees/*` trees, or other `~/.local/share/opencode/worktree/*` trees.
  - No ad-hoc diagnostic or probe scripts committed to the repo. Temporary ones go in `.scratch/` and are deleted after use (0.2 used a temporary `tests/_baseline_probe.py`; do the same and delete it).
- **Stop rules** (commit, push, then stop and report the numbers):
  - Any golden frame count differs from the R.1 baseline after 6.1. That would mean the speed cap changed geometry.
  - Default tier over `peak_rss_mb 1536` or `wall_s 600`.
  - The node lane's audit gate reports any run (the default demo must stay at 0).
  - `machine.postprocess` refuses any frame of the default demo export, or `machine.sender --dry-run` fails on it.

## 4. Visual & UI Design Specifications & Vision Verification
- **Status: Non-visual / Backend change.** No UI components, layout or styling.

## 5. Test Scaffolding & Verification Commands
- **Runner**: `scripts/safe-test.sh` (AGENTS.md).
  - Per task: `scripts/safe-test.sh tests/<file>.py` (foreground, touched files only).
  - 7.1: `scripts/safe-test.sh`, then `scripts/safe-test.sh --node`, then the heavy tier once:

    `RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=8388608 SAFE_TEST_MIN_AVAIL_MB=9216 SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh`

    If that exits `75` on the memory floor, use the cap-coupled fallback #12 and #15 used: `SAFE_TEST_AS_KB=4718592 SAFE_TEST_MIN_AVAIL_MB=5120 SAFE_TEST_BUDGET_MB=4096`. Record which one ran. Never set the floor below `max(MIN_AVAIL_MB, AS_KB/1024 + 512)`.
- **Never**: raw `python -m unittest` / `discover`; backgrounded, `nohup`, `setsid` or `&` runs; raw `npm run test:node`.
- **Lock**: if `safe-test.sh` exits `75` on the lock, another worktree's run holds it. Wait and retry; never bypass it. Exit `4` means over the RSS budget.
- **Time budget.** Expect roughly 10 min for R.1 and 6.2 together (eight probe generations) and roughly 25 min for 7.1 (default ≈ 5.5, node ≈ 5, heavy ≈ 10). With the per-task commits, a cut-off between them is harmless.

## 6. Implementation Task Checklist
- [ ] R.1 Re-record 0.1 (merged case, `e1fbaf0`) and the 0.2 baseline at `h_mm_s` = 60 for `base_head`, `head_2`, `short_stock`, `demo_head_box` (frames, simulated duration, rapid frames); the old table marked superseded
- [ ] R.2 `scripts/export_frames.py`: add `demo_head_box` (as `tests/_phase_probe.py` builds it), make it the default target; test φ = 0 and frame-count parity
- [ ] 6.1 Set `v_max.h_mm_s` to 15 (rationale stays in `machine.controller.note`)
- [ ] 6.2 Re-capture all four goldens: `scripts/extract_golden.py after --change machine-control-grbl --reason "v_max.h_mm_s 60→15 (step-rate ceiling)"`. Record the before/after frame count (must be equal) and simulated duration against R.1's table
- [ ] 7.1 Default tier (≤ 1536 MB, ≤ 600 s), `--node` (audit gate 0 runs), heavy tier once; record the `safe-test:` summary lines verbatim
- [ ] 7.2 `python scripts/export_frames.py -o .scratch/default-frames.json` (default `demo_head_box`), then `python -m machine.postprocess .scratch/default-frames.json -o .scratch/default.nc`, then `python -m machine.sender --dry-run .scratch/default.nc` (check `--help` for the exact argument form). Record the frame count, G-code line count, planned time and any refusal. This is the **merged** branch of 7.2: no φ ≠ 0 refusal is expected. Don't commit `.scratch/`
- [ ] 7.3 Populate verification.md:
  - the Requirement Adherence Matrix, covering every spec scenario
  - the 0.3 reference results (already there; confirm)
  - assumptions resolved or still unverified (step angle, microstepping, θ ratio, step-rate ceiling, servo resolution)
  - verbatim logs
  - the tests.md manual hardware checks, marked **pending owner**

## 7. Post-Implementation & Verification Obligations
1. Every checkbox in `tasks.md` is `- [x]`, and only for runs that genuinely passed. The hardware checks stay **pending owner** and are never ticked or invented.
2. Data preservation: the re-captured golden frame counts equal R.1's. Only durations change, and only where `h` motion dominates.
3. Run `openspec-verify-change machine-control-grbl`.

## 8. Verification Review & Single-Pass Automated Repair (Max Retries = 1)
- **If verification succeeds with zero critical issues**:
  1. Sync delta specs via `openspec-sync-specs` for `machine-control-grbl` (creates `openspec/specs/machine-control/spec.md`).
  2. Commit, stage paths explicitly (check `git status` first), and push `exec/machine-control-grbl`.
  3. Open a PR against `main` with `gh pr create`. The body should summarise `proposal.md` and `verification.md`, the pending-owner hardware checks, and the 7.2 dry-run numbers. Report the URL. Do not merge.
- **If verification reports CRITICAL issues or a test fails**:
  1. One bounded repair pass via `spec-coder-sub`, with the failure context and minimal targeted patches. Then re-verify.
  2. If it passes: sync, commit, push and open the PR as above.
  3. If it still fails: **HALT**. Commit and push the WIP to `exec/machine-control-grbl` (no PR), and report the blockers.

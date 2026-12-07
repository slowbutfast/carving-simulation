# Surgical Patch Handoff: OpenSpec Change 'machine-control-grbl' [PATCH-01]

## 0. Where to work
- Work in the worktree that has `exec/machine-control-grbl` checked out (`carving-simulation-wt/exec-machine-control-grbl`; PR #16, head `8f6644d`).
- First run `git merge --ff-only patch/machine-control-grbl-01`. That fast-forwards onto the commit carrying this handoff, `patch.md`, the P01 tasks, and the spec edits (both the delta spec and the synced `openspec/specs/machine-control/spec.md`). If it isn't a fast-forward, stop and report.
- Commit and push after each P01 task (`wip(machine-control-grbl): P01.x …`). That way a time-limit cut-off loses at most one task, and a re-run resumes at the first unticked P01 box.
- Push to `exec/machine-control-grbl` so PR #16 updates. Don't open a new PR, and don't merge.
- Don't touch `main`, `feat/machine-control-grbl`, `plan/machine-control-grbl`, the `.claude/worktrees/*` trees, or other `~/.local/share/opencode/worktree/*` trees.

## 1. Executive Objective & Diagnostic Feedback
- **Change Name**: machine-control-grbl
- **Patch ID**: PATCH-01
- **Objective**: Make the post-processor refuse θ past the hard stop as written to `Y`, and stop sub-0.0005 per-frame motion from being silently dropped. Also pin the dry-run emulator's default settings to the generator, and correct one verification note.
- **Feedback & Diagnostic Trace**:
  ```
  PR #16 review (8f6644d), Important:
    [machine/postprocess.py:L77-L96, L166-L170, L114-L125] _check_limits tests _wrap_deg(theta) against
      [-170, 170]; _axis_words and the approach write Y = theta*180/pi unwrapped. theta = 190 deg passes as
      -170 and is written Y190.000 -- past the stop.
    [machine/postprocess.py:L114-L125, L172-L196] _axis_words(previous, current) compares with the previous
      frame, not the last written value; a drift < 0.0005 per frame never reaches the machine
      (1,000 x 0.0004 mm = 0.4 mm of h lag).
  Nit:
    [machine/transport.py:L102] DEFAULT_GRBL_SETTINGS drifted from grbl_settings.generate()
      ($23 0 vs 2, $132 160.000 vs 160.491); [machine/sender.py:L366] --dry-run help is silent about
      skipping the $$ comparison.
    [verification.md 7.2] planned < simulated time is attributed to "coalesced dwells"; the post-processor
      does not coalesce (each held frame is its own G4). The gap is rapids: _rapid_seconds uses v_max only,
      and zero-change rapids are dropped.
  ```
- **Root Cause Analysis**:
  - **θ check.** The limit check copied `kinematics.validate_joint`'s `_wrap_deg`. That's right for a simulator angle and wrong for a physical axis with a stop: the G-code `Y` is the unwrapped value, so the guard must test that value.
  - **Word drift.** Word omission is frame-to-frame differencing. GRBL is modal with `G90` absolute coordinates, so what matters is the difference from the position last *commanded*, not from the previous frame.

## 2. Strict Target Context Map
| File Path (relative to repo root) | Target Lines | Modification Summary |
|---|---|---|
| `machine/postprocess.py` | `L77-L96` (`_check_limits`) | Test `θ_deg = θ·RAD2DEG` **unwrapped** against `theta_limits_deg`. The refusal message keeps its current form (`frame N: joint theta=190.000 deg is outside [-170.0, 170.0] deg`). Delete `_wrap_deg` (L46–L50) if nothing else uses it |
| `machine/postprocess.py` | `L114-L125` (`_axis_words`), `L166-L196` (approach + loop) | `_axis_words(last, current)` compares against a `last = {"X": r0, "Y": θ0_deg, "Z": h0}` dict seeded from frame 0 by the two approach lines. After emitting a `G0`/`G1`, update `last` for the words written. A dropped zero-change rapid and a `G4` dwell don't update it. **`dt` for `G1 F=60/dt` is still the frame-to-frame `dt`**; only word omission changes. Keep the dwell rule: no words and `dt > 0` gives `G4 P<dt>` |
| `machine/transport.py` | `L102` (`DEFAULT_GRBL_SETTINGS`) | Update the values to equal `grbl_settings.generate(load_config())` on the committed config. Leave the `FakeGrbl.__init__` signature alone |
| `machine/sender.py` | `L366` (`--dry-run`) | Add `help=` text: it emulates a controller loaded with the generated settings, so it does not compare against a real controller's `$$` |
| `tests/test_machine_postprocess.py` | append | The scenario "An unwrapped theta past the stop is refused" (θ = 190°; also assert 169.9° passes). The scenario "A sub-threshold drift still reaches the machine" (2,000 frames, +0.0003 mm `h` each, `dt` 0.01: the last `Z` word is within 0.0005 of the final `h`; also, no `G1` lacks axis words). Both must fail before P01.2 |
| `tests/test_machine_transport.py` | append | `DEFAULT_GRBL_SETTINGS` equals `{s.n: s.value for s in grbl_settings.generate(load_config())}` |
| `openspec/changes/machine-control-grbl/verification.md` | §7.2 "planned_seconds" paragraph; append a PATCH-01 section | Correct the explanation (rapids, not dwells); record P01 before/after (line count, planned time) |
| `openspec/changes/machine-control-grbl/research.md` | append under "Raised but not acted on" (or equivalent) | Follow-up: `kinematics.validate_joint` also wraps θ for its limit check. It's out of this change's blast radius (generation code), and a separate change should decide whether the generator must also check unwrapped θ |
| `openspec/changes/machine-control-grbl/{tasks,patch}.md` | ticks / status | P01.x ticked; PATCH-01 → RESOLVED |

## 3. Blast Radius & Invariant Guardrails
- **STRICT BLAST RADIUS**: Modify ONLY the lines and files in the Target Context Map.
- **FORBIDDEN**:
  - Do NOT refactor surrounding working code.
  - Do NOT modify `.env` or credential files.
  - Do NOT modify existing passing tests unless the assertion itself is shown wrong against the spec. One exception: if an existing post-processor test pins a line count that changes because a drifting word is now written, update it and list it in verification.md.
  - Do NOT touch `kinematics.py`, `toolpath/`, `server.py`, `static/`, `machine_config.json`, goldens, or any `metrics-*.json`. Generation output must not change.
  - Do NOT change `WORD_EPSILON`, the 3-decimal format, the `G93`/`F = 60/dt` rule, or the dwell rule.
  - Do NOT write `machine_calibration.json`. 7.2's re-run uses a throwaway overlay in `.scratch/`, as before, and `.scratch/` isn't committed.
  - Do NOT commit the owner's files (`README.md`, `package.json`, `assets/head_2.zip`, `scripts/tunnel.sh`, `assets/demo_head.stl`). Stage paths explicitly; never `git add -A`.
  - No ad-hoc diagnostic scripts in the repo.
- **Stop rules** (commit, push, then report):
  - The default demo's post-process refuses any frame after P01.2. That would mean real frames sit outside the unwrapped travel. Report the first frame index, stage and θ, and don't widen the limits.
  - The 7.2 dry run fails.
  - The default tier goes over `peak_rss_mb 1536` or `wall_s 600`.
- **INVARIANTS TO PRESERVE**:
  - All currently passing tests still pass.
  - The default demo still has 87,810 frames, and post-processes with every `G1` line's `60/F` equal to its frame `dt` within 1e-6.
  - The program line count may rise slightly, as drifting words now get written. Record it.

## 4. Visual & UI Impact (if applicable)
- Status: Non-visual patch. No styling or layout modifications permitted.

## 5. Reproduction & Verification Protocol
1. **Reproduce first:** add the P01.1 tests, then run `scripts/safe-test.sh tests/test_machine_postprocess.py`. Both new scenarios must **fail**; record the output.
2. **Apply the minimal fix** (P01.2, P01.3).
3. **Verify the fix:** `scripts/safe-test.sh tests/test_machine_postprocess.py tests/test_machine_transport.py tests/test_machine_sender.py tests/test_module_structure.py` should all pass.
4. **End to end (P01.4):** run these three commands in order:
   - `python scripts/export_frames.py -o .scratch/default-frames.json`
   - `python -m machine.postprocess .scratch/default-frames.json --calibration .scratch/calibration.json -o .scratch/default.nc`
   - `python -m machine.sender --dry-run --yes-heater-ready --allow-unverified --calibration .scratch/calibration.json .scratch/default.nc`

   Use the same argument form as verification.md 7.2. Record the frames, lines and planned time against 87,810 / 87,815 / 3,768.974 s.
5. **Regression (P01.5):** `scripts/safe-test.sh` (default tier, ≤ 1536 MB, ≤ 600 s). The node lane and heavy tier aren't needed: nothing they cover changes. Say so in verification.md.

Never use raw `unittest`/`discover`, raw `npm run test:node`, or backgrounded/`nohup`/`setsid`/`&` runs. Exit `4` means over the RSS budget; `75` means come back later (wait; don't bypass).

## 6. Surgical Patch Checklist
- [ ] P01.1 Add the two scenario tests. Run `scripts/safe-test.sh tests/test_machine_postprocess.py` and confirm both fail.
- [ ] P01.2 Fix `machine/postprocess.py`: unwrapped θ check (L77–L96), and last-written word tracking (L114–L125, L166–L196).
- [ ] P01.3 Pin `DEFAULT_GRBL_SETTINGS` to `generate()` with a test, and add the `--dry-run` help text.
- [ ] P01.4 Re-run the targeted suites (pass) and the 7.2 export → post-process → dry run (record the numbers). Correct the 7.2 explanation, and add the `kinematics` follow-up to research.md.
- [ ] P01.5 Default tier. Update verification.md, tick `tasks.md`, mark PATCH-01 RESOLVED in `patch.md`, push to `exec/machine-control-grbl`. Don't merge.

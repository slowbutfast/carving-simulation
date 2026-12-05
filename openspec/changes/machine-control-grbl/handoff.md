# OpenCode Orchestration Handoff: OpenSpec Change 'machine-control-grbl'

You are the orchestration agent for OpenSpec change 'machine-control-grbl' running in OpenCode.
Your primary directive is to execute this change using the **`openspec-apply-sub`** skill, which delegates task implementation to the `spec-coder-sub` subagent.

Read these before delegating anything. They are the contract:
- `openspec/changes/machine-control-grbl/specs/machine-control/spec.md`: 8 requirements and every scenario.
- `architecture.md`: decisions 1–16.
- `research.md`: the glossary, especially *Joint axis mapping*, *Unverified* and *Calibration*.
- `revisions.md`: what the review changed, and why.

## 1. Orchestration Directive
- **Change Name**: machine-control-grbl
- **Target Skill**: `openspec-apply-sub` (or `/opsx:apply-sub machine-control-grbl`)
- **Architecture Paradigm**: Vertical Slice Architecture (VSA). `machine/` is one new slice; it never imports `toolpath`, and generation code never imports `machine`.
- **Branch**: create `feat/machine-control-grbl` from `origin/plan/machine-control-grbl` (the same commits as local `main`: plan `1dcc571`, revision `66a6a21`, this handoff). `origin/main` does **not** have the change directory yet; if `openspec/changes/machine-control-grbl/` is missing, you branched from the wrong ref.
- **Base**: today's `main`. Do **not** wait for, rebase onto, or touch `feat/fixed-wrist-3dof`: it is parked at its own stop rule (`c00d22c`, unpushed). Task 0.1 records which case applied.

## 2. Target Context Map

| File Path (relative to repo root) | Target Lines | Modification Summary |
|---|---|---|
| `machine/__init__.py` | `[NEW]` | Empty package marker (no re-exports, no imports) |
| `machine/transport.py` | `[NEW]` | `Transport` interface (`write`, `readline(timeout)`, `close`); `SerialTransport` with `import serial` **inside `__init__`**; `FakeGrbl` and `FakeTmc2209` test doubles (architecture decision 8; tasks 1.1, 4.2) |
| `machine/drivetrain.py` | `[NEW]` | Steps per unit for belt, drum and leadscrew axes; `machine_calibration.json` overlay; provenance + `verified` per value (spec "Drivetrain-derived steps per unit") |
| `machine/grbl_settings.py` | `[NEW]` | Pure `$`-settings generator; step-rate feasibility gate; file writer with a source comment per line; `--apply` CLI that echoes and confirms each line. `$32=0`, `$5=0`, `$20–$22=1`, `$23` from directions, `$24–$27` from shared scalars |
| `machine/postprocess.py` | `[NEW]` | float64 frames → G93 program: preamble, safe approach (`G0 X Y` then `G0 Z`), `G1 F=60/dt`, `G0` for rapids, `G4 P<dt>` for held frames, θ rad → degrees, omitted unchanged words, refusals, line → frame map. CLI `python -m machine.postprocess <frames.json> -o <file.nc>` that refuses `/result` payloads (`columns` key) |
| `machine/tmc2209.py` | `[NEW]` | UART datagrams, CRC8 (poly `0x07`, LSB-first), echo discard, `configure_for_homing` (`GCONF` with `pdn_disable=1`, `en_SpreadCycle=0`, **`mstep_reg_select=0`**; then `IHOLD_IRUN`, `TCOOLTHRS`, `SGTHRS`; **never `CHOPCONF`**), `restore_run_current`, `read_sg_result`, wrap-aware `IFCNT` check |
| `machine/sender.py` | `[NEW]` | Spec order: banner → `$$` compare → unverified gate → TMC → `$H` → restore → `G10 L20 P1 X<r_max−pull_off> Y<θ_min+pull_off> Z<h_max−pull_off>` → heater gate → character-counted stream; `!` + `0x18` on any `error:`/`ALARM:`; `--dry-run`, `--yes-heater-ready`, `--allow-unverified` |
| `machine/calibrate.py` | `[NEW]` | Far-end jog travel with `0x18` → banner → `$H` recovery; 0.9–1.1 travel-ratio refusal; stall-threshold step; 180° θ ratio move from the stop; servo neutral; writes `machine_calibration.json` only on full success |
| `machine/firmware/README.md` | `[NEW]` | Fork URL + pinned commit, `config.h` changes (variable spindle, `HOMING_CYCLE_0=Z`, `_1=X`, `_2=Y`, directions), build/flash steps, `$32=0` rationale. **No firmware source** |
| `machine/firmware/WIRING.md` | `[NEW]` | Switch parts per limit input (NO, parallel, ~0.1 µF), DIAG → θ limit, USB-UART → PDN_UART via 1 kΩ, servo on spindle PWM with the Uno Z-limit/spindle pin swap, microstepping r 1/16, θ 1/16 (pins), h 1/4 |
| `machine_config.json` | `L1-L98` (add a top-level `machine` block; `v_max.h_mm_s` at `L33` changes only in task 6.1) | `machine` block exactly per spec "Machine configuration block with provenance". No new keys inside `v_max`; the rationale goes in `machine.controller.note` |
| `machine_config.py` | `L144-L236` (`_validate_stock` neighbourhood, `validate_config` at `L178`) | Add `_validate_machine(config)` and call it from `validate_config`; errors name the key path |
| `tests/_fixtures.py` | `L51-L60` (`legacy_cylinder_config`), `L146` (`load_config`) | Only if a fixture builds a config that bypasses the committed `machine` block; `legacy_cylinder_config` starts from `kinematics.load_config()` and should inherit it |
| `tests/test_module_structure.py` | `L48` (`ISOLATED_PACKAGES`), `L66` (budget scan packages) | Add `"machine"` to both; add the no-`serial`-at-import and no-`toolpath`-import checks |
| `scripts/export_frames.py` | `[NEW]` | Generate a preset/config target and dump float64 frames JSON (`t, r, theta, h, phi, z_s, is_rapid, stage`). It may import the generator; `machine/` may not |
| `scripts/extract_golden.py` | `L27` (`TARGETS`), CLI only | **Run, don't edit**: task 6.2 re-captures with `--change machine-control-grbl --reason "v_max.h_mm_s 60→15 (step-rate ceiling)"` |
| `requirements-machine.txt` | `[NEW]` | `pyserial` only. Do not add it to `requirements.txt` or `requirements-dev.txt` |
| `tests/test_machine_transport.py` | `[NEW]` | Fakes' own behaviour (task 1.1) |
| `tests/test_machine_drivetrain.py` | `[NEW]` | Config block + steps per unit |
| `tests/test_machine_settings.py` | `[NEW]` | Settings generator + feasibility |
| `tests/test_machine_postprocess.py` | `[NEW]` | Post-processor; inputs built from synthetic φ = 0 joints via `kinematics.build_trajectory` (`kinematics.py:L479`) |
| `tests/test_machine_tmc2209.py` | `[NEW]` | Datagrams, CRC vector derived by hand from the datasheet algorithm, `GCONF` bits, echo, `IFCNT` wrap |
| `tests/test_machine_sender.py` | `[NEW]` | Ordering asserted from the `FakeGrbl` byte log; all sender scenarios |
| `tests/test_machine_calibrate.py` | `[NEW]` | Calibration scenarios + `WIRING.md`/`README.md` content checks |
| `tests/fixtures/golden_*.json` | regenerated | Task 6.2 only, after sections 1–5 pass |
| `openspec/changes/machine-control-grbl/research.md` | append | Task 0.3 reference results; fork choice (5.4) |
| `openspec/changes/machine-control-grbl/verification.md` | `[NEW]` | Task 7.3 |

## 3. Technical & Architectural Boundaries
- **In-Scope Decisions** (architecture.md):
  - Joint-space G-code: `X = r` mm, `Y = θ` **degrees**, `Z = h` mm. Frames carry θ and φ in **radians**; convert θ only.
  - `G93` inverse time, `F = 60 / dt` per `G1`; `G0` for rapids. Never `G94` with a mixed-unit feed.
  - `$32=0`. Laser mode drops the servo PWM on `G0`/`G4`/idle.
  - The sender **reads and checks before it moves**: no `$H`, no TMC write until `$$` matches and `$100–$102` are verified (or `--allow-unverified`).
  - The sender never writes `$` settings; only `grbl_settings --apply` does, interactively.
  - TMC2209: `mstep_reg_select = 0`; never write `CHOPCONF`; verify every write by `IFCNT == (before + 1) & 0xFF`; discard the single-wire echo.
  - Homing scalars `$24–$27` are shared (GRBL 1.1 has one of each); `pull_off` is mm on r/h and degrees on θ.
  - `machine_calibration.json` overlays `machine_config.json`; it never edits it.
  - The post-processor reads float64 frames only and refuses `/result` (float32 `t`).
  - `v_max.h_mm_s` 60 → 15 is the **only** change to generation behaviour, and it lands with the golden re-capture (6.1–6.2).
- **Hard Exclusions / No-Go**:
  - Do NOT modify `.env`, `.env.*`, or credential files.
  - Do NOT introduce dependencies beyond `pyserial`, and only in `requirements-machine.txt`. No `import serial` at module import time anywhere.
  - Do NOT import `toolpath` (or `toolpath_sim`, `face_sculpt`, `server`) from any `machine/` module.
  - Do NOT vendor firmware source or `config.h` into the repo; record changes as a diff/description in `firmware/README.md`.
  - Do NOT touch `toolpath/`, `kinematics.py`, `server.py`, `server_support/`, `static/`, or presets' geometry.
  - Do NOT check out, rebase onto, cherry-pick from, or modify `feat/fixed-wrist-3dof`, the `.claude/worktrees/patch-02` worktree, or any `~/.local/share/opencode/worktree/*` tree.
  - Do NOT commit the owner's files: `README.md`, `package.json`, `assets/head_2.zip`, `scripts/tunnel.sh`, `assets/demo_head.stl`. Leave them exactly as found.
  - Do NOT re-capture goldens before sections 1–5 pass, and only with the `--change machine-control-grbl` provenance.
  - Do NOT write `machine_calibration.json` with invented values. It is produced on hardware by calibration; tests write it only into temp dirs.
  - Do NOT perform code modifications outside the Target Context Map without prior task coverage.
- **Stop rules**:
  - **0.3**: if a fetched GRBL 1.1 or TMC2209 reference contradicts the spec (laser-mode PWM, global `$24–$27`, `ALARM:1` reset, `error:26`, `GCONF` bit positions, `MRES` reset value, `IFCNT` width, UART echo, CRC8), stop and report before section 1. Do not "fix" the spec yourself.
  - If a `machine` module would exceed 700 lines, split it within `machine/` and say so in verification.md; do not raise the budget.
  - If the default tier exceeds `peak_rss_mb 1536` or `wall_s 600`, stop and report the numbers.

## 4. Visual & UI Design Specifications & Vision Verification
- **Status: Non-visual / Backend change.** No user-facing components, layout, or styling affected. Do NOT generate UI components or CSS rules. The operator surface is the `python -m machine.*` CLIs.

## 5. Test Scaffolding & Verification Commands
- **Primary Test Runner**: `scripts/safe-test.sh` (AGENTS.md). `tests/<file>.py` targets become dotted module names.
  - Per task: `scripts/safe-test.sh tests/test_machine_<x>.py` (foreground, only the files you touched).
  - Before the PR: `scripts/safe-test.sh` (default tier; must pass with `peak_rss_mb ≤ 1536` and `wall_s ≤ 600`) and `scripts/safe-test.sh --node`.
  - Once, during verification: `RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=8388608 SAFE_TEST_MIN_AVAIL_MB=9216 SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh`. If it exits `75` because the container can't meet the floor, record that verbatim; do not lower `SAFE_TEST_MIN_AVAIL_MB` below `max(MIN_AVAIL_MB, AS_KB/1024 + 512)`.
  - Exit `4` = peak-RSS budget exceeded; `75` = lock/memory floor said "come back later", not a test failure.
- **Never**: raw `python -m unittest` / `discover`; backgrounded, `nohup`, `setsid` or `&` test runs; raw `npm run test:node`.
- **TDD Requirement**: Task group ## 1 MUST scaffold failing unit/integration tests before touching implementation code. Verify they fail initially (record the failing run for each file in verification.md).
- **Resource & Concurrency Rules**:
  - During task implementation, run ONLY the narrowest test file corresponding to the modified code. Do NOT run the default tier, node lane or heavy tier on every checkbox.
  - All runs go through `scripts/safe-test.sh`, which serialises across worktrees. If another worktree holds the lock, wait; do not bypass it.
- **No hardware**: every `machine` test uses `FakeGrbl` / `FakeTmc2209`. No test may open a real serial port or require `pyserial`.
- **No golden frames**: `tests/fixtures/golden_*.json` hold digests, not frames. Build post-processor and sender inputs in the test from synthetic φ = 0 joints through `kinematics.build_trajectory`.

## 6. Implementation Task Checklist

### 0. Preconditions and reference checks
- [ ] 0.1 Check the state of `fixed-wrist-3dof`: if merged, rebase onto `main` first; if still parked (`feat/fixed-wrist-3dof` @ `c00d22c`, task 3.7 stop rule), proceed on today's `main` (sections 1–5 don't depend on it; architecture decision 16). Record which case applied in verification.md
- [ ] 0.2 Record the baseline in verification.md: frame count and simulated duration of the current default demo and of each golden target with `v_max.h_mm_s` = 60 (`tests/_phase_probe.py`), for the before/after comparison in 6.2
- [ ] 0.3 Fetch and record in research.md (source, licence, date): GRBL 1.1 laser-mode PWM behaviour on `G0`/`G4`/idle, `$24–$27` being global, `ALARM:1` needing a reset before `$X`, `error:26`, the Uno Z-limit/spindle pin swap with variable spindle, and `HOMING_CYCLE_n` in `config.h`; the TMC2209 datasheet's `GCONF` bit positions (`pdn_disable` bit 6, `mstep_reg_select` bit 7, `en_SpreadCycle` bit 2), `CHOPCONF.MRES` reset value, `IFCNT` width, UART read reply format and echo, CRC8 algorithm, and the StallGuard4 DIAG condition. Move each from "Unverified assumptions" to "Verified facts" or "Superseded claims". If any contradicts the spec, stop and report before section 1

### 1. Test Scaffolding (TDD)
- [ ] 1.1 Write `machine/transport.py`'s test doubles and their tests in `tests/test_machine_transport.py` (`FakeGrbl`: banner, `$$` answered in the alarm state, `$H`, `$J=`, `$X` rejected after `ALARM:1` until `0x18`, `G10`, injected `error:`/`ALARM:` at a line, per-axis far-end alarm position, RX-byte accounting assertion, a log of every byte received; `FakeTmc2209`: register file, 8-bit `IFCNT` with a settable start, droppable writes, optional echo)
- [ ] 1.2 Write failing tests in `tests/test_machine_drivetrain.py` for "Machine configuration block with provenance" (including shared homing scalars and `controller.note` instead of a key in `v_max`) and "Drivetrain-derived steps per unit"
- [ ] 1.3 Write failing tests in `tests/test_machine_settings.py` for "Generated GRBL settings with step-rate feasibility" (including `$32=0` and `$24–$27` from the shared scalars)
- [ ] 1.4 Write failing tests in `tests/test_machine_postprocess.py` for "G93 joint-space post-processor". Build the input in the test from synthetic φ = 0 joints (rings, a descent, rapids, a held frame) through `kinematics.build_trajectory`, at least 2,000 frames; the golden fixtures hold digests, not frames. Cover the approach, the dwell, the columnar-input refusal, the below-stock first frame and φ ≠ 0
- [ ] 1.5 Write failing tests in `tests/test_machine_tmc2209.py` for "TMC2209 UART stall-homing configuration": CRC8 vector derived by hand in the test from the datasheet algorithm, `GCONF` bits, no `CHOPCONF` write, echo, `IFCNT` wrap, lost write
- [ ] 1.6 Write failing tests in `tests/test_machine_sender.py` for every "Streaming sender…" scenario, asserting from the `FakeGrbl` byte log that no `$H` and no TMC write happen before the `$$` and unverified checks pass
- [ ] 1.7 Write failing tests in `tests/test_machine_calibrate.py` for "Measured calibration" (reset recovery, 180° θ move, travel-ratio refusal) and "Firmware and wiring record" (three homing cycles named)
- [ ] 1.8 Add `machine` to the scanned packages in `tests/test_module_structure.py` and add the no-`serial`-at-import and no-`toolpath`-import checks ("Machine package structure")

### 2. Config and drivetrain
- [ ] 2.1 Add the `machine` block to `machine_config.json` (controller with `note`, drivetrain with `accel`, shared homing scalars plus per-axis `method`/`direction`, tmc2209, servo; values and `verified`/`source` exactly as the spec's defaults) and its validation in `machine_config.py`; update presets and `legacy_cylinder_config()` fixtures that need it
- [ ] 2.2 Implement `machine/drivetrain.py` (steps per unit, calibration overlay, provenance)

### 3. Settings, post-processor and frame export
- [ ] 3.1 Implement `machine/grbl_settings.py` (pure generator, feasibility gate, file writer, `--apply` CLI that echoes and confirms each line over a transport)
- [ ] 3.2 Implement `machine/postprocess.py` (approach, G93 lines, `G0` for rapids, `G4` for held frames, unit conversion, omitted unchanged words, refusals, line → frame map, `python -m machine.postprocess <frames.json> -o <file.nc>` CLI that refuses `/result` payloads)
- [ ] 3.3 Add `scripts/export_frames.py`: generate a preset or config target and write its float64 frames as JSON (`t, r, theta, h, phi, z_s, is_rapid, stage`)

### 4. Driver and sender
- [ ] 4.1 Implement `machine/tmc2209.py` (datagrams, CRC8, echo handling, register constants, `configure_for_homing` with `GCONF.mstep_reg_select = 0`, `restore_run_current`, `read_sg_result`, wrap-aware `IFCNT` verification)
- [ ] 4.2 Implement `machine/transport.py` `SerialTransport` with a lazy `import serial`; add `requirements-machine.txt` (`pyserial`)
- [ ] 4.3 Implement `machine/sender.py` in the spec's order (checks before any motion, TMC, `$H`, `G10 L20` with the pull-off signs, heater gate, character counting, safe stop, `--dry-run`)

### 5. Calibration and firmware record
- [ ] 5.1 Implement `machine/calibrate.py` travel measurement (far-end jog, bounded increments, `0x18` → banner → `$H` recovery, the 0.9–1.1 travel-ratio check against the configured span, abort on unexpected alarms)
- [ ] 5.2 Add the stall-threshold step: log `SG_RESULT`, raise `SGTHRS` stepwise from the conservative default, record the chosen value
- [ ] 5.3 Add the θ ratio step (180° from the home stop, refused until θ travel is measured) and the servo neutral step (operator prompts injectable for tests); write `machine_calibration.json` only on full success
- [ ] 5.4 Write `machine/firmware/README.md` (fork URL and pinned commit; our `config.h` changes: variable spindle for the servo, `HOMING_CYCLE_0 = Z`, `HOMING_CYCLE_1 = X`, `HOMING_CYCLE_2 = Y`, homing directions; build and flash steps; `$32=0` and why) and `machine/firmware/WIRING.md` (every item in the spec, including the Uno Z-limit/spindle pin swap and the microstepping jumpers r 1/16, θ 1/16 on the pins, h 1/4). Pick the fork by checking its licence (GPLv3), last activity and Uno support; record the date and rejected candidates in research.md

### 6. Speed cap and goldens
- [ ] 6.1 Set `v_max.h_mm_s` to 15 (the rationale lives in `machine.controller.note`, not in `v_max`)
- [ ] 6.2 Re-capture every golden on the branch with `scripts/extract_golden.py after --change machine-control-grbl --reason "v_max.h_mm_s 60→15 (step-rate ceiling)"` after sections 1–5 pass, and record the before/after frame count and simulated duration against 0.2

### 7. Verification & Empirical Audit
- [ ] 7.1 Run `scripts/safe-test.sh` (default tier, `peak_rss_mb ≤ 1536`, `wall_s ≤ 600`), `scripts/safe-test.sh --node`, and the heavy tier once
- [ ] 7.2 Export the default demo with `scripts/export_frames.py` and post-process it. If `fixed-wrist-3dof` has merged, dry-run it through `machine.sender --dry-run` and record planned time and line count; if not, record the expected refusal on the first tilted frame (index and stage)
- [ ] 7.3 Populate verification.md with the Requirement Adherence Matrix, the 0.3 reference results, resolved and still-unverified assumptions (step angle, microstepping, θ ratio, step-rate ceiling, servo resolution), verbatim execution logs, and mark the tests.md manual hardware checks **pending owner**

## 7. Post-Implementation & Verification Obligations
When `spec-coder-sub` finishes:
1. Verify all checkboxes in `tasks.md` are marked `- [x]`. Only tick boxes that genuinely ran and passed. The manual hardware checks in tests.md are **pending owner**: say so; never tick or fabricate them.
2. Check data preservation: the re-captured goldens must differ only by the `v_max.h_mm_s` change (frame counts equal to the 0.2 baseline; durations longer on h-dominated segments). If frame counts changed, stop and report.
3. Ensure `openspec/changes/machine-control-grbl/verification.md` is populated with:
   - Executive Summary & Environment (including which 0.1 case applied)
   - Requirement Adherence Audit Matrix (every spec scenario → its verifying test)
   - Resolved Assumptions & Empirical Proof (0.3 references; what stays unverified until hardware)
   - Nomenclature & Code Symbol Audit (glossary terms ↔ code symbols: `steps_per_unit`, `neutral_s`, `pull_off`, `Transport`, `FakeGrbl`)
   - Verbatim Execution Logs (including the failing TDD runs from section 1)
4. Automatically run verification via `openspec-verify-change`.

## 8. Verification Review & Single-Pass Automated Repair (Max Retries = 1)
- **If verification succeeds with zero critical issues**:
  1. Sync delta specs via the `openspec-sync-specs` skill for `machine-control-grbl` (creates `openspec/specs/machine-control/spec.md`).
  2. **Open a Pull Request**:
     - Work on `feat/machine-control-grbl` (never commit to `main`/`master`; never force-push).
     - Stage and commit all implementation code and every artifact within the change directory (`git add openspec/changes/machine-control-grbl openspec/specs machine scripts/export_frames.py requirements-machine.txt machine_config.json machine_config.py tests`), checking `git status` first so none of the owner's files are staged; then push the branch (`git push -u origin HEAD`).
     - Open a Pull Request against `main` with `gh pr create` (concise title; body summarising `proposal.md` and `verification.md`, the pending-owner hardware checks, and the fixed-wrist-3dof merge-order note from architecture decision 12) and report the PR URL. Do not merge it.
- **If CRITICAL issues or failed test verification errors are detected on initial pass**:
  1. Announce: "Verification failed on initial pass. Attempting a single bounded repair pass via subagent..."
  2. Delegate a single-pass repair task to `spec-coder-sub` with the verification failure context:
     > "Fix the specific verification failures and test errors reported for change 'machine-control-grbl'. Refer to the error log, make minimal targeted patches to resolve the failures, run verification commands, and update tasks.md."
  3. Re-run verification via `openspec-verify-change`.
  4. **If verification passes after repair**:
     - Sync delta specs via the `openspec-sync-specs` skill for `machine-control-grbl`.
     - Stage, commit, push branch, and open PR as above.
  5. **If verification STILL fails after the single repair pass**:
     - **HALT**: Do NOT loop or re-run again. Commit the work-in-progress to `feat/machine-control-grbl` (no push, no PR), and present the Verification Report and remaining blockers to the user for manual guidance.

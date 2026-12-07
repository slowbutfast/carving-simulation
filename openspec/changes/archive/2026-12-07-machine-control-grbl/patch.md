# Patches: machine-control-grbl

### [PATCH-01] Post-processor θ travel check and sub-threshold word drift
- **Date**: 2026-12-06
- **Feedback Source**: Code Review (PR #16 at `8f6644d`)
- **Feedback Summary**:
  - **Overview.** The resume run is sound: goldens are count-identical, and the default demo exports, post-processes and dry-runs end to end. Review of `machine/postprocess.py`, written in sections 1–5 and unreviewed until now, found two defects in the code that turns frames into motion. Neither shows up in today's tests or the 7.2 dry run, and both need fixing before the first real carve.
  - **Defects:**
    1. **θ travel is checked wrapped, but written unwrapped** (Logic Bug / safety guard, Important).
       - `_check_limits` (L77–L96) tests `_wrap_deg(θ·180/π)` against `limits.theta_limits_deg` ([−170°, 170°]). `_axis_words` (L114–L125) and the approach line (L166–L170) write `Y = θ·180/π` **unwrapped**.
       - The orbit has a hard stop and cannot wrap. A frame at 190° passes the check as −170° and is written as `Y190.000`, past the stop.
       - GRBL soft limits (`$20=1`) would alarm mid-carve at best. The post-processor's own guard, meant to refuse before anything moves, misses it.
       - Today's default stays inside the travel (back-wedge θ ≈ ±10°), so nothing fails yet; this is a latent guard bug.
    2. **Sub-threshold changes are dropped and accumulate** (Logic Bug, Important).
       - `_axis_words(previous, current)` compares each frame with the **previous frame**, not with the value last written.
       - An axis that moves less than `WORD_EPSILON` (0.0005) on every frame is never written. 1,000 frames at 0.0004 mm leave `h` 0.4 mm behind the path until a larger step writes the absolute value. That is gouge-scale.
       - Near-flat finishing (`z_tip` following the drop-cut in tiny steps every 0.5 mm) is the realistic case.
    3. **The dry-run emulator's default settings drift** (Maintainability, Minor).
       - `machine/transport.py` `DEFAULT_GRBL_SETTINGS` (L102) had drifted from `grbl_settings.generate()` (`$23` 0 vs 2, `$132` 160.000 vs 160.491). 7.2 fixed the CLI by seeding from `generate()`, but the constant is still `FakeGrbl`'s default.
       - `--dry-run` also doesn't say that it skips the controller-settings comparison.
    4. **Wrong explanation in verification.md 7.2** (Documentation, Minor).
       - It says the planned time (3,768.974 s) is below the simulated time (3,796.426 s) because held frames are "coalesced into dwells". They aren't: each held frame becomes its own `G4 P<dt>`.
       - The gap comes from rapids: `_rapid_seconds` times them from `v_max` alone, and zero-change rapids are dropped.
  - **Suspected targets**: `machine/postprocess.py` (`_check_limits`, `_axis_words`, the approach lines, the main loop), `machine/transport.py` (`DEFAULT_GRBL_SETTINGS`), `machine/sender.py` (`--dry-run` help), `tests/test_machine_postprocess.py`, `tests/test_machine_transport.py` / `tests/test_machine_sender.py`, `verification.md`.
  - **Root cause**:
    - (1) The limit check copied `kinematics.validate_joint`'s wrap, which suits a simulator angle, not a stopped physical axis.
    - (2) Word omission was written as frame-to-frame differencing instead of tracking the modal (last-written) position.
  - **Resolution strategy**:
    - Check θ unwrapped, in the same degrees written to `Y`.
    - Keep the last written `X/Y/Z` (seeded by the approach lines) and compare against it.
    - Pin `DEFAULT_GRBL_SETTINGS` to `generate()` with a test (no signature change; 13 tests use the default), and document `--dry-run`.
    - Correct the 7.2 explanation.
    - Leave `kinematics.py` untouched: the generator's own wrapped check is out of this change's blast radius and is recorded as a follow-up.
- **Reported Issue / Raw Trace**:
  ```
  PR #16 review (8f6644d), Important:
    [machine/postprocess.py:L76-L96, L185-L187] _check_limits tests _wrap_deg(theta) against [-170, 170];
      _axis_words writes Y = theta*180/pi unwrapped. theta = 190 deg passes as -170 and is written Y190.000.
    [machine/postprocess.py:L113-L125, L181] _axis_words(previous, current) compares with the previous frame,
      not the last written value; a drift < 0.0005 per frame never reaches the machine
      (1,000 x 0.0004 mm = 0.4 mm of h lag).
  Nit:
    [machine/sender.py:L386-L403] dry run seeds FakeGrbl from generate(); transport.DEFAULT_GRBL_SETTINGS drifted
      ($23 0 vs 2, $132 160.000 vs 160.491).
    [verification.md 7.2] the planned < simulated time is attributed to coalesced dwells; the post-processor
      does not coalesce.
  ```
- **Root Cause**: as above.
- **Target Files**: `machine/postprocess.py`, `machine/transport.py`, `machine/sender.py`, `tests/test_machine_postprocess.py`, `tests/test_machine_transport.py`, `tests/test_machine_sender.py`, `openspec/changes/machine-control-grbl/{verification,tasks,patch,research}.md`
- **Resolution Strategy**: as above; the protocol is in `handoff-patch.md`.
- **Status**: RESOLVED (2026-12-06)

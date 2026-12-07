### Revision: 2026-12-05

**Feedback sources:**
- Peer review of `1dcc571` (agent critique, findings 1–13).
- The `fixed-wrist-3dof` stop report: parked at its task 3.7 stop rule, `c00d22c`.

**Key changes:**

**`specs/machine-control/spec.md`**
- `$32=1` → `$32=0`. Laser mode zeroes the servo PWM on `G0`/`G4`/idle. (#1)
- The sender checks `$$` and the verified state of `$100–$102` before `$H`. Scenarios now assert that no `$H` or TMC write is sent on refusal. (#2)
- `GCONF`: `mstep_reg_select = 0` and `pdn_disable = 1`, with no `CHOPCONF` write. New scenarios cover single-wire echo stripping and 8-bit `IFCNT` wrap. (#3)
- The post-processor input is float64 frames from `scripts/export_frames.py`. `/result` columnar payloads are refused because float32 `t` is too coarse. Test inputs are synthetic φ = 0 trajectories, because the goldens hold digests. (#4, #11)
- The θ ratio is measured with a 180° move from the home stop, refused until θ travel is measured. (#5)
- `$24–$27` come from shared `machine.homing` scalars. `pull_off` is in mm on r/h and degrees on θ. `G10 L20 P1` signs are explicit. (#6)
- The program approaches `frames[0]` as `G0` X/Y at home height, then `G0` Z, and refuses a first frame below the stock top. A held frame becomes `G4 P<dt>`, never a word-less `G1`. (#7)
- Far-end alarm recovery is `0x18` → banner → `$H`. (#8)
- `config.h` uses three homing cycles: Z, then X, then Y. (#9)
- `v_max` gets no new keys; the rationale lives in `machine.controller.note`. (#10)
- New: calibration refuses to write on an r/h travel ratio outside 0.9–1.1, since step-angle and microstepping errors are discrete factors.

**`architecture.md`**
- Decisions 6 and 7 rewritten (homing cycles, shared scalars, check-before-move, `GCONF` bits, echo).
- Decision 12 now covers golden ordering with `fixed-wrist-3dof`.
- New decisions 13–16: servo PWM in spindle mode, float64 frames only, no straight line from home, tests independent of the toolpath branch.
- The travel-ratio mitigation added to the risks.

**`tests.md`**
- Adds `tests/test_machine_transport.py`. (#12)
- Every file's coverage is updated to the scenarios above.
- Adds a manual servo-hold check.

**`tasks.md`**
- 0.1 no longer blocks on `fixed-wrist-3dof`.
- New 0.3 fetches and verifies the GRBL and TMC2209 references before section 1. (#13)
- New 3.3 `scripts/export_frames.py`.
- The `v_max` change moves next to the golden re-capture (6.1–6.2).
- 7.2 records either the dry run or the expected φ ≠ 0 refusal.

**`proposal.md` / `research.md`**
- The `fixed-wrist-3dof` state is recorded.
- New verified facts: golden format, `/result` encoding, `v_max` not validated.
- The review's corrections are listed as superseded claims.
- The review's GRBL/TMC claims are listed as unverified, pending 0.3.

### Revision: 2026-12-06 — resume after fixed-wrist-3dof merged
- **Feedback Source**: run state. The first implementation run hit its time limit during 7.1; sections 0–5 were committed as WIP. `fixed-wrist-3dof` then merged (#15).
- **Key Changes**:
  - Branch rebased onto `e1fbaf0`. One conflict in `machine_config.py`: both sides only added functions, so both were kept. One test fix: `v_max` no longer has `phi_deg_s`.
  - `tasks.md`: new group R. R.1 re-records the 0.1/0.2 baseline against the 3-DOF `main`, with four goldens. R.2 makes `export_frames.py` able to export the default `demo_head_box`.
  - 7.2 now takes the "merged" branch: a real end-to-end dry run of the default demo.
  - `handoff.md` replaced by a resume handoff that commits after every task.

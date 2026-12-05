## Automated Tests

- `scripts/safe-test.sh tests/test_path_builder.py` (new):
  - `move` and `move_tip` produce the same joints as `_joint` and `_tip_joint`, keep the three lists in lockstep, and update `last_theta`/`last_sign`.
  - `extend_joints` does not re-validate (collector `count` unchanged).
  - `as_lists()` returns plain lists of dicts, bools and strs.
  - An AST check finds no direct `.append` on joint, rapid or stage lists in `roughing.py`/`finishing.py`.
  - `_level_shadow` equals the old inline expression on a random profile.
- `scripts/safe-test.sh tests/test_golden.py tests/test_toolpath_pipeline.py tests/test_finishing.py`: the short-stock golden digest is unchanged, and the existing roughing and finishing behavior tests pass unmodified.
- `scripts/safe-test.sh tests/test_module_structure.py`:
  - The size budget passes.
  - The acyclic import graph passes with `links` and `path_builder`.
  - The facade inventory still resolves `exit_moves`.
  - The facade-patch rule still holds.
- Move-only check for `links.py`: the `decompose-monoliths` AST compare (pre-change `finishing.py` against the new `links.py`), run during verification.
- `scripts/safe-test.sh` (default tier) and the heavy tier once (the `AGENTS.md` command): all three goldens match, and `git diff --stat tests/fixtures/golden_*.json` is empty.
- `scripts/compare_metrics.py` before/after on the short-stock `demo`: generation time and peak RSS are within noise.

## Manual Verification

- **Playback unchanged**:
  - **WHEN** `demo` is generated and played in the studio before and after the change
  - **THEN** the frame count, diagnostics list, and the rig's motion over the first ~2,000 frames are identical

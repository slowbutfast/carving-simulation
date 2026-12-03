## 1. Test Scaffolding (TDD)

- [ ] 1.1 Record the baseline: run `scripts/safe-test.sh tests/test_golden.py` and `scripts/compare_metrics.py` on the short-stock `demo`, and save the output for verification.md
- [ ] 1.2 Write failing tests in `tests/test_path_builder.py` for "Stages emit joints through a path builder" (builder shape, no re-validation in `extend_joints`, AST no-direct-append)
- [ ] 1.3 Write failing tests for "Clearance link moves live in `toolpath.links`" (import resolution from `links`, `finishing` and `toolpath_sim`) and the `_level_shadow` equivalence

## 2. Path builder

- [ ] 2.1 Create `toolpath/path_builder.py` with `PathBuilder.move`, `move_tip`, `extend_joints`, `as_lists`, and `last_theta`/`last_sign`

## 3. Links module (move-only)

- [ ] 3.1 Move `_safe_radius`, `_tool_body_clearance`, `_body_clear`, `_sample_poses`, `_clear_line`, `exit_moves` and `entry_moves` verbatim into `toolpath/links.py`; re-export them from `toolpath/finishing.py`
- [ ] 3.2 Update `tests/fixtures/facade_inventory.json` only if the facade import source must change; run `tests/test_module_structure.py`

## 4. Roughing and finishing through the builder

- [ ] 4.1 Replace every triple append in `roughing.py` with `builder.move(...)`, keeping φ as a `phi` variable that is `0.0`; run the goldens
- [ ] 4.2 Extract `_emit_ring_runs` (with a `phi` parameter) and `_level_shadow` from `build_roughing` without changing the call order; run the goldens
- [ ] 4.3 Replace the triple appends in `finishing.py` with `builder.move` and `builder.extend_joints`; run the goldens and `tests/test_finishing.py`

## 5. Verification & Empirical Audit

- [ ] 5.1 Run `scripts/safe-test.sh` (default tier, `peak_rss_mb ≤ 1536`, `wall_s ≤ 600`), then `scripts/safe-test.sh --node`, then the heavy tier once; confirm all three goldens match and `tests/fixtures/golden_*.json` is untouched
- [ ] 5.2 Run the AST move-only comparison for `links.py` and `scripts/compare_metrics.py` against the baseline from 1.1
- [ ] 5.3 Populate verification.md with the Requirement Adherence Matrix, resolved assumptions (builder overhead, no patched link helpers), and verbatim execution logs

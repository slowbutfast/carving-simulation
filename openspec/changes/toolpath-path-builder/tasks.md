## 1. Test Scaffolding (TDD)

- [x] 1.1 Record the baseline: run `scripts/safe-test.sh tests/test_golden.py` and `scripts/compare_metrics.py` on the short-stock `demo`, and save the output for verification.md (both ran; `compare_metrics.py` hits a pre-existing `FileNotFoundError` for the archived `openspec/changes/toolpath-memory/`, so the runtime baseline was captured with `tests/_phase_probe.py` — verification.md §1.1)
- [x] 1.2 Write failing tests in `tests/test_path_builder.py` for "Stages emit joints through a path builder" (builder shape, no re-validation in `extend_joints`, AST no-direct-append)
- [x] 1.3 Write failing tests for "Clearance link moves live in `toolpath.links`" (import resolution from `links`, `finishing` and `toolpath_sim`) and the `_level_shadow` equivalence

## 2. Path builder

- [x] 2.1 Create `toolpath/path_builder.py` with `PathBuilder.move`, `move_tip`, `extend_joints`, `as_lists`, and `last_theta`/`last_sign`

## 3. Links module (move-only)

- [x] 3.1 Move `_safe_radius`, `_tool_body_clearance`, `_body_clear`, `_sample_poses`, `_clear_line`, `exit_moves` and `entry_moves` verbatim into `toolpath/links.py`; re-export them from `toolpath/finishing.py`
- [x] 3.2 Update `tests/fixtures/facade_inventory.json` only if the facade import source must change; run `tests/test_module_structure.py`

## 4. Roughing and finishing through the builder

- [x] 4.1 Replace every triple append in `roughing.py` with `builder.move(...)`, keeping φ as a `phi` variable that is `0.0`; run the goldens
- [x] 4.2 Extract `_emit_ring_runs` (with a `phi` parameter) and `_level_shadow` from `build_roughing` without changing the call order; run the goldens
- [x] 4.3 Replace the triple appends in `finishing.py` with `builder.move` and `builder.extend_joints`; run the goldens and `tests/test_finishing.py`

## 5. Verification & Empirical Audit

- [x] 5.1 Run `scripts/safe-test.sh` (default tier, `peak_rss_mb ≤ 1536`, `wall_s ≤ 600`), then `scripts/safe-test.sh --node`, then the heavy tier once; confirm all three goldens match and `tests/fixtures/golden_*.json` is untouched (default tier `peak_rss_mb=458 wall_s=227`, node `57 pass / 0 fail`; all three goldens match. The mandated 8 GiB / 9216 MiB heavy command exits 75 because this shared container has ~7.5 GiB available; the orchestrator ran the equivalent heavy tier with the compliant reduced cap `SAFE_TEST_AS_KB=6291456` / floor `6656` MiB: `tier=heavy peak_rss_mb=427 wall_s=85`, `base_head` + `head_2` digests pass. See verification.md.)
- [x] 5.2 Run the AST move-only comparison for `links.py` and `scripts/compare_metrics.py` against the baseline from 1.1
- [x] 5.3 Populate verification.md with the Requirement Adherence Matrix, resolved assumptions (builder overhead, no patched link helpers), and verbatim execution logs

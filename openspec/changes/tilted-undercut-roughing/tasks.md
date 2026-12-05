## 1. Test Scaffolding (TDD)

- [ ] 1.1 Record the baseline: `scripts/compare_metrics.py` input for `head_2` `demo` (via `tests/_phase_probe.py`, label `before`) and the current `UNREACHABLE_UNDERCUT_AREA` percentage
- [ ] 1.2 Add the ledge and plain-cylinder mesh fixtures to `tests/_fixtures.py`
- [ ] 1.3 Write failing tests in `tests/test_roughing_tilt.py` for "Tilted roughing cuts under a ledge", "No tilted roughing without an undercut", "Branch-signed φ and h-limit skip", "Tilted shadow reduces to vertical at φ = 0", the body-drop run split, and the stock-model invariants
- [ ] 1.4 Write failing pipeline and gouge tests for stage order, the `rough_tilt: false` switch, feed classification of `roughing_tilt`, and gouge stride

## 2. Shadow and stock model

- [ ] 2.1 Extend `_level_shadow` with `tan_phi`, `p`, `sin_phi` and the above-pivot arm term; keep the `tan_phi = 0` path identical (goldens unchanged at this step)
- [ ] 2.2 Make `build_roughing` also return the `stock_model` (final cut radius minus `reach(0)` per level × θ, floored at `profile + allowance`); keep the goldens unchanged at this step

## 3. Tilted roughing stage

- [ ] 3.1 Create `toolpath/roughing_tilt.py` `build_tilted_roughing`: the level/φ loop, branch signing and clamp, h-limit skip with `TILT_ROUGH_H_LIMIT`, and the residual mask
- [ ] 3.2 Add batched `tool_body_penetrates` confirmation that drops hits before run formation, and `TILT_ROUGH_BODY_CLEARANCE`
- [ ] 3.3 Emit runs through `links.entry_moves` → `_emit_ring_runs(phi)` → `links.exit_moves`; update the stock model after each run
- [ ] 3.4 Add `toolpath.rough_tilt` (default `true`) and `toolpath.rough_tilt_phis_deg` (default `[30, 55, 75]`) to `machine_config.json`, with validation in `machine_config.py`
- [ ] 3.5 Wire it into `toolpath/pipeline.py` (order and `last_theta`), the feed-classification cut tuple, and `gouges.GOUGE_STRIDE_BY_STAGE` (finishing stride)

## 4. Goldens and budgets

- [ ] 4.1 Once sections 1–3 pass, measure `head_2`/`base_head` `demo` frame counts (must be ≤ 250,000) and the `after` metrics, then re-capture the goldens with `scripts/extract_golden.py after --change tilted-undercut-roughing`
- [ ] 4.2 Run the worker audit on the short-stock `demo`; if `roughing_tilt` shows `SHANK_COLLISION`, add `rough_tilt_stock_margin_mm` per architecture.md and repeat

## 5. Verification & Empirical Audit

- [ ] 5.1 Run `scripts/safe-test.sh` (default tier, `peak_rss_mb ≤ 1536`, `wall_s ≤ 600`), `scripts/safe-test.sh --node`, and the heavy tier once (the `AGENTS.md` command)
- [ ] 5.2 Do the manual verification in tests.md, including the carved-voxel before/after counts and the `UNREACHABLE_UNDERCUT_AREA` delta
- [ ] 5.3 Populate verification.md with the Requirement Adherence Matrix, resolved assumptions (frame growth, stock-model conservatism, material removed), the `compare_metrics.py` deltas, and verbatim execution logs

## 1. Test Scaffolding (TDD)

- [x] 1.1 Write failing tests in `tests/test_tilt_check.py` for "Trajectory opens with a tilt-check sweep": the φ schedule, constant joints, limits, and stock clearance
- [x] 1.2 Write failing pipeline tests for "Sweep covers the full φ range at the start" and "Sweep can be disabled"; add `tilt_check` to the stage tuples in `tests/test_toolpath_pipeline.py`, `tests/test_head2.py` and `tests/test_gouges.py` as needed
- [x] 1.3 Write failing tests for "Golden digests are re-captured only by an output-changing change" (`extract_golden.py --change` and provenance)
- [x] 1.4 Add a rig assertion to `tests/test_cad_rig.mjs`: the tilt pivot rotation follows `phi` on `tilt_check` frames

## 2. Sweep generation

- [x] 2.1 Add `PathBuilder.move_joint(joint, *, stage, rapid)` (with validation) to `toolpath/path_builder.py`
- [x] 2.2 Implement `toolpath/tilt_check.py` `build_tilt_check(config, collector)` per architecture.md decisions 1–2
- [x] 2.3 Add `toolpath.tilt_check` (default `true`) and `toolpath.tilt_check_step_deg` (default `5.0`) to `machine_config.json`, with validation in `machine_config.py`
- [x] 2.4 Prepend the sweep in `toolpath/pipeline.py`; add `tilt_check` to `gouges.GOUGE_STRIDE_BY_STAGE` with the link stride; confirm it is excluded from feed classification

## 3. Goldens

- [x] 3.1 Add `--change` and the `captured_from.change`/`reason` provenance to `scripts/extract_golden.py`
- [x] 3.2 After sections 1–2 pass, produce `metrics-after-<target>-1.json` for all three targets with `tests/_phase_probe.py` (heavy-tier memory settings from `AGENTS.md` for `base_head`/`head_2`), then run `scripts/extract_golden.py after --change tilt-check-sweep`

## 4. Verification & Empirical Audit

- [x] 4.1 Run `scripts/safe-test.sh` (default tier, `peak_rss_mb ≤ 1536`, `wall_s ≤ 600`), `scripts/safe-test.sh --node`, and the heavy tier once; run the worker collision audit on the new path
- [x] 4.2 Do the manual verification in tests.md; record the sweep duration and frame count — **MANUAL / OWNER: the physical servo-sign check is not performed.** Programmatic/visual parts done: 433 frames, 14.137 s; Playwright screenshot inspected; live status bar shows φ but not the stage label (wording gap). **SUPERSEDED (2026-12-05):** the owner fixed the wrist at φ = 0 and `fixed-wrist-3dof` deletes the tilt-check sweep, so the physical servo-sign check will not be run for this change.
- [x] 4.3 Populate verification.md with the Requirement Adherence Matrix, resolved assumptions (worker sees no collisions in the sweep; servo sign if hardware was available), and verbatim execution logs

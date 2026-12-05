## 1. Test Scaffolding (TDD)

- [ ] 1.1 Write failing tests in `tests/test_target_placement.py` for "Top-anchored relief placement" (all scenarios, including overrides and unplaced meshes)
- [ ] 1.2 Write failing tests for "`demo_head` preset import with bounded decimation and provenance" (committed preset validity, sidecar contents, abort on excess deviation using a synthetic STL; skip with a reason when `fast_simplification` is absent)
- [ ] 1.3 Write failing API tests: `/api/presets` lists demo_head, `config.target_placement` in the payload and collision-log header, and none for head_2

## 2. Importer

- [ ] 2.1 Add `fast_simplification` to `requirements-cad.txt`
- [ ] 2.2 Add the `.stl` source path to `scripts/import_head_mesh.py` (`import_stl`, `--source`, `--name`, `--target-faces`): verify watertight, decimate, check Hausdorff, normalize (footprint-centred, min z 0, no rotation), atomic writes, and the sidecar with a default `placement` block
- [ ] 2.3 Run the importer on `assets/demo_head.stl`; commit `presets/demo_head.stl` and `presets/demo_head.json` (licence `"unverified"`); add `PRESET_LABELS["demo_head"] = "Demo Head (face-up)"` in `server.py`

## 3. Runtime placement

- [ ] 3.1 Implement `target_placement.py` `place_target` (axis offset, footprint fit via `stock_geometry`, top anchor, slice and cap, report, `PLACEMENT_INVALID`)
- [ ] 3.2 Wire it into `face_sculpt.load_base_head` (sidecar placement merged with `config.target_mesh.placement`); keep head_2 and base_head byte-identical
- [ ] 3.3 Expose the report in the `server.py` payload (`config.target_placement`) and in the `toolpath/collision_log.py` header

## 4. Verification & Empirical Audit

- [ ] 4.1 Run `scripts/safe-test.sh` (default tier, `peak_rss_mb ≤ 1536`, `wall_s ≤ 600`), `scripts/safe-test.sh --node`, and the heavy tier once; confirm all goldens are unchanged
- [ ] 4.2 Do the manual verification in tests.md; record the decimation stats and the placed footprint
- [ ] 4.3 Populate verification.md with the Requirement Adherence Matrix, resolved assumptions (decimation deviation; licence still **pending owner**), and verbatim execution logs

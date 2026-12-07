# Verification — `demo-head-preset`

**Status: PASS** (implementation verified; licence and physical block remain
**PENDING OWNER**, see below).

- **Date:** 2026-12-05
- **Branch:** `feat/multi-20261205-0352` (change 3 of 4)
- **Environment:** Linux 5.15.0-1081-oracle aarch64, Python 3.11.2
  (`.venv`), trimesh 5.2.1, numpy 2.4.6, `fast_simplification` 0.2.0.
- **Runner:** `scripts/safe-test.sh` only (serialised, memory-guarded).
- **Goldens:** `git diff --stat tests/fixtures/golden_*.json` is **empty**.

---

## 1. Executive summary

The importer now accepts a raw `.stl`, decimates it with
`fast_simplification` through trimesh, refuses a symmetric Hausdorff deviation
over 0.3 mm, normalises the footprint/min-z without rotation, and writes the
mesh plus a provenance sidecar atomically. The committed
`presets/demo_head.{stl,json}` were produced by running the real importer on
`assets/demo_head.stl` (verify determinism in §4.5).

Runtime placement (`target_placement.place_target`) is applied by
`face_sculpt.load_base_head` only for targets whose sidecar or
`config.target_mesh.placement` carries a `top_anchored` block. `head_2` and
`base_head` are returned byte-identical. The placement report reaches the
HTTP payload as `config.target_placement` and the collision-log object.

---

## 2. Requirement Adherence Audit Matrix

| Spec requirement / scenario | Verifying test(s) | Status |
| :-- | :-- | :-- |
| Import: committed preset watertight, positive volume, ≤ 10,000 faces, min z 0, XY bbox centred, extents within 0.3 mm of source | `test_import_head_mesh.TestCommittedDemoHeadPreset.test_mesh_is_valid_bounded_and_normalised`, `test_extents_match_the_source_within_the_decimation_bound`; `test_head2.TestDemoHeadTarget.test_committed_preset_is_valid_bounded_and_normalised` | **PASS** |
| Import: `--target-faces 200` aborts non-zero, names the measured deviation, writes nothing | `test_import_head_mesh.TestStlImport.test_excess_deviation_aborts_and_writes_nothing` | **PASS** (audit) |
| Import: sidecar records `source.path`, `source.sha256`, `source.licence: "unverified"`, `decimation`, `transform`, default `placement` | `test_import_head_mesh.TestCommittedDemoHeadPreset.test_sidecar_records_provenance_and_the_default_placement`; `test_head2.TestDemoHeadTarget.test_sidecar_records_source_decimation_and_placement` | **PASS** |
| Import: the `.stl` path is deterministic | `test_import_head_mesh.TestStlImport.test_the_stl_path_is_deterministic` (+ manual byte-identity, §4.5) | **PASS** |
| Decimation dependency only in `requirements-cad.txt` | audit: `fast_simplification` present only in `requirements-cad.txt` | **PASS (audit)** |
| Placement: default block on 100 × 120 × 56 box → scale 0.630 ± 0.005, z_top 55.5, z_floor 20.5, watertight, inside |x| ≤ 48.5, |y| ≤ 58.5 | `test_target_placement.TestTopAnchoredPlacement.test_default_block_on_a_100x120x56_box`; `test_head2.TestDemoHeadTarget.test_the_target_is_top_anchored_on_the_box` | **PASS** |
| Placement follows stock changes (H = 70 → 69.5 / 34.5, scale unchanged) | `test_target_placement.TestTopAnchoredPlacement.test_a_taller_stock_moves_the_z_values_not_the_scale` | **PASS** |
| Cylinder fit uses the radius | `test_target_placement.TestTopAnchoredPlacement.test_a_cylinder_fit_uses_the_radius` | **PASS** |
| `axis_xy_mm` places the point on the axis and shrinks the scale | `test_axis_offset_puts_that_point_on_the_axis`, `test_axis_offset_shrinks_the_scale_on_the_asymmetric_bust` | **PASS** |
| `PLACEMENT_INVALID` when `z_floor < z_plinth` | `test_target_placement.TestTopAnchoredPlacement.test_a_floor_below_the_plinth_is_rejected`; `test_face_sculpt.TestDemoHeadPlacementInSculpt.test_a_floor_below_the_plinth_raises_placement_invalid`; `test_target_placement.TestDemoHeadPlacementAPI.test_floor_below_the_plinth_returns_422_placement_invalid` | **PASS** |
| Config placement keys override the sidecar one by one | `test_target_placement.TestPlacementMergeAndUnplacedMeshes.test_config_keys_override_the_sidecar_one_by_one`, `test_the_sidecar_block_is_applied`, `test_a_placement_override_can_disable_the_block` | **PASS** |
| Unplaced meshes (`head_2`, `base_head`) returned unchanged, no report | `test_head_2_is_returned_unchanged`, `test_base_head_is_returned_unchanged`; `test_target_placement.TestDemoHeadPlacementAPI.test_head_2_has_no_target_placement` | **PASS** |
| Placement report reaches the payload and the collision-log header | `test_target_placement.TestDemoHeadPlacementAPI.test_mesh_path_demo_head_reports_the_placement`; `TestCollisionLogHeader.test_the_header_carries_the_report_when_present` | **PASS** |
| `demo_head` appears in `/api/presets` as `Demo Head (face-up)` | `test_target_placement.TestDemoHeadPlacementAPI.test_presets_list_demo_head_with_the_face_up_label` | **PASS** |
| Non-zero sliders on demo_head emit `SCULPT_SLIDERS_IGNORED` | `test_head2.TestDemoHeadTarget.test_demo_head_has_no_landmarks_and_ignores_sliders` | **PASS** |
| All goldens unchanged | default, `--node`, heavy tiers; `git diff --stat tests/fixtures/golden_*.json` empty | **PASS** |

---

## 3. Resolved assumptions & empirical proof

| Assumption (research.md) | Resolution | Evidence |
| :-- | :-- | :-- |
| 10,000 faces keep the symmetric Hausdorff deviation ≤ 0.3 mm | **Confirmed:** 0.218791 mm max, 0.005685 mm mean (20,000 seeded samples per side) | importer run, §4.2; sidecar `decimation` |
| The source is 77,886 faces, watertight | Confirmed | importer output |
| Decimated extents match the source within 0.3 mm | Confirmed: extents 154.053 × 180.568 × 123.235 mm vs source 154.036 × 180.568 × 123.223 mm (≤ 0.017 mm) | `test_extents_match_the_source_within_the_decimation_bound` |
| The default fit scale is ≈ 0.630 | Confirmed: **0.62965297** | §4.4 |
| Licence and provenance of `assets/demo_head.stl` | **PENDING OWNER.** Sidecar records `licence: "unverified"`; not to be published until the owner supplies it. | sidecar |
| The physical block is 100 × 120 × 56 mm | **PENDING OWNER** (same open item as `stock-shape-box`). The placement defaults assume it. | `machine_config`/research |

---

## 4. Empirical execution logs

### 4.1 Default tier — `scripts/safe-test.sh`

```
Ran 366 tests in 244.618s
OK (skipped=29)
safe-test: status=0 peak_rss_mb=477 wall_s=245 tier=default
```

(`peak_rss_mb=477 ≤ 1536`, `wall_s=245 ≤ 600`.)

### 4.2 Manual importer run

```
$ .venv/bin/python scripts/import_head_mesh.py --source assets/demo_head.stl \
      --name demo_head --target-faces 10000
faces 77886 -> 10000; Hausdorff max 0.2188 mm, mean 0.0057 mm
wrote presets/demo_head.stl
wrote presets/demo_head.json
```

Committed preset: 10,000 faces / 5,002 vertices, watertight, consistent
winding, volume 1,834,047.65 mm³, bounds
`[-77.0266, -90.2840, 0.0] … [77.0266, 90.2840, 123.2352]`, XY bbox centre
`(0, 0)`, min z `0`.

### 4.3 Node lane — `scripts/safe-test.sh --node`

```
# tests 75
# pass 74
# fail 0
# skipped 1
safe-test: status=0 peak_rss_mb=245 wall_s=91 tier=default
```

### 4.4 Placed target on the 100 × 120 × 56 box

```json
{
  "scale": 0.62965297,
  "z_top": 55.5,
  "z_floor": 20.5,
  "axis_xy_mm": [0.0, 0.0],
  "footprint_mm": [75.132324, 113.434681],
  "relief_depth_mm": 35.0
}
```

Placed mesh: watertight, volume 105,122.02 mm³, 6,640 faces, bounds
`[-36.5816, -56.5871, 20.5] … [38.5507, 56.8476, 55.5]`.

### 4.5 Import determinism (byte-for-byte)

A second import of the same source into a scratch directory produced
identical files:

```
c963450d… presets/demo_head.stl
c963450d… .scratch/preset/demo_head.stl
c96d60c9… presets/demo_head.json
c96d60c9… .scratch/preset/demo_head.json
```

### 4.6 Heavy tier

The primary command exited **75** because only ~7,427 MiB was available
(< 9,216 MiB floor). The documented reduced cap was used:

```
$ RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=6291456 SAFE_TEST_MIN_AVAIL_MB=6656 \
    SAFE_TEST_BUDGET_MB=6144 scripts/safe-test.sh
Ran 366 tests in 288.870s
OK (skipped=7)
safe-test: status=0 peak_rss_mb=497 wall_s=290 tier=heavy
```

Heavy command used: **reduced cap** (6291456 KB / 6656 MiB / 6144 MiB), never
below the floor `max(6656, 6291456/1024 + 512) = 6656`.

---

## 5. Nomenclature & code-symbol audit

| Glossary term (research.md) | Code symbol / location | Match |
| :-- | :-- | :-- |
| Normalized preset | `presets/demo_head.{stl,json}`; `scripts/_import_stl.normalize_stl` | yes |
| Placement | `target_placement.place_target`; `face_sculpt.placement_block` | yes |
| Top anchor | `z_top = H_stock_mm − top_margin_mm` in `place_target` | yes |
| Relief depth | `relief_depth_mm` (default 35) | yes |
| Relief floor | `z_floor = z_top − relief_depth_mm` | yes |
| Axis offset | `axis_xy_mm` (default `[0, 0]`) | yes |
| Fit scale | `target_placement.fit_scale` / report `scale` | yes |
| `PLACEMENT_INVALID` | `target_placement.PlacementInvalid` (code `PLACEMENT_INVALID`) | yes |

---

## 6. Deviations from the written plan (all behaviour-preserving)

1. **Cap implementation.** The installed trimesh renamed
   `intersections.slice_plane` to `slice_mesh_plane`, and its `cap=True` path
   imports `shapely`, which this project does not depend on. The floor slice is
   therefore a manifold boolean (`trimesh.boolean.intersection(..., engine="manifold")`)
   against the half-space above `z_floor`. The result is the same capped,
   watertight solid (min z exactly 20.5 in the test).
2. **Report plumbing.** `place_target` returns `(mesh, report)` as specified;
   `load_base_head` returns the mesh (all existing single-mesh callers, including
   change 4's out-of-map scripts, keep working) and attaches the report to
   `mesh.metadata["target_placement"]` and `config["target_placement"]`.
3. **Collision-log header wiring.** `toolpath/collision_log._collision_log_header`
   now accepts an optional `target_placement`; the server attaches the same
   report to the collision-log object it returns and writes, so the HTTP
   requirement is met in change 3. Passing it from `toolpath/pipeline.py` is
   left to change 4, which owns that file.
4. **Importer split.** The `.stl` path lives in `scripts/_import_stl.py` so
   `scripts/import_head_mesh.py` stays under the 700-line budget (513 lines).
   The importer re-exports `import_stl` for the CLI and tests.

---

## 7. Pending owner items (NOT done)

- **`assets/demo_head.stl` licence/provenance.** Sidecar says
  `licence: "unverified"`. The owner must supply the licence before any
  publication; this is deliberately not marked complete.
- **Physical block size and orientation.** 100 × 120 × 56 mm is assumed, not
  measured (shared with `stock-shape-box`).

---

## 8. Quick re-verification (60-second audit)

```bash
scripts/safe-test.sh tests/test_target_placement.py tests/test_import_head_mesh.py \
    tests/test_head2.py tests/test_face_sculpt.py
git diff --stat tests/fixtures/golden_*.json      # must print nothing
openspec validate demo-head-preset --strict       # "Change ... is valid"
```

Expected: all tests `OK`; the one-line summary shows `status=0` and a
`peak_rss_mb` well under the budget.

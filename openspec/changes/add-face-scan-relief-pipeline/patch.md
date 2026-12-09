# Patch Ledger: add-face-scan-relief-pipeline

## Status: Patched (first real TrueDepth capture)

The pipeline passed every synthetic and golden-fixture test, then failed three ways on the first real capture from the iPhone app. All three fixes are in commit `836413b`. The synthetic fixture could not have caught any of them: it is smooth and shallow (47.5 mm relief, 8 frames), while the real capture had 118.7 mm of relief and a steep fringe at the silhouette.

Source: the failures and the measurements below were reported by the owner from their own machine. The three new tests and the default tier were re-run in this sandbox (see Verification).

## P-B1: `fast_simplification` missing as a runtime dependency
- **Symptom:** the first real upload returned 500 with `ModuleNotFoundError: No module named 'fast_simplification'` from `trimesh.simplify_quadric_decimation`.
- **Root cause:** it was declared only in `requirements-cad.txt`, whose comment said "the runtime and test lanes never import it". But `write_scan_preset` decimates on the upload path. The tests that need it (`tests/test_import_head_mesh.py`) **skip** when it is missing, so a missing package looked green.
- **Correction to an earlier claim:** the first diagnosis blamed the golden fixture for being too small to reach decimation. That was wrong: it has 105,762 faces and does decimate.
- **Fix:** declare it in `requirements.txt` with a comment explaining the runtime need, and correct the comment in `requirements-cad.txt`.
- **Artifact impact:** `proposal.md` said "Dependencies: none new"; it now says one runtime dependency was added. See the proposal edit.
- **Open follow-up:** consider making the scan tests fail, not skip, when the package is missing, since it is now required at runtime.

## P-B2: decimation can return a mesh that is not watertight
- **Symptom:** after P-B1, the server returned 500 with `ValueError: the reduced relief solid is not watertight`.
- **Root cause:** `fast_simplification` does not guarantee a manifold result. On the real relief at the default aggression (7), going from 148,452 to 40,000 faces left 2 edges each shared by 4 faces, plus 2 zero-area faces, all at the junction between the rim wall and the bottom fan. The golden fixture decimates cleanly at every budget, so tests never reached it. The importer's 10k step has the same weakness.
- **Alternatives measured on the real capture (owner):** aggression 5 was watertight with 0.031 mm max deviation, but that is luck, not a guarantee; aggression 3 overshot the budget (69,582 faces); `manifold3d.simplify(0.1)` is always watertight but gave 38,576 faces at 0.102 mm, with no control over the face count.
- **Fix:** new `scripts/_import_stl.decimate_solid(mesh, face_count)`. It tries `DECIMATION_AGGRESSIONS = (7, 6, 5, 4)` and returns the first result that is watertight, consistently wound and within budget, or raises `ValueError` naming the aggressions tried. Both decimation sites use it: `write_scan_preset`'s 4x source budget and `import_stl`'s `target_faces`. `scan_relief.py` went from 694 to 692 lines (budget 700; checked here). On the real capture, the 40k step succeeds at aggression 6.
- **Spec impact:** `face-scan-relief` required watertightness only *before* decimation; it now also requires the retry behaviour and the error. See the spec edit.

## P-B3: face cells below the floor (the solid intersects itself)
- **Symptom:** relief heights went down to -42.1 mm while the floor was at -13.3 mm and the bottom cap at -14.1 mm.
- **Root cause:** the parameters contradict each other. The floor is `base_thickness_mm` (90) below the highest cell, but the relief gate allows `max_relief_mm` (120). The real capture had 118.7 mm of relief: about 77 mm of face plus a steep fringe. 858 cells (1.8%) were below the floor, all within about 6 mm of the mask edge (x about +-80, down to y about -91), where depth falls away at grazing angles near the silhouette. The solid was watertight in terms of edges but intersected itself.
- **This is a spec conformance bug.** The existing scenario "Skirt reaches the floor" already requires that "no cell is below it". The implementation did not meet that and no test exercised it.
- **Fix:** `heights = np.maximum(heights, floor)` in `taper_to_floor`, with a comment. The fringe it flattens is undercut and cannot be carved from the front anyway. Without the clamp, the 10k Hausdorff gate fails (0.340 mm against the 0.3 mm limit) even with P-B2. With both, the real capture passes: 10,000 faces, 0.261 mm, watertight, 1.8 s. The golden fixture's metrics are unchanged (Hausdorff 0.12212).
- **Open design question (not decided here):** should `max_relief_mm` be at most `base_thickness_mm`, or should the mask margin exclude the fringe? The clamp handles it safely, but the 120/90 mismatch remains an inconsistency in the defaults.

## New tests
| Test | Notes |
| :--- | :--- |
| `test_scan_relief.TaperTest.test_a_face_deeper_than_the_base_rests_on_the_floor` | regression for P-B3 |
| `test_import_head_mesh.TestDecimateSolid.test_a_non_watertight_pass_is_retried_more_gently` | stubbed decimator, needs no package |
| `test_import_head_mesh.TestDecimateSolid.test_no_watertight_pass_raises` | stubbed decimator |

## Verification (this sandbox)
- `scripts/safe-test.sh tests/test_import_head_mesh.py tests/test_scan_relief.py tests/test_scan_upload.py tests/test_module_structure.py`: **86 tests OK, 1 skipped** (`source asset is not present`), peak 1,052 MB, 56 s. The three new tests are in this run and pass.
- Default tier: **596 tests OK, 28 skipped**, `peak_rss_mb=1114`, `wall_s=382`.
- `fast_simplification` was present in the runner's `.venv`, so the decimation tests ran rather than skipping.
- The real-capture numbers (aggression 6 at 40k, 0.261 mm, 1.8 s) are from the owner's machine and were not reproduced here, because the real capture is not, and must not be, in the repository.

## Gaps this patch leaves
- **Fixture gap:** the golden fixture cannot catch P-B1 to P-B3. A synthetic fixture with a steep silhouette fringe and relief between 90 and 120 mm would, and it must contain no real face data.
- **Process notes:** `scripts/make_scan_fixture.py` ignores `--help` and regenerates the golden fixture (deterministic, so nothing changes, but it is a trap). `scripts/safe-test.sh` cannot run on macOS, so none of the Python tests run on the owner's Mac under the current policy.

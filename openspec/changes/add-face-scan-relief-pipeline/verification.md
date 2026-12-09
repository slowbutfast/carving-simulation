# Verification: add-face-scan-relief-pipeline

## 1. Executive Summary & Environment

**Result: implementation complete and verified at the default tier; four verification items could not be run and are listed in section 6.** No requirement is known to fail. Two are only partially evidenced (noted in the matrix).

| | |
| :--- | :--- |
| Branch | `feat/add-face-scan-relief-pipeline`, cut from `feat/fix-floating-rig-parts-and-wax-islands` at `3ba6e0d` (stacked: needs `source_meta` and other work not on `main`) |
| Date | 2026-12-08 |
| Python | `.venv`: numpy 2.4.6, scipy 1.17.1, trimesh 5.2.1, fastapi 0.165.0, fast_simplification 0.2.0 |
| Container | 5,676-5,679 MiB available at test time (matters for the heavy tier, section 6) |
| How the work was produced | OpenCode orchestrator (`oc-run.sh`) ran `spec-coder-sub` through groups 1-7 and the first default/node runs; its primary model timed out at 1800 s, the fallback model timed out at 1800 s, the run exited 2. Groups 8.1-8.4 were finished by hand in this session. |

Default tier, run by hand after the last code change:

```
Ran 568 tests in 383.538s
OK (skipped=28)
safe-test: status=0 peak_rss_mb=1116 wall_s=384 tier=default
```

Limits are `peak_rss_mb <= 1536` and `wall_s <= 600`, both met.

Size budget (`tests/test_module_structure.py`, source <= 700, tests <= 900; no exemption added):

| File | Lines |
| :--- | ---: |
| `server.py` | 699 |
| `scan_bundle.py` | 380 |
| `scan_relief.py` | 694 |
| `scan_solid.py` | 127 |
| `server_support/scan_upload.py` | 192 |
| `tests/test_scan_relief.py` | 727 |
| `tests/test_scan_upload.py` | 359 |
| `tests/test_scan_bundle.py` | 438 |

## 2. Requirement Adherence Audit Matrix

Test names are the method names in the stated files. "PASS" means the test ran green in the default-tier run above (`PASS (heavy)` means it ran green in the targeted heavy run in section 5).

### 2.1 `face-scan-capture-bundle` (`tests/test_scan_bundle.py` unless stated)

| Requirement / Scenario | Verified by | Result |
| :--- | :--- | :--- |
| Layout / Golden bundle parses | `GoldenFixtureTest.test_golden_fixture_parses_to_the_recorded_fields` | PASS |
| Layout / Bad magic | `RejectionTest.test_bad_magic` | PASS |
| Layout / Unsupported version | `RejectionTest.test_unsupported_version_names_the_version_found` | PASS |
| Integrity / Truncated upload | `RejectionTest.test_truncated_tail` | PASS |
| Integrity / Flipped payload byte | `RejectionTest.test_flipped_payload_byte` | PASS |
| Integrity / Trailing garbage | `RejectionTest.test_trailing_bytes` | PASS |
| Metadata / Consent missing | `test_consent_missing`, `test_consent_false` | PASS |
| Metadata / Unknown key | `test_unknown_metadata_key_names_it` | PASS |
| Metadata / Oversized metadata | `test_oversized_metadata_length_is_rejected_before_reading_it` | PASS |
| Frame record / Singular pose | `test_singular_pose_names_the_frame_index` (also `test_non_orthonormal_rotation`, `test_bad_bottom_row`) | PASS |
| Frame record / Non-finite intrinsics | `test_non_finite_intrinsics_name_the_frame_index` (also `test_zero_skew_and_principal_row`) | PASS |
| Frame record / Invalid depth samples allowed | `ConventionTest.test_invalid_depth_samples_are_accepted` | PASS |
| Size limits / Hostile frame dimensions | `SizeLimitTest.test_hostile_frame_dimensions_allocate_no_depth_array` | PASS |
| Size limits / Too many frames | `test_frame_count_too_many` (also `test_frame_count_zero`, `test_too_many_vertices`, `SizeLimitTest.test_a_blob_over_the_cap_is_rejected`) | PASS |
| Conventions / Intrinsics rescaling | `ConventionTest.test_intrinsics_are_rescaled_to_the_depth_map` | PASS |
| Conventions / Mirror flag | `test_depth_mirrored_flag_defaults_to_false_and_round_trips` here; the relief-side effect in `tests/test_scan_relief.py` `SolidTest.test_mirrored_depth_with_the_flag_matches_the_unmirrored_bundle` | PASS |
| Golden fixture / Fixture drift | `GoldenFixtureTest.test_regenerating_the_golden_bundle_reproduces_the_checked_in_bytes` (byte and SHA-256 equality) | PASS (it fails on drift; its message does not name the digest specifically) |
| Cap equals server cap (extra) | `SizeLimitTest.test_bundle_cap_matches_the_server_upload_cap` | PASS |

### 2.2 `face-scan-relief` (`tests/test_scan_relief.py` unless stated)

| Requirement / Scenario | Verified by | Result |
| :--- | :--- | :--- |
| Registration / World-frame invariance | `FusionTest.test_world_frame_invariance_of_the_fused_grid`, `RegistrationTest.test_world_frame_is_cancelled_by_the_anchor` | PASS |
| Registration / Out-of-range depth dropped | `RegistrationTest.test_out_of_range_samples_are_dropped` (axis flip and off-axis point: `test_principal_point_unprojects_onto_the_face_plane`, `test_off_axis_pixel_matches_the_hand_computed_point`) | PASS |
| Fusion / Noise rejection | `FusionTest.test_median_rejects_noise_on_a_spherical_cap` | PASS |
| Fusion / Outlier frame | `FusionTest.test_a_single_outlier_frame_is_rejected` | PASS |
| Fusion / Sparse cell | `FusionTest.test_a_cell_seen_in_two_frames_is_unobserved`, `test_observation_floor_is_max_three_or_a_fifth` | PASS |
| Mask / Hull mask | `MaskTest.test_hull_mask_contains_the_origin_and_excludes_far_away`, `test_hull_mask_respects_the_margin` | PASS |
| Mask / Fallback mask | `MaskTest.test_ellipse_fallback_is_recorded`, `test_mask_from_ellipse_uses_well_observed_cells` | PASS |
| Fill / Pinhole holes are filled | `FillSmoothGateTest.test_scattered_holes_are_filled_from_their_neighbours` | PASS |
| Fill / Low coverage | `FillSmoothGateTest.test_low_coverage_is_rejected_with_value_and_threshold` | PASS |
| Fill / Flat input (and `relief_extreme`) | `test_flat_relief_is_rejected`, `test_absurd_relief_is_rejected` | PASS |
| Z gain / Gain doubles relief | `GainTest.test_gain_scales_about_the_median` | PASS |
| Z gain / Out-of-range gain | `GainTest.test_out_of_range_gain_is_refused`, `test_parameter_validation_names_the_field` | PASS |
| Taper / Skirt reaches the floor | `TaperTest.test_border_cells_sit_exactly_on_the_floor`, `test_a_zero_taper_drops_straight_to_the_floor` | PASS |
| Taper / Placement slice has material | `PresetOutputTest.test_placement_into_the_default_stock` (`z_floor` 20.5); `tests/test_scan_toolpath.py` `test_the_scan_mesh_was_top_anchored_on_the_stock` | PASS; PASS (heavy) |
| Solid / Closed solid | `SolidTest.test_a_tapered_grid_builds_a_closed_positive_solid`, `test_a_flat_region_and_a_single_cell_spike_stay_closed`, `test_a_raised_border_gets_real_walls` | PASS |
| Solid / Orientation | `SolidTest.test_orientation_is_face_up_and_forehead_positive` | PASS |
| Preset output / Preset appears in the list | `tests/test_scan_upload.py` `EndpointTest.test_a_valid_bundle_is_written_and_listed` | PASS |
| Preset output / Importer unchanged by default | existing `tests/test_import_head_mesh.py` tests pass unmodified; `test_source_override_replaces_exactly_path_and_sha256` asserts omitted, `None` and same-value overrides give byte-identical sidecars | PASS |
| Preset output / Provenance recorded | `PresetOutputTest.test_sidecar_records_the_bundle_provenance`, `test_preset_contract_and_face_budget`, `test_id_shape_and_files`, `test_metrics_are_reported` | PASS |
| Determinism / Reproducible output | `DeterminismTest.test_two_runs_are_byte_identical` | PASS |
| Determinism / Failure leaves no files | `AtomicityTest.test_a_low_coverage_bundle_writes_nothing`, `test_an_importer_refusal_writes_nothing` | PASS |
| CLI / success | `CliTest.test_cli_writes_the_preset_from_another_directory`; also run by hand (section 4) | PASS |
| CLI / quality failure | `CliTest.test_cli_quality_failure_exits_three_and_writes_nothing`; `test_cli_corrupt_bundle_exits_two`, `test_cli_bad_parameter_exits_two` | PASS |
| Carvable end to end (tests.md heavy test, not a scenario) | `tests/test_scan_toolpath.py` `test_a_toolpath_generates_without_errors` | PASS (heavy) |
| Worst case memory (architecture D5) | `WorstCaseTest.test_sixty_frames_and_four_hundred_cells_stay_small` | PASS (its own RSS figure was not captured; whole-tier peak was 1116 MB) |

### 2.3 `scan-upload-endpoint` (`tests/test_scan_upload.py` unless stated)

| Requirement / Scenario | Verified by | Result |
| :--- | :--- | :--- |
| Gate / Disabled by default | `HeaderTest.test_disabled_by_default_returns_404_without_reading_the_body` | PASS |
| Gate / Enabled without a secret | `HeaderTest.test_enabled_without_a_secret_returns_503` | PASS |
| Auth / Wrong token | `HeaderTest.test_a_wrong_token_returns_401_before_the_body_is_read` (also missing token, and auth-before-length) | PASS |
| Auth / Token not leaked | `TokenLeakTest.test_no_failure_path_leaks_either_token`, `test_an_unsuccessful_upload_echoes_no_token` | PASS |
| Body / Declared oversize | `HeaderTest.test_a_declared_oversize_body_returns_413_without_reading_it` | PASS |
| Body / Lying length | `HeaderTest.test_a_lying_length_is_capped_while_streaming` | PASS (the "memory stays near the cap" clause is not measured) |
| Body / Empty body | `HeaderTest.test_an_empty_body_returns_422` | PASS |
| Processing / Successful scan | `EndpointTest.test_a_valid_bundle_is_written_and_listed` | PASS |
| Processing / Corrupt bundle | `EndpointTest.test_a_flipped_payload_byte_is_422_crc_mismatch_and_writes_nothing`; `test_a_low_coverage_bundle_is_422_with_value_and_threshold` | PASS |
| Processing / Concurrent scans | `EndpointTest.test_a_second_scan_while_one_runs_returns_429` (asserts `Retry-After` > 0) | PASS |
| No `_GEN_SEMAPHORE` | `EndpointTest.test_the_route_is_registered_and_does_not_take_the_generation_guard` | PASS |
| Editor use / Selectable as a mesh path | same success test, which calls `server._resolve_preset_mesh(f"{id}.stl")` | PASS |
| Editor use / Scans are ignored by git | `GitignoreTest.test_scan_presets_are_ignored_but_bundled_presets_are_not`; by hand: `git check-ignore -v presets/scan_20261208_153012_ab12cd.stl` -> `.gitignore:38:presets/scan_*`, and `presets/demo_head.stl` prints nothing | PASS |
| Budget / Structure guards stay green | `tests/test_module_structure.py` (13 tests, in the default tier); sizes in section 1; no exemption added | PASS |

## 3. Resolved Assumptions & Empirical Proof

From `research.md` "Unverified assumptions".

| Assumption | Outcome |
| :--- | :--- |
| A route registered always at top level counts for the `@app` guard | **Resolved.** Route is at `server.py:685-687`, `test_module_structure.py` passes, `server.py` is 699 lines. |
| 0.3 mm Hausdorff at 10k faces is reachable | **Resolved for the golden bundle:** 40,000 -> 10,000 faces, Hausdorff max 0.19676 mm, mean 0.007863 mm. `target_faces` did not need raising. **Open for real scans:** the synthetic head is smooth and noise-controlled. |
| `z_floor = 55.5 - 35 = 20.5` clears `z_plinth` | **Resolved** for the default stock: asserted in `test_placement_into_the_default_stock` and the heavy test. Re-check if the stock or relief depth changes. |
| Median over about 30 frames removes speckle without erasing relief | **Partially resolved:** the synthetic noise test (1 mm Gaussian, spherical cap) passes the 0.35 mm RMS bound. Real TrueDepth noise is untested. |
| Grid and memory stay under the 1536 MB cap | **Resolved for the default tier:** whole-tier peak 1116 MB; the 60-frame / 400-cell worst case passes. |
| Mask from face vertices removes hair and ears | **Open.** Only synthetic masks exist; needs real captures. |
| `scripts/` may be absent from a hosted bundle | **Unresolved but handled:** `scan_relief` and `scripts._import_stl` are imported lazily inside the worker, and the route 404s unless the flag is set. |
| TrueDepth is 640x480; noise about 1 mm; about 0.65 mm per pixel; depth intrinsics need rescaling; `AVDepthData` smoothing can be turned off; expression relief is 3-10 mm | **Carried to the iOS change.** Need a physical iPhone. |
| `NSAllowsLocalNetworking` covers raw IPs | **Carried to the iOS change.** The research lookup failed. |
| Handedness: mirrored or inverted faces pass every gate | **Mitigated, not eliminated:** `test_orientation_is_face_up_and_forehead_positive` pins the asymmetric synthetic head's orientation, and the iOS writer must reproduce it on a real capture (`ios-writer-contract.md`). |

## 4. Manual Verification (tests.md)

Run by hand with the project venv; output paths are in the session scratchpad.

**Pipeline via CLI** -- PASS

```
$ .venv/bin/python scripts/scan_to_preset.py tests/fixtures/scan_bundle_golden.bin --out-dir <scratchpad>/scan_out
scan_20261209_000443_2df8a4
metrics: coverage 0.9948, relief 47.521 mm, frames 8, faces 10000, Hausdorff 0.1968 mm
exit=0
```

Directory held one `.stl` (500,084 bytes) and one `.json`. Sidecar: `source.path` `bundle:scan_20261209_000443_2df8a4`, `source.sha256` `2df8a4cc...3c4480`, `generator` `scan_relief`, `subject` `synthetic-head`, `consent` true, `expression` `neutral`, `device` `synthetic`, no local path anywhere. (The id timestamp is UTC.)

**Bad body via CLI** -- PASS

```
$ scripts/scan_to_preset.py <truncated 5000-byte copy> --out-dir <scratchpad>/scan_out2
error: truncated: frame 0: 224x288 samples need 129024 bytes but only 4099 remain
exit=2          (output directory was never created)
```

**Structure guards** -- PASS: `wc -l server.py` -> 699; `git status` shows no change under `presets/`, `static/`, `toolpath/`, `machine/`, `target_placement.py`, or existing fixtures.

## 5. Heavy tier, reduced

The prescribed command was refused by the runner:

```
$ RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=8388608 SAFE_TEST_MIN_AVAIL_MB=9216 SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh tests/test_scan_toolpath.py
safe-test: available_mb=5679 threshold_mb=9216
safe-test: only 5679 MiB available (< 9216 MiB); refusing to run        (exit 75)
```

`SAFE_TEST_MIN_AVAIL_MB` was not lowered (the `Never` list forbids it). The scan toolpath test was instead run at the default 4 GiB address-space cap, whose cap-coupled floor is 4,608 MiB, with a larger RSS budget:

```
$ RUN_HEAVY_TESTS=1 SAFE_TEST_BUDGET_MB=3500 scripts/safe-test.sh tests/test_scan_toolpath.py
safe-test: available_mb=5676 threshold_mb=4608
test_a_toolpath_generates_without_errors ... ok
test_the_scan_mesh_was_top_anchored_on_the_stock ... ok
Ran 2 tests in 70.665s
OK
safe-test: status=0 peak_rss_mb=1927 wall_s=71 tier=heavy
```

So a real toolpath generates on a scan preset with no error diagnostics. This is **not** the full heavy tier.

## 6. Not Run, and Deviations

| Item | State | Why / consequence |
| :--- | :--- | :--- |
| Full heavy tier (all goldens, 8 GiB settings) | **Not run** | Needs 9,216 MiB available; the container has about 5.7 GiB. This change edits no toolpath, `target_placement`, or golden code, so the `base_head`/`head_2` digests are not expected to move, but that is unproven here. Run it on a machine that meets the floor before merge. |
| Live-server `curl` steps (upload 201, gate closed 404, bad token 401, studio dropdown) | **Not run** | The two `curl` calls to `127.0.0.1` were denied by the session's permission settings, so they were not retried by other means. A server I had started was stopped; no request reached it and `presets/` is untouched. The same behaviour is covered by the `TestClient` tests in section 2.3, but the real `uvicorn` path and the studio preset dropdown were not exercised. |
| Node lane | **Passed on re-run, one earlier failure unexplained** | The orchestrator's run showed `# fail 1` of 90; its attempt to capture the failure died on a `/tmp/opencode` permission error. A clean re-run gave `# tests 90 / # pass 89 / # fail 0 / # skipped 1`, `safe-test: status=0 peak_rss_mb=793 wall_s=321`. The failing test was never identified, so treat it as an unexplained flake, not a confirmed one. |
| Real-device orientation check | **Deferred** | Belongs to the iOS change. |

Deviations from the plan, for the reviewer:

- **`scan_solid.py` was added** (task 3.7 fallback): `scan_relief.py` came out at 789 lines, over budget. `architecture.md` D4 and the diagram were updated to three modules.
- **The heavy test was missing** from the orchestrator's work although `tests.md` promised one. It was added by hand as `tests/test_scan_toolpath.py`.
- **The golden bundle is 1,034,329 bytes**, larger than the "low hundreds of KB" tasks.md aimed for (8 frames of 224x288 depth, not 96x72). It is committed as is.
- **The route returns `Response`**, not a `dict`, because the handler builds the status itself.
- **Tasks 8.1 and 8.4 are ticked; 8.2 and 8.3 are deliberately left open** with notes in `tasks.md`, for the two reasons in the first rows of the table above.
- **Agent scratch files** (`.scratch/`, probe scripts) were deleted and never committed.

## 7. Nomenclature & Code Symbol Audit

- No scan module imports `toolpath.heightmap`; the only mentions are `scan_relief.py:26` (a docstring warning that it is a different thing) and `server_support/scan_upload.py:41` (a comment that scans are independent of `server._GEN_SEMAPHORE`).
- No `@app` route exists outside `server.py` (`server_placement_problems` passes).
- "Relief grid", "floor", "face space", "capture bundle" and "scan preset" are used as the research glossary defines them. "Floor" in the code always means the solid's flat back; `target_placement`'s `z_floor` is only referred to by that name.
- No change to `static/`, `toolpath/`, `machine/`, `kinematics.py`, `target_placement.py`, `presets/*` (existing files) or `tests/fixtures/golden_*.json`. New binary data is only the golden bundle.

## 8. Verbatim Execution Logs

Kept in the session scratchpad (`/tmp/claude-1001/s/953414246493/scratchpad/`): `default-tier.log`, `node-lane.log`, `heavy-scan.log`. Key lines:

```
default-tier.log   Ran 568 tests in 383.538s / OK (skipped=28) / safe-test: status=0 peak_rss_mb=1116 wall_s=384 tier=default
node-lane.log      # tests 90 / # pass 89 / # fail 0 / # skipped 1 / safe-test: status=0 peak_rss_mb=793 wall_s=321 tier=default
heavy-scan.log     Ran 2 tests in 70.665s / OK / safe-test: status=0 peak_rss_mb=1927 wall_s=71 tier=heavy
```

Orchestrator transcript (not re-run): earlier default-tier run `Ran 566 tests in 396.087s / OK (skipped=26) / peak_rss_mb=1115 wall_s=397`; first node run `# pass 88 / # fail 1 / # skipped 1`, `peak_rss_mb=807 wall_s=351`.

## 9. After the First Real Capture

The first real TrueDepth capture from the iPhone app (owner) exposed three failures that no synthetic or golden-fixture test reached. They are written up in `patch.md` (P-B1 to P-B3) and fixed in commit `836413b`.

**Assumptions this overturns or qualifies**
- *"Dependencies: none new"* (proposal): wrong. `fast_simplification` is a runtime dependency.
- *Hausdorff and decimation gates calibrated on synthetic data* (section 3, flagged as a risk at the time): the risk was real. Real relief is deeper and steeper than the fixture; the gates held (0.261 mm against 0.3 mm) only after the decimation retry and the floor clamp.
- *"No cell is below the floor"* (an existing scenario): the implementation did not satisfy it until P-B3.

**Evidence, and where it came from**

| Item | Result | Source |
| :--- | :--- | :--- |
| New tests (`TaperTest...rests_on_the_floor`, two `TestDecimateSolid` tests) | pass | sandbox |
| `test_import_head_mesh`, `test_scan_relief`, `test_scan_upload`, `test_module_structure` | 86 OK, 1 skipped, peak 1,052 MB, 56 s | sandbox |
| Default tier | 596 OK, 28 skipped, `peak_rss_mb=1114`, `wall_s=382` | sandbox |
| `scan_relief.py` length | 692 lines (budget 700) | sandbox |
| Real capture end to end: 30 frames, coverage 0.939, hull mask, relief 118.7 mm; 10,000 faces, Hausdorff 0.261 mm, watertight, 1.8 s | pass | owner (not reproducible here; the capture is not in the repository) |
| Golden fixture metrics after the fix | unchanged (Hausdorff 0.12212) | owner |

**Task 8.3 (manual steps) is still open.** A live send from the phone to a running server did reach the Mac and produce a preset (owner), which exercises the upload path end to end. That is not the same as the recorded `tests.md` steps: the closed-gate, wrong-token and studio-dropdown checks have no recorded result, and the first send's 422 reason was not captured. Task 8.2 (heavy tier) is unchanged: it still needs a machine with at least 9,216 MiB available.

**Out of scope, noted only so it is not lost:** the owner also found a false-positive `SHANK_COLLISION` in the wax SDF checker, unrelated to this change. It belongs in its own change (proposed `fix-wax-sdf-stale-distances`, from `main`), not here.

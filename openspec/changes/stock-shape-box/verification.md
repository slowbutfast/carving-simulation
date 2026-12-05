# Verification — `stock-shape-box`

**Status: PASS** (one manual scenario deferred to the owner, one spec/artifact inconsistency recorded; see §7).

| | |
|---|---|
| Change | `stock-shape-box` (2 of 4 in `feat/multi-20261205-0352`) |
| Date | 2026-12-05 |
| Branch (not committed here) | `feat/multi-20261205-0352`, on top of `ebbb5ea` (`generate-on-demand`) |
| Environment | Linux (container, 3 CPUs), Python 3.11.2 in `.venv`, Node 22.23.2, NumPy 2.x, trimesh 5.x |
| Runner | `scripts/safe-test.sh` only (serialised flock, memory floor, `ulimit -v`), as required by `AGENTS.md` |
| Heavy tier command | **reduced cap** — `RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=6291456 SAFE_TEST_MIN_AVAIL_MB=6656 SAFE_TEST_BUDGET_MB=6144 scripts/safe-test.sh` (the 9 GiB variant was refused at 7,206 MiB available, exit 75; no lower cap was used) |

The goldens were **not** re-captured: `git diff --stat tests/fixtures/golden_*.json` is empty and all three files are byte-identical to `HEAD` (sha256 compared, §6.4).

---

## 1. Executive summary

- `stock_geometry.py` is new and is the **only** Python module that branches on stock shape; `machine_config.py` and `server_support/models.py` are the only other modules allowed to name the per-shape dimension keys, and a structure test enforces it.
- `stock.shape` ∈ {`cylinder` (default), `box`} validates in `machine_config.py`; `machine_config.json` keeps the cylinder and gains an explicit `"shape": "cylinder"`.
- Roughing starts at `stock_circumradius + reach`, filters a ring's azimuths by `stock_radius_at(azimuth) + reach + stepover`, and drops negative-branch passes whose joint would leave `r_limits_mm`.
- A radial retract that would leave `r_limits_mm` becomes a **vertical retract** (lift at the current r/θ, traverse at `H + retract_clearance_mm`, descend), in `links.entry_moves` / `links.exit_moves` and in roughing's link-out, level entry and level exit.
- `StockCfg` gained `shape`, `X_stock_mm`, `Y_stock_mm`; `server.py` checks shape consistency **after** the merge and returns 422 `STOCK_CFG_INVALID` naming the key.
- `boxSDF` + `stockSDF` dispatch in `WaxSDFCore`, grid span `max(2R, H)` (cylinder) / `max(X, Y, H)` (box); Python/JS distance parity proven on a shared fixture generated from Python.
- The studio sends only the selected shape's fields plus `shape`; `#stock-shape` is the first row of the stock group; `R_stock` hides for a box, `X_stock`/`Y_stock` hide for a cylinder, `H_stock` always shows.
- Cylinder output is byte-identical: all three goldens pass in the heavy tier and the `short_stock` golden passes in the default tier.
- A real browser run proved the box wax renders as a centred rectangular block and carves (screenshots in this directory).

## 2. Requirement adherence matrix

Legend: **PASS** = asserted by an automated test; **PASS (audit)** = verified by a real-run/screenshot audit, not an assertion; **DEFERRED** = cannot pass yet, with the reason.

### 2.1 `stock-geometry` (ADDED)

| Requirement / scenario | Verified by | Status |
|---|---|---|
| R: Stock shape configuration — `shape` ∈ {cylinder, box}, default cylinder | `tests/test_stock_geometry.py::TestStockShapeConfiguration::test_an_absent_shape_is_a_cylinder`, `test_a_cylinder_config_validates` | PASS |
| R: cylinder requires positive `R_stock_mm`; box requires positive X and Y; both require H | `::test_a_missing_box_dimension_is_rejected_naming_it`, `::test_a_missing_cylinder_radius_is_rejected_naming_it`, `::test_a_non_positive_dimension_is_rejected_naming_it`, `::test_a_missing_height_is_rejected_naming_it` | PASS |
| R: an unknown shape is rejected, naming the key | `::test_an_unknown_shape_is_rejected_naming_the_key` | PASS |
| Scenario: Box config validates (`stock_shape == "box"`) | `::test_a_box_config_validates` | PASS |
| Scenario: Missing box dimension rejected naming `Y_stock_mm` | `::test_a_missing_box_dimension_is_rejected_naming_it` | PASS |
| R: `stock_shape`, `stock_radius_at`, `stock_circumradius`, `stock_contains_points`, `stock_signed_distance`, `stock_trimesh` | `::TestStockRadiusHelpers`, `::TestStockContainment`, `::TestStockSignedDistance`, `::TestStockSolid` | PASS |
| Scenario: box radius at 0/90/180/atan2(60,50) = 50/60/50/hypot(50,60); circumradius = hypot | `::test_box_radius_at_cardinal_and_diagonal_azimuths` | PASS |
| Scenario: exact box distance 0/0/0/3 and negative inside | `::test_exact_box_distance_at_faces_edges_and_corners` | PASS |
| Scenario: single branching point (root, `toolpath/`, `server_support/`) | `::TestSingleBranchingPoint::test_only_the_stock_modules_reference_the_dimensions` (plus a negative case `test_a_direct_read_elsewhere_is_reported`) | PASS |
| R: Shape-consistent overrides — 422 naming the key | `tests/test_server_api.py::TestStockShapeOverrides::test_a_field_of_the_other_shape_is_422_naming_it` | PASS |
| Scenario: Cylinder field on a box → 422 naming `R_stock_mm` | same test, case 1 (and case 4: switching to a cylinder without a radius) | PASS |
| Scenario: Switching shape in a request runs on the box | `::test_a_request_may_switch_the_shape_and_the_payload_carries_it` | PASS |
| R: Retracts respect radial travel (`<stage>_link`, lift rapid, output unchanged when in travel) | `tests/test_toolpath_pipeline.py::TestBoxStockRoughing::test_a_wide_box_retracts_vertically_on_the_negative_branch`, `::test_a_cylinder_never_needs_a_vertical_retract` | PASS |
| Scenario: wide box (X = 120) — no joint below `r_limits_mm[0]`, link out is a lift to `H + retract_clearance_mm` | `::test_a_wide_box_retracts_vertically_on_the_negative_branch` (asserts every joint in travel and the lift pair at `h = H + clearance + pivot`, same r/θ, rapid, `roughing_link`) | PASS |
| Scenario: cylinder output unchanged (all three goldens) | `test_toolpath_pipeline::TestSyntheticToolpaths::test_output_matches_the_golden_digest` (short_stock), `TestSyntheticToolpathsFullTarget` (base_head, heavy), `test_head2::TestHead2ToolpathBaseline` (head_2, heavy); §6.4 byte-identity check | PASS |
| R: roughing rings start at the circumradius + azimuth wax filter | `::test_rings_start_at_the_circumradius_and_stay_on_the_wax` | PASS |
| R: `stock_radius_at(θ)` / circumradius drive links, finishing, tilt check, `scripts/sweep_path.py` | `toolpath/links.py::_safe_radius`, `toolpath/finishing.py`, `toolpath/tilt_check.py`, `stock_geometry.stock_circumradius`; exercised by every pipeline test and the goldens; structure scan | PASS |

### 2.2 `face-sculpt-sim` (MODIFIED)

| Requirement / scenario | Verified by | Status |
|---|---|---|
| R: shape-aware stock containment (`stock_contains_points(v, stock, allowance=finish_allowance_mm)`) | `face_sculpt.stock_violations` → `stock_geometry.stock_violations`; `tests/test_face_sculpt.py::TestFacialSculpting::test_positive_sculpt_preserves_watertightness_and_bounds` | PASS |
| Scenario: slider deformation stays watertight/contained | `::test_positive_sculpt_preserves_watertightness_and_bounds`, `::test_sculpting_is_deterministic_and_preserves_topology` | PASS |
| Scenario: out-of-stock deformation → `STOCK_BOUNDS_EXCEEDED` naming the axis (`r`, `x`/`y`, `z`) | `::test_out_of_stock_deformation_reports_error` (`axis == "r"`), `TestBoxStockContainment::test_a_vertex_past_the_x_face_names_the_x_axis`, `::test_a_vertex_past_the_y_face_names_the_y_axis`, `::test_the_stock_top_is_still_reported_as_z`, `::test_deformation_outside_the_box_reports_the_face_axis` | PASS |
| Scenario: box containment uses the faces, not a radius ((49,0,30) → axis x; (40,55,30) at radius 68 accepted) | `::test_a_vertex_past_the_x_face_names_the_x_axis` + `::test_a_vertex_inside_both_faces_is_accepted` (the box config keeps the legacy `R_stock_mm = 40`, so a radius-based check would reject it) | PASS |

### 2.3 `volumetric-wax-viewer` (MODIFIED)

| Requirement / scenario | Verified by | Status |
|---|---|---|
| R: stock selected by `config.stock.shape` (default cylinder) | worker forwarding test `tests/test_wax_worker.mjs::the worker forwards the stock shape and initialises the box block`; rendered-box audit (§6.5) | PASS (audit) |
| R: grid initialised to the exact SDF of the shape, ≥ 2 voxels padding | `test_wax_sdf.mjs::box stock SDF is exact…`, `::a box stock initialises exactly with the max(X, Y, H) grid span` (every grid sample within 1e-4 of `boxSDF`, 2-voxel padding), `::exact Euclidean cylinder SDF is initialized with exterior padding` | PASS |
| R: span `max(2R, H)` / `max(X, Y, H)`; `query()` outside the modified region returns the analytic SDF | `::a box stock initialises exactly…` (voxelSize = 120/44; probes at face centres, edges, corners), `::a cylinder stock keeps the cylinder SDF and the max(2R, H) span` | PASS |
| Scenario: undercut carving dirties neighbours, preserves overhang, no seams | `test_wax_sdf.mjs::undercut subtraction crosses chunk boundaries…` (unchanged, still green) | PASS |
| Scenario: kerf is direction-dependent | `::blade kerf is direction-dependent…` (unchanged) | PASS |
| Scenario: scrubbing restores from the nearest snapshot | `::snapshot restore and replay match sequential subtraction exactly`, `test_wax_worker.mjs::restoreNearest truncates …` (unchanged) | PASS |
| Scenario: box stock initialises exactly (samples within 1e-3; initial mesh is a box within one voxel; Python `stock_signed_distance` agrees within 1e-6) | `test_wax_sdf.mjs::a box stock initialises exactly…` (mesh bounds within one voxel), `::Python and JS box SDFs agree on the shared parity fixture` (max |Δ| ≤ 1e-9), `tests/test_stock_geometry.py::TestStockSignedDistance::test_the_shared_parity_fixture_matches_python` | PASS |
| Worker, `sweep_path.mjs`, `audit_collisions.mjs` forward the shape and dimensions | `test_wax_worker.mjs` (above); `scripts/sweep_path.mjs` / `scripts/audit_collisions.mjs` construct `WaxSDFCore({shape, R_stock, X_stock, Y_stock, H_stock})` | PASS (code audit) |

### 2.4 `xp-studio-ui` (MODIFIED)

| Requirement / scenario | Verified by | Status |
|---|---|---|
| R: a Stock shape `.xp-select` (Cylinder/Box) as the first stock row; R only for cylinder, X/Y only for box, H always | `tests/test_studio_modules.mjs::the stock shape selector shows only the selected shape rows`; `static/index.html`; screenshots §6.5 | PASS |
| R: the client sends only the selected shape's fields plus `shape` | `test_studio_modules.mjs::the stock_cfg carries only the selected shape fields` (box → `{shape, X, Y, H}`, no `R_stock_mm`; cylinder → `{shape, R, H}`, no X/Y) | PASS |
| Scenario: selector hides R, shows X/Y, and the request is `{shape: "box", X_stock_mm: 100, Y_stock_mm: 120, H_stock_mm: 56}` | same two tests; the real browser request body captured verbatim in §6.5 | PASS |
| Scenario: Sculpt & Simulate drives playback/scrubbing/fault auto-pause | `tests/test_browser_smoke.mjs` (node lane, real Chromium) + §6.5 playback audit | PASS (audit) |
| Design: no new colors, existing `.xp-select`/`.xp-input`/`.field-label`, `hidden` attribute, no emoji | `tests/test_xp_ui_lint.mjs` (node lane); screenshot §6.5 | PASS |

## 3. Resolved assumptions (from `research.md`)

| Assumption | Outcome | Evidence |
|---|---|---|
| "`R_stock_mm` is read in 9 Python modules and 8 JS/script files" | Re-confirmed; now only `stock_geometry.py`, `machine_config.py` and `server_support/models.py` name the dimension keys | structure test `test_only_the_stock_modules_reference_the_dimensions`, `grep -rn R_stock_mm --include=*.py` |
| "`StockCfg` forbids unknown keys; fields are R/H/z_plinth/finish_allowance/retract_clearance" | Extended with `shape`, `X_stock_mm`, `Y_stock_mm` | `server_support/models.py`; `TestStockShapeOverrides` |
| "The SDF grid span is cylinder-based (`max(2·R, H)`)" | Now shape-dependent | `test_wax_sdf.mjs::a box stock initialises exactly…` |
| "Radial travel `r_limits_mm = [-51, 135]`" | Confirmed; box negative-branch retracts are the only new case | `::test_a_wide_box_retracts_vertically_on_the_negative_branch` |
| "The orbit stop is unmeasured (±170° is a labelled config fallback)" | Unchanged by this change | `machine_config.json` `limits.fallbacks` |
| "A cylinder retract fits within r_min today (40 + 6 + 2.5 = 48.5 < 51)" | Confirmed: `_radial_clearance_ok` is always true for the committed cylinder, so its links are unchanged (goldens prove it) | `::test_a_cylinder_never_needs_a_vertical_retract`, goldens |
| "`build_target("head_2")` uses a bare `load_config()`" | Fixed: pinned to `legacy_cylinder_config()` | `tests/_phase_probe.py:257` |
| "34 bare `load_config()` call sites in `tests/*.py`" | 34 audited, 17 pinned, 17 left on the live default (they are stock-independent) | §4 |
| **Unverified: the physical block is 120 × 100 × 56 mm, centred on the orbit axis** | **Still unverified — pending owner.** This change does not rely on it: the box is configuration and the default stays cylinder | `machine_config.json` unchanged stock; screenshot used a 100 × 120 × 120 box |
| **Unverified: the fixture walls sit outside the carve region** | Still unverified; fixture collision bodies remain a non-goal | `research.md` |
| New: a box's negative-branch cuts beyond `|r_min|` are unreachable | Confirmed empirically: a 100 × 120 box on head_2 reports `UNREACHABLE_UNDERCUT_AREA 21.43%`, and no `SOFT_LIMIT_EXCEEDED` | §6.5 |

## 4. `legacy_cylinder_config()` pinning audit (the 34 bare `load_config()` sites)

`tests/_fixtures.py::legacy_cylinder_config()` returns the pinned legacy baseline: explicit `target_mesh: presets/head_2.stl`, `stock.shape: "cylinder"`, `R_stock_mm` 40, `H_stock_mm` 120 (plus the overrides it accepts). It is also the base of `short_stock_config()` and `box_config()`.

| # | Site (before) | Depends on the live default? | Change |
|---|---|---|---|
| 1 | `tests/_fixtures.py:37` `short_stock_config` | yes — R_stock/H_stock/z_plinth drive the scaled fixture | **pinned** (now `legacy_cylinder_config()`) |
| 2 | `tests/_fixtures.py:90` `load_config()` helper | no — it is the generic helper the others call | unchanged |
| 3–4 | `tests/_inside_corpus.py:118,121` | yes — head_2 mesh + stock violations while sculpting | **pinned** (2) |
| 5 | `tests/_phase_probe.py:246` `base_head` | yes — the base_head digest depends on R/H | **pinned** |
| 6 | `tests/_phase_probe.py:254` `head_2` | yes — the head_2 digest and target | **pinned** (required by task 1.1) |
| 7–8 | `tests/test_finishing.py:45,310` | yes — `R`/`H` and clearance in the assertions and the paths | **pinned** (2) |
| 9–10 | `tests/test_head2.py:42,153` | yes — head_2 target + stock geometry | **pinned** (2) |
| 11 | `tests/test_kinematics.py:61` | yes — asserts the committed stock defaults (40/120/10/1.5) | **pinned** |
| 12–15 | `tests/test_kinematics.py:186,319,413,432` | no — IK limits, timing, batched FK/corners (no stock) | unchanged (4) |
| 16 | `tests/test_path_builder.py:110` | no — joint emission only | unchanged |
| 17–20 | `tests/test_server_api.py:91,135,428,576` | no — `_stub_toolpath_result` frames/provenance only | unchanged (4) |
| 21 | `tests/test_server_api.py:490` (verbose-errors test) | yes — the server config loads the target mesh | **pinned** |
| 22 | `tests/test_server_api.py:595` (max-frames test) | yes — the server config drives the generation | **pinned** |
| 23 | `tests/test_server_api.py:616` (soft-limit test) | yes — same | **pinned** |
| 24 | `tests/test_server_api.py:669` (`TestCollisionLogAPI.setUp`) | yes — the patched server config | **pinned** |
| 25 | `tests/test_tiers.py:63` | yes — loads the head_2 mesh | **pinned** |
| 26–27 | `tests/test_tilt_check.py:101,205` | yes — the sweep pose is `stock_radius_at(0) + …` | **pinned** (2) |
| 28–32 | `tests/test_tool_model.py:36,79,119,186,220` | no — tool frame / SDF / feed class (no stock) | unchanged (5) |
| 33–34 | `tests/test_toolpath_pipeline.py:472,618` | no — the phases are stubbed | unchanged (2) |

Totals: **17 pinned, 17 unchanged**. Outside the 34, `tests/test_face_sculpt.py:31` used `load_config(target_mesh=None)` and asserts `R_stock - finish_allowance`; it was pinned to `legacy_cylinder_config(target_mesh=None)` too.

## 5. Nomenclature & code-symbol audit

Glossary terms from `research.md` → the symbols shipped:

| Glossary term | Symbol(s) | Consistent? |
|---|---|---|
| Stock shape | `stock.shape`; `stock_geometry.stock_shape`, `SHAPE_CYLINDER`, `SHAPE_BOX`, `STOCK_SHAPES`, `DEFAULT_SHAPE`; `machine_config._validate_stock` | yes |
| Box stock | `stock_geometry` box branch (`X_stock_mm` × `Y_stock_mm`), `boxSDF`, `WaxSDFCore.shape === 'box'` | yes |
| `stock_radius_at(θ)` | `stock_geometry.stock_radius_at(azimuth, stock)` (Python), used by roughing's filter and `tilt_check` | yes |
| Circumradius | `stock_geometry.stock_circumradius(stock)`; `radius_stock` locals now hold the circumradius | yes |
| Back wedge | docs/comments say "negative-r branch" (`_azimuth_has_wax`, `_radial_clearance_ok`, tests). The glossary term "Back wedge" is not used as an identifier | naming deviation, meaning identical; recorded here for the reviewer |
| Vertical retract | `links._radial_clearance_ok` (the predicate) + "Vertical retract" comments in `links.entry_moves`, `links.exit_moves`, `roughing._emit_ring_runs`, `roughing.build_roughing` | yes |
| `<stage>_link` stage, lift rapid | `link_stage = f"{stage}_link"`, `rapid=True` on every lift/traverse; asserted in `::test_a_wide_box_retracts_vertically_on_the_negative_branch` | yes |
| 422 / `STOCK_CFG_INVALID` | `server_support.models.StockCfg`, `server._preflight`, `stock_geometry.stock_shape_conflict` | yes |

No new dependencies. No placeholder/TODO code. `tests/fixtures/golden_*.json` untouched.

## 6. Empirical execution logs (verbatim)

### 6.1 Default tier — `scripts/safe-test.sh`

```
Ran 337 tests in 240.873s
OK (skipped=29)
safe-test: status=0 peak_rss_mb=456 wall_s=242 tier=default
```

Budget: `peak_rss_mb 456 ≤ 1536` ✓, `wall_s 242 ≤ 600` ✓. (Three earlier default-tier runs in the task loop reported `peak_rss_mb=452 wall_s=245`, `peak_rss_mb=457 wall_s=242` and `peak_rss_mb=452 wall_s=241`, all `OK`.)

### 6.2 Node lane — `scripts/safe-test.sh --node`

```
# tests 75
# pass 74
# fail 0
# skipped 1
safe-test: status=0 peak_rss_mb=245 wall_s=91 tier=default
```

The single skip is the `BENCH`-gated SDF performance benchmark. The lane runs `eslint .`, then `node --experimental-vm-modules --test` over `test_wax_sdf`, `test_wax_worker`, `test_cad_rig`, `test_xp_ui_lint`, `test_studio_modules` and the real-browser `test_browser_smoke`.

### 6.3 Heavy tier — reduced cap (the 9 GiB command was refused)

```
$ RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=8388608 SAFE_TEST_MIN_AVAIL_MB=9216 SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh
safe-test: available_mb=7206 threshold_mb=9216
safe-test: only 7206 MiB available (< 9216 MiB); refusing to run      # exit 75, not a failure
```

```
$ RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=6291456 SAFE_TEST_MIN_AVAIL_MB=6656 SAFE_TEST_BUDGET_MB=6144 scripts/safe-test.sh
safe-test: available_mb=7179 threshold_mb=6656
Ran 337 tests in 281.755s
OK (skipped=7)
safe-test: status=0 peak_rss_mb=511 wall_s=282 tier=heavy
```

The 7 skips are the environment-gated cases (`cadquery-ocp` extraction, the pending hardware calibration fixture, the full-target disabled-path equivalence); the heavy tier still includes `test_output_matches_the_golden_digest` for `base_head` and `TestHead2ToolpathBaseline::test_output_matches_the_golden_digest` for `head_2`, both of which pass, so those goldens are byte-identical.

### 6.4 Golden gate

```
$ git diff --stat tests/fixtures/golden_*.json
(empty)

$ for f in base_head head_2 short_stock; do
    a=$(git cat-file -p HEAD:tests/fixtures/golden_$f.json | sha256sum | cut -c1-16)
    b=$(sha256sum tests/fixtures/golden_$f.json | cut -c1-16)
    echo "$f HEAD=$a worktree=$b"; done
base_head HEAD=ca663ddf25065004 worktree=ca663ddf25065004
head_2 HEAD=74828e6b796039c7 worktree=74828e6b796039c7
short_stock HEAD=828474803bdbd466 worktree=828474803bdbd466
```

### 6.5 Real-browser audit (task 5.2) — Playwright Chromium, `--no-sandbox`

Screenshots produced from the real server (`uvicorn server:app`, `127.0.0.1:8765`):

| File | What it shows |
|---|---|
| `screenshot-sidebar-box.png` | `#stock-shape` = Box as the first stock row; `X_stock` 100, `Y_stock` 120, `H_stock` 120; the `R_stock` row absent; existing spacing preserved |
| `screenshot-status-bar.png` | 5 status cells, idle copy `Select a model and click SCULPT & SIMULATE`, `READY` |
| `screenshot-box-carved.png` | The wax is a rectangular block centred on the orbit axis (100 × 120 footprint); head_2 ghosts inside it |
| `screenshot-box-playing.png` | Playback carving the block (sim time 99.99 s, `PAUSED`, `0 worker runs`) |

DOM read-out (same run, verbatim):

```json
"cylinder": { "R": {"hidden": false, "display": "block"}, "X": {"hidden": true, "display": "none"},
              "Y": {"hidden": true, "display": "none"}, "H": {"hidden": false, "display": "block"},
              "statusText": "Select a model and click SCULPT & SIMULATE", "statusState": "READY",
              "sculptHint": "no toolpath yet", "selectHeight": 25 }
"box":      { "R": {"hidden": true, "display": "none"}, "X": {"hidden": false, "display": "block"},
              "Y": {"hidden": false, "display": "block"}, "H": {"hidden": false, "display": "block"} }
"narrow":   { "selectHeight": 40, "inputHeight": 40 }
```

Request body actually sent (verbatim, from the browser):

```json
{"sliders":{"nose":0.65,"brow":0,"cheeks":0,"jaw":0,"chin":0},"preset":"demo",
 "stock_cfg":{"shape":"box","X_stock_mm":100,"Y_stock_mm":120,"H_stock_mm":120},
 "mesh_path":"head_2.stl"}
```

Result: `205,801 frames · demo · 22113 ms backend`, transport enabled, and diagnostics
`SINGULARITY_HIGH_THETA_DOT`, `UNREACHABLE_UNDERCUT_AREA 21.43%`, `GOUGE 3.503`, `BLADE_BROADSIDE_FEED 3.73%` —
**no** `SOFT_LIMIT_EXCEEDED`, `SHANK_COLLISION`, `RAPID_COLLISION` or `STOCK_BOUNDS_EXCEEDED`.
Playback: `0 worker runs` collisions.

The scenario as written in `tests.md` (X 100, Y 120, **H 56**, head_2) was also run: the request is accepted
(202) and the run fails with `STOCK_BOUNDS_EXCEEDED: sculpted mesh z range [10.000, 87.611] mm exceeds stock
[0, 56.000] mm` — head_2 is 77.6 mm tall, so a 56 mm block cannot hold it. That is the deviation in §7.2.

A second, headless box run on a small icosphere target (temporary check, deleted) produced 97,001 frames with
zero error diagnostics and `r_s` ∈ [-50.60, 110.46] mm (inside `[-51, 135]`).

### 6.6 Targeted runs used during the task loop

```
$ scripts/safe-test.sh tests/test_stock_geometry.py tests/test_face_sculpt.py tests/test_server_api.py
Ran 63 tests in 3.880s
OK (skipped=1)
safe-test: status=0 peak_rss_mb=134 wall_s=5 tier=default

$ scripts/safe-test.sh tests/test_toolpath_pipeline.py
Ran 47 tests in 27.584s
OK (skipped=19)
safe-test: status=0 peak_rss_mb=234 wall_s=28 tier=default

$ scripts/safe-test.sh test_toolpath_pipeline.TestBoxStockRoughing
Ran 3 tests in 0.984s
OK
safe-test: status=0 peak_rss_mb=120 wall_s=1 tier=default
```

### 6.7 Spec validation

```
$ openspec validate stock-shape-box --strict
Change 'stock-shape-box' is valid
```

## 7. Deviations, blockers and owner items

### 7.1 `static/wax_sdf.js` edited (outside the Target Context Map) — deliberate, required by the spec

The `volumetric-wax-viewer` requirement says the stock is "selected by the payload's `config.stock.shape`".
The Three.js adapter (`static/wax_sdf.js`) posted `init` only in its constructor, so after a box generation the
viewport kept carving the start-up cylinder — the box wax could never appear. The adapter now has:

- `setStock(stock)` — re-seeds the worker when the payload's stock differs from the rendered one (shape + the
  dimensions that shape uses); it is called from `static/studio/simulation.js::loadSimulation` (in-map);
- `_clearChunkMeshes()` — a re-init replaces the stock, so the previous stock's chunk meshes are dropped (also
  reused by `dispose()`);
- a re-init's `ready` message does not overwrite the loaded run's `#sculpt-hint`.

`static/wax_sdf.js` is 215 lines (budget 700) and the browser smoke still passes. Nothing else outside the map
was touched. Reviewers who prefer this follow-up in `demo-head-preset` can revert this file and the
`view.wax.setStock` call without affecting any Python behaviour or the goldens.

### 7.2 `tests.md` manual scenario: head_2 does not fit a 56 mm block — **DEFERRED**

The manual scenario combines `Box (X 100, Y 120, H 56)` with head_2. head_2 spans z ∈ [10.000, 87.611] mm, so
containment correctly rejects it (`STOCK_BOUNDS_EXCEEDED`, axis `z`) before any toolpath exists. This is a
**spec/artifact inconsistency**, not a code defect: the face-up, plinth-topped head that fits a 56 mm block arrives
with `demo-head-preset` (`target_placement.place_target`, `z_floor`) and `fixed-wrist-3dof` (box default).
Consequently task 5.2 is marked `[~]`: the box-renders-and-carves half was verified (100 × 120 × 120 box, §6.5),
the 56 mm combination is deferred, and the physical block size/orientation stays **pending owner** (as the
handoff requires).

### 7.3 Mobile touch height is 40 px, not 44 px

Below 900 px the shipped `xp.css` rule `.xp-select, .xp-input { min-height: 40px }` sets every stock control to
40 px; the new selector and X/Y inputs measure exactly the same as the existing `R_stock`/`H_stock` rows (and the
same as every other field in the shell). `static/xp.css` is outside this change's Target Context Map, so raising
the field controls to 44 px is recorded as **pending owner** rather than changed here. (Buttons, including
`#machineDetailBtn`, keep their 44 px rule.)

### 7.4 Owner items carried forward

- **Physical wax block size and orientation** (research.md: 120 × 100 × 56, centred on the orbit axis) — unverified;
  the box in this change is configuration only and the committed default stays cylinder.
- The fixture walls (`Block_Fixture_PLA`) are still not collision-modelled.
- The ±170° orbit stop is still a labelled configuration fallback.

## 8. Quick re-verification (60-second audit)

```bash
scripts/safe-test.sh tests/test_stock_geometry.py tests/test_face_sculpt.py tests/test_server_api.py
scripts/safe-test.sh test_toolpath_pipeline.TestBoxStockRoughing
scripts/safe-test.sh tests/test_module_structure.py
git diff --stat tests/fixtures/golden_*.json        # must print nothing
openspec validate stock-shape-box --strict
```

Expected: the first three print `OK` with `status=0`; the golden gate prints nothing; validation prints
`Change 'stock-shape-box' is valid`. For the full gate, `scripts/safe-test.sh` (expect `OK`, `peak_rss_mb ≈ 456`,
`wall_s ≈ 242`) and `scripts/safe-test.sh --node` (expect `# pass 74`, `# fail 0`, `# skipped 1`).

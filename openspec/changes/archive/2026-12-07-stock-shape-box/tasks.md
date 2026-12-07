## 1. Test Scaffolding (TDD)

- [x] 1.1 Add `legacy_cylinder_config()` to `tests/_fixtures.py`; switch `tests/_phase_probe.py` `build_target("head_2")` and every default-dependent test (audit the 34 bare `load_config()` sites) to it; run the goldens to confirm they are unchanged
- [x] 1.2 Write failing tests in `tests/test_stock_geometry.py` for "Stock shape configuration" and "Shared stock geometry helpers", including the structure scan
- [x] 1.3 Write failing tests for "Shape-consistent stock overrides" (`tests/test_server_api.py`) and box containment (`tests/test_face_sculpt.py`)
- [x] 1.4 Write failing tests for "Retracts respect radial travel" and box roughing (`tests/test_toolpath_pipeline.py`)
- [x] 1.5 Write failing node tests for `boxSDF`, grid span, Python/JS parity, worker forwarding, and the UI selector

## 2. Python stock geometry

- [x] 2.1 Implement `stock_geometry.py`; add `stock.shape`, `X_stock_mm` and `Y_stock_mm` validation to `machine_config.py` (`machine_config.json` keeps `cylinder` and gets an explicit `"shape": "cylinder"`)
- [x] 2.2 Move `face_sculpt.stock_violations`, `tool_model.py` (L396 clearance), `toolpath/finishing.py`, `toolpath/links.py`, `toolpath/tilt_check.py` and `scripts/sweep_path.py` onto the helpers
- [x] 2.3 Roughing: start rings at the circumradius and add the azimuth wax filter, without changing the cylinder output
- [x] 2.4 Vertical retract fallback in links and roughing link-out when the joint `r` would leave `r_limits_mm`

## 3. API

- [x] 3.1 Extend `server_support/models.py` `StockCfg`; add the post-merge shape-consistency check in `server.py` (422, `STOCK_CFG_INVALID`, naming the key)

## 4. Viewer and UI

- [x] 4.1 Add `boxSDF` and shape dispatch (`stockSDF`) to `static/wax_sdf_core.js`, with the grid span per shape
- [x] 4.2 Forward the shape and dimensions in `static/wax_worker.js`, `scripts/sweep_path.mjs` and `scripts/audit_collisions.mjs`
- [x] 4.3 Add the stock shape selector and the X/Y rows to `static/index.html`; send per-shape `stock_cfg` from `static/studio/{context,simulation}.js` per design.md

## 5. Verification & Empirical Audit

- [x] 5.1 Run `scripts/safe-test.sh` (default tier, `peak_rss_mb ≤ 1536`, `wall_s ≤ 600`), `scripts/safe-test.sh --node`, and the heavy tier once; confirm all three goldens are unchanged
- [~] 5.2 Do the manual verification in tests.md (box wax renders and playback carves: verified with a real browser run on a 100 x 120 x 120 box; the written 100 x 120 x 56 + head_2 combination cannot pass because head_2 is 77.6 mm tall - see verification.md, deviation 2; the physical block size/orientation stays pending owner)
- [x] 5.3 Populate verification.md with the Requirement Adherence Matrix, resolved assumptions, the list of tests pinned to `legacy_cylinder_config()`, and verbatim execution logs

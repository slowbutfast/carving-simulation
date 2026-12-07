## MODIFIED Requirements

### Requirement: Facial sculpt controls, CAD rig controls, transport dock, and 5-cell fault/warning telemetry
The sidebar SHALL provide:
- facial sculpt `.xp-slider` controls (`nose`, `brow`, `cheeks`, `jaw`, `chin`)
- stock and preset inputs:
  - a **Stock shape** `.xp-select` (`Cylinder` / `Box`), defaulting to the configured `stock.shape`
  - `R_stock` (shown only for `Cylinder`), `X_stock` and `Y_stock` (shown only for `Box`), and `H_stock`
  - `demo` / `standard`
  - `Show Target Ghost`
  - `Machine Detail: Full / Tool Only`, defaulting to `Tool Only` below `900px`, with a `>= 44px` touch target
- `Unassigned Parts` and `Provenance` (`step_sha256`) readouts
- the green XP `#simulate-button` (`SCULPT & SIMULATE`)

The client SHALL send only the fields of the selected shape in `stock_cfg`, along with `shape`.

Anchored inside `.inset-well.viewport-well`, `.transport-dock` SHALL provide emoji-free playback controls (`Prev`, `Play`/`Pause`, `Next`, `Carve to End`), the timeline `#sim-scrubber`, `#sim-time`, and `#sim-speed` (`1x`, `5x`, `10x`, `20x`).

`footer.status-bar` SHALL display 5 inset `.status-cell` panes (`#status-text`, `#status-joints`, `#status-tip`, `#status-feed`, `#status-state`).
- Faults (`RAPID_COLLISION`, `SHANK_COLLISION`, `SOFT_LIMIT_EXCEEDED`, `STOCK_BOUNDS_EXCEEDED`) SHALL auto-pause playback and apply `.status-badge-collision` (`#e81123` background, `#ffffff` text).
- Warnings (`SINGULARITY_HIGH_THETA_DOT`, `UNREACHABLE_UNDERCUT_AREA`, `BLADE_BROADSIDE_FEED`, `GLB_LOAD_FAILED`) highlight amber (`#f59e0b`).

#### Scenario: Sculpt & Simulate drives CAD rig playback, scrubbing, and fault auto-pause
- **WHEN** the user clicks `SCULPT & SIMULATE`, presses `Play`, scrubs `#sim-scrubber`, toggles `Machine Detail`, or encounters a collision/limit diagnostic
- **THEN** `static/app.js` decodes the columnar `POST /api/sculpt-and-sim` payload, animates `CadCarverRig` and `VolumetricWaxGrid` via `THREE.Clock`, updates all 5 `.status-cell` panes without wrapping/overflow, and auto-pauses with `.status-badge-collision` on collision/limit errors

#### Scenario: Stock shape selector shows per-shape inputs and sends a consistent override
- **WHEN** the user selects `Box`, enters X 100, Y 120, H 56, and clicks `SCULPT & SIMULATE`
- **THEN** the `R_stock` row is hidden, the `X_stock`/`Y_stock` rows are visible, and the request's `stock_cfg` is `{shape: "box", X_stock_mm: 100, Y_stock_mm: 120, H_stock_mm: 56}` with no `R_stock_mm`

# stock-geometry Specification

## Purpose
Define shape-aware stock configuration, the single Python branching point for cylinder and box geometry, shape-consistent request overrides, and radial-travel-safe retracts shared by the generator and the viewer.
## Requirements
### Requirement: Stock shape configuration
`machine_config.json` `stock` SHALL accept `shape` ∈ {`"cylinder"`, `"box"`}, defaulting to `"cylinder"` when it is absent.
- `"cylinder"` SHALL require a positive `R_stock_mm`.
- `"box"` SHALL require positive `X_stock_mm` and `Y_stock_mm`.
- Both shapes SHALL require `H_stock_mm` and SHALL span z ∈ [0, `H_stock_mm`], centred on the orbit axis, with box faces normal to machine X and Y.

`machine_config.validate_config` SHALL reject a missing or non-positive required dimension, and an unknown shape, naming the key.

#### Scenario: Box config validates
- **WHEN** a config sets `stock = {shape: "box", X_stock_mm: 100, Y_stock_mm: 120, H_stock_mm: 56, …}`
- **THEN** `load_config` succeeds, and `stock_shape(cfg["stock"]) == "box"`

#### Scenario: Missing box dimension is rejected
- **WHEN** a config sets `shape: "box"` without `Y_stock_mm`
- **THEN** `validate_config` raises an error naming `Y_stock_mm`

### Requirement: Shared stock geometry helpers
`stock_geometry.py` SHALL be the only Python module that branches on stock shape. It SHALL provide:
- `stock_shape(stock)`
- `stock_radius_at(azimuth, stock)`: `R_stock` for a cylinder; `min(X/2/|cos a|, Y/2/|sin a|)` for a box, treating a zero denominator as infinite
- `stock_circumradius(stock)`
- `stock_contains_points(points, stock, allowance=0.0)`: true when a point lies inside the stock shrunk laterally by `allowance`, with z ∈ [0, H]
- `stock_signed_distance(points, stock)`: exact, inside-negative
- `stock_trimesh(stock)`

No other Python module SHALL read `R_stock_mm`, `X_stock_mm` or `Y_stock_mm` directly, except configuration validation and the request model.

#### Scenario: Box radius at cardinal and diagonal azimuths
- **WHEN** a 100 × 120 box is queried at azimuths 0°, 90°, 180° and atan2(60, 50)
- **THEN** `stock_radius_at` returns 50, 60, 50 and hypot(50, 60) within 1e-9, and `stock_circumradius` returns hypot(50, 60)

#### Scenario: Exact box distance
- **WHEN** `stock_signed_distance` is evaluated at a face centre, an edge, a corner, and a point 3 mm outside a corner along the diagonal
- **THEN** it returns 0, 0, 0 and 3 within 1e-9, and is negative strictly inside

#### Scenario: Single branching point
- **WHEN** the structure test scans `*.py` at the root, in `toolpath/` and in `server_support/`
- **THEN** only `stock_geometry.py`, `machine_config.py` and `server_support/models.py` reference `R_stock_mm`, `X_stock_mm` or `Y_stock_mm`

### Requirement: Shape-consistent stock overrides
`StockCfg` SHALL accept `shape`, `X_stock_mm` and `Y_stock_mm` (positive) alongside the existing fields. The effective shape SHALL be the override's `shape` if given, otherwise the configured one. A request SHALL get HTTP 422 naming the offending key when:
- the effective shape is `box` and `R_stock_mm` is given, or
- the effective shape is `cylinder` and `X_stock_mm` or `Y_stock_mm` is given, or
- the merged stock lacks a required dimension for its shape.

#### Scenario: Cylinder field on a box is rejected
- **WHEN** the configured shape is `box` and a request sends `stock_cfg: {R_stock_mm: 40}`
- **THEN** the response is HTTP 422 naming `R_stock_mm`

#### Scenario: Switching shape in a request
- **WHEN** the configured shape is `cylinder` and a request sends `stock_cfg: {shape: "box", X_stock_mm: 100, Y_stock_mm: 120}`
- **THEN** generation runs on the box stock

### Requirement: Retracts respect radial travel
Any link or rapid that the generator builds as a radial move to a clearance radius SHALL, when the resulting joint `r` would fall outside `r_limits_mm`, instead:
- lift vertically at the current (r, θ) to `z_s = H_stock + retract_clearance_mm`
- traverse at that height
- descend vertically at the destination

The lift SHALL be classified rapid with stage `<stage>_link`, and no emitted joint SHALL violate `r_limits_mm` because of a retract. When every radial retract is within limits (every committed cylinder config), the output SHALL be unchanged.

#### Scenario: Wide box retracts vertically on the negative branch
- **WHEN** a box with `X_stock_mm = 120` is roughed and a back-wedge pass on the −r branch ends
- **THEN** no joint has `r < r_limits_mm[0]`, and the link out is a vertical lift to `H_stock + retract_clearance_mm`

#### Scenario: Cylinder output unchanged
- **WHEN** the default and heavy tiers run with the committed cylinder configs
- **THEN** all three golden digests are unchanged

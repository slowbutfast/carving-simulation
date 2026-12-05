## ADDED Requirements

### Requirement: Trajectory opens with a tilt-check sweep
When `toolpath.tilt_check` is true (default), `generate_synthetic_carve_path` SHALL begin the joint path with a `tilt_check` stage:
- The **sweep pose** SHALL be the joint pose of wax `r_s = R_stock + retract_clearance_mm + radial_support_extent(0)`, θ = 0, `z_s = H_stock + retract_clearance_mm`, at φ = 0.
- The sweep SHALL hold that pose's `r`, θ and `h` constant and step φ through 0 → `phi_lo` → `phi_hi` → 0, in increments of at most `toolpath.tilt_check_step_deg` (default 5°), including both limit values exactly.
- Every sweep joint SHALL pass `validate_joints`, and every sweep move SHALL be non-rapid.
- At no sweep pose SHALL `tool_model.body_penetrates` or the heated region intersect the initial stock cylinder.
- The first roughing move SHALL follow the sweep's final φ = 0 pose.

When `toolpath.tilt_check` is false, the output SHALL equal the output without this stage.

#### Scenario: Sweep covers the full φ range at the start
- **WHEN** the short-stock fixture is generated with defaults
- **THEN** the first frames have stage `tilt_check`, their `r`, `theta` and `h` are constant within 1e-9, their `phi` reaches `phi_lo` and `phi_hi` (radians) within 1e-9, and the first and last `tilt_check` frames have φ = 0

#### Scenario: Sweep stays clear of the stock
- **WHEN** every `tilt_check` frame's tool pose is tested against the initial stock cylinder (radius `R_stock`, height `H_stock`)
- **THEN** no unheated body or heated-region sample lies inside the cylinder, and the tip `z_s` is never below `H_stock + retract_clearance_mm`

#### Scenario: Sweep can be disabled
- **WHEN** `toolpath.tilt_check` is false
- **THEN** no frame has stage `tilt_check`, and the first frame equals the roughing home pose

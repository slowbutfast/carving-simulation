## ADDED Requirements

### Requirement: Generation-time soft-limit diagnostics carry location context
When toolpath generation produces any `SOFT_LIMIT_EXCEEDED` diagnostic, the result SHALL, for each violating axis, carry one top-level `SOFT_LIMIT_EXCEEDED` diagnostic whose:
- `message` names the axis, the worst value, the violated bound, the stage and joint index range of the worst run, and the worst joint pose `(r mm, θ deg, h mm, φ deg)`
- `context` object contains:
  - `stage`
  - `joint_range` `[first, last]` of the worst run
  - `runs`, the number of violation runs for that axis
  - `worst`, which holds `joint_index`, `value`, `bound`, `overshoot`, `joints` (`r_mm`, `theta_deg`, `h_mm`, `phi_deg`) and `wax` (`r_s_mm`, `z_s_mm`)

`count` SHALL keep its existing meaning: the total number of violating joint validations.

#### Scenario: An h-limit violation names stage and pose
- **WHEN** a configuration whose `h_limits_mm` lower bound is raised above the lowest roughing level is generated
- **THEN** the result has a `SOFT_LIMIT_EXCEEDED` diagnostic with `axis: "h"`
- **AND** its `context.stage` is one of the generated stage names, `context.joint_range` is `[i, j]` with `i ≤ j`, `context.worst.overshoot > 0`, and `context.worst.joints.h_mm` lies below the configured lower bound
- **AND** its `message` contains the stage name and the substring `worst at`

#### Scenario: Context is absent on a successful generation
- **WHEN** a configuration produces no error diagnostics
- **THEN** no diagnostic in the result carries a `context` key

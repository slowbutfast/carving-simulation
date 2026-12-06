# carver-kinematics Specification

## Purpose
Define the right-handed turntable and wax coordinate frames, 4-DOF forward and inverse kinematics, soft-limit validation, timing model, relative tip-speed calculations, and singularity diagnostics for the thermal CNC wax carver.
## Requirements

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

### Requirement: Relative tip speed, timing model, and axis singularity detection
The system SHALL compute segment timestamps $t$ from configured feed rates (`feed_cut_mm_s`, `feed_rapid_mm_s`) and per-axis velocity limits (`v_max_r_mm_s`, `v_max_theta_rad_s`, `v_max_h_mm_s`) via $\Delta t = \max(\Delta s / \text{feed}, \max_i |\Delta q_i| / v_{\text{max}, i})$. Using unwrapped θ (`rad`), the system SHALL compute the relative tip speed in the wax frame, $v_{\text{tip}} = \sqrt{\dot{r}_s^2 + (r_s \dot{\theta}_s)^2 + \dot{z}_s^2}$.

It SHALL emit a `SINGULARITY_HIGH_THETA_DOT` warning whenever $|r_s| < r_{s,\min}$ (`r_s_min_mm`, default 2.0 mm) and $|\dot{\theta}_s| > \dot{\theta}_{\text{warn}}$ (`theta_dot_warn_rad_s`, default 3.0 rad/s), limiting segment speed to `v_max_theta_rad_s`. Because the orbit ring carries the column, arm and counterweight, `v_max_theta_rad_s` SHALL default to no more than 1.0 rad/s until measured.

It SHALL emit a `SLOW_FEED_NEAR_AXIS` warning when cutting segments (stages `roughing`, `finishing`) whose `v_tip < slow_feed_fraction · feed_cut_mm_s` (`slow_feed_fraction`, default 0.5) make up more than 1% of cutting path length. The warning SHALL report that percentage as `value`, plus the r_s range of those segments.

#### Scenario: Pure orbit rotation reports relative tip speed
- **WHEN** only θ changes at $r_s = 30$ mm
- **THEN** `v_tip` equals $|r_s \dot\theta_s|$ rather than zero

#### Scenario: Near-axis trajectory triggers singularity warning
- **WHEN** a trajectory segment passes inside $|r_s| < r_{s,\min}$ (including a crossing from $r_s > 0$ to $r_s < 0$) with required $|\dot{\theta}_s| > \dot{\theta}_{\text{warn}}$
- **THEN** the trajectory diagnostics include `SINGULARITY_HIGH_THETA_DOT` and segment timing respects `v_max_theta_rad_s`

#### Scenario: Slow feed near the axis is quantified
- **WHEN** finishing rings at r_s < 10 mm are timed with `v_max_theta_rad_s = 1.0` and `feed_cut_mm_s = 20`
- **THEN** `SLOW_FEED_NEAR_AXIS` is emitted, with `value` equal to the slow segments' share of cutting length (percent, within 1e-6) and an r_s range whose upper bound is ≤ 10

### Requirement: Fixed-wrist 3-DOF forward kinematics and coordinate datums
The system SHALL compute the tool reference point's signed cylindrical coordinates $(\theta_s, r_s, z_s)$ and the wax-frame vectors (`tip_xyz_wax`, `tool_axis_wax`) from joint coordinates $(r, \theta, h)$ in Python, with dimensions from `machine_geometry.json` merged under `machine_config.json`:
- **Frames & Orbit**: right-handed `+Z`-up machine frame (`mm`), origin on the orbit axis at the stock seat plane. The wax is static, θ (`rad`) is the orbit-ring angle with θ = 0 when the column lies on `+X`, and $\theta_s = \theta$.
- **Joints**: `r` (`mm`, signed) is the horizontal distance from the orbit axis to the tool axis along $+\hat{e}_r(\theta)$. `h` (`mm`) is the height of the former tilt pivot (now a fixed mount) above the seat plane.
- **Fixed wrist**: the tool axis is always $\hat{u} = -\hat{e}_z$, so $r_s = r - x$, $z_s = h - p - h_2$, `tool_axis_wax = (0, 0, −1)`, and `tip_xyz_wax` $= (r_s\cos\theta, r_s\sin\theta, z_s)$, with `p = pivot_to_tip_mm`, `x = arm_radial_offset_mm` and `h2 = arm_to_pivot_z_mm`.

`forward_kinematics` and `forward_kinematics_batch` SHALL take no φ argument. Trajectory frames SHALL carry `phi = 0.0` for payload compatibility.

#### Scenario: Forward kinematics algebra
- **WHEN** `forward_kinematics(r, theta, h, config)` is evaluated at `r = 30, θ = 0`, at `r = −20, θ = π/2`, and at an arbitrary `h`
- **THEN** $r_s = r - x$ and $z_s = h - p - h_2$ within 1e-9, `tip_xyz_wax` for `r = −20, θ = π/2` is `(0, −20 − x, z_s)` within 1e-9, and `tool_axis_wax` is `(0, 0, −1)`

#### Scenario: CAD reference pose reproduces the CAD tool reference point
- **WHEN** `forward_kinematics` is evaluated at `machine_geometry.json.cad_reference_pose` (whose φ is 0)
- **THEN** `tip_xyz_wax` equals the CAD-measured tool reference point `(0, 0, 91.0)` within 0.05 mm

### Requirement: Closed-form 3-DOF inverse kinematics and soft limits
The system SHALL solve `(r, θ, h)` from a wax tip pose `(r_s, θ_s, z_s)` in closed form: `r = r_s + x`, `θ = θ_s`, `h = z_s + p + h2`. When a target is reachable with either sign of `r` (θ or θ + π), the solver SHALL prefer the solution that keeps θ inside `theta_limits_deg` with the smaller |Δθ| from the previous pose.

Every joint SHALL be validated against `r_limits_mm` (signed), `h_limits_mm` and `theta_limits_deg`. These default to the CAD-derived travel, and configuration may only narrow them. An unknown CAD limit (`null`) SHALL require an explicit, provenance-labelled fallback. A violation SHALL be a `SOFT_LIMIT_EXCEEDED` error naming the axis and value, never clamped. A joint carrying a non-zero `phi` SHALL be rejected with `SOFT_LIMIT_EXCEEDED` on axis `phi`.

#### Scenario: Round trip
- **WHEN** IK solves a reachable target and FK evaluates the result
- **THEN** the target `(r_s, θ_s, z_s)` is reproduced within 1e-9 mm

#### Scenario: Out-of-bounds joint target rejected
- **WHEN** a tip pose requires `r`, `h` or `θ` outside the configured limits
- **THEN** a `SOFT_LIMIT_EXCEEDED` diagnostic names the axis and value

#### Scenario: Signed-r solution avoids a configured orbit stop
- **WHEN** `theta_limits_deg = [−170°, 170°]`, the previous θ is 160°, and the next target lies at azimuth −170°
- **THEN** the solver returns θ = 10° with `r < 0`

#### Scenario: Non-zero φ is rejected
- **WHEN** a joint `{r: 30, theta: 0, h: 100, phi: 0.1}` is validated
- **THEN** `SOFT_LIMIT_EXCEEDED` is reported with `axis: "phi"`

## ADDED Requirements

### Requirement: Fixed-wrist rig and transport controls driven by backend poses
The web viewer SHALL render the carver rig described by "CAD-derived carver rig with orbiting ring and static wax", driven only by Python-sampled joint poses and `tip_xyz_wax` / `tool_axis_wax`, with no kinematic trigonometry in JavaScript.
- The `tilt` link SHALL stay at its CAD reference rotation: frames carry `phi = 0`, and the rig SHALL NOT be given a non-zero φ.
- The viewer SHALL provide `Play/Pause`, `Scrub`, `1x–20x` speed, and `Carve to End`.
- It SHALL auto-pause on `RAPID_COLLISION`, `SHANK_COLLISION` or `SOFT_LIMIT_EXCEEDED`.

#### Scenario: Playback animates three joints with a fixed wrist
- **WHEN** the default `demo` job is played
- **THEN** the orbit ring (`+theta`), the Z-carriage (`h`) and the radial carriage (`r`) follow the backend poses, the tilt pivot's rotation stays at 0 on every frame, and the rig tip matches `tip_xyz_wax` within 0.1 mm at 20 sampled frames

#### Scenario: A face-up carve emits no shank or rapid collisions
- **WHEN** the node-lane browser smoke test captures the real default `demo` `/result` payload and carves it headlessly with the shared `carveRange` at grid 128 with `auditAll: true` (the same loop as `scripts/audit_collisions.mjs`)
- **THEN** it reports zero `SHANK_COLLISION` and zero `RAPID_COLLISION` runs, and otherwise the test fails naming the first run's frame, body and worst SDF

## REMOVED Requirements

### Requirement: Primitive 4-DOF kinematic rig and transport controls driven by backend poses
**Reason**: The wrist axis is removed, so the rig is 3-DOF.
**Migration**: Replaced by "Fixed-wrist rig and transport controls driven by backend poses". `CadCarverRig.update` keeps reading `frame.phi`, which is always 0.

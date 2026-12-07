## MODIFIED Requirements

### Requirement: CAD-derived carver rig with orbiting ring and static wax
The web viewer SHALL replace `PrimitiveCarverRig` with `CadCarverRig` (`static/cad_rig.js`). It loads `static/models/{static,orbit,z,radial,tilt,unassigned}.glb` into a nested link hierarchy `static ⊃ orbit ⊃ z ⊃ radial ⊃ tilt` inside the existing `-90°` X-rotated root group. Per frame it SHALL set only:
- the `orbit` rotation about machine Z by `+theta`
- the `z` translation by `h − cad_reference_pose.h`
- the `radial` translation along the orbit link's local `+X` by `r − cad_reference_pose.r`
- the `tilt` rotation about the pivot axis (from `machine_geometry.json`) by `phi`

These use `.position.set` / `.rotation.set` / pre-baked pivot offsets only, with no kinematic trigonometry in JS. The wax stock mesh SHALL be parented to `static` and SHALL NOT rotate. `unassigned` parts SHALL be parented to `static` at their CAD placement and rendered ghosted only while the ghost toggle is on; the toggle SHALL default to off, and an on-screen note listing their names SHALL remain visible and act as the toggle. `stock_placeholder` parts SHALL NOT be rendered. If any GLB fails to load, the viewer SHALL fall back to rendering only the tool (from `tool_model` constants) and the wax, and show a non-blocking error.

#### Scenario: Rig tip coincides with the backend reference point
- **WHEN** a trajectory is played and paused at 20 frames sampled across `demo`, including frames with φ ≠ 0 and r < 0
- **THEN** the world position of the cartridge's lowest-point marker in `CadCarverRig` matches the frame's `tip_xyz_wax` (mapped through the root group) within 0.1 mm

#### Scenario: Wax stays still while the ring orbits
- **WHEN** θ advances by 90° during playback
- **THEN** the wax mesh's world transform is unchanged and the orbit link's world rotation about Z has changed by 90°

#### Scenario: Unassigned ghosts are hidden by default
- **WHEN** the rig finishes loading with `unassigned_parts` non-empty and the user has not touched the ghost toggle
- **THEN** the unassigned group is not visible, the note listing `Cold_Tool_6mm_Shank` and `Dowel_3x37` is shown, and the note's `aria-pressed` is `true`

#### Scenario: Clicking the note shows and hides the ghosts
- **WHEN** the user clicks the unassigned-parts note once and then again
- **THEN** the unassigned group becomes visible with the ghost material after the first click and hidden again after the second, and `aria-pressed` toggles accordingly

#### Scenario: Switches move with their link
- **WHEN** the rig is posed with `h` and `theta` different from the CAD reference pose
- **THEN** the world position of each `Switch_SS-5GL` mesh differs from its CAD placement by exactly the translation of its link (`z` link for `:1` and `:2`, `orbit` link for `:3`), and none remains at the CAD placement

## ADDED Requirements

### Requirement: Floating wax islands are not rendered
The rendered wax mesh SHALL contain only solid material connected to the stock base. A solid voxel is one with SDF value `< 0`; connectivity SHALL be 6-neighbour; the base voxels are the solid voxels of the lowest stock layer (the stock seat plane). Any solid component not connected to a base voxel (an island) SHALL be omitted from the extracted surface. The cull SHALL be applied only to meshing: it SHALL NOT modify `WaxSDFCore.data`, snapshots, collision tests or carve results. If no base voxel is solid, no culling SHALL occur. The core SHALL expose the number of omitted islands and voxels for diagnostics, and the same mask SHALL apply to `meshAll` and `meshDirtyChunks`, including chunks whose own voxels did not change when a cut elsewhere severed them.

#### Scenario: Severed pocket disappears from the mesh
- **WHEN** a carve leaves a block of solid voxels completely surrounded by removed voxels and meshing runs
- **THEN** no triangle of the extracted mesh lies within that block, the island count reported is 1, and `core.data` still holds the original negative values for that block

#### Scenario: Attached material is untouched
- **WHEN** a carve removes material but every remaining solid voxel is connected to the base
- **THEN** the island count is 0 and the mesh equals the mesh produced with culling disabled

#### Scenario: Severing in one chunk updates a different chunk
- **WHEN** a carve in chunk A severs a pocket that lies entirely inside chunk B, and `meshDirtyChunks` is called
- **THEN** chunk B is returned with a mesh that no longer contains the pocket

#### Scenario: Scrub back restores the pocket
- **WHEN** playback is scrubbed back to a snapshot taken before the pocket was severed
- **THEN** after restore the pocket is connected, is meshed again, and the island count is 0

#### Scenario: Default demo carved to the end has no islands in the mesh
- **WHEN** the committed `head_2` demo response is carved over its whole path with `auditAll: true` and meshed
- **THEN** the mesh contains a single connected solid surface body, and the reported island count equals the number of solid components other than the base-connected one (9 for the current plan)

#### Scenario: No base voxel disables culling
- **WHEN** every voxel of the lowest stock layer has been removed
- **THEN** no voxel is culled and the full solid is meshed

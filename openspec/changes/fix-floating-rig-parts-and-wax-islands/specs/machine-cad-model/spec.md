## MODIFIED Requirements

### Requirement: Explicit CAD part-to-link role mapping with unassigned reporting
The extractor SHALL assign every CAD leaf occurrence to exactly one link via the committed `cad_part_roles.json`. The file holds ordered name-prefix rules mapping to `static | orbit | z | radial | tilt | stock_placeholder | unassigned`. Any occurrence that matches no rule SHALL be assigned `unassigned`. All `unassigned` and `stock_placeholder` occurrences SHALL be listed by name in `machine_geometry.json`. `Cold_Tool_6mm_Shank` SHALL be mapped to `unassigned`, and `Wax_Block_Cast_120x100x56` to `stock_placeholder`. Neither SHALL contribute to kinematic constants, collision bodies or wax subtraction.

A part that is physically mounted on a moving link (a limit switch, end stop or bumper) SHALL be assigned to the link it is mounted on, not to `static`. Where one name prefix covers instances mounted on different links, the rules SHALL pin each instance by its full occurrence name (for example `Switch_SS-5GL:1`) ahead of any generic rule, and `cad_part_roles.json` SHALL NOT contain a generic prefix rule for that name. `Switch_SS-5GL:1` and `Switch_SS-5GL:2` SHALL be assigned to `z` (mounted beside `Radial_Stop_M_PLA:1` and `:2`), and `Switch_SS-5GL:3` SHALL be assigned to `orbit` (mounted beside `Z_Bottom_Switch_Clamp_U_PLA:1`).

#### Scenario: Unknown and placeholder parts are reported, not dropped
- **WHEN** extraction completes
- **THEN** `machine_geometry.json.unassigned_parts` contains `Cold_Tool_6mm_Shank:1`, `stock_placeholder_parts` contains `Wax_Block_Cast_120x100x56:1`, and the sum of per-link occurrence counts equals the 295 leaf occurrences in the STEP

#### Scenario: New CAD part without a rule surfaces as unassigned
- **WHEN** a STEP revision adds an occurrence whose name matches no rule in `cad_part_roles.json`
- **THEN** that occurrence appears in `unassigned_parts` and the extractor's summary output names it

#### Scenario: Limit switches follow the link they are mounted on
- **WHEN** extraction completes on the committed STEP
- **THEN** `Switch_SS-5GL:1` and `Switch_SS-5GL:2` are in the `z` link, `Switch_SS-5GL:3` is in the `orbit` link, and no `Switch_SS-5GL` occurrence is in `static`

#### Scenario: Mounted parts sit with their mounting part
- **WHEN** the placed bounding box of each `Switch_*` and `*_Stop*` occurrence is compared with the placed bounding boxes of the parts it touches or overlaps
- **THEN** its link equals the link of the moving mounting part it overlaps, so that no such part is left behind when its mounting link moves

#### Scenario: A generic prefix rule cannot reassign a pinned instance
- **WHEN** `cad_part_roles.json` is loaded and `Switch_SS-5GL:2` is resolved
- **THEN** the first matching rule is the instance-level rule for `Switch_SS-5GL:2`, and no rule whose prefix is exactly `Switch_SS-5GL` exists

#### Scenario: Per-link counts still sum to the STEP total
- **WHEN** the regenerated `machine_geometry.json` is read
- **THEN** `link_counts` is static 95, orbit 116, z 56 (the switch moves plus the two `FST_SHCS_M2x12` mounting screws of `Switch_SS-5GL:3`, which the fastener-proximity rule follows to `orbit`), radial 17, tilt 8, unassigned 2, stock_placeholder 1, and the sum is 295

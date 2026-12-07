## ADDED Requirements

### Requirement: Vertical links live in `toolpath.links`
`toolpath/links.py` SHALL define the vertical link builder: `vertical_link(builder, start, end, *, z_safe, stage)` appends lift (rapid), traverse (rapid) and descend (non-rapid) moves through `PathBuilder`. Roughing and finishing SHALL build every transition with it. `toolpath.links` SHALL NOT import `toolpath.roughing` or `toolpath.finishing`, and SHALL contain no radial-retract or pitch logic.

#### Scenario: One link builder
- **WHEN** `toolpath/` is scanned
- **THEN** `entry_moves`, `exit_moves` and `_safe_radius` are not defined anywhere, and every `*_link` stage joint emitted by roughing and finishing comes from `vertical_link`

### Requirement: Toolpath facade exports the recorded inventory
The toolpath generator SHALL live in the `toolpath/` package. `toolpath_sim.py` SHALL contain only imports, `__all__` and a docstring, and SHALL re-export exactly the names listed in `tests/fixtures/facade_inventory.json`. The names removed with the wrist axis (`finishing_phi`, `cutter_location`, `tool_body_penetrates`, `section_polylines`, `section_contour`, `exit_moves`) SHALL be removed from both the facade and the inventory in the same change, and no importer in `server.py`, `scripts/` or `tests/` SHALL reference them.

#### Scenario: Inventory and facade agree
- **WHEN** the facade test runs
- **THEN** every inventory name resolves on `toolpath_sim`, the facade exports nothing outside the inventory, and none of the removed names appear in either

## REMOVED Requirements

### Requirement: Clearance link moves live in `toolpath.links`
**Reason**: Radial pitch-outside-stock links are deleted with the wrist axis.
**Migration**: Replaced by "Vertical links live in `toolpath.links`".

### Requirement: Toolpath package behind the toolpath_sim facade
**Reason**: Its "every name imported at the start of this change" clause refers to `decompose-monoliths` and can't hold once wrist-only names are deleted.
**Migration**: Replaced by "Toolpath facade exports the recorded inventory", which pins the facade to `tests/fixtures/facade_inventory.json`.

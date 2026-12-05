## ADDED Requirements

### Requirement: Stages emit joints through a path builder
`toolpath/roughing.py` and `toolpath/finishing.py` SHALL append generated joints only through `toolpath.path_builder.PathBuilder`, which appends the joint, its rapid flag and its stage together. Neither module SHALL call `.append` on a joint, rapid or stage list directly. `PathBuilder.as_lists()` SHALL return `(joints, rapid, stages)` with the same element types the pipeline consumes today. Every roughing emission SHALL take φ from a parameter, not a literal.

#### Scenario: No direct list appends remain
- **WHEN** `toolpath/roughing.py` and `toolpath/finishing.py` are parsed
- **THEN** no `Call` node appends to a name bound to the joints, rapid or stages lists outside `PathBuilder`

#### Scenario: Builder preserves list shape
- **WHEN** a `PathBuilder` receives `move(…, stage="roughing", rapid=False)` followed by `move_tip(…, stage="roughing_link", rapid=True)`
- **THEN** `as_lists()` returns two joints whose `r`, `theta`, `h` and `phi` equal `_joint` / `_tip_joint` for the same inputs, rapid flags `[False, True]` and stages `["roughing", "roughing_link"]`

### Requirement: Clearance link moves live in `toolpath.links`
`entry_moves`, `exit_moves`, `_safe_radius` and their private helpers SHALL be defined in `toolpath/links.py`, with ASTs identical to their pre-change definitions apart from qualified names. `toolpath.finishing` SHALL re-export them under the same names, and `toolpath_sim` SHALL keep exporting `exit_moves`. `toolpath.links` SHALL NOT import `toolpath.roughing` or `toolpath.finishing`.

#### Scenario: Moved helpers are move-only
- **WHEN** the verification script compares each moved definition with its pre-change version
- **THEN** every `ast.dump` pair is equal, or differs only in qualified names

#### Scenario: Import graph stays acyclic
- **WHEN** the acyclic-import test runs
- **THEN** it passes with `links` imported by `finishing` (and later `roughing`) and importing neither

### Requirement: Path-builder refactor is byte-identical
After this change, the toolpath output SHALL match the committed golden digests exactly: short-stock in the default tier, `base_head` and `head_2` in the heavy tier. The golden fixture files SHALL NOT be modified by this change.

#### Scenario: Goldens unchanged
- **WHEN** the default and heavy tiers run
- **THEN** all three canonical SHA-256 digests equal the committed values, and `git diff` shows no change under `tests/fixtures/golden_*.json`

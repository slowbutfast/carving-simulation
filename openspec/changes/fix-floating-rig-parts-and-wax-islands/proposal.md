## Why

In the default `head_2` demo, two grey limit switches hang in mid-air beside the radial rail and two purple translucent rods stay behind while the tilt head moves; carving the whole path also leaves small floating red wax islands. The switch problem is a data error (one prefix rule, `Switch_SS-5GL → static`, covers three instances that physically sit on the `z` and `orbit` links), the rods are `unassigned` ghosts that are only valid at the CAD reference pose, and the wax grid has no connected-component cleanup (research.md, Verified facts).

## What Changes

- Pin the three `Switch_SS-5GL` instances to their physical links in `cad_part_roles.json`: `:1` and `:2` to `z`, `:3` to `orbit`. Remove the generic `Switch_SS-5GL → static` rule so a re-exported STEP cannot silently fall back to `static`.
- Regenerate `static/models/{static,orbit,z}.glb` and `machine_geometry.json` (per-link counts move to static 95, z 56, orbit 116; sum stays 295). `scripts/extract_machine.py` itself does not change.
- Add a rig-consistency test: every `Switch_*` and `*_Stop*` part resolves to the same link as its nearest mounting part, so this class of error is caught at extraction time.
- Draw the unassigned ghost group (`Cold_Tool_6mm_Shank`, `Dowel_3x37`) hidden by default. The `Unassigned parts not simulated: …` note keeps its toggle role (`aria-pressed`), so the user can still show them. Their link stays `unassigned`; `Cold_Tool` remains excluded from collision and wax subtraction as the existing spec requires.
- Remove wax islands from the rendered stock: before meshing, find solid voxels connected (6-neighbour) to the base voxels and omit every other solid component from the mesh. The SDF data is not mutated, so scrubbing and re-carving are unaffected.
- No change to the carve-halts-at-first-collision behaviour, planner diagnostics, `Dowel_3x37` link assignment, or the physics/collision results.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `machine-cad-model`: the part-to-link mapping requirement gains an invariant that parts mounted on a moving link (limit switches, end stops) SHALL be assigned to the link they are mounted on, with the three `Switch_SS-5GL` instances pinned explicitly.
- `volumetric-wax-viewer`: adds a requirement that the rendered wax contains only material connected to the stock base (floating islands are not drawn), and that the unassigned ghost group is hidden until the user enables it.

## Impact

- **Data and generated artifacts:** `cad_part_roles.json`; regenerated `static/models/static.glb`, `orbit.glb`, `z.glb` and `machine_geometry.json` (needs a machine with OCP and the STEP, which this environment lacks).
- **Code:** `static/wax_sdf_core.js` (new island-detection step in meshing), `static/cad_rig.js` (`ghostsVisible` default), `static/studio/scene.js` (note state reflects the new default). No Python runtime change, no API change, no new dependencies.
- **Tests:** `tests/test_machine_cad.py` (link counts, switch links, placement invariant), `tests/test_cad_rig.mjs` (ghost default), `tests/test_wax_sdf.*`-style core tests for island culling, headless parity with `scripts/audit_collisions.mjs`.
- **Performance:** one flood fill over the 128³ grid (~2.1 M voxels) per mesh refresh. Must be bounded and measured (see design).
- **Risk:** occurrence numbering (`:1/:2/:3`) depends on the STEP export; mitigated by the placement-invariant test.

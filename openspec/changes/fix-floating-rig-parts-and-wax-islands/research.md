## Source material

### User report, 2026-12-07 (gregory.lazatin2006, session request)

> can you investigate these visual errors from the digital simulation, and propose how to fix them? the floating parts are the limit switches, and some purple, transluscent rods.

Pasted explanation #1 (origin unknown, appears to be generated from a screenshot; recorded verbatim because parts of it were later found wrong, see Superseded claims):

> 1. Floating Red Slivers (Disconnected Stock Remnants). The tiny, thin red fragments hovering in mid-air above the part are unremoved stock artifacts left behind by the simulation's material-removal math: Missed overlaps: When two adjacent toolpath passes (stepovers or stepdowns) do not overlap cleanly, or when a rapid retract cuts slightly off-grid, the simulator leaves behind microscopic columns or sheets of "uncut" material. No gravity engine: Because CNC simulators calculate Boolean subtraction (Stock minus Tool) rather than rigid-body physics, disconnected scraps do not fall away—they remain suspended at their original coordinates in space.
>
> 3. Floating Machine Parts (Unlinked Assembly Components). The grey block floating on the grid to the upper-left (which looks like a limit switch or sensor) and the detached grey cylinder on the right edge of the rotary table are kinematic hierarchy errors in the 3D machine model: Unparented meshes: ... those sub-components were imported into the scene without being parented to a moving axis (X, Y, Z, A, or C) or the static machine base. Origin offset: Because they lack a parent transform or have an incorrect local origin offset, they sit frozen at their raw CAD export coordinates while the rest of the machine assembly translates or rotates around them.

Pasted explanation #2 (same session, follow-up request "run a demo sculpt with the default demo face-up model, then investigate"):

> Because your simulator models the workpiece as a 3D grid of discrete voxels or vertical dexels, these floating remnants happen for three specific reasons visible in your workspace: Stepover Gaps Between Passes: ... single-cell "walls" or corners get skipped between adjacent passes and remain stranded in mid-air. Boundary Edge Misses: The outer ring of floating specks sits right along the original top perimeter of the stock box (Stock width X and Stock depth Y). ... No Connected-Component Culling: Real-world wax chips fall away once severed, and advanced CAM simulators run a "flood-fill" or connected-component check to delete any voxel clusters no longer attached to the base fixture. Your custom web-based simulator (127.0.0.1:8080) renders every uncut cell directly, leaving disconnected boundary cells suspended in space.

### Raised but not acted on

- **Why the carve halts at the first collision (frame 19,349 of 96,577, `SHANK_COLLISION: shaft`) and the viewer keeps playing the tool over uncut stock.** Observed and reported to the user as a separate issue. It is collision-policy / toolpath-planning scope, not a rendering fix. Not in this change.
- **`GOUGE` (4.2 mm) and `UNREACHABLE_UNDERCUT_AREA` (19.9 %) warnings for `head_2`.** Planner diagnostics, not rendering bugs.
- **Pasted claim of "dexels", "Boolean mesh subtraction", "X/Y/A/C axes".** Wrong vocabulary for this machine (see Superseded claims); no action beyond correcting the record.
- **Which link the `Dowel_3x37` pin belongs to.** Open question, deliberately not decided here (see Unverified assumptions). The dowel stays `unassigned` in this change.

## Glossary

| Term | Means | Does NOT mean |
| :--- | :--- | :--- |
| link | One node of the rig chain `static → orbit(θ) → z(h) → radial(r) → tilt(φ)`; a part's link decides which transform moves it | a mesh file, or a generic scene-graph parent |
| unassigned | Occurrence matching no rule in `cad_part_roles.json`, or explicitly mapped to `unassigned`; drawn as a ghost under `static` and excluded from collision and wax subtraction | "forgot to parent"; for `Cold_Tool_6mm_Shank` it is a spec-mandated choice |
| ghost (unassigned ghost) | The purple (`#a78bfa`, opacity 0.35) rendering of unassigned parts | the "Show Target Ghost" checkbox (`#showGhost`), which is the target-mesh overlay and unrelated |
| island | A connected component of solid voxels (`data < 0`, 6-neighbour) in the wax SDF that does not include the base seat voxels | a thin ridge still attached to the stock |
| solid voxel | A cell of `WaxSDFCore.data` with SDF value `< 0` (inside) | a dexel or a mesh vertex |
| base voxels | Solid voxels at the lowest stock layer (stock seat plane, z ≈ 0) | the machine's static base plate |
| fault / halt | `carveRange` stopping at the first collision when `auditAll` is false | an exception |
| occurrence name | STEP leaf name with export suffix, e.g. `Switch_SS-5GL:2` | a stable identifier across STEP re-exports |

## External research

| Source | What it establishes | Licence | Accessed |
| :--- | :--- | :--- | :--- |
| None consulted. The flood-fill / connected-component cull is a standard technique; no external code adopted. | n/a | n/a | 2026-12-07 |

## Candidate tech

| Option | Decision | Reason | Date |
| :--- | :--- | :--- | :--- |
| Instance-level prefix rules in `cad_part_roles.json` (`Switch_SS-5GL:1` etc.) | Adopted | `_prefix_link` is `startswith` on names that include `:N`, first match wins, so no code change in the extractor | 2026-12-07 |
| Hide ghost group by default (`ghostsVisible = false`) | Adopted | Spec forbids `Cold_Tool` from contributing to the simulation; a static ghost is only correct at the CAD reference pose | 2026-12-07 |
| Reparent ghosts under the tilt pivot group | Rejected | Makes a non-simulated spare tool look like part of the tool path | 2026-12-07 |
| Reassign `Cold_Tool` to `tilt` | Rejected | Contradicts `machine-cad-model` spec line "SHALL be mapped to `unassigned`" | 2026-12-07 |
| Mesh-time island filter (non-destructive) | Adopted (default) | Never mutates `WaxSDFCore.data`, so scrub / re-carve semantics are untouched | 2026-12-07 |
| Destructive in-grid cull (set unreached voxels positive) | Deferred | Consistent with forward-only carving but depends on how the worker handles backward seeks (unverified) | 2026-12-07 |
| `scipy.ndimage.label` or any dependency | Rejected | The grid lives in JS (`static/wax_sdf_core.js`); a 6-neighbour flood fill is ~30 lines | 2026-12-07 |

## Patterns adopted

- **Connected-component culling by flood fill from the fixture**, as described in the user's pasted explanation #2 and standard in CAM material-removal simulators. Lands in `static/wax_sdf_core.js` (`WaxSDFCore`), applied at meshing time. No source code adopted.
- **Instance-pinned role rules**: ordered prefix rules already in `cad_part_roles.json`; the change only adds more specific rules ahead of the generic one.

## Verified facts

| Claim | Value | How verified | Date | Volatility |
| :--- | :--- | :--- | :--- | :--- |
| `Switch_SS-5GL` is mapped to `static` by one prefix rule | rule in `cad_part_roles.json` | Read the file | 2026-12-07 | decays (edited by this change) |
| `Switch_SS-5GL:1` bbox | x −80.7..−66.9, y −38.7..−18.9, z 213.5..219.9 | Parsed accessor min/max from `static/models/static.glb` | 2026-12-07 | decays (STEP re-export) |
| `Switch_SS-5GL:2` bbox | x 150.9..164.7, y −71.1..−51.3, z 213.5..219.9 | same | 2026-12-07 | decays |
| `Switch_SS-5GL:3` bbox | x 251.0..257.4, y −9.9..9.9, z 19.7..33.5 | same | 2026-12-07 | decays |
| `Radial_Stop_M_PLA:1` (link `z`) bbox | x −81.5..−68.5, y −58.5..−16.8, z 213..246 | Parsed from `z.glb` | 2026-12-07 | decays |
| `Radial_Stop_M_PLA:2` (link `z`) bbox | x 152.5..165.5, y −73.2..−31.5, z 213..246 | Parsed from `z.glb` | 2026-12-07 | decays |
| `Z_Bottom_Switch_Clamp_U_PLA:1` (link `orbit`) bbox | x 257.4..289, y −41..41, z 6..30 | Parsed from `orbit.glb` | 2026-12-07 | decays |
| Switches `:1`/`:2` overlap the z-link radial stops in x and z; `:3` abuts the orbit-link Z-bottom clamp | overlap / adjacency | Compared the bbox values above | 2026-12-07 | decays |
| Other switches already correct | `Orbit_Limit_Switches` static (on static `Stop_Block_PLA`); `Z_Home_Switch` orbit | Parsed bboxes and rules | 2026-12-07 | decays |
| Per-link occurrence counts before the fix | static 100, orbit 113, z 54, radial 17, tilt 8, unassigned 2, stock_placeholder 1 (sum 295) | `link_counts` in `machine_geometry.json` | 2026-12-07 | decays |
| Rig chain and link transforms | `orbit.rotation.z=θ`, `z.position.z=h−h_ref`, `radial.position.x=r−r_ref`, tilt group rotates about pivot | Read `static/cad_rig.js` lines 157–161, 472–479 | 2026-12-07 | stable |
| `unassignedGroup` is parented to `links.static` and drawn with the ghost material | yes | Read `static/cad_rig.js` lines 91–98, 171–173 | 2026-12-07 | stable |
| Unassigned parts: `Cold_Tool_6mm_Shank:1` and `Dowel_3x37:1` | bboxes x −18..−12, z 178..287 and x 12.5..15.5, y −45..−8, z 149.5..152.5 | Parsed `unassigned.glb` | 2026-12-07 | decays |
| `Cold_Tool` unassigned is mandated by spec | `openspec/specs/machine-cad-model/spec.md:27` | Read the spec | 2026-12-07 | decays |
| Rendered symptom: both grey blocks and both purple rods keep screen position while the head/carriage move | yes | Headless Chromium (playwright-core, SwiftShader) at 3× DPR, default `head_2` target, frame 0 vs end of playback | 2026-12-07 | stable |
| `_prefix_link` uses `name.startswith(prefix)` in rule order; names include `:N` | yes | Read `scripts/extract_machine.py:280-284` | 2026-12-07 | stable |
| Wax stock is a 128³ SDF voxel grid (voxel ≈ 0.968 mm for R=40, H=120) meshed by marching cubes; inside is `data < 0` | yes | Read `static/wax_sdf_core.js` constructor and `_initialize`; headless run printed `voxel: 0.968` | 2026-12-07 | stable |
| Viewer-semantics carve (`auditAll:false`) of the default demo halts at frame 19,349 of 96,577; stock is 1 component, 0 islands | yes | `carveRange` headless on a saved `POST /api/sculpt-and-sim` response, flood-fill of `data<0` | 2026-12-07 | decays (planner changes) |
| Carving the entire path (`auditAll:true`) yields 1 main component (317,861 voxels) plus 9 islands of 1–8 voxels | yes | same script | 2026-12-07 | decays |
| Islands sit at r 28–36 mm, z 36–86 mm (none on the top perimeter), SDF values −4 to −12 | yes | same script, per-island sample voxel | 2026-12-07 | decays |
| No connected-component cleanup exists in the repo | yes | `grep` for component/island/flood terms in `static/wax_sdf_core.js`, `wax_sdf.js`, `app.js`, `studio/*.js` | 2026-12-07 | decays |
| Generation of the default demo takes ~10–15 s and the browser smoke test boots the real server on an ephemeral port | yes | Ran `TestClient` (9.8 s, 11.7 s) and a playwright script; read `tests/test_browser_smoke.mjs` | 2026-12-07 | stable |

## Unverified assumptions

- **Island cause.** Believed to be material between adjacent passes that is severed on all sides (a real severed chip), not a stepover bug. Not proven; checking means bisecting the island voxels against the frame ranges that carved their six neighbours (moderate cost). The fix does not depend on it.
- **Backward-seek behaviour of the wax worker.** Believed to re-carve from frame 0 on a backward scrub, which would make a destructive cull safe. Not checked; reading `static/wax_worker.js` and `static/studio/simulation.js` would settle it. The adopted design (mesh-time filter) avoids the dependency.
- **`Dowel_3x37` link.** Spans the radial-side servo body (y −44..−11) into the tilt-side `HW_Tilt` (y −14.5..7.7), x≈14 is off the servo-horn axis. Unknown what it physically pins; needs the user. Out of scope here.
- **The user's screenshot state.** The red slivers were seen in the user's own screenshot, which was not available to this investigation. The reproduction used the default demo; islands only appear there when the whole path is carved. Checking means a screenshot or saved response from the user.
- **Occurrence-number stability.** `:1`, `:2`, `:3` suffixes are assumed stable for the committed STEP; a re-export could renumber. Mitigated by a test that checks link versus bbox position.
- **Regeneration tooling.** `scripts/extract_machine.py` needs OCP, which is not installed in `.venv` on this machine. Regenerating GLBs and `machine_geometry.json` needs a machine with `requirements-cad.txt` installed and the STEP at `assets/Wax+Face+Carver+v2.stp`. Cost: environment setup.

## Superseded claims

| Believed | Why wrong | Replaced by |
| :--- | :--- | :--- |
| Floating machine parts are "unparented meshes" with no parent transform | Every part belongs to a link and renders; the three `Switch_SS-5GL` instances are parented to `static`, which is the wrong link for two-thirds of them | Wrong-link assignment via a single prefix rule |
| Floating purple rods are an unparented-mesh defect | They are the intentional `unassigned` ghost group, parented to `static` | Ghosts are only correct at the CAD reference pose; hide by default |
| Slivers come from missed stepover overlap or rapid retracts cutting off-grid | The carve is an SDF min/max update on a voxel grid; islands measured at r 28–36 mm, z 36–86 mm, 1–8 voxels, SDF deep negative | Severed pockets of material; cause not proven but location contradicts "boundary" and "retract" theories |
| Slivers lie along the original top perimeter of the stock | None of the 9 measured islands is near z = 120 | Mid-height, outer-radius ring |
| The workpiece is stored as dexels | 128³ float SDF grid | SDF voxels, marching cubes |
| Slivers appear in the default demo view | The default demo halts at frame 19,349 of 96,577, with one component and 0 islands | Islands appear only when the full path is carved (`auditAll`) or if a run does not fault |
| "No connected-component culling" | Correct | (confirmed; no change to this claim) |
| Wax mesher is marching cubes with a single `voxel()` read site | It is marching tetrahedra (`CORNERS`/`TETS`) and `voxel()` is read twice: corner values in `_meshChunkWithMap` and `_gradient` for normals (read `static/wax_sdf_core.js` ~723, ~849) | Two read sites, one `meshVoxel` helper (architecture Decision 3) |

## Links out

- `cad_part_roles.json`, `scripts/extract_machine.py`, `machine_geometry.json`, `static/models/*.glb`
- `static/cad_rig.js`, `static/wax_sdf_core.js`, `static/studio/scene.js`, `static/studio/shell.js`
- `openspec/specs/machine-cad-model/spec.md`, `openspec/specs/volumetric-wax-viewer/spec.md`
- `tests/test_machine_cad.py`, `tests/test_machine_cad_extract.py`, `tests/test_cad_rig.mjs`, `tests/test_browser_smoke.mjs`
- Scratch reproduction (not committed): `/tmp/claude-1001/-home-node-global-sandbox-projects-carving-simulation/6eb0f139-2afe-4701-b886-bd785dffc422/scratchpad/` (`shoot2.mjs`, `islands.mjs`, `run_demo.py`, screenshots)

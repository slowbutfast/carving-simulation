## Source material

**2026-12-01, owner:**

> "the sautering iron/rod is connected and can rotate. can you propose we can add/rig that rotation to generated toolpaths? currently i'm not seeing it rotate, but that could also be because of how far we get into the toolpath that's generated before it hits an error."

**2026-12-01, owner, choosing a direction:** "Tilted roughing + sweep (Recommended)". The option read: "Add a tilt-sweep check move first so we can confirm the rig and limits right away. Then add a tilted undercut roughing pass after the vertical roughing, so phi actually moves during roughing under the nose, brow and chin."

This is change 3 of 4. It comes after `verbose-generation-errors` and `toolpath-path-builder`, and before `tilted-undercut-roughing`.

### Raised but not acted on

- **Driving the physical servo** (G-code or a serial protocol). Controller output is deferred (`HANDOFF.md` §2.1). The sweep is a sim motion that *also* serves as a safe pattern for the physical check, once a controller exists.
- **Scrubber stage markers or "jump to finishing"**: the "Visibility only" option, which the owner didn't pick.

## Glossary

| Term | Means | Does NOT mean |
| :--- | :--- | :--- |
| Rotation / tilt / φ | The wrist pitch joint `phi`: rotation of the Servo_Horn, Tip_Holder and T12 cartridge (`tilt` link) about the tangential pivot axis. +φ tilts the tip inward (−r). | Rotation of the iron about its own long axis (that DOF doesn't exist), or the θ orbit. |
| Tilt-check sweep | A short motion at the start of the path: joints `r` and `h` fixed at a pose outside and above the stock, with φ stepped 0 → `phi_lo` → `phi_hi` → 0. | A cutting move, or a calibration that changes config. |
| `tilt_check` | The stage name of those moves. | `roughing_link`. |
| Sweep pose | `r_s = R_stock + retract_clearance + radial_support_extent(0)`, θ = 0, `z_s = H_stock + retract_clearance` at φ = 0, converted to joints once and then held. | A wax-frame pose held fixed (the *tip* moves during the sweep). |

## External research

None.

## Candidate tech

| Option | Decision | Reason | Date |
| :--- | :--- | :--- | :--- |
| Hold the joints `r, h` and vary φ | Adopted | Matches what the physical servo does alone. With h fixed, `z_tip = h − p·cosφ − h2` only rises with \|φ\|, so the tool stays above the stock top. | 2026-12-02 |
| Hold the wax tip and vary φ (compensating r and h) | Rejected | It moves three axes at once and sweeps the pivot through a large arc. Not a clean servo check. | 2026-12-02 |
| A separate "tilt test" preset | Rejected | The owner wants to see tilt in normal runs. A config flag on by default is simpler. | 2026-12-02 |

## Patterns adopted

- Emission through `PathBuilder` (change 2).
- Resampling by maximum heated-region displacement, unchanged: a φ-only move is resampled correctly because the heated region moves.

## Verified facts

| Claim | Value | How verified | Date | Volatility |
| :--- | :--- | :--- | :--- | :--- |
| The rig already rotates the tilt link from `frame.phi` (radians) | `static/cad_rig.js:479` `tiltPivot.rotation.set(0, tiltSign*phi, 0)` | Read the code | 2026-12-01 | stable |
| φ is in the payload | The `phi` float32 column | `server_support/encoding.py:33` | 2026-12-01 | stable |
| Roughing is φ = 0 throughout and occupies frames 0 to about 66k of 96,141 (demo) | Roughing broadside events span 627–33,253; finishing events start at 66,948 | `logs/last_collision_report.json` event `frame_range`s by stage | 2026-12-01 | decays |
| Sweep-pose joints | `p = 60`, `x = 0`, `h2 = 0`, reach(0) = 2.5 → `r = 48.5`, `h = 186.0` | `.venv/bin/python` with `machine_config.load_config()` and `tool_model.radial_support_extent` | 2026-12-02 | decays (config) |
| Tip pose over the sweep | φ = −60: (r_s 100.5, z 156); 0: (48.5, 126); +30: (18.5, 134); +60: (−3.5, 156); +75: (−9.5, 170.5). Never below z = 126 = H_stock + 6 | Same script | 2026-12-02 | decays (config) |
| Sweep joints are within limits | r = 48.5 ∈ [−51, 135], h = 186 ∈ [71.0091, 231], φ ∈ [−60, 75] | Same script, against `limits` | 2026-12-02 | decays (config) |
| Sweep duration | 270° of φ travel at `v_max.phi_deg_s = 120` → ≈ 2.25 s plus a ramp | Arithmetic from `machine_config.json` | 2026-12-02 | decays |

## Unverified assumptions

- **`cad_rig.js` `tiltSign = 1` matches the physical servo's direction.** The sweep exists to check this; it costs one physical observation.
- **The worker's SDF check sees no `RAPID_COLLISION` or `SHANK_COLLISION` during the sweep.** The geometry says the tool stays above the stock, but the tilt-head hull dimensions in `machine_geometry.json` haven't been checked against this pose. A browser smoke run confirms it.

## Superseded claims

None.

## Links out

- `openspec/specs/face-sculpt-sim/spec.md`: trajectory requirement
- `openspec/specs/volumetric-wax-viewer/spec.md`: CAD rig and collision diagnostics
- `openspec/changes/toolpath-path-builder/`

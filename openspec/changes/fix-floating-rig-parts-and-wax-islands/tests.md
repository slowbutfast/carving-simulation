## Automated Tests

All runs go through `scripts/safe-test.sh` (project policy in `AGENTS.md`); no raw `unittest` or backgrounded runs.

- `scripts/safe-test.sh tests/test_machine_cad.py`: committed `machine_geometry.json` has `Switch_SS-5GL:1/:2` in `z`, `:3` in `orbit`, none in `static`; `link_counts` equals static 95 / orbit 116 / z 56 / radial 17 / tilt 8 / unassigned 2 / stock_placeholder 1 and still sums to 295; `Cold_Tool_6mm_Shank:1` remains unassigned.
- `scripts/safe-test.sh tests/test_machine_cad_extract.py`: `cad_part_roles.json` has no rule with prefix exactly `Switch_SS-5GL`; `Switch_SS-5GL:N` resolves to its pinned rule first (via `_prefix_link` / `assign_roles`, no OCP); an un-pinned `Switch_SS-5GL:4` falls to `unassigned` and is reported by name; placement-invariant test: for every `Switch_*` / `*_Stop*` occurrence, the link equals the link of the moving part its bbox overlaps (uses committed placed bboxes, not OCP).
- `scripts/safe-test.sh --node` (includes `tests/test_cad_rig.mjs`): `CadCarverRig.ghostsVisible` is `false` after load and `unassignedGroup.visible` is `false`; `setGhostVisible(true)` shows it with the ghost material; the note's `aria-pressed` follows; with θ and h off the CAD pose, each `Switch_SS-5GL` mesh's world position is shifted by exactly its link's translation (`z` for `:1`/`:2`, `orbit` for `:3`).
- `scripts/safe-test.sh --node` (new core test file, e.g. `tests/test_wax_islands.mjs`, wired into the node lane):
  - a hand-built SDF with a fully enclosed pocket reports 1 island and the mesh has no triangle inside the pocket, while `core.data` is bit-identical to before meshing;
  - attached-only carve ⇒ 0 islands and mesh identical to culling disabled;
  - cross-chunk case: a cut in chunk A severs a pocket inside chunk B; `meshDirtyChunks` returns B without the pocket;
  - `snapshot` → sever → `restore`: pocket is attached and meshed again, island count 0;
  - no solid base voxel ⇒ nothing culled;
  - culled mesh equals the mesh of an SDF in which the island is explicitly positive (normals included);
  - `meshAll` and incremental `meshDirtyChunks` produce the same culled surface;
  - performance: `refreshConnectivity()` on a 128³ grid with the demo-carved state completes within the 60 ms budget (assert generously, report the measured value) and `peak_rss_mb` stays inside the node lane budget.
- Golden / headless parity: `tests/test_golden.py` and the existing golden fixtures must be unchanged (no planner or Python change); `node scripts/audit_collisions.mjs <head_2 response>` output (runs, frames) is unchanged, with the island report an additive field.
- `scripts/safe-test.sh` (default tier, once before the PR): must pass with `peak_rss_mb <= 1536` and `wall_s <= 600`.
- `RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=8388608 SAFE_TEST_MIN_AVAIL_MB=9216 SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh` (once, during verification): full-scale generation on the real targets is unchanged.
- Browser smoke (`scripts/safe-test.sh --node`, `tests/test_browser_smoke.mjs`): default `head_2` generates and loads with no page errors; the unassigned group is hidden on load.

## Manual Verification

- **Floating switches**:
  - **WHEN** the default `head_2` demo is generated, then played and scrubbed so that `h` and `θ` change
  - **THEN** both grey blocks beside the radial rail travel with the carriage and the third switch turns with the orbit ring; none stays at its start position (compare a frame-0 and an end-of-playback screenshot at 3× scale, as in the investigation)
- **Purple ghosts**:
  - **WHEN** the page loads
  - **THEN** no purple translucent rod is visible, and the note reads "2 Unassigned parts not simulated: Cold_Tool_6mm_Shank, Dowel_3x37"
  - **WHEN** the note is clicked
  - **THEN** both rods appear at their CAD pose in purple at 0.35 opacity; clicking again hides them
- **Floating wax specks**:
  - **WHEN** the committed `head_2` response is carved over its whole path (headless `auditAll`, then mesh), and the same state is viewed in the browser if the full path can be reached
  - **THEN** no free-floating red fragments are visible, and the headless island report lists the 9 islands from the investigation as omitted
- **Scrub behaviour**:
  - **WHEN** the scrubber is dragged backwards and forwards across the frame where an island is severed
  - **THEN** the pocket reappears when scrubbing back before the cut, and disappears again after it, with no stale chunk left behind
- **Collision halt (unchanged)**:
  - **WHEN** the default demo is run to the end
  - **THEN** it still halts carving at the `SHANK_COLLISION` (frame 19,349) and shows `SHANK_COLLISION: shaft`

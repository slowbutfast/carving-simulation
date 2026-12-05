## Source material

**2026-12-02, owner, rejecting the first plan:**

> "would refactoring the toolpath generation be useful here, and have we already done that? just update the plan"

**2026-12-02, owner:** "can you propose an openspec change structure (i.e. how many openspec changes, and in what order)". Then: "ff all 4 changes".

This is change 2 of 4. It comes after `verbose-generation-errors` and before `tilt-check-sweep` and `tilted-undercut-roughing`.

### Raised but not acted on

- **A full toolpath redesign** (for example a declarative move-graph or a G-code IR). Not needed: `decompose-monoliths` already gave the package a sound layout. The friction is local to how stages emit joints. Real G-code output stays deferred, as `HANDOFF.md` §2.1 says.
- **Changing roughing or finishing behavior.** That is explicitly forbidden in this change: goldens must not move.

## Glossary

| Term | Means | Does NOT mean |
| :--- | :--- | :--- |
| Path builder | `toolpath.path_builder.PathBuilder`: one object that owns the parallel `joints`, `rapid` and `stages` lists for a stage, and appends to all three at once. | A new trajectory format. `as_lists()` returns exactly today's three lists. |
| Move | One appended joint, with its rapid flag and stage. | A resampled frame. |
| Ring runs | The roughing serpentine at one Z level and radius: contiguous active θ indices on one branch sign, with the link-out / side-change / link-in moves between runs. | A finishing slice. |
| Links module | `toolpath.links`: the clearance moves (`entry_moves`, `exit_moves`) and their helpers, moved out of `finishing.py`. | `toolpath.joints` (the IK translation helpers). |
| Byte-identical | The canonical golden SHA-256 (`tests/_golden.py`) is unchanged. | "Visually the same". |
| Move-only | The definition-level AST is identical apart from qualified names (the `module-structure` rule). This change is **not** move-only: roughing's body is restructured. Only `links.py` is move-only. | Byte-identical output, which is a separate gate that applies to everything. |

## External research

None. Internal refactor.

## Candidate tech

| Option | Decision | Reason | Date |
| :--- | :--- | :--- | :--- |
| `PathBuilder` class wrapping `_joint`/`_tip_joint` | Adopted | Removes about 11 hand-written triple-append blocks in roughing and 4 in finishing, and gives tilted roughing (change 4) one emission API. | 2026-12-02 |
| Dataclass `Move` list replacing the three lists end to end | Rejected | It would ripple into `resample`, `gouges` and `pipeline`, and risk the goldens. `as_lists()` gives the same benefit at the boundary. | 2026-12-02 |
| Leave `entry_moves`/`exit_moves` in `finishing.py` and import them from roughing | Rejected | Roughing importing finishing inverts the stage order in the import graph, and `module-structure` checks that the graph stays acyclic and readable. | 2026-12-02 |

## Patterns adopted

- The facade re-export pattern from `decompose-monoliths`: `finishing` re-exports the moved names, and `toolpath_sim` keeps `exit_moves`.
- The AST move-only check from `decompose-monoliths` verification, applied to the functions moved into `links.py`.

## Verified facts

| Claim | Value | How verified | Date | Volatility |
| :--- | :--- | :--- | :--- | :--- |
| The structural split is already done | `decompose-monoliths` (PR #10) created `toolpath/` with 12 modules behind the `toolpath_sim` facade | `openspec/changes/archive/2026-12-01-decompose-monoliths/proposal.md`, `git log` (27294a5) | 2026-12-02 | stable |
| Roughing hard-codes φ = 0 at every emission | 11 `_joint(...)` calls in `toolpath/roughing.py`, all with `0.0` for phi | `grep -c "_joint(" toolpath/roughing.py` → 11, and read the code | 2026-12-02 | stable |
| The stages append to three parallel lists by hand | `joints.append` / `rapid.append` / `stages.append` triples in `roughing.py` and `finishing.py:320-329, 497-523` | grep | 2026-12-02 | stable |
| Only `exit_moves` from the link helpers is used outside `finishing.py` | `toolpath_sim.py:60` imports `exit_moves`; nothing else outside finishing references the link helpers | `grep -rn` over `*.py` | 2026-12-02 | stable |
| The goldens guard output byte-for-byte | short-stock in the default tier; base_head and head_2 in the heavy tier | the `toolpath-performance` spec and `tests/fixtures/golden_*.json` | 2026-12-02 | stable |
| Size budget | ≤ 700 lines per source module; `roughing.py` is 287 and `finishing.py` 527 | `wc -l` | 2026-12-02 | decays |

## Unverified assumptions

- **The builder's per-move function call adds negligible runtime.** There are about 10⁴ moves before resampling, so it should be well under 1% of generation time. Checking costs one `scripts/compare_metrics.py` run.
- **No test patches `finishing._safe_radius` or its siblings by name.** The grep found none; the AST-based facade test will catch any that exist.

## Superseded claims

None.

## Links out

- `openspec/specs/module-structure/spec.md`
- `openspec/specs/toolpath-performance/spec.md`: Requirement "Optimised generation is byte-identical to the golden digest"
- `openspec/changes/verbose-generation-errors/` (prerequisite)

# module-structure Specification

## Purpose
Define the concern-separated module layout for the carving simulator: the `toolpath` package behind the `toolpath_sim` facade, the `static/studio` client modules behind the `static/app.js` entry, and the `kinematics` and `server` helper modules, with a move-only guarantee, a size budget, acyclic import graphs and a test-patching rule that keep the structure reviewable.

## Requirements

### Requirement: Toolpath package behind the toolpath_sim facade
The toolpath generator SHALL live in a `toolpath/` package of single-concern modules.
`toolpath_sim.py` SHALL contain no function or class definitions of its own, and SHALL
re-export, under the same names, every name that `server.py`, `scripts/`, `tests/` and the
`tests/_*.py` tools import from it at the start of this change, including the private
helpers tests use. Spec statements that place behaviour "in" or "inside" `toolpath_sim.py`
SHALL be read as applying to the `toolpath_sim` public API and the `toolpath` package that
implements it.

#### Scenario: Existing importers are untouched
- **WHEN** the change is complete
- **THEN** `server.py`, `scripts/sweep_path.py` and `tests/_reference.py`, `_profile_probe.py`, `_probe_shim.py` and `_phase_probe.py` import `toolpath_sim` exactly as before, and every name they use resolves

#### Scenario: The facade defines nothing
- **WHEN** `toolpath_sim.py` is parsed
- **THEN** it contains only imports, `__all__` and a module docstring

### Requirement: Studio client split into ES modules behind the app.js entry
`static/app.js` SHALL remain the single `<script type="module">` entry (`/app.js`).
Application code SHALL live in `static/studio/*.js` modules loaded through native
`import`, with shared mutable state exported from `static/studio/context.js`. Spec
statements about `static/app.js` SHALL apply to the studio client as a whole (`static/app.js`
plus `static/studio/*.js`), and every file-scoped guard in the UI tests SHALL cover all of
those files: the emoji guard, the zero-`Math.sin`/`Math.cos` guard and the `+Y`-up guard.

#### Scenario: Guards cover the new modules
- **WHEN** a `static/studio/*.js` module contains an emoji or `Math.sin`
- **THEN** `tests/test_xp_ui_lint.mjs` fails, naming that module

#### Scenario: The studio still loads end to end
- **WHEN** the browser smoke test from `ui-client-hardening` runs on the split client
- **THEN** it passes unchanged, with zero `pageerror` and zero `console.error`

### Requirement: Kinematics and server keep their public modules
`kinematics.py` SHALL keep exporting every name it exports today. Config loading and
validation SHALL be defined in `machine_config.py`, and `Diagnostic` and
`DiagnosticCollector` in `diagnostics.py`, re-exported by `kinematics`. `server.py` SHALL
keep `app`, every endpoint, `_GEN_SEMAPHORE`, the job store and the job worker. Only pure
helpers (request models, payload encoding, collision-log writing) MAY move to
`server_support/`.

#### Scenario: Spec-pinned server state stays in server.py
- **WHEN** `server.py` is inspected after the change
- **THEN** it defines `_GEN_SEMAPHORE`, the job store and every `@app` endpoint

### Requirement: The decomposition is move-only
Every function and class moved by this change SHALL have an AST identical to its
pre-change definition, ignoring only import statements and module-qualified name edits.
That excludes docstrings that changed only by a module path. Toolpath output SHALL stay
byte-identical to the committed golden digests (short-stock in the default tier;
`base_head` and `head_2` in the heavy tier).

#### Scenario: Mechanical proof of move-only
- **WHEN** the verification script compares each pre-change definition with its new home by name
- **THEN** every pair's `ast.dump` is equal, or the difference is listed and limited to qualified names

#### Scenario: Goldens unchanged
- **WHEN** the default and heavy tiers run after each phase
- **THEN** all three golden digests match

### Requirement: Size budget
A test SHALL fail when a source module exceeds **700** lines or a test file exceeds
**900** lines. Source modules are `*.py` at the root and in `toolpath/` and
`server_support/`, plus `static/**/*.js`. Test files are `tests/test_*.py` and
`tests/*.mjs`. Exemptions SHALL be listed in the test with a reason, initially
`static/wax_sdf_core.js` (a cohesive, parity-pinned SDF kernel). Fixture JSON, `openspec/`
and `node_modules/` are excluded.

#### Scenario: A regrown file fails
- **WHEN** any non-exempt module grows past its budget
- **THEN** the size-budget test fails, naming the file and its line count

### Requirement: Acyclic module graphs
Each `toolpath` module SHALL import cleanly on its own in a fresh interpreter, in any
order. The `static/studio/*.js` import graph (relative imports) SHALL be acyclic. Upward
dependencies SHALL go through callbacks registered by the entry module.

#### Scenario: A cycle is rejected
- **WHEN** two studio modules import each other
- **THEN** `tests/test_studio_modules.mjs` fails, naming the cycle

### Requirement: Tests patch defining modules
Tests SHALL patch tunables (for example `GOUGE_CHUNK_POSES`, `RESAMPLE_CHUNK_SEGMENTS`) on
the module that defines them, never on a facade such as `toolpath_sim` or `kinematics`.
Facade functions that callers look up through the facade at call time (for example
`toolpath_sim.generate_synthetic_carve_path`) MAY still be patched on the facade. A
structure test SHALL reject, wherever the source line breaks fall,
`patch.object(toolpath_sim, "<UPPER_CASE>")` / `patch.object(kinematics, "<UPPER_CASE>")`
and `patch("toolpath_sim.<UPPER_CASE>")` / `patch("kinematics.<UPPER_CASE>")` in `tests/`.

#### Scenario: A facade tunable patch is rejected
- **WHEN** a test contains `patch.object(toolpath_sim, "GOUGE_CHUNK_POSES", 7)`, even when
  the call is written across several lines
- **THEN** `tests/test_module_structure.py` fails, naming the file and line

#### Scenario: A facade function patch is allowed
- **WHEN** a test patches `toolpath_sim.generate_synthetic_carve_path` because the server
  looks the function up on the facade at call time
- **THEN** the structure test does not report it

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

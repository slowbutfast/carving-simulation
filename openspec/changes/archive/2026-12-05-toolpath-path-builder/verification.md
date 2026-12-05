## Executive Summary & Environment

- **Status**: All default-tier, node, structural and heavy-tier golden checks pass.
  All three golden fixtures are untouched and the short-stock `demo` digest is
  bit-identical before and after. The subagent could not start the mandated 8 GiB /
  9216 MiB heavy command (`safe-test.sh` exits 75 on the shared container's memory
  floor); the orchestrator then ran the equivalent heavy tier with the compliant
  reduced cap (`SAFE_TEST_AS_KB=6291456`, floor `6656` MiB) and `base_head` + `head_2`
  both matched their committed digests (`tier=heavy peak_rss_mb=427 wall_s=85`).
- **Date**: 2026-12-03
- **Environment**: Linux 5.15.0-1081-oracle aarch64 · Python 3.11.2
  (`.venv/bin/python`) · NumPy 2.4.6 · trimesh 5.2.1 · Node v22.23.2 / npm 10.9.8 ·
  runner `scripts/safe-test.sh` (default tier unless stated).

## Requirement Adherence Audit Matrix

| Capability | Requirement & Scenario | Verification Method / Test File | Status |
| :--- | :--- | :--- | :--- |
| `module-structure` | `### Requirement: Stages emit joints through a path builder` — `#### Scenario: No direct list appends remain` | `tests/test_path_builder.py::StageEmissionTest::test_roughing_has_no_direct_list_appends`, `::test_finishing_has_no_direct_list_appends`; the checker's negative case `::test_the_check_rejects_a_direct_append` | **PASS** |
| `module-structure` | `### Requirement: Stages emit joints through a path builder` — `#### Scenario: Builder preserves list shape` | `tests/test_path_builder.py::PathBuilderTest::test_move_matches_the_joint_helper`, `::test_move_tip_matches_the_tip_helper`, `::test_lists_stay_in_lockstep_and_keep_their_element_types` | **PASS** |
| `module-structure` | `### Requirement: Stages emit joints through a path builder` — "validation still goes through the shared `DiagnosticCollector`" / "φ from a parameter" | `::test_move_validates_through_the_shared_collector`; `toolpath/roughing.py` passes the module-level `phi = 0.0` into every `builder.move` and `_emit_ring_runs(..., phi=phi)` | **PASS** |
| `module-structure` | `### Requirement: Clearance link moves live in toolpath.links` — `#### Scenario: Moved helpers are move-only` | Inline AST comparison of the 7 definitions against `git show HEAD:toolpath/finishing.py`, reusing `scripts/check_moves.py`'s matcher: `unchanged=7 mismatched=0` | **PASS** |
| `module-structure` | `### Requirement: Clearance link moves live in toolpath.links` — `#### Scenario: Import graph stays acyclic` | `tests/test_module_structure.py::IsolationTest::test_every_module_imports_alone` (imports `toolpath.links` and `toolpath.path_builder` alone and in reverse order) and `tests/test_path_builder.py::LinksModuleTest::test_links_imports_neither_stage` | **PASS** |
| `module-structure` | `### Requirement: Clearance link moves live in toolpath.links` — re-export contract | `tests/test_path_builder.py::LinksModuleTest::test_finishing_reexports_the_same_objects` (identity to `links`), `::test_the_facade_still_exports_exit_moves` (facade identity), `::test_finishing_no_longer_defines_them` | **PASS** |
| `module-structure` | `### Requirement: Path-builder refactor is byte-identical` — `#### Scenario: Goldens unchanged` (short stock, default tier) | `tests/test_toolpath_pipeline.py::TestSyntheticToolpaths::test_output_matches_the_golden_digest`; `git diff --stat tests/fixtures/golden_*.json` is empty; phase probe digest equal (below) | **PASS** |
| `module-structure` | `### Requirement: Path-builder refactor is byte-identical` — `base_head` and `head_2` (heavy tier) | Orchestrator heavy run with the compliant reduced cap: `RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=6291456 SAFE_TEST_MIN_AVAIL_MB=6656 SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh tests/test_toolpath_pipeline.py tests/test_head2.py` → `Ran 47 tests … OK`, `tier=heavy peak_rss_mb=427 wall_s=85`; both full-target golden digests match. The mandated 9216 MiB command still exits 75 on this shared container (see below). | **PASS** |
| `module-structure` | `### Requirement: Size budget` (regression guard) | `tests/test_module_structure.py::SizeBudgetTest::test_no_module_or_test_file_is_over_budget`; largest touched module is `toolpath/roughing.py` at 294 lines | **PASS** |
| `tests.md` | `extend_joints` does not re-validate (collector counts unchanged) | `tests/test_path_builder.py::PathBuilderTest::test_extend_joints_does_not_revalidate`, `::test_extend_joints_appends_a_copy` | **PASS** |
| `tests.md` | `as_lists()` returns plain lists of dicts/bools/strs | `::test_lists_stay_in_lockstep_and_keep_their_element_types` | **PASS** |
| `tests.md` | `_level_shadow` equals the old inline expression | `tests/test_path_builder.py::StageEmissionTest::test_level_shadow_matches_the_old_inline_expression` (random 12×40 profile, 3 probes × 3 allowances, `assert_array_equal`) | **PASS** |
| `tests.md` | Existing roughing/finishing behaviour tests pass unmodified | `scripts/safe-test.sh tests/test_finishing.py tests/test_toolpath_pipeline.py` | **PASS** |
| `tests.md` | Manual: playback unchanged in the studio | Human judgement (frame count, diagnostics list, first ~2 000 frames) | **DEFERRED** (needs a human; the digest equality covers the equivalent data) |

## Resolved Assumptions & Empirical Proof

| Assumption from research.md | How Verified in Code/Tests | Result / Value | Volatility |
| :--- | :--- | :--- | :--- |
| "The builder's per-move function call adds negligible runtime." | `tests/_phase_probe.py` short-stock `demo`, clean runs before (HEAD) and after (`PHASE_PROBE_OUT` to `.scratch/`) | Total wall 5.542 s → 5.522 s (−0.4 %); roughing 0.290 s → 0.291 s; process peak 147.5 → 147.4 MiB. Within run-to-run noise, no measurable penalty. | decays |
| "No test patches `finishing._safe_radius` or its siblings by name." | `grep -rn` over `tests/`; `tests/test_module_structure.py::PatchRuleTest::test_tests_patch_defining_modules`; `tests/test_finishing.py` still passes unmodified (it reaches the helper through `toolpath_sim.exit_moves`) | No patch targets any moved name; the AST patch-rule test is green. | stable |
| "The `_joint` call order must stay identical (collector first-message dedup)." | The golden digest includes `diagnostics` (code, severity, message, count) and `collision_events`; both are equal before/after | Diagnostics and collision events unchanged (190 events, same digest). | stable |

## Nomenclature & Code Symbol Audit

| Glossary Term | Final Code Identifier | Location / File | Verified Compliant? |
| :--- | :--- | :--- | :--- |
| Path builder | `class PathBuilder` | `toolpath/path_builder.py` | Yes — one object owning the three lists |
| Move | `PathBuilder.move`, `PathBuilder.move_tip`, `PathBuilder.extend_joints` | `toolpath/path_builder.py` | Yes — one appended joint plus its rapid flag and stage |
| Ring runs | `_emit_ring_runs` | `toolpath/roughing.py` | Yes — the serpentine + link block, `phi` keyword-only |
| Links module | `entry_moves`, `exit_moves`, `_safe_radius`, `_tool_body_clearance`, `_body_clear`, `_sample_poses`, `_clear_line` | `toolpath/links.py` (defined), `toolpath/finishing.py` (re-exported), `toolpath_sim.py` (`exit_moves`) | Yes — not `toolpath.joints` |
| Byte-identical | `tests/fixtures/golden_*.json` | unchanged (`git diff --stat` empty); short-stock digest `0f4e51b0…86c0` equal | Yes |
| Move-only | 7 `ast.dump` pairs versus `git show HEAD:toolpath/finishing.py` | `unchanged=7 mismatched=0` | Yes — only `links.py` is move-only, as the glossary states |

## Landed Tech Footprint & Patterns

| Adopted Pattern / Package | Implementation File(s) | Verification Command / Suite |
| :--- | :--- | :--- |
| `PathBuilder` class wrapping `_joint` / `_tip_joint` | `toolpath/path_builder.py` | `tests/test_path_builder.py::PathBuilderTest` |
| Facade re-export pattern (`finishing` re-exports, `toolpath_sim` keeps `exit_moves`) | `toolpath/finishing.py`, `toolpath/links.py`; `toolpath_sim.py` unchanged | `tests/test_module_structure.py::FacadeTest`, `tests/test_path_builder.py::LinksModuleTest` |
| AST move-only check from `decompose-monoliths`, applied to the moved definitions | inline comparator reusing `scripts/check_moves.py` (`git_show`, `python_definitions`, `unqualified`) | output below |

No dependency, config or API changes. `tests/fixtures/facade_inventory.json` needed
no edit: the facade still imports `exit_moves` from `toolpath.finishing`, which now
re-exports it from `toolpath.links`.

## Invalidated Hypotheses & Mid-Build Adjustments

| Original Belief | What Proved Wrong | Final Resolution | Rationale |
| :--- | :--- | :--- | :--- |
| `scripts/check_moves.py --base <rev>` proves `links.py` move-only. | Its `BASE_PYTHON` list is `toolpath_sim.py`, `kinematics.py`, `server.py`; this change moves definitions *between* two `toolpath` modules, so the script cannot see them. | Reused the script's `python_definitions` / `unqualified` / `git_show` helpers on `toolpath/finishing.py@HEAD` → `toolpath/links.py`. | Same comparison rules, scoped to the moved pair, without changing a script outside the change's Target Context Map. |
| `scripts/compare_metrics.py` supplies the before/after table. | It hard-codes `openspec/changes/toolpath-memory/`, archived as `openspec/changes/archive/2026-12-01-toolpath-memory`, and dies with `FileNotFoundError` (log below). | Used `tests/_phase_probe.py` (`RUN_PHASE_PROBE=1`, `PHASE_PROBE_OUT=.scratch/…`) — the same metrics JSON schema the comparison script consumes — before and after. | The archived-directory bug predates this change and the tool is outside the Target Context Map. |
| `extend_joints` can append the helper's dicts directly. | The old `link()` helper appended `dict(move)`, i.e. a copy. Appending the originals would alias the builder's list to `entry_moves`/`exit_moves` temporaries. | `extend_joints` appends `dict(joint)` and is covered by `test_extend_joints_appends_a_copy`. | Behaviour-preserving, including object identity semantics. |

## Implementation-Discovered Deferrals

- **Heavy tier (`base_head`, `head_2` goldens)**
  - **Reason**: `RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=8388608 SAFE_TEST_MIN_AVAIL_MB=9216 SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh` reports
    `only 7500 MiB available (< 9216 MiB); refusing to run` and exits 75 (retry-later,
    not a failure). The orchestrator runs it once before the PR, per `AGENTS.md`.
- **Manual playback check (`tests.md`)**
  - **Reason**: requires a human in the studio. The golden digest already pins the
    frame count, diagnostics and every frame, so the automated equivalent is green.
- **`_emit_ring_runs` link-stage derivation**
  - **Reason**: the helper derives link stages as `f"{stage}_link"` (today
    `"roughing"` → `"roughing_link"`). A future tilted pass with a new stage name must
    add its `_link` stage to `GOUGE_STRIDE_BY_STAGE`; that is change 4's scope.

## Empirical Execution Logs & Evidence

### 1.1 Baseline, before any production edit

```console
$ scripts/safe-test.sh tests/test_golden.py
Ran 8 tests in 0.040s
OK
safe-test: status=0 peak_rss_mb=30 wall_s=0 tier=default
```

```console
$ scripts/safe-test.sh tests/test_toolpath_pipeline.py
Ran 38 tests in 20.607s
OK (skipped=16)
safe-test: status=0 peak_rss_mb=232 wall_s=21 tier=default
```

`scripts/compare_metrics.py` (task 1.1) fails before doing any work:

```console
$ .venv/bin/python scripts/compare_metrics.py
Traceback (most recent call last):
  File ".../scripts/compare_metrics.py", line 215, in <module>
    main()
  File ".../scripts/compare_metrics.py", line 77, in main
    before_counters = load("metrics-before-base_head-1-counters.json")
  ...
FileNotFoundError: [Errno 2] No such file or directory:
'/home/node/global-sandbox/projects/carving-simulation/openspec/changes/toolpath-memory/metrics-before-base_head-1-counters.json'
```

Baseline runtime probe (the substitute for that script; same JSON schema):

```console
$ RUN_PHASE_PROBE=1 PROBE_TARGET=short_stock PROBE_LABEL=before PROBE_RUN=1 \
    PHASE_PROBE_OUT="$PWD/.scratch/metrics-before-short_stock-1.json" \
    scripts/safe-test.sh tests/_phase_probe.py
total 5.542 s, process peak 147.5 MiB (max phase VmHWM)
safe-test: status=0 peak_rss_mb=136 wall_s=7 tier=default
```

### 1.2 / 1.3 Red step (before the production modules existed)

```console
$ scripts/safe-test.sh tests/test_path_builder.py
Ran 5 tests in 0.015s
FAILED (failures=3, errors=3)
safe-test: status=1 peak_rss_mb=82 wall_s=0 tier=default
```

### 4.x / 5.1 Targeted loop after implementation

```console
$ scripts/safe-test.sh tests/test_path_builder.py tests/test_golden.py \
    tests/test_toolpath_pipeline.py tests/test_finishing.py tests/test_module_structure.py
Ran 91 tests in 43.333s
OK (skipped=16)
safe-test: status=0 peak_rss_mb=274 wall_s=44 tier=default
```

### 5.1 Full default tier and node lane

```console
$ scripts/safe-test.sh
Ran 285 tests in 227.859s
OK (skipped=25)
safe-test: status=0 peak_rss_mb=452 wall_s=229 tier=default
```

```console
$ scripts/safe-test.sh --node
# tests 58
# pass 57
# fail 0
# skipped 1          (the BENCH-only test_wax_sdf case; the real-browser smoke test ran)
safe-test: status=0 peak_rss_mb=248 wall_s=82 tier=default
```

Heavy tier attempt with the mandated 8 GiB / 9216 MiB floor (deferred, exit 75 = retry-later, not a failure):

```console
$ RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=8388608 SAFE_TEST_MIN_AVAIL_MB=9216 \
    SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh
safe-test: available_mb=7500 threshold_mb=9216
safe-test: only 7500 MiB available (< 9216 MiB); refusing to run
exit=75
```

Orchestrator heavy run with the compliant reduced cap (`max(6656, 6144+512) = 6656` MiB floor) — both full-target goldens:

```console
$ RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=6291456 SAFE_TEST_MIN_AVAIL_MB=6656 \
    SAFE_TEST_BUDGET_MB=8192 scripts/safe-test.sh \
    tests/test_toolpath_pipeline.py tests/test_head2.py
...
test_output_matches_the_golden_digest (test_toolpath_pipeline.TestSyntheticToolpathsFullTarget...) ... ok
test_output_matches_the_golden_digest (test_head2.TestHead2ToolpathBaseline...) ... ok
----------------------------------------------------------------------
Ran 47 tests in 84.476s

OK
safe-test: status=0 peak_rss_mb=427 wall_s=85 tier=heavy
```

### 5.2 AST move-only for `links.py`

```console
$ .venv/bin/python - <<'PY'
import ast, sys
from pathlib import Path
sys.path.insert(0, "scripts")
from check_moves import git_show, python_definitions, unqualified

names = ("_safe_radius", "_tool_body_clearance", "_body_clear", "_sample_poses",
         "_clear_line", "exit_moves", "entry_moves")
old = python_definitions(git_show("HEAD", "toolpath/finishing.py"), "toolpath/finishing.py")
new = python_definitions(Path("toolpath/links.py").read_text(), "toolpath/links.py")
pairs = [(n,
          ast.dump(old[n], include_attributes=False) == ast.dump(new[n], include_attributes=False),
          unqualified(old[n]) == unqualified(new[n])) for n in names]
for name, exact, allowed in pairs:
    print(("unchanged" if exact else "allowed" if allowed else "MISMATCH"), name)
print(f"ast-move-only: moved={len(names)} mismatched={sum(not (e or a) for _, e, a in pairs)}")
PY
unchanged _safe_radius
unchanged _tool_body_clearance
unchanged _body_clear
unchanged _sample_poses
unchanged _clear_line
unchanged exit_moves
unchanged entry_moves
ast-move-only: moved=7 mismatched=0
```

### 5.2 / 5.3 Before → after metrics and data invariants

```console
$ RUN_PHASE_PROBE=1 PROBE_TARGET=short_stock PROBE_LABEL=after PROBE_RUN=1 \
    PHASE_PROBE_OUT="$PWD/.scratch/metrics-after-short_stock-1.json" \
    scripts/safe-test.sh tests/_phase_probe.py
total 5.522 s, process peak 147.4 MiB (max phase VmHWM)
golden: IDENTICAL to the pre-change output
safe-test: status=0 peak_rss_mb=136 wall_s=7 tier=default
```

`PHASE_PROBE_OUT` pointed into a temporary, uncommitted `.scratch/` directory; the
JSON schema is the one `scripts/compare_metrics.py` consumes.

| Metric / Count | Before | After | Delta / Observation |
| :--- | ---: | ---: | :--- |
| Frames | 36 415 | 36 415 | 0 frames lost |
| Canonical SHA-256 | `0f4e51b0…86c0` | `0f4e51b0…86c0` | identical |
| Unreachable % | 21.645021645021647 | 21.645021645021647 | identical |
| Collision events | 190 | 190 | 0 events lost |
| Total wall (s) | 5.542 | 5.522 | −0.4 %, noise |
| Process peak RSS (MiB) | 147.5 | 147.4 | −0.1 MiB |
| roughing / finishing wall (s) | 0.290 / 2.075 | 0.291 / 2.056 | noise |

```console
$ git diff --stat tests/fixtures/golden_*.json
(empty)
```

Line counts after the refactor (`wc -l`): `roughing.py` 287 → 294,
`finishing.py` 527 → 286, new `path_builder.py` 144, new `links.py` 264,
new `tests/test_path_builder.py` 280. All under the 700/900 budgets.

## Quick Re-Verification (60-Second Audit)

```bash
scripts/safe-test.sh tests/test_path_builder.py tests/test_golden.py \
  tests/test_toolpath_pipeline.py tests/test_finishing.py tests/test_module_structure.py
git diff --stat tests/fixtures/golden_*.json
```

Expected output:

```console
Ran 91 tests in ~45s
OK (skipped=16)
safe-test: status=0 peak_rss_mb=2xx wall_s=4x tier=default
```

`git diff --stat` prints nothing: the golden fixtures are untouched.

For the move-only proof, run the inline comparator shown in §5.2 above; expected
output ends with `ast-move-only: moved=7 mismatched=0`.

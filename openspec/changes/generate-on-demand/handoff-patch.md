# Surgical Patch Handoff: OpenSpec Change 'generate-on-demand' [PATCH-02]

## 0. Where to Work (read first)

- **Worktree**: `/home/node/global-sandbox/projects/carving-simulation/.claude/worktrees/patch-02`, branch `patch/generate-on-demand-02`. It starts at the PR #13 head (`d8d7949`) plus the commit that records this handoff.
- **Do NOT work in the batch worktree** (`~/.local/share/opencode/worktree/.../bold-yak`). It holds the blocked `fixed-wrist-3dof` tree, staged and uncommitted (63 paths, including `static/index.html` and `static/studio/context.js`). Do not stash it, commit it, or reset it.
- **On success**: make one commit, `fix(generate-on-demand): gate every trigger on presets and fall back to the server default [PATCH-02]`, then fast-forward the PR branch with `git push origin HEAD:feat/multi-20261205-0352`. Never force-push. If the push is rejected as a non-fast-forward, stop and report it.
- **Test policy (AGENTS.md)**: every run goes through `scripts/safe-test.sh`, in the foreground. Never use raw `node --test`, raw `npm run test:node`, raw `unittest`, or backgrounded runs. Exit `75` means "come back later" (lock or memory floor), not a failure: retry, and don't lower `SAFE_TEST_MIN_AVAIL_MB`.

## 1. Executive Objective & Diagnostic Feedback
- **Change Name**: generate-on-demand
- **Patch ID**: PATCH-02
- **Objective**: No generation trigger can send the hard-coded `base_head` preset. Every trigger waits for `/api/presets` to settle, and a failed presets API falls back to the server's configured target by omitting `mesh_path`.
- **Feedback & Diagnostic Trace**:
  ```
  static/index.html:76 and static/studio/simulation.js:136-145: the hard-coded base_head option
  still leaks the wrong default. (1) The Sculpt & Simulate menu item gets around the gate:
  loadPresets disables #simulate-button during /api/presets, but menu-sculpt (shell.js:192-195)
  calls hooks.sculptAndSimulate() directly, so a menu click in that window sends
  mesh_path: "base_head.stl". (2) When the presets API fails, the comment in sculptAndSimulate is
  wrong: the catch in loadPresets never clears the select, the static option is still selected,
  so we send base_head.stl instead of letting the server use target_mesh.path.
  Fix: value="" fallback option, gate inside sculptAndSimulate, two module tests.
  ```
- **Root Cause Analysis**: The "presets have settled" condition lives on one trigger (`#simulate-button.disabled`), not in `sculptAndSimulate`, which every trigger calls (button, `menu-sculpt`, future shortcuts). The fallback `<option>` also carries a real preset id (`base_head`), so "the API never answered" sends the same request as "the user picked base_head". Before PATCH-01 that happened to be harmless. Now it sends a non-default target and flips `sliders_enabled`, because base_head has a landmark sidecar.

## 2. Strict Target Context Map
| File Path (relative to repo root) | Target Lines | Modification Summary |
|---|---|---|
| `static/index.html` | `L75-77` | The static option becomes `<option value="" selected>Configured default</option>`. Nothing else in the markup changes. |
| `static/studio/context.js` | `L95-110` (`state` literal) | Add `presetsReady: true` beside `generating: false`. The default is `true` so harnesses that never call `loadPresets` keep working. |
| `static/studio/api.js` | `L86-118` (`loadPresets`) | Set `state.presetsReady = false` before the fetch and `true` in the existing `finally`, next to the button re-enable. In the `catch`, write `<option value="" selected>Configured default</option>` in place of the base_head option. Update the L87-89 comment to say every trigger is gated through `state.presetsReady`. |
| `static/studio/simulation.js` | `L118-120`, `L136-138` | `sculptAndSimulate`: the first guard becomes `if (state.generating \|\| !state.presetsReady) return;`. It must return before `state.generating = true` and before any status or overlay change. Correct the L136-138 comment: the select holds the empty-value "Configured default" option until presets load or when the API fails, and that omits `mesh_path`. Leave the `if (selectedPreset)` line (L145) as is. |
| `tests/test_studio_modules.mjs` | `L630-725` | Add the two new tests (section 5) after "the simulate button stays disabled until the presets settle". In "the simulate button is enabled when the presets API fails" (L658-684), change the assertion `/value="base_head"/` to `/value=""/` and its message to "the fallback option defers to the server default". That assertion pinned the defect, so changing it is in scope. |
| `openspec/changes/generate-on-demand/specs/xp-studio-ui/spec.md` | `Requirement: Preset selection drives the generated target` | Amend the requirement text and add two scenarios (section 4). |
| `openspec/specs/xp-studio-ui/spec.md` | same requirement (≈L185-194) | Mirror the delta's text exactly. Main specs are synced per change on this repo (see PATCH-01). |
| `openspec/changes/generate-on-demand/{tasks,verification,patch}.md` | P02 group / matrix / PATCH-02 | Tick P02.1-P02.4, add matrix rows and logs, set PATCH-02 to `RESOLVED` with the commit sha. |

## 3. Blast Radius & Invariant Guardrails
- **STRICT BLAST RADIUS**: Modify ONLY the lines and files in the Target Context Map.
- **FORBIDDEN**:
  - No Python changes. `server.py` `presets()` from PATCH-01 is correct and stays as is.
  - Do not touch `static/studio/shell.js`. The gate belongs in `sculptAndSimulate`, so the menu handler needs no change.
  - Do not refactor `loadPresets` or `sculptAndSimulate` beyond the lines named.
  - Do not modify `.env` or credential files, the other changes under `openspec/changes/`, or the owner's uncommitted files in the main checkout (`README.md`, `package.json`, `assets/head_2.zip`, `scripts/tunnel.sh`).
  - Do not modify existing passing tests, except the one `base_head` fallback assertion named above.
- **INVARIANTS TO PRESERVE**:
  - The studio still opens idle (`READY`, `Select a model and click SCULPT & SIMULATE`, `no toolpath yet`). A click after presets settle still starts exactly one job, with `mesh_path: "<selected>.stl"` (`head_2.stl` under the default config).
  - `#simulate-button` behaviour is unchanged: disabled during the round trip and enabled on both success and failure.
  - The browser smoke test still passes, because it waits for the select to hold every `/api/presets` entry before clicking.
  - The Python goldens are untouched (client-only patch).

## 4. Visual & UI Impact
- The only visible change is the label of the fallback option, shown before `/api/presets` answers or when it fails: `Configured default` instead of `Base Head`. It stays in the existing `.xp-select`. No new tokens, classes, styles or layout.
- **Spec amendment** (paste into both spec files, replacing the requirement body; keep the existing two scenarios):

  ```markdown
  ### Requirement: Preset selection drives the generated target
  `#preset-select` SHALL be populated from `GET /api/presets`, selecting the entry marked `default: true` (or the first entry when none is marked). Every generation request SHALL include `mesh_path: "<selected id>.stl"` when a preset is selected. Changing the selection SHALL NOT start a generation by itself.

  Until `GET /api/presets` settles, no generation SHALL start from any trigger (`#simulate-button`, the `Sculpt & Simulate` menu item, or a direct call). Before the presets load, and after the presets API fails, `#preset-select` SHALL hold a single `Configured default` option with an empty value, and a generation request SHALL omit `mesh_path` so the server's configured `target_mesh.path` applies.
  ```

  Add these scenarios after the existing two:

  ```markdown
  #### Scenario: The menu cannot generate before the presets settle
  - **WHEN** the `Sculpt & Simulate` menu item is activated while `GET /api/presets` is still pending
  - **THEN** no generation request is sent, and a later activation after the presets settle sends exactly one request carrying the selected preset

  #### Scenario: A failed presets API falls back to the server default
  - **WHEN** `GET /api/presets` fails and the user starts a generation
  - **THEN** `#preset-select` holds only the empty-value `Configured default` option, and the job request body has no `mesh_path`
  ```

## 5. Reproduction & Verification Protocol
New tests in `tests/test_studio_modules.mjs`. Reuse the existing `studioHarness`, `jsonResponse` and the `globalThis.fetch` / `console.error` swap pattern from "sculptAndSimulate sends the selected preset as mesh_path" (L686-725):

- **(a) "sculptAndSimulate waits for the presets to settle"**: route `fetch` by URL. `/api/presets` returns a promise released by hand with `{ presets: [{ id: 'head_2', default: true }] }`. `/api/sculpt-and-sim/jobs` records the body and returns `jsonResponse({ status: 'accepted' }, 202)`.
  - Start `api.loadPresets()` without awaiting it.
  - Call `await simulation.sculptAndSimulate()` and assert zero job requests and `context.state.generating === false`.
  - Release the presets, `await` the pending promise, then call `sculptAndSimulate()` again and assert exactly one job request with `mesh_path === 'head_2.stl'`.
- **(b) "a failed presets API generates the server default"**: `/api/presets` throws, and the jobs route records as above.
  - After `await api.loadPresets()`, assert `nodes['preset-select'].innerHTML` matches `/value=""/` and does not match `/base_head/`.
  - Set `nodes['preset-select'].value = ''`, because the harness select doesn't parse innerHTML. Call `sculptAndSimulate()` and assert one request whose body has no own `mesh_path`.

Commands:
1. **Reproduce first**: `scripts/safe-test.sh --node`. Confirm (a) fails because a request is sent while presets are pending, and that (b) and the updated fallback assertion fail on `value="base_head"`.
2. **Apply the minimal fix** in the mapped files.
3. **Verify the fix**: re-run `scripts/safe-test.sh --node` and confirm all pass. The smoke test needs the cached Chromium 1255. Use `SKIP_BROWSER_TESTS=1` only if it is genuinely absent, and record that.
4. **Full regression suite**: `scripts/safe-test.sh` (default tier; `peak_rss_mb ≤ 1536`, `wall_s ≤ 600`). The heavy tier is not required, because the patch is client-only.
5. **Spec**: `openspec validate --strict generate-on-demand`, plus `openspec validate --strict fixed-wrist-3dof` to confirm the sibling still validates.

## 6. Surgical Patch Checklist
- [ ] P02.1 Add tests (a) and (b), change the L658-684 fallback assertion to `value=""`, run `scripts/safe-test.sh --node` and confirm they fail as described.
- [ ] P02.2 Implement the fix in `static/studio/context.js` (`state`), `static/studio/api.js` (L86-118), `static/studio/simulation.js` (L118-120, L136-138) and `static/index.html` (L75-77).
- [ ] P02.3 Amend the requirement in both spec files (section 4) and run `openspec validate --strict generate-on-demand`.
- [ ] P02.4 Re-run `scripts/safe-test.sh --node` and confirm PASS, then run `scripts/safe-test.sh` and confirm zero regressions within budget. Add verification.md rows for both new scenarios with verbatim logs. Set PATCH-02 to `RESOLVED` with the commit sha.
- [ ] P02.5 Update `openspec/changes/generate-on-demand/tasks.md` P02 checkboxes to `- [x]`, commit once, and `git push origin HEAD:feat/multi-20261205-0352`.

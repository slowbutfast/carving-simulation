## Automated Tests

All runs go through `scripts/safe-test.sh` (AGENTS.md). Run them after **every phase**,
not just at the end.

- `scripts/safe-test.sh tests/test_module_structure.py`:
  - **Facade.** `toolpath_sim.py` defines nothing (only imports, `__all__` and a
    docstring) and exports the full pre-change inventory. Every name resolves, including
    the private helpers tests use.
  - **Isolation.** Each `toolpath.*`, `machine_config`, `diagnostics` and
    `server_support.*` module imports on its own in a fresh `python -I` subprocess.
  - **Size budget.** ≤ 700 lines per source module, ≤ 900 per test file, with the
    exemption list (`static/wax_sdf_core.js`, with its reason). A synthetic over-budget
    file in a temporary copy fails with its path and line count.
  - **Patching rule.** No `patch.object(toolpath_sim, …)` or `patch("toolpath_sim.…")` in
    `tests/`. A synthetic violation is rejected.
  - **Server placement.** `server.py` defines `_GEN_SEMAPHORE`, the job store and every
    `@app` route.
- `scripts/safe-test.sh --node` (lint plus `node --test`):
  - ESLint 0 errors: every moved client name is imported where it's used.
  - **`tests/test_studio_modules.mjs`:**
    - the studio import graph is acyclic, and an injected cycle in a fixture graph is
      reported;
    - `decode.js` unit tests: base64 to typed array, column decoding, frame count;
    - `jobs.js` failure-text helpers.
  - **`tests/test_xp_ui_lint.mjs`.** The emoji, zero-trig and `+Y`-up guards iterate over
    `static/app.js` and every `static/studio/*.js`. A planted `Math.sin` in a studio module
    fails.
  - **`tests/test_browser_smoke.mjs`** (from `ui-client-hardening`), unchanged: real load,
    slider replay and the client-error case all pass.
- `scripts/safe-test.sh` (default tier): all moved tests pass under their new files with
  the same total test count. The short-stock golden digest matches.
- `RUN_HEAVY_TESTS=1 SAFE_TEST_AS_KB=6291456 scripts/safe-test.sh` (heavy tier, at the
  end of phases 1, 2 and 4): the `base_head` and `head_2` golden digests match.
- `.venv/bin/python scripts/check_moves.py --base <pre-change sha>` (verification): every
  moved definition is AST-identical, or the difference is limited to qualified names and
  the `view.` rewrites. The report is pasted into verification.md per phase.

### Test-count invariant

The default and heavy tiers SHALL report the same number of tests (minus none, plus the
new structure tests) as before phase 2. Tests are moved, never dropped.

## Manual Verification

- **Studio sanity (after phase 3):**
  - **WHEN** the studio is opened (for example over the cloudflared tunnel) and a
    toolpath generates on load
  - **THEN** playback, scrub, the menus, tabs, the help dialog, the upload refusal and the
    collision log behave as before. Devtools shows no errors, and the network panel shows
    each `static/studio/*.js` loaded once
- **Review aid:**
  - **WHEN** reviewing each phase's commit
  - **THEN** the `check_moves.py` report accounts for every moved definition, and no hunk
    in the diff edits logic

## Automated Tests

- `scripts/safe-test.sh --node`:
  - `tests/test_studio_modules.mjs`:
    - After `start()`, there is no generation request; the idle copy, `#sculpt-hint` and the disabled transport hold.
    - `play()` with no frames doesn't call `sculptAndSimulate`.
    - `loadPresets` selects the `default: true` entry, or the first.
    - `sculptAndSimulate` sends `mesh_path` from the select, and omits it when the select is empty.
    - The simulate button stays disabled until presets settle, on both success and failure.
    - Changing the select sends no request.
  - `tests/test_browser_smoke.mjs`:
    - No generation request before the click (the idle wait).
    - Click `#simulate-button`; the default target loads with the four assertions.
    - The replay branch runs via a second click.
    - The auto-start regression fails the idle assertion.
  - The ESLint lint stays clean.
- `scripts/safe-test.sh tests/test_server_api.py`: a request with `mesh_path` for each listed preset is accepted, and an unknown one gets 422 (existing behaviour, re-asserted for the ids the client sends).
- `scripts/safe-test.sh`: the default tier passes (no Python changes are expected).

## Manual Verification

- **Idle open**:
  - **WHEN** the studio is opened in a fresh tab
  - **THEN** no processing overlay appears; the status reads `READY · Select a model and click SCULPT & SIMULATE`; the default preset is selected; Play and the scrubber are disabled; the server log shows no job
- **First generation on click**:
  - **WHEN** `SCULPT & SIMULATE` is clicked
  - **THEN** one job runs for the selected preset, and the transport enables when it loads
- **Switching presets**:
  - **WHEN** another preset is selected
  - **THEN** nothing generates until the button is clicked, and that generation uses the new preset

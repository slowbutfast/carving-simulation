## ADDED Requirements

### Requirement: Failed jobs report every diagnostic with its context
When a generation job ends in `error`, the client SHALL:
- keep the status text as the first diagnostic's message, as today
- append **every** diagnostic in `detail.diagnostics` to the diagnostics list, not only the first, each under its own code and severity
- render a diagnostic's `context` (when present) as a second line in the row: the stage, the joint range, and the worst pose as `r … θ … h … φ …`
- append an `API_ERROR` row reading `<type>: <message>` when `detail.exception` is present, followed by one row holding the `detail.traceback` lines in a monospace block
- `console.error` the whole error body under the prefix `[carver] generation failed`

Rows SHALL be built from DOM nodes and `textContent`. Backend strings SHALL NOT be assigned to `innerHTML`.

#### Scenario: Every soft-limit diagnostic is listed with context
- **WHEN** a job fails with two diagnostics (`SOFT_LIMIT_EXCEEDED` on `h` and on `r`), each with `context`
- **THEN** the diagnostics list shows both, each with a context line containing its stage and joint range

#### Scenario: An internal error shows the exception and traceback
- **WHEN** a job fails with `detail.exception = {type: "ValueError", message: "boom"}` and a three-line `traceback`
- **THEN** the diagnostics list shows a row containing `ValueError: boom` and a row containing all three traceback lines

#### Scenario: Markup in a backend message is shown as text
- **WHEN** a diagnostic message contains `<b>x</b>`
- **THEN** the row's text contains the literal `<b>x</b>`, and no `b` element is created

### Requirement: Playback-fault rows carry pose context
A worker SDF collision row (`RAPID_COLLISION`, `SHANK_COLLISION`) SHALL include the frame index, the body name, the frame's stage (decoded from the payload's `stage` column; the status-bar stage reading SHALL use it too, in place of the `rapid`/`cut` guess), joints (`r`, `θ`, `h`, `φ` in mm and degrees), and the SDF depth when the worker reports one.

#### Scenario: A shank collision row names stage and tilt
- **WHEN** the worker reports `SHANK_COLLISION` at frame 70,000 with body `shaft` and `sdf` −0.8
- **THEN** the appended row's text contains `frame 70000`, `shaft`, the stage of frame 70,000, a `φ` value in degrees, and `-0.80`

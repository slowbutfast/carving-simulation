> [!NOTE]
> This document specifies **technical system architecture only** (data flow, storage, APIs, concurrency, state synchronization, and security).
> All visual, aesthetic, and UI design decisions (colors, typography, component styling, responsive layout) must be defined in `design.md`.

## Context

Startup (`static/app.js` `start()`) initialises the scene, wires events, loads limits and presets, and then immediately calls `sculptAndSimulate()`. `play()` also generates when no toolpath is loaded. The job body never includes the selected preset. The server enforces single-flight generation (`_GEN_SEMAPHORE`), so an unrequested load-time job also blocks the user's first intentional one for its whole duration.

## System Architecture Diagram

```mermaid
sequenceDiagram
  participant U as User
  participant A as app.start()
  participant P as api.loadPresets
  participant S as simulation.sculptAndSimulate
  participant B as server
  A->>P: GET /api/presets
  P-->>A: presets (default: true marked)
  A->>A: idle copy, transport disabled (no job)
  U->>S: click #simulate-button / menu Sculpt
  S->>B: POST /api/sculpt-and-sim/jobs {sliders, preset, stock_cfg, mesh_path}
  B-->>S: job → poll → /result
  S->>A: loadSimulation → enable transport
```

## Goals / Non-Goals

**Goals:**
- No implicit generation.
- A deterministic idle state.
- The selected preset reaches the server.
- The smoke test proves both.

**Non-Goals:**
- Renaming the button.
- Uploading custom files to the server.
- Caching or pre-generating toolpaths server-side.

## Technical Decisions

1. **Startup.**
   - Delete the `sculptAndSimulate()` call from `start()`.
   - Add `showIdleState()`, which sets the idle copy and transport-disabled states, to `static/studio/status.js` and call it from `start()`.
   - The transport buttons are already `disabled` in markup; the function asserts that rather than relying on it.
2. **Play.** `transport.play()` returns early when `!state.frames` and doesn't call `hooks.sculptAndSimulate`. The keyboard and menu Play paths go through `togglePlay` → `play`, so one change covers all three.
3. **Preset → request.**
   - `simulation.sculptAndSimulate` reads `dom['preset-select'].value` and adds `mesh_path: \`${id}.stl\``.
   - If the select is empty (the presets API failed), it omits `mesh_path` and the server's configured default applies.
   - `loadPresets` picks `presets.find(p => p.default)?.id ?? presets[0].id`.
4. **Race.** A click before `/api/presets` resolves sends the static fallback option's id (`base_head`), which matches today's markup. To avoid that, the simulate button stays disabled until `loadPresets` settles, whether it succeeds or fails.
5. **Smoke test.**
   - Install `page.on('request')` before navigation and record any `/api/sculpt-and-sim` request.
   - Wait for the presets to populate, plus 2 s, and assert none were recorded.
   - Then click.
   - The existing intercept replay is triggered by a second click instead of a reload.

## Risks / Trade-offs

- [Users might expect the old auto-preview] → The idle copy tells them exactly what to do.
- [Disabling the button until presets load delays the first click] → `/api/presets` is a directory glob, so the delay is milliseconds. On failure, the button is enabled anyway.
- [`mesh_path` for a preset that is the configured default changes nothing server-side] → It's intended: explicit and idempotent.

## Migration & Rollback Plan

This is client-only. To roll back, revert the commit. The API is unchanged.

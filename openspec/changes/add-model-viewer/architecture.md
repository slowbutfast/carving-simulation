## Context

The studio (`static/index.html`) can only draw a bundled preset as the placed `target_mesh` after a full generation job. Scans from the phone become `presets/scan_<UTC>_<sha6>.stl` and are listed by `GET /api/presets`, but nothing shows them before a carve (research.md, Superseded claims). The viewer fills that gap with the least possible surface: one static page, no server change.

Constraints that shape every decision:

- `server.py` is 699 of 700 lines and `tests/test_module_structure.py` enforces the budget, so no route can be added (research.md, Verified facts).
- The root `StaticFiles(html=True)` mount serves any file under `static/`, after `/presets`, `/vendor` and the API routes.
- three.js 0.187.0 is vendored; `OrbitControls` and `STLLoader` are available through the studio's import map.
- Tests run only through `scripts/safe-test.sh`; the node lane runs ESLint, `node --test` and a real-Chromium smoke test.
- A running generation job in the studio must not be disturbed.

## System Architecture Diagram

```mermaid
flowchart LR
  subgraph Studio["Studio tab (static/index.html)"]
    FM["File menu: 3D Model Viewer... (anchor, target=_blank)"]
  end
  subgraph Viewer["Viewer tab (static/viewer.html)"]
    VJ["viewer.js: DOM, three scene, fetch, events"]
    VC["viewer_core.js: pure logic (no DOM, no three)"]
    VJ --> VC
  end
  FM -- "opens" --> Viewer
  VJ -- "GET /api/presets (once)" --> API["server.py /api/presets"]
  VJ -- "GET /presets/<id>.stl" --> PS["StaticFiles /presets"]
  VJ -- "import map" --> V3["/vendor three + OrbitControls + STLLoader"]
  API --> D[("presets/*.stl")]
  PS --> D
```

Data flow on load: fetch the list once, pick the initial index (`initialIndex`), load that STL, frame it (`initialPose`), then prefetch the neighbours. On a key or button: compute the next index (`step`), look in the LRU cache, otherwise fetch and parse, then swap the mesh and refit the camera (`refit`).

## Goals / Non-Goals

**Goals:**
- A page that cycles through every preset with the arrow keys and renders it so a relief reads as a face.
- No `server.py` change, no new dependency, no change to studio JavaScript.
- Pure logic isolated in `viewer_core.js` so cycling, framing, lighting maths, the LRU cache and the status string are unit-tested without WebGL.
- Bounded memory when cycling through many scans.
- Correct under rapid key presses (no stale model, no races).

**Non-Goals:**
- Showing the placed or sliced carve target (needs a server-side placement preview; research.md, Raised but not acted on).
- Detecting a mirrored scan. A mirror image looks plausible; the sticker test remains the check.
- Uploading, deleting or renaming models, or any write request.
- Polling or live updates when a scan arrives.
- OBJ or 3MF support. Presets are STL.
- An iOS "open in viewer" button (the `?preset=` link is built so it is trivial later).
- Authentication. The page exposes nothing `/api/presets` and `/presets` do not already expose.

## Technical Decisions

**D1. Static page, not a route.** Files `static/viewer.html`, `static/viewer.js`, `static/viewer_core.js`. Alternative: `@app.get('/viewer')` returning the file. Rejected: breaks the 700-line budget and adds a top-level route for no benefit. Note the page is addressed with its extension (`/viewer.html`); `html=True` only adds `index.html` for directories.

**D2. Separate page, not a mode of the studio.** The studio scene is Y-up, owns the rig, simulation, hotkeys and a running-job state machine. Embedding a viewer would couple to all of that and risk regressions in a 700-line-budgeted module set. A new tab (`target="_blank"`, `rel="noopener"`) also guarantees a running job is untouched. Alternative: reuse `previewGroup` and `framePreview`. Rejected for those reasons; the approach (STLLoader, `0xe8d595` material, geometry disposal) is copied, not the code.

**D3. Machine frame, Z up.** `camera.up = (0,0,1)`, mesh untouched. Presets are authored in the machine frame (research.md: minimum z at or above 0, face toward +Z). Rotating the mesh into Y-up would hide the real orientation and add a transform that could be wrong. The default camera sits on the -Y side, elevated toward +Z, so +Y (forehead) is up on screen. Alternative: rotate to Y-up like the studio. Rejected: a face-up relief would then need the same fix-up the studio applies elsewhere, and a mistake there would be invisible.

**D4. Pure core module.** `viewer_core.js` exports `step`, `initialIndex`, `initialPose`, `refit`, `lightDirection`, `keyAction`, `statusText`, `LruCache`. It imports nothing (no three, no DOM) so `node --test` loads it directly; `initialPose` and `refit` take plain `{min:[x,y,z], max:[x,y,z]}` boxes and return plain arrays. `viewer.js` converts to `THREE.Vector3`. This is the same split the repo already uses (`wax_sdf_core.js`, `upload.js`).

**D5. Keys.** One `keydown` listener on `window`. `keyAction(event)` returns `next|prev|first|last|reset|light|null` and returns `null` for `ctrl`/`meta`/`alt`. The listener additionally ignores targets that are `input`, `select`, `textarea` or contenteditable, because a focused `<select>` already moves its own selection on arrows and the handler would otherwise double-step. `preventDefault` only for handled keys, so page scroll keys keep working. `OrbitControls.listenToKeyEvents` is never called, which is what stops the arrows from also panning (research.md, Verified facts).

**D6. Latest request wins.** A monotonically increasing `requestId`. Each load captures it; on completion, if it is no longer current the result is cached (it is valid data) but not displayed. An `AbortController` per load cancels the superseded fetch. Alternative: serialise loads in a queue. Rejected: slower after a burst of presses, and the user only wants the last one.

**D7. Bounded geometry cache.** `LruCache(5)` keyed by preset id, value `{geometry, faces, box}`. Eviction calls `geometry.dispose()` exactly once. The displayed geometry is never evicted (it is touched on display). After showing a model, the next and previous are loaded in the background with low priority (`fetch` with `priority: 'low'` where supported); a failure there is silent and retried on demand. Scan presets are at most about 500 KB, so five entries is under 3 MB of parsed data.

**D8. Fit and pose maths.** `distance = 1.9 * max(box dims)` with a floor of 1 mm times 1.9 for a degenerate box. Near and far are derived from the distance and the box diagonal so the whole box is always inside the frustum. `refit(direction, box)` keeps the unit viewing direction and returns a new `{position, target}` for the next model. The initial direction is the studio's `(1.15, 0.95, 1.35)` mirrored onto the -Y side and normalised: `(0.62, -0.51, 0.72)` after normalisation (to be fixed in code with a test pinning forehead-above-chin).

**D9. Lighting.** Hemisphere light (sky `0xffffff`, ground `0x8a8a7a`, intensity 0.55) plus a directional key light at 25 degrees elevation, azimuth `step * 90 degrees`. A low raking angle is what makes a shallow relief legible. `L` advances the step; the value is mirrored to `data-light` on `#viewer-stage` so it is testable without reading pixels.

**D10. Rendering.** `WebGLRenderer({antialias: true})`, `setPixelRatio(min(devicePixelRatio, 2))`, render on demand: a render happens on control `change`, on model swap, on resize and on light change, with damping handled by a short `requestAnimationFrame` loop that stops when the controls report no motion. This keeps an idle tab at zero GPU and lets the "no polling" test hold. Alternative: continuous rAF. Rejected: wastes battery on a phone and complicates headless tests.

**D11. Resize.** A `ResizeObserver` on `#viewer-stage` sets size and aspect, as the studio does, so the canvas follows layout at phone width and when the window is resized.

**D12. Menu link is a plain anchor in the static File menu.** `<a id="menu-viewer" class="menu-option" role="menuitem" href="/viewer.html" target="_blank" rel="noopener">`. It needs no handler and no entry in `context.js`'s id registry. It must not go in `#menu-presets` (rebuilt by `populatePresetMenu`). Check before coding: `.menu-option` is styled as a button; an anchor needs `text-decoration: none; color: inherit; display: flex` to match, which `design.md` specifies as a scoped rule. After activation the File menu stays open in the studio because there is no handler to call `closeMenus`; the existing outside-click and `Escape` handlers close it. If that proves ugly in the browser test, a one-line `click` listener in `shell.js` that calls `closeMenus()` is the fallback and is the only permitted studio JS touch (tasks.md 5.3).

**D13. Errors are states, not exceptions.** Presets fetch failure, an empty list, a single failed STL and an STL with zero triangles are each rendered into `#viewer-status` and leave controls working. No `console.error` is emitted for expected failures (a browser test asserts a clean console on the API-down path). A load failure for one model does not block cycling to its neighbours.

**D14. Read-only surface.** The page issues only `GET`s to its own assets, `/vendor`, `/api/presets` and `/presets/*`. There is no token, cookie or write. Preset paths come from the server's response; the page resolves them against `location.origin` and rejects any `path` that does not start with `/presets/` to avoid fetching arbitrary URLs if a response were tampered with.

**D15. Parsing.** `STLLoader.parse(arrayBuffer)` handles both binary and ASCII STL. After parsing: reject zero position count, `computeVertexNormals()` only if no normal attribute, `computeBoundingBox()`. Face count is `position.count / 3`. The scan pipeline writes binary STL; ASCII is supported for free.

## Risks / Trade-offs

- **Viewer shows the raw solid, the carve shows a sliced one** → a good-looking model can still carve badly (a 118 mm relief is cut to 35 mm). Mitigation: a permanent on-page note (`#viewer-note`), the proposal and README say so, and the placed preview is a recorded follow-up.
- **A mirrored scan looks plausible** → not detectable here. Mitigation: unchanged; the sticker test stays on the owner's list.
- **Orientation of the bundled `base_head` and `head_2` is unchecked** (research.md, Unverified assumptions) → the default pose may show them from an odd side. Mitigation: orbit and `R` work regardless; the manual check records what each looks like and the pose constant can be tuned.
- **Double handling of arrows on focused controls** → ignored for form targets (D5), with a browser test on the dropdown.
- **Stale response after rapid presses** → request ids and abort (D6), with a browser test that slows the network.
- **GPU memory growth when cycling many scans** → LRU of 5 with disposal (D7), unit-tested for exactly-once disposal.
- **Anchor in a menu styled for buttons** → scoped CSS rule and a visual check; the `closeMenus` fallback (D12).
- **Headless Chromium rendering** (SwiftShader) is slow → the browser test asserts DOM state (`data-light`, status text, camera values exposed on `#viewer-stage` as data attributes or via a test-only `window.__viewer` read), never pixels. Exposing `window.__viewer` read-only state is acceptable because the page is read-only; it is documented in tests.md.
- **A hosted deployment lists only committed presets** (scan presets are git-ignored) → the viewer shows whatever the API returns; no code path assumes scans exist.
- **Line budget** → `viewer.js` plus `viewer_core.js` estimated well under 700 lines each; a lint test enforces it.

## Migration & Rollback Plan

No data, schema or server change. Deploy by merging the new static files and the one-item edit to `static/index.html`. Rollback is `git revert` of the merge: the viewer URL then returns 404 and the studio is exactly as before. Nothing is persisted by the viewer, so there is nothing to clean up. Open questions:

- Whether the File menu should close itself after the viewer link is chosen (D12 fallback); decided by the first browser run.
- Whether the default camera direction suits `base_head` and `head_2`; decided by looking at them (tasks.md 7.3).
- Whether to link the viewer from the iOS result sheet; deferred, separate change.

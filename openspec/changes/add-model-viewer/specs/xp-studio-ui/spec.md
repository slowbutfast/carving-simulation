## MODIFIED Requirements

### Requirement: Emoji-free Windows XP Luna desktop shell, menu bar, and responsive tabs
The web UI SHALL render inside the 6-layer Windows XP Luna `.desktop` and `.window#studio-window` shell (`static/xp.css`, `static/index.html`) featuring a Luna blue `.titlebar` (`Minimize`, `Maximize`, `Close`), horizontal `.menu-bar` (`File(F)`, `Presets(P)`, `Simulation(S)`, `Help(H)`) with outside-click and `Escape` dismissal, `.mobile-tabs` (`Model`, `Sculpt`, `Sim`) for viewports `< 900px`, a 5-cell `.status-bar`, and an accessible `#help-dialog`. The `File` menu SHALL include a `3D Model Viewer...` item (`#menu-viewer`) that opens `/viewer.html` in a new tab and does not navigate or reload the studio page. All UI labels, titlebar icons, buttons, and transport controls SHALL be strictly emoji-free (plain ASCII text or CSS geometric shapes only), and that guard SHALL also cover `static/viewer.html`, `static/viewer.js` and `static/viewer_core.js`.

#### Scenario: Window chrome, menus, mobile tabs, and emoji-free guard pass
- **WHEN** the user interacts with `.menu-item` dropdowns, toggles window minimize/maximize, opens `#help-dialog`, switches `.mobile-tab` below `900px`, or runs the UI lint check
- **THEN** menus/dialogs/panels update cleanly, dismiss on `Escape` or outside click, and zero Unicode emoji characters appear in `static/index.html`, `static/xp.css`, `static/app.js`, `static/viewer.html`, `static/viewer.js` or `static/viewer_core.js`

#### Scenario: The File menu offers the viewer
- **WHEN** the user opens the `File` menu and chooses `3D Model Viewer...`
- **THEN** `/viewer.html` opens in a new tab, and the studio page keeps its running job, status text and scene

## ADDED Requirements

### Requirement: The sculpt base mesh is not listed as a preset
`GET /api/presets` SHALL omit every preset whose stem is in `server.HIDDEN_PRESETS`, which is `{"base_head"}`: the ellipsoid the facial sculpt sliders deform, which `face_sculpt.load_base_head` still loads from `presets/base_head.stl`. The file SHALL stay on disk. Hidden presets SHALL NOT be marked `default`, even when the configured `target_mesh.path` names one. When no visible preset exists, the single fallback entry SHALL be `demo_head`, not a hidden preset. Because the studio Presets menu and the model viewer both read this list, neither offers `base_head`.

#### Scenario: base_head is not listed
- **WHEN** `/api/presets` is requested with the bundled presets
- **THEN** `demo_head` and `head_2` are listed, `base_head` is not, and `presets/base_head.stl` still exists

#### Scenario: A hidden configured target marks no default
- **WHEN** `target_mesh.path` is `presets/base_head.stl`
- **THEN** no entry has `default: true` and `base_head` is not listed

#### Scenario: The empty-list fallback is demo_head
- **WHEN** the presets directory has no visible preset
- **THEN** the list is exactly one entry, `demo_head`, marked default

## ADDED Requirements

### Requirement: Auto-Carve controls and viewport status badge in the XP Luna shell
`static/index.html` and `static/xp.css` SHALL provide:
- An opt-in `#autoCarve` checkbox (`Auto-carve incoming scans`) and `#auto-carve-note` helper copy in the Simulation panel.
- A checkable `#menu-auto-carve` (`role="menuitemcheckbox"`) item in the `Simulation` dropdown menu synchronized with `#autoCarve`.
- A hidden-by-default `#auto-carve-badge` pill in `.viewport-toolbar` using a pure CSS `.auto-carve-dot` indicator (zero Unicode emojis) displaying `AUTO-CARVE: LISTENING | GENERATING | CARVING`.

The footer `.status-bar` SHALL keep strictly five `.status-cell` elements, and the `generate-on-demand` idle-on-load invariant SHALL remain unchanged.

#### Scenario: XP shell lint guards stay green
- **WHEN** `tests/test_xp_ui_lint.mjs` runs
- **THEN** the footer has exactly 5 status cells, all HTML/CSS/JS sources are free of Unicode emojis, and `#auto-carve-badge` toggles visibility via `[hidden]`

### Requirement: Separate Bundled Presets from Face Scans and Imported Models with CRUD controls
In the `Model Source` panel of `static/index.html`, `#preset-select` SHALL list bundled presets only, while `#model-library` ("Your Models") SHALL render separate **Face Scans** and **Imported Models** groups with inline Select, Rename (`#model-rename-row`, toggled via `[hidden]`), Delete (with confirmation), and Refresh (`#model-refresh-btn`) controls, and `#menu-presets` SHALL group entries under `Bundled Presets`, `Face Scans`, and `Imported Models`. Dropping a file in `#upload-zone` SHALL preview it locally and persist it via `POST /api/models` when `models_writable` is true.

#### Scenario: Studio separates bundled presets from user models in DOM and selection state
- **WHEN** `applyPresetsList` receives bundled presets, face scans, and imported models
- **THEN** `#preset-select` contains only bundled presets, `#model-library` renders `Face Scans` and `Imported Models` headings, and selecting a user model stores its ID in `state.selectedLibraryModelId` for `sculptAndSimulate`

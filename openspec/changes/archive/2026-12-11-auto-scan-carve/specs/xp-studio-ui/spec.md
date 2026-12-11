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

### Requirement: Uncluttered grouped model selector and Model Manager entry point
In the `Model Source` panel of `static/index.html`, `#preset-select` SHALL render flat `<option>` entries when only a single category is present and `<optgroup>` sections (`Bundled Presets`, `Face Scans`, `Imported Models`) when user scans or imports exist, `#menu-presets` SHALL mirror those three groups, and `#menu-viewer` (in `#menu-file`, labeled `Model Manager...`) plus `#open-model-manager` SHALL link to `/viewer.html` for full Model Library management without crowding the Studio sidebar. Dropping a file in `#upload-zone` SHALL preview it locally and persist it via `POST /api/models` when `models_writable` is true, and opening `/?preset=<id>` SHALL pre-select that model. The retired `Facial Sculpt` slider panel (`#nose`, `#brow`, `#cheeks`, `#jaw`, `#chin`) and `#sliderNote` SHALL be omitted from the Studio sidebar, and `sculptAndSimulate` SHALL submit `sliders: {}`.

#### Scenario: Studio groups multi-category library cleanly in preset-select
- **WHEN** `applyPresetsList` receives bundled presets, face scans, and imported models
- **THEN** `#preset-select` renders `Bundled Presets`, `Face Scans`, and `Imported Models` `<optgroup>` sections, `#menu-presets` mirrors those groups, and selecting any entry sets `#preset-select.value` for `sculptAndSimulate`

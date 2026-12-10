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

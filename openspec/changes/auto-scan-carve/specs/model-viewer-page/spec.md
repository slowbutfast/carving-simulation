## ADDED Requirements

### Requirement: Grouped category selector in 3D Model Viewer
When `GET /api/presets` returns entries across multiple categories (`preset`, `scan`, `imported`), `static/viewer.js` SHALL group `#viewer-select` options into `<optgroup>` elements labeled `Bundled Presets`, `Face Scans`, and `Imported Models`; when all entries share a single category, it SHALL render flat `<option>` elements.

#### Scenario: Viewer groups multi-category library without breaking single-category lists
- **WHEN** the viewer loads a library containing bundled presets and face scans
- **THEN** `#viewer-select` renders separate `Bundled Presets` and `Face Scans` `<optgroup>` sections while preserving existing keyboard and deep-link navigation

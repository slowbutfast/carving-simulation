## ADDED Requirements

### Requirement: Model Manager page with separated categories and CRUD controls
`static/viewer.html` SHALL be titled **Model Manager** (preserving the `/viewer.html` URL, `#viewer-stage` 3D preview, toolbar controls, phone responsive layout, and zero-polling passive GET behavior) and SHALL include `#manager-pane` powered by `static/viewer_manager.js` that:
- Separates **Bundled Presets** (read-only `Built-in` badge, no Rename/Delete buttons) from **Face Scans** and **Imported Models** (with inline Rename, Delete with confirmation, and `Carve` deep links `/?preset=<id>`).
- Provides on-demand `Import...` (`POST /api/models`) and `Refresh` (`GET /api/presets`) controls, evicting deleted models from the 3D geometry LRU cache.
- Groups `#viewer-select` options into `<optgroup>` elements (`Bundled Presets`, `Face Scans`, `Imported Models`) when multiple categories exist and renders flat `<option>` elements otherwise.
- Disables `Import...`, `Rename`, and `Delete` with a read-only notice when `GET /api/presets` reports `models_writable: false`.

#### Scenario: Model Manager previews, renames, imports, deletes, and respects read-only mode
- **WHEN** a user opens `/viewer.html` with bundled presets, face scans, and imported models
- **THEN** `#manager-list` renders `Bundled Presets`, `Face Scans`, and `Imported Models` sections, bundled presets omit Rename/Delete buttons, inline rename updates the model without triggering viewer keyboard shortcuts, import uploads via `POST /api/models`, delete confirms and removes the model, and `models_writable: false` disables mutating controls

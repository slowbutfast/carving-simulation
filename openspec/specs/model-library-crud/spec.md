# model-library-crud Specification

## Purpose
Define three-way model library classification (read-only Bundled Presets vs. mutable Face Scans and Imported Models) and backend CRUD endpoints (`POST /api/models`, `PATCH /api/models/{model_id}`, `DELETE /api/models/{model_id}`) with watertight validation and read-only deployment protection.

## Requirements

### Requirement: Three-way model classification and read-only bundled preset protection
`server_support/model_library.py` (isolated under `python -I`) SHALL classify models in `presets/*.stl` into `category: "preset"` (bundled reference models), `category: "scan"` (`scan_*`), or `category: "imported"` (`import_*`), marking only `"scan"` and `"imported"` entries `mutable: true`. `GET /api/presets` SHALL return all non-hidden entries ordered bundled-presets (A–Z), then face scans (newest first), then imported models (newest first), reading custom `display_name` and `created_at` from optional `<id>.json` sidecars. `GET /api/health` SHALL report boolean `models_writable`, returning `false` when `VERCEL` is set or `CARVER_READ_ONLY=1`.

#### Scenario: Listing separates categories and honors sidecar display_name
- **WHEN** `presets/` contains `demo_head.stl`, `head_2.stl`, `scan_*.stl` (with `display_name`), and `import_*.stl`
- **THEN** `GET /api/presets` returns bundled presets first (`mutable: false`), followed by face scans newest-first (`mutable: true`), followed by imported models newest-first (`mutable: true`)

#### Scenario: Read-only deployments advertise models_writable false and block mutations
- **WHEN** `CARVER_READ_ONLY=1` is set
- **THEN** `GET /api/health` returns `models_writable: false` and `POST /api/models`, `PATCH /api/models/{id}`, and `DELETE /api/models/{id}` return `403` with `code: "read_only"`

### Requirement: Import, rename, and delete endpoints for user models
`server.py` SHALL expose:
- `POST /api/models` (`201`): streams up to `MAX_UPLOAD_BYTES` with `X-Filename`, validates `.stl`/`.obj`/`.3mf` and watertightness, normalises the mesh (XY bbox centred at `(0, 0)`, `min(z) = 0`), writes `presets/import_<timestamp>_<slug>_<hash6>.{stl,json}` atomically (git-ignored via `presets/import_*`), and returns the new entry.
- `PATCH /api/models/{model_id}` (`200`): atomically updates `display_name` in `<model_id>.json` without renaming the `.stl`, preserving existing sidecar metadata.
- `DELETE /api/models/{model_id}` (`200`): removes `<model_id>.stl` and optional `.json`/`.source.json` sidecars.

Bundled presets SHALL be refused with `403` (`immutable_preset`), missing models with `404` (`not_found`), invalid IDs/extensions/non-watertight meshes with `422`, and oversize bodies with `413`.

#### Scenario: Watertight STL/OBJ upload persists under Imported Models
- **WHEN** a watertight `.stl` or `.obj` is posted to `POST /api/models`
- **THEN** the response is `201` with `category: "imported"`, `mutable: true`, and the saved STL is XY-centred with `min(z) == 0`

#### Scenario: Non-watertight mesh or unsupported extension is rejected
- **WHEN** an open mesh or `.glb` file is posted to `POST /api/models`
- **THEN** the server returns `422` (`not_watertight` or `unsupported_format`) and writes nothing

#### Scenario: Rename and delete work on user models and refuse bundled presets
- **WHEN** `PATCH` or `DELETE` targets a `scan_*` or `import_*` model
- **THEN** rename updates `display_name` while preserving existing sidecar keys, delete removes the `.stl` and `.json` files, and targeting `demo_head` returns `403` (`immutable_preset`)

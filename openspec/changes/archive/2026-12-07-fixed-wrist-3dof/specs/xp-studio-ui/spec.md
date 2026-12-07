## MODIFIED Requirements

### Requirement: Presets API marks the configured target as default
`GET /api/presets` SHALL mark the entry whose stem equals the stem of the configured `target_mesh.path` with `default: true`, and every other entry with `default: false`; with no configured target, no entry is marked.

#### Scenario: demo_head is marked as the default
- **WHEN** `/api/presets` is requested with the default configuration
- **THEN** exactly one entry has `default: true`, and its id is `demo_head`, with the label `Demo Head (face-up)`

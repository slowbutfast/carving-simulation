## ADDED Requirements

### Requirement: Presets API marks the configured target as default
`GET /api/presets` SHALL mark the preset whose file is the configured `target_mesh.path` with `default: true`, and no other entry. Client-side selection of the marked entry is specified by `generate-on-demand` ("Preset selection drives the generated target").

#### Scenario: demo_head is marked as the default
- **WHEN** `/api/presets` is requested with the default configuration
- **THEN** exactly one entry has `default: true`, and its id is `demo_head`, with the label `Demo Head (face-up)`

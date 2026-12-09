## ADDED Requirements

### Requirement: Gated upload route
`server.py` SHALL define `POST /api/scans` as an `@app` route that delegates to `server_support/scan_upload.py`. The route SHALL always be registered. When the environment variable `CARVER_ALLOW_SCAN_UPLOAD` is not exactly `1`, it SHALL return HTTP 404 before reading the request body, so a hosted deployment exposes no write path to `presets/`. When it is `1` but `CARVER_SCAN_TOKEN` is unset or empty, it SHALL return HTTP 503 and process nothing.

#### Scenario: Disabled by default
- **WHEN** `CARVER_ALLOW_SCAN_UPLOAD` is unset and a valid bundle is posted
- **THEN** the response is 404 and the presets directory is unchanged

#### Scenario: Enabled without a secret
- **WHEN** `CARVER_ALLOW_SCAN_UPLOAD=1`, `CARVER_SCAN_TOKEN` is unset and a valid bundle is posted
- **THEN** the response is 503 and nothing is written

### Requirement: Shared-secret authentication
When enabled, the route SHALL require the header `X-Scan-Token` to equal `CARVER_SCAN_TOKEN`, compared in constant time (`hmac.compare_digest`). A missing or wrong token SHALL return 401 before the body is read. The token SHALL NOT be logged or echoed in any response.

#### Scenario: Wrong token
- **WHEN** the header is present with the wrong value
- **THEN** the response is 401 and no body is read

#### Scenario: Token not leaked
- **WHEN** any request fails with 401, 413, 422 or 503
- **THEN** the response body and the log records contain neither the configured token nor the supplied one

### Requirement: Bounded request body
The route SHALL accept `application/octet-stream` and SHALL reject a declared `Content-Length` above `MAX_UPLOAD_BYTES` (50 MiB) with 413 without reading it. While streaming it SHALL stop and return 413 as soon as the bytes read exceed the cap, whatever `Content-Length` claimed. An empty body SHALL return 422.

#### Scenario: Declared oversize
- **WHEN** `Content-Length` is 60 MiB
- **THEN** the response is 413 and no body bytes are consumed

#### Scenario: Lying length
- **WHEN** `Content-Length` says 1 KiB and the stream delivers 60 MiB
- **THEN** the response is 413 once 50 MiB have been read, and memory held stays near the cap

### Requirement: Processing, status codes and response
On a valid, authorised request the route SHALL run `scan_relief` in a worker thread and return 201 with JSON `{id, slug, label, path, metrics}`, where `path` is `/presets/<id>.stl` and `metrics` carries `coverage`, `relief_mm`, `frames`, `faces` and `hausdorff_max_mm`. A `BundleError` SHALL map to 422 with `{code, message}`; a `QualityError` to 422 with `{code, message, value, threshold}`. Only one scan SHALL be processed at a time: a request that arrives while another is running SHALL return 429 with `Retry-After`. The route SHALL NOT take `_GEN_SEMAPHORE`, so an in-flight toolpath generation is neither blocked nor starved by a scan.

#### Scenario: Successful scan
- **WHEN** a valid golden bundle is posted with the right token
- **THEN** the response is 201, `path` resolves under `/presets/`, and `GET /api/presets` then lists the new slug

#### Scenario: Corrupt bundle
- **WHEN** the body is a valid bundle with one payload byte flipped
- **THEN** the response is 422 with `code: "crc_mismatch"` and nothing is written

#### Scenario: Concurrent scans
- **WHEN** a second scan is posted while the first is still processing
- **THEN** the second returns 429 with a `Retry-After` header and the first completes normally

### Requirement: Scan presets are usable by the toolpath editor
A scan preset written by the route SHALL be selectable through the existing `mesh_path` resolution (inside `presets/`) and SHALL NOT require any change to `static/`. `.gitignore` SHALL exclude `presets/scan_*` so user scans are not committed by accident.

#### Scenario: Selectable as a mesh path
- **WHEN** `SimulationRequest.mesh_path` is set to `scan_<id>.stl` after a successful upload
- **THEN** `_resolve_preset_mesh` accepts it

#### Scenario: Scans are ignored by git
- **WHEN** `git check-ignore presets/scan_20261208_153012_ab12cd.stl` runs
- **THEN** it reports the path as ignored, while `presets/demo_head.stl` is not

### Requirement: server.py stays inside the module budget
The route and its import SHALL fit in `server.py` without raising it above 700 lines and without adding a size-budget exemption; headroom SHALL come from whitespace-only compaction of module-level constants, which changes no AST.

#### Scenario: Structure guards stay green
- **WHEN** `tests/test_module_structure.py` runs after the change
- **THEN** it passes with `server.py` at or under 700 lines, `server_support/scan_upload.py` importing in isolation under `python -I`, and no `@app` route defined outside `server.py`

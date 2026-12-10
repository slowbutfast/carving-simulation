## ADDED Requirements

### Requirement: Headless precheck worker command without meshing
`static/wax_worker.js` SHALL handle `{ type: 'precheck', requestId }` by resetting to frame 0, sweeping `carveRange` across all loaded frames with `auditAll: false` in chunks without calling `meshDirtyChunks()` or storing snapshots, posting `{ type: 'precheck_progress', requestId, index, frames }`, resetting back to an uncarved frame 0, and posting `{ type: 'precheck_done', requestId, clean, collision, frames }`. `static/wax_sdf.js` SHALL expose `precheck({ onProgress })` returning a Promise that resolves cleanly and aborts any superseded pending precheck on `setPath`, `setStock`, or `dispose`.

#### Scenario: Clean trajectory precheck emits no meshes and resets to frame 0
- **WHEN** `{ type: 'precheck', requestId }` runs on a collision-free trajectory
- **THEN** `precheck_done` reports `clean: true, collision: null`, zero `meshes` messages are emitted during the sweep, and the worker SDF is restored to frame 0

#### Scenario: Colliding trajectory precheck fails fast and restores frame 0
- **WHEN** `{ type: 'precheck', requestId }` runs on a trajectory with a buried shaft
- **THEN** `precheck_done` reports `clean: false` with `collision.code === 'SHANK_COLLISION'` and `collision.body === 'shaft'`, zero `meshes` messages are emitted, and the worker SDF is restored to frame 0

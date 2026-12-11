# upfront-collision-audit Specification

## Purpose
Define upfront volumetric collision auditing across both backend toolpath generation (`toolpath/sdf_audit.py`) and headless pre-play worker verification so `SHANK_COLLISION` and `RAPID_COLLISION` fail fast before playback begins.

## Requirements

### Requirement: Backend volumetric SDF collision audit during generation
`toolpath/sdf_audit.py` SHALL replay the emitted trajectory in a 128³ float32 volumetric wax SDF matching `WaxSDFCore` (`stock_geometry.stock_signed_distance`, kerf-inflated blade subtraction, shaft/body/head sample rings, and `-0.5 * voxelSize` threshold) and report the first `SHANK_COLLISION` or `RAPID_COLLISION` with frame index, offending body, stage, pose, and signed distance. `toolpath/pipeline.py` SHALL run this audit during the `feed_class` progress band (preserving the measured phase-weight contract and cooperative `JobCancelled` propagation) and emit an `error` diagnostic plus collision-log run on any hit so `server.py` rejects the job with HTTP `422`.

#### Scenario: Buried shaft fails generation upfront with SHANK_COLLISION
- **WHEN** a trajectory places the unheated shaft inside uncut wax (`sdf < -0.5 * voxelSize`)
- **THEN** `audit_trajectory` returns a `SHANK_COLLISION` event naming `body: "shaft"` and negative `sdf_mm`, and `pipeline.py` emits an error diagnostic

#### Scenario: Rapid move through uncut stock fails upfront with RAPID_COLLISION
- **WHEN** a rapid move passes through uncarved wax
- **THEN** `audit_trajectory` returns a `RAPID_COLLISION` event naming the first offending body (`blade` or `shaft`)

#### Scenario: Clean top-down cut passes and respects stock_geometry single branching point
- **WHEN** heated cutting clears wax above the unheated shaft before descending
- **THEN** `audit_trajectory` returns `None`, and `toolpath/sdf_audit.py` delegates all stock dimensions and signed distances to `stock_geometry` without naming `R_stock_mm`, `X_stock_mm`, or `Y_stock_mm`

### Requirement: Headless pre-play worker audit before autonomous playback
Before starting autonomous playback, `sculptAndSimulate({ autoPlay: true, precheck: true })` SHALL run `view.wax.precheck({ onProgress })` while updating `#processing-overlay` to `"Checking collisions"`. If a collision is detected, the studio SHALL call `handleCollision(collision)` to surface the fault immediately and SHALL NOT start playback.

#### Scenario: Precheck collision blocks auto-play immediately
- **WHEN** `view.wax.precheck` resolves with `clean: false` and a `SHANK_COLLISION` record
- **THEN** the studio displays the fault diagnostic at frame 0, skips `play()`, and releases the Auto-Carve busy lease

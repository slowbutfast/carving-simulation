## ADDED Requirements

### Requirement: Tilted roughing stays within frame and resource budgets
With `toolpath.rough_tilt` enabled, the `demo` preset on the sculpted base_head and on `head_2` SHALL produce at most `api.max_frames` (250,000) frames. The short-stock fixture SHALL generate within the default-tier budget (`peak_rss_mb ≤ 1536`, `wall_s ≤ 600` for the whole tier). Generation wall time for `head_2` `demo` SHALL be recorded before and after this change with `scripts/compare_metrics.py`, and the increase SHALL be reported in `verification.md`.

#### Scenario: Demo stays under the frame cap
- **WHEN** the heavy tier generates `base_head` and `head_2` `demo` with tilted roughing enabled
- **THEN** neither raises `FRAME_CAP_EXCEEDED`, and their frame counts are recorded in the re-captured golden records

#### Scenario: Default tier stays in budget
- **WHEN** `scripts/safe-test.sh` runs the default tier after this change
- **THEN** it exits 0 with `peak_rss_mb ≤ 1536` and `wall_s ≤ 600`

> [!NOTE]
> This document specifies **technical system architecture only** (data flow, storage, APIs, concurrency, state synchronization, and security).
> All visual, aesthetic, and UI design decisions (colors, typography, component styling, responsive layout) must be defined in `design.md`.

## Context

After `toolpath-path-builder`, every stage emits through `PathBuilder`, and `pipeline` concatenates the stages' `as_lists()`. The rig and the readouts already follow `frame.phi`. Nothing in the path varies φ until finishing.

## System Architecture Diagram

```mermaid
sequenceDiagram
  participant P as pipeline
  participant T as tilt_check.build_tilt_check
  participant R as roughing.build_roughing
  participant F as finishing.build_finishing
  P->>T: config, collector (if toolpath.tilt_check)
  T-->>P: PathBuilder [stage tilt_check]
  P->>R: mesh, cfg, params
  R-->>P: PathBuilder [roughing*, first = home pose]
  P->>F: ...
  P->>P: concat → resample (φ-only segments sampled by heated-region displacement) → trajectory
```

## Goals / Non-Goals

**Goals:**
- Tilt is visible within the first ~3 s of every path.
- A provably clear sweep.
- Re-captured goldens with provenance.

**Non-Goals:**
- Tilt during cutting (change 4).
- Physical servo output.
- UI changes.

## Technical Decisions

1. **Hold the joints, not the wax tip.**
   - Compute `j0 = _joint(r_s0, 0, z_s0, 0)` once, then emit `{r: j0.r, theta: 0, h: j0.h, phi: φ_k}` for each φ_k.
   - With `x = h2 = 0` and `p = 60`, the tip stays at z ≥ 126 (research.md).
   - Emit through a new `PathBuilder.move_joint(joint, *, stage, rapid)`, which validates the raw joint. This is a small API addition, because `move`/`move_tip` take wax poses.
2. **φ schedule.**
   - `[0, −s, …, phi_lo, …, phi_hi, …, s, 0]` in steps of `s = tilt_check_step_deg`, with the limits included exactly. Duplicate points at the reversals are dropped.
   - Steps are explicit, rather than relying on resampling, so the joint list itself shows the sweep, for tests and the collision log.
3. **Placement.** The sweep is prepended before `build_roughing`.
   - Roughing's first move is its home pose, the same `r_s` and θ = 0 at `z_s = H_stock`. So the transition is a 6 mm descent at φ = 0, which needs no extra link.
   - `rough_last_theta` threading is unaffected, because the sweep is at θ = 0.
4. **Gouge and feed handling.**
   - `tilt_check` uses `GOUGE_LINK_STRIDE`.
   - It is excluded from the feed-direction classification (it is not a cut), the same way `*_link` stages are today, because `pipeline.py:191` checks the cut-stage tuple.
5. **Clearance proof.** A test evaluates `tool_model` body and heated samples for every sweep frame against an analytic stock cylinder. The geometry is analytic, so it's cheap.
6. **Golden re-capture.**
   - `scripts/extract_golden.py` gains `--change`.
   - Metrics come from `tests/_phase_probe.py` (`RUN_PHASE_PROBE=1 PROBE_TARGET=<t> PROBE_LABEL=after PHASE_PROBE_OUT=openspec/changes/<change>/metrics-after-<t>-1.json`, run through `scripts/safe-test.sh`), then `scripts/extract_golden.py after --change <change>`.

## Risks / Trade-offs

- [The tilt-head hull hits something the analytic test doesn't model, such as the arm] → The browser smoke and worker audit (`scripts/audit_collisions.mjs`) run on the new path during verification.
- [Wrong servo sign on hardware] → Out of scope for the sim. The sweep's documented order (negative first) lets an observer tell the sign from the first motion.
- [Goldens change for a cosmetic stage] → Accepted. The re-capture is gated behind the behaviour tests and records its provenance.

## Migration & Rollback Plan

Setting `toolpath.tilt_check: false` restores the previous path, apart from the re-captured goldens, which would need a revert. To roll back fully, revert the commit, including the fixtures.

## Source material

**2026-12-04, owner:**

> "i think carving away a bunch of material to essentially shave off a plane is very pointless and wastes time/material. can you instead propose a change where … the nose or like the furthest upward point of the model is at the top so that it essentially … resets the model to print as high up as possible so that we don't have to spend time essentially like bringing the model down"

**2026-12-04, design response (this session):**
- Top-anchored placement: the highest point sits at `H_stock − top_margin`.
- A relief floor at `z_top − relief_depth_mm`, below which nothing is carved.
- The axis placed on a flat patch rather than the nose.
- Default relief depth: about 30–40 mm.

**2026-12-04, owner:** "deleting it is fine. and that default looks good. ff the specs for the change."

This is change 2 of 3: `stock-shape-box` → `demo-head-preset` → `fixed-wrist-3dof`.

### Raised but not acted on

- **Moving the orbit axis onto the flattest patch by default.** Measured below: it costs about 20% of the scale for a small flatness gain. The axis offset is configurable, and the default stays centred.
- **Landmarks for demo_head.** None exist, so the sculpt sliders stay disabled through the existing `SCULPT_SLIDERS_IGNORED` path.
- **Making demo_head the default target.** That happens in `fixed-wrist-3dof`.

## Glossary

| Term | Means | Does NOT mean |
| :--- | :--- | :--- |
| Normalized preset | `presets/demo_head.stl` as committed: decimated, the XY footprint bbox centred on the origin, the flat back on z = 0, the face toward +Z, raw source scale (mm). | The placed target the generator carves. |
| Placement | A runtime transform, normalized preset → placed target, computed from the current stock: axis offset, fit scale, top anchor, then a relief-floor slice. | An importer transform baked into the file. |
| Top anchor | Translating in z so the highest vertex sits at `H_stock − top_margin_mm`. | Seating the base on `z_plinth` (today's head_2 rule). |
| Relief depth | `relief_depth_mm`: the vertical extent carved below the top anchor. | The bust's full height. |
| Relief floor | `z_floor = z_top − relief_depth_mm`. The placed target is sliced and capped here, and nothing below it is carved. | `z_plinth`. The floor must be ≥ `z_plinth`. |
| Axis offset | `axis_xy_mm`: the point in normalized-preset XY that lands on the orbit axis. Default `[0, 0]`, the footprint centre. | A stock offset. The stock stays centred. |
| Fit scale | The largest uniform scale that keeps the offset footprint inside the stock shrunk by `fit_margin_mm` (default `finish_allowance_mm`). | A z-driven scale. Height doesn't bound it, because the floor slice discards what lies below. |

## External research

None. Decimation uses `fast_simplification` (MIT, via `trimesh.Trimesh.simplify_quadric_decimation`) in the import tool only.

## Candidate tech

| Option | Decision | Reason | Date |
| :--- | :--- | :--- | :--- |
| Runtime placement from a sidecar `placement` block | Adopted | It stays correct when the user changes stock in the UI, or selects the preset through `mesh_path`. A baked placement would trip `STOCK_BOUNDS_EXCEEDED` on any stock change. | 2026-12-04 |
| Offline decimation in `scripts/import_head_mesh.py`, with `fast_simplification` in `requirements-cad.txt` | Adopted | Keeps the runtime and test lanes free of a new dependency, and the committed preset is small. | 2026-12-04 |
| Shipping all 77,886 faces | Rejected | That is 300× head_2. The cost lands on inside tests, ray casts and payload size, and the extra detail is below voxel resolution (about 0.94 mm). | 2026-12-04 |
| Auto-placing the axis on the flattest patch | Rejected as the default | It shrinks the scale from 0.63 to about 0.50 for 1.99 → 1.30 mm of height change in the blade footprint (Verified facts). | 2026-12-04 |

## Patterns adopted

- The `presets/head_2.json` sidecar pattern (source sha256 and transform) extends to `presets/demo_head.json`, which adds `decimation` and `placement` blocks.
- `trimesh.intersections.slice_plane(..., cap=True)` for the relief floor.

## Verified facts

| Claim | Value | How verified | Date | Volatility |
| :--- | :--- | :--- | :--- | :--- |
| The source mesh | 77,886 faces, watertight; extents 154.0 × 180.6 × 123.2 mm; bounds x [−75.6, 78.5], y [−88.1, 92.5], z [0, 123.2]; top vertex (−1.4, 0.4, 123.2) | `.venv/bin/python -I`, `trimesh.load('assets/demo_head.stl')` | 2026-12-04 | stable |
| It's already face-up, with its long axis on Y | Chin at −Y, crown at +Y, flat back on z = 0 (the pasted plan; confirmed by the bounds) | Same script | 2026-12-04 | stable |
| The source asset is not tracked | `.gitignore:37 assets/*.stl` | `git check-ignore -v` | 2026-12-04 | stable |
| No decimation backend is installed | `fast_simplification` and `open3d` are both missing in `.venv` | Import attempt | 2026-12-04 | decays |
| Fit scale, centred, for a 100 × 120 box with a 1.5 mm margin | `min(97/154, 117/180.6) = 0.630` → about 97 × 114 mm footprint | Arithmetic from the bounds | 2026-12-04 | decays (stock) |
| Flatness at the axis, centred | The top surface varies by 1.99 mm within a 4 mm (placed) radius of the footprint centre | Downward ray heightmap on a 2 mm raw grid, scale 0.63 | 2026-12-04 | stable |
| The flattest candidates are off-centre | (0, −24) raw: 1.30 mm; (28, 22) raw: 0.88 mm | Same script | 2026-12-04 | stable |
| What an offset to (0, −24) costs | Fit scale ≤ 58.5/116.5 = 0.50 | Arithmetic | 2026-12-04 | decays |
| The relief floor clears the plinth with the defaults | H 56 − 0.5 − 35 = 20.5 ≥ `z_plinth` 10 | Arithmetic | 2026-12-04 | decays |
| A vertical tip reaches the floor | `z_s ≥ h_min − p = 71.0091 − 60 = 11.0` | `machine_config.load_config()` | 2026-12-02 | decays |

## Unverified assumptions

- **Licence and provenance of `assets/demo_head.stl`.** Unknown. The sidecar records `licence: "unverified"` until the owner supplies it; this costs one question to the owner.
- **10,000 faces keep the Hausdorff deviation ≤ 0.3 mm (raw).** Checked by the importer at run time, which fails otherwise.
- **The physical block is 100 (X) × 120 (Y) × 56 mm.** Same open item as in `stock-shape-box`.

## Superseded claims

- *Pasted plan:* "rotate +90° around Z so chin-to-crown aligns with X". **Superseded.** The source already has its long axis on Y, and Y is the safe direction given `r_min = −51`. No rotation.
- *Pasted plan:* "uniform scale to fit inside stock minus finish_allowance_mm and z_plinth_mm". **Superseded.** Height no longer bounds the scale, because the relief floor slice discards everything below `z_floor`.

## Links out

- `openspec/changes/stock-shape-box/` (prerequisite: the box helpers)
- `openspec/specs/face-sculpt-sim/spec.md`, Requirement "Pre-normalized default target head mesh (`head_2`) with mesh-keyed landmarks"

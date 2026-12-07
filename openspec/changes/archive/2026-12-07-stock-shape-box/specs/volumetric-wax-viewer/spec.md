## MODIFIED Requirements

### Requirement: Chunked volumetric SDF wax subtraction with undercut and scrub support
The web viewer SHALL represent the wax stock, seated on the stock seat plane `z = 0`, in a Web Worker (`wax_worker.js` wrapping `wax_sdf_core.js`) as a 3D float32 grid (default `128³`, partitioned into `16³` chunks). The stock is a cylinder (`R_stock`, `H_stock`) or an axis-aligned box (`X_stock` × `Y_stock` × `H_stock`, centred on the orbit axis), selected by the payload's `config.stock.shape` (default `cylinder`).

The grid is initialised to the exact Euclidean SDF of that shape (`cylinderSDF` or `boxSDF`) for $z \in [0, H_{\text{stock}}]$, with $\ge 2$ voxels of exterior padding on all sides. The grid span is `max(2·R_stock, H_stock)` for a cylinder and `max(X_stock, Y_stock, H_stock)` for a box. `query()` outside the modified region SHALL return the same analytic shape SDF.

Each step SHALL subtract the **blade heated region**: the oriented prism (`blade_thickness_mm` × `blade_width_mm` × `heated_length_mm`) in the tool frame $(a_n, a_w, u)$, inflated by `melt_kerf_mm`, using `max(sdf, -d_heated)`. The worker SHALL:
- build the tool frame from the frame's `tool_axis_wax` and `theta_s` ($a_w = \hat{e}_\theta$)
- mark touched chunks and adjacent boundary-neighbor chunks dirty
- remesh via Marching Cubes with a 1-voxel apron and global SDF gradient normals

Periodic SDF snapshots SHALL allow backward and forward scrubbing without freezing the main thread.

#### Scenario: Undercut carving updates dirty chunks and neighbors without seams
- **WHEN** a $\phi$-tilted finishing segment sweeps beneath a nose or chin overhang across a chunk boundary
- **THEN** `wax_sdf_core.js` subtracts the tilted blade envelope, marks both the touched chunk and adjacent boundary-sharing chunks dirty, preserves upper overhang voxels (`sdf < 0` above the cavity within `1e-3` tolerance), and produces a seam-free Marching Cubes mesh

#### Scenario: Blade kerf is direction-dependent
- **WHEN** a single cutting move of 20 mm at φ = 0 is subtracted along $+\hat{e}_\theta$ in one grid and along $+\hat{e}_r$ in another
- **THEN** the carved slot width perpendicular to the motion is `blade_thickness_mm + 2·melt_kerf_mm` (± 1 voxel) for the θ move and `blade_width_mm + 2·melt_kerf_mm` (± 1 voxel) for the r move

#### Scenario: Scrubbing restores from nearest SDF snapshot
- **WHEN** the user drags the timeline scrubber backward or forward to an arbitrary percentage
- **THEN** the rig updates immediately while the Web Worker restores the nearest preceding SDF snapshot and replays intervening steps asynchronously

#### Scenario: Box stock initialises exactly
- **WHEN** a `WaxSDFCore` is created with `shape: "box"`, `X_stock: 100`, `Y_stock: 120`, `H_stock: 56`
- **THEN** grid samples match `boxSDF` within 1e-3 at face centres, edges and corners, the initial mesh is a box of those dimensions within one voxel, and the Python `stock_signed_distance` agrees with `boxSDF` within 1e-6 on a shared point set

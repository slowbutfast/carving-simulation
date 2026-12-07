## MODIFIED Requirements

### Requirement: Watertight parametric facial deformation with stock containment
The system SHALL bundle a procedurally generated, watertight `presets/base_head.stl` (facing `+X` at $\theta = 0$, seated on a cylindrical plinth $z \in [0, z_{\text{plinth}}]$) with `presets/base_head_landmarks.json`. `apply_facial_modifications` SHALL apply smooth `scipy.spatial.cKDTree` RBF/Gaussian normal deformations (`nose`, `brow`, `cheeks`, `jaw`, `chin`), bounded by a per-landmark max displacement guard to prevent self-intersection. It SHALL preserve watertightness, positive volume, and **shape-aware stock containment**: every vertex SHALL satisfy `stock_geometry.stock_contains_points(v, stock, allowance=finish_allowance_mm)`. For a cylinder that means $r \le R_{\text{stock}} - \text{finish\_allowance\_mm}$; for a box, $|x| \le X/2 - \text{allowance}$ and $|y| \le Y/2 - \text{allowance}$; for both, $z \in [0, H_{\text{stock}}]$.

#### Scenario: Facial slider deformation preserves watertightness and non-self-intersection
- **WHEN** non-zero facial modification parameters are applied to `presets/base_head.stl`
- **THEN** the output mesh remains a closed, positive-volume, non-self-intersecting `trimesh.Trimesh` contained in the stock shrunk by `finish_allowance_mm`

#### Scenario: Out-of-stock deformation returns structured error
- **WHEN** facial parameters or stock dimensions cause the sculpted mesh to leave the shrunk stock
- **THEN** the system returns a `STOCK_BOUNDS_EXCEEDED` diagnostic instead of silently clipping the face, naming the axis (`r` for a cylinder; `x` or `y` for a box; `z` for either) and the worst value

#### Scenario: Box containment uses the faces, not a radius
- **WHEN** a mesh vertex lies at (49, 0, 30) inside a 100 × 120 × 56 box with allowance 1.5
- **THEN** `STOCK_BOUNDS_EXCEEDED` is reported with `axis: "x"`, while a vertex at (40, 55, 30), radius 68 but inside both face bounds, is accepted

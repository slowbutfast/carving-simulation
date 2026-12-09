## Source material

### 2026-12-08, owner (verbatim)

> i'm thinking of developing a standalone IOS app that levereages the front facing camera and lidar sensor to scan faces that can be printed on the machine. at a high level, i just want it to 1. be loadable on iphone 2. connect to a local version of the app, run on a mac 3. scan a face that can printed as a face-up model face on the carving machine, using the built in toolpath editor.
>
> i haven't developed apps for IOS before, but the app doesn't have to do anything more than those three stated features. can you research this project's feasability, propose a design, and explain the process of developing an IOS app

> will this app have enough fidelity to scan facial expressions (e.g., broadly happy, sad, mad, etc)? of course, when translated into a textureless, single color expression that'll lead to issues, but is it enough?

> in terms of organization, should we organize the project as being in this repo as well?

Conclusions reached in that conversation and carried into this change:

- The iPhone work and the Mac work are split into two changes. This change is the **Mac side only**: the bundle format, the fusion pipeline, the upload endpoint and a golden fixture. The Swift capture app is a follow-up change that consumes the contract defined here.
- The app lives in this repo under `ios/`; the contract is pinned by one golden fixture bundle read by Python and (later) Swift.
- The phone is a dumb capture device. All geometry runs on the Mac, in numpy, testable on Linux with synthetic depth.
- Expressions are in scope as "broad" expressions held still for 2-3 s. Subtle ones (fine brow folds, nasolabial creases) are expected to be limited by the carver, not the scan.

### Raised but not acted on

| Raised | Why not in this change |
| :--- | :--- |
| The Swift/ARKit capture app | Second change. Needs Xcode and a physical Face ID iPhone, neither available in the Linux sandbox. This change defines what it must emit. |
| LiDAR (rear camera) | The front camera has no LiDAR; TrueDepth is the front sensor. Rear LiDAR is lower-resolution and not selfie-usable. Not a target. |
| Full-head scan / multi-view stitching | `place_target` slices a 35 mm relief from the top, so a frontal view covers the carved region. Stitching is cost with no payoff here. |
| Bonjour / zeroconf discovery | Manual `http://<host>.local:8000` entry is enough for v1. |
| On-device meshing | Slower to iterate and untestable here; rejected in favour of Mac-side numpy. |
| XcodeGen / `project.yml` | Only if `.pbxproj` merges become a problem. Belongs to the iOS change. |
| Expression blendshape gating | Capture-time concern. This change only reserves a metadata field for it. |
| Teeth / open-mouth interior | A relief grid cannot represent undercuts. Documented limitation, not solved. |

## Glossary

| Term | Means | Does NOT mean |
| :--- | :--- | :--- |
| TrueDepth | The front-facing structured-light depth system on Face ID iPhones | LiDAR. LiDAR is the rear sensor on Pro models. |
| Capture bundle | The single binary file the phone uploads: header plus N depth frames with intrinsics and poses | A 3MF/ZIP package; it is a private, versioned format defined in this change |
| Depth frame | One 640x480-ish Float32 depth map in metres, with its intrinsics and the two poses | A colour image; no colour is transmitted |
| Face space | Coordinate frame of `ARFaceAnchor` (origin at the head centre, +Z out of the face, +Y up, right-handed so +X is to the subject's left; the axis directions are derived from that handedness, not read from Apple's docs) | The machine frame (`+Z up, origin on the orbit axis`) or the preset frame (min z = 0) |
| Relief grid | The fused 2D array of face-space heights `h(x, y)` that this change builds from depth | `toolpath/heightmap.py`. That module samples a *finished mesh* into a grid for carving; ours goes the other direction (depth -> mesh). Never import one from the other. |
| Fusion | Per-cell median of unprojected depth across frames, after registering each frame into face space | Mesh fusion / TSDF / ICP; no iterative alignment is done |
| Floor | The flat back plane of the extruded solid at `z = 0` | `z_floor` in `target_placement`, which is the relief slice plane `z_top - relief_depth_mm` |
| Scan preset | `presets/scan_<id>.stl` plus `presets/scan_<id>.json`, produced by this pipeline | A bundled preset such as `base_head`/`demo_head`; it is user data, not shipped |
| Face mask | The oval region of the grid kept as face; cells outside taper to the floor | The `ARFaceGeometry` mesh itself; it is only used to derive the mask outline |
| Relief depth | `placement.relief_depth_mm`, how far down from the highest point the carve goes (default 35) | The physical depth of the face in the scan (about 90 mm nose to ear) |

## External research

Web results below are search-engine snippets; the pages themselves were not opened (see Verified facts for how each claim is scoped).

| Source | What it establishes | Licence | Accessed |
| :--- | :--- | :--- | :--- |
| developer.apple.com/documentation/arkit/arframe/captureddepthdata | Depth map on `ARFrame` is available only in face-tracking experiences on the front TrueDepth camera, and may be `nil` when no depth was captured with the current colour frame (depth runs at a different rate) | Apple docs, reference only | 2026-12-08 |
| ar5iv.labs.arxiv.org/html/2201.10865 | Reports a 640x480 depth image on all devices tested | Paper, reference only | 2026-12-08 |
| developer.apple.com/forums/thread/705865 | Thread titled "Unwanted smoothing in AVDepthData on iPhone 13 (not evident in iPhone 12)"; only the title was read | Forum, reference only | 2026-12-08 |
| developer.apple.com/support/compare-memberships | Free-tier provisioning profiles expire after 7 days; 3 apps per device limit | Apple docs, reference only | 2026-12-08 |
| Search for `NSLocalNetworkUsageDescription` / `NSAllowsLocalNetworking` | **Failed lookup.** Returned nothing on the local-network/ATS half. Whether `NSAllowsLocalNetworking` covers raw IPs is unresolved; belongs to the iOS change. | n/a | 2026-12-08 |

## Candidate tech

| Option | Decision | Reason | Date |
| :--- | :--- | :--- | :--- |
| numpy + scipy fusion on the Mac | Adopted | Already dependencies (`numpy>=1.24`, `scipy>=1.10`); testable on Linux with synthetic depth | 2026-12-08 |
| trimesh for solid assembly and validation | Adopted | Pinned `trimesh>=5.2,<5.3`; the preset importers already use it | 2026-12-08 |
| Reuse `scripts/_import_stl.py` helpers (`normalize_stl`, `_require_solid`, `_atomic_export`, `_atomic_write_text`, `DEFAULT_PLACEMENT`, `validate_source_meta`) | Adopted | One definition of "valid preset"; the sidecar schema cannot drift | 2026-12-08 |
| Run decimation, normalisation and the atomic write through `scripts._import_stl.import_stl` | Adopted (reverses an earlier rejection, see Superseded claims) | The preset face-count class is 10k so the toolpath's mesh queries stay fast; a 0.75 mm grid solid is about 100k faces. `import_stl` already decimates, gates on Hausdorff, normalises and writes STL plus sidecar atomically. Needs one backward-compatible kwarg so the sidecar `source` names the bundle, not a temp STL. | 2026-12-08 |
| `fastapi` body streaming for the upload | Adopted | Already a dependency; raw `application/octet-stream` body avoids a multipart parse of tens of MB | 2026-12-08 |
| Open3D / TSDF fusion | Rejected | New heavy dependency; the single-view relief needs only a median | 2026-12-08 |
| APIRouter in `server_support/` | Rejected | Guard `server_placement_problems` forbids `@app` routes outside `server.py`; the route stays in `server.py`, logic goes to a helper module | 2026-12-08 |
| JSON/base64 bundle | Rejected | +33% size against a 50 MB cap; binary header plus raw arrays chosen | 2026-12-08 |

## Patterns adopted

- **Importer pattern** (`scripts/_import_stl.py`): validate everything, then write STL and sidecar atomically, nothing written on failure. Lands in `scan_relief.write_scan_preset`.
- **Sidecar provenance** (`validate_source_meta` allow-list, `source.sha256`): the bundle's SHA-256 is recorded as the source, with `subject` and `consent` fields, so a scan preset carries the same provenance as `demo_head.json`.
- **`mount_three` single-line wiring** (`server_support/vendor.py`): helper logic lives in `server_support/`, `server.py` only calls it.
- **Golden-fixture pinning** (`tests/fixtures/*.json`, `tests/_golden.py`): the bundle format is pinned by one checked-in fixture.
- **Env-flag gating of a write path**: new here; mirrors how the project treats Vercel as a read-only deployment (see `mesh_formats.py` docstring on absent deps).

## Verified facts

| Claim | Value | How verified | Date | Volatility |
| :--- | :--- | :--- | :--- | :--- |
| `/api/presets` lists every `presets/*.stl` | Yes; slug is the stem, label falls back to the title-cased slug | Read `server.py:175-204` | 2026-12-08 | stable |
| `SimulationRequest.mesh_path` resolves only inside `presets/` | Yes, HTTP 422 on traversal | Read `server.py:130-145`, `server_support/models.py:44-45` | 2026-12-08 | stable |
| `/presets` is a static mount of `presets/` | Yes, mounted only if the directory exists at import time | Read `server.py:693-694` | 2026-12-08 | stable |
| Preset sidecar schema | `mesh`, `source{path,sha256,licence,generator,...,subject,consent}`, `decimation`, `transform.translation_mm`, `placement{mode,relief_depth_mm,top_margin_mm,axis_xy_mm,fit_margin_mm}` | Read `presets/demo_head.json` and `scripts/_import_stl.py:55-70,203-284` | 2026-12-08 | stable |
| `place_target` fit-scales XY uniformly, so metric scale is not required | Uniform scale from the XY convex hull against the stock; relief height not a bound | Read `target_placement.py:1-24,86-135` | 2026-12-08 | stable |
| Default relief depth | 35 mm, top margin 0.5 mm | Read `target_placement.py:36-38`, `demo_head.json` | 2026-12-08 | stable |
| Normalised preset contract | XY bbox centred, min z = 0, no rotation, watertight, winding-consistent, positive volume | Read `scripts/_import_stl.py:103-112,169-192` | 2026-12-08 | stable |
| `server.py` is exactly at the module size budget | 700 lines, budget 700 (a file fails only when over) | `wc -l server.py`; read `tests/test_module_structure.py:46-47,~85-96` | 2026-12-08 | decays on any edit |
| Endpoints must stay in `server.py` | `server_placement_problems` fails if any `server_support/*.py` defines an `@app` route | Read `tests/test_module_structure.py:390-408` | 2026-12-08 | stable |
| Spec text agrees | "`server.py` SHALL keep `app`, every endpoint ... Only pure helpers MAY move to `server_support/`" | Read `openspec/specs/module-structure/spec.md` | 2026-12-08 | stable |
| `server_support` modules must import in isolation | Every module imports alone under `python -I` | Read `tests/test_module_structure.py:48,199-204` | 2026-12-08 | stable |
| Constants block in `server.py` has spare blank lines | Single assignments at lines 64-80 are separated by two blank lines each; collapsing them frees about 7 lines with zero AST change | Read `server.py:62-82` with `cat -A` | 2026-12-08 | decays |
| Upload cap and formats | `MAX_UPLOAD_BYTES = 50 MiB`; `.stl .obj .3mf` | Read `server.py:73-80` | 2026-12-08 | stable |
| `kintsugi.validate_and_load_mesh` is not in the repo | Referenced only in a `mesh_formats.py` docstring; no such module | `grep -rn kintsugi --include=*.py` returned that one hit | 2026-12-08 | stable |
| `toolpath/heightmap.py` exists and samples a mesh into a grid | `heightmap.build(mesh, cfg, z_floor)` | Read `toolpath/pipeline.py:19,114-118` | 2026-12-08 | stable |
| Test runner policy | Every run through `scripts/safe-test.sh`; peak RSS <= 1536 MB, wall <= 600 s for the default tier | Read `AGENTS.md` | 2026-12-08 | stable |
| Project venv has numpy, scipy, trimesh, fastapi | Present under `.venv` | `ls .venv/lib/*/site-packages` | 2026-12-08 | decays |
| ARKit depth is face-tracking-only and can be `nil` | As stated by Apple's `capturedDepthData` page | Search snippet of the Apple page; page not opened | 2026-12-08 | stable |

## Unverified assumptions

| Assumption | Cost to check |
| :--- | :--- |
| TrueDepth depth is 640x480 on current Face ID iPhones | One real capture on the owner's phone (iOS change) |
| Single-frame depth noise is about 1 mm at 25-50 cm | Needs real frames; sets the median frame count default (30). If wrong, only the default changes. |
| About 0.6-0.7 mm per pixel at face distance | Arithmetic from assumed intrinsics; confirm from the real calibration data |
| Depth intrinsics are referenced to a different image size than the depth map and need rescaling | Read `AVCameraCalibrationData.intrinsicMatrixReferenceDimensions` on-device. The bundle carries the reference dimensions so the Mac does the rescale either way. |
| `AVDepthData` smoothing can be disabled on newer iPhones | On-device check; if not, fusion still works but is less sharp |
| A typical expression (smile, frown, furrow) has 3-10 mm of relief | Eyeball from scans; verified only by carving wax |
| Median over about 30 frames removes speckle without erasing a 3 mm brow furrow | Synthetic fixtures give a bound; real scans decide |
| The relief grid at 0.75 mm pitch over a ~140 mm window stays under the 10k-face-class memory budget | Compute in design; test in default tier (RSS cap 1536 MB) |
| `place_target` rejects `z_floor < z_plinth` (10 mm); the default stock gives `z_floor = 55.5 - 35 = 20.5` | Read `target_placement.py:200-206`; the arithmetic assumes the default 56 mm stock and 35 mm relief; re-check if the owner changes either |
| `scripts/` is not a package and may be absent from a hosted deployment | `scripts/__init__.py` does not exist (namespace import works, tests use `from scripts import ...`); whether Vercel ships `scripts/` was not checked, so the helper imports it lazily inside the handler |
| A route registered always at top level counts for the `@app` guard (`_route_names` walks only `tree.body`; read at `tests/test_module_structure.py:376-387`); the remaining unknown is the final line count after the edit, settled by running the guard | Run `tests/test_module_structure.py` after adding it |
| Hair and ear returns can be masked out with a face-oval crop | Depends on a good mask source; synthetic masks in tests, real masks later |

## Superseded claims

| Believed | Why wrong | Replaced by |
| :--- | :--- | :--- |
| "Front camera and lidar" scan the face | The front camera uses TrueDepth; LiDAR is rear-only | TrueDepth only |
| An upload endpoint can sit in a `server_support` router | `tests/test_module_structure.py` forbids `@app` routes there, and the spec says endpoints stay in `server.py` | Route in `server.py`, logic in `server_support/scan_upload.py` |
| The browser's uploaded mesh reaches the sim | Not established. The server API takes only a `presets/` path; what the browser does with an upload after parsing was not traced. | Scans are written into `presets/` so the existing preset path is the only integration |
| `ARFaceGeometry` gives the face shape | It is a fitted 1,220-vertex template, not a scan | Depth map for geometry; `ARFaceGeometry` only for pose and mask outline |
| Decimation via `import_stl` is redundant for a grid-built solid | A 0.75 mm grid solid is about 100k faces; presets are held to 10k so toolpath mesh queries stay fast, and `import_stl` already carries the Hausdorff gate and atomic write | Reuse `import_stl` with a provenance override kwarg (see Candidate tech) |
| Solid thickness follows the scan | `place_target` scales Z by the XY fit scale (`vertices[:,2] * scale`) and slices at `z_top - relief_depth_mm` after scaling, so a thin solid can fall entirely above the slice plane | Fixed base thickness (default 90 mm) so the slice always has material to cut, see architecture |

## Links out

- Preset importers: `scripts/import_head_mesh.py`, `scripts/_import_stl.py`
- Placement: `target_placement.py`, `stock_geometry.py`
- Server: `server.py`, `server_support/models.py`, `server_support/vendor.py`
- Structure guard: `tests/test_module_structure.py`, `openspec/specs/module-structure/spec.md`
- Test policy: `AGENTS.md`, `scripts/safe-test.sh`, `tests/_tiers.py`
- Existing preset provenance example: `presets/demo_head.json`

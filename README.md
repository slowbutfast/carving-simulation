# Carving Simulation — 4-DOF Thermal CNC Wax Carver Digital Twin

Interactive 3D kinematic, facial-sculpting, and volumetric material-removal simulator for a custom **4-DOF Cylindrical Thermal CNC Wax Carver**. The machine is modelled from the owner's Fusion export (`assets/Wax+Face+Carver+v2.stp`): a static wax stock, an orbiting ring that carries the column, a Z carriage, a signed radial carriage, and a wrist-pitch joint with a heated rectangular blade (1.2 x 6.0 x 14.0 mm).

## Architecture

- **Backend (`Python` / `FastAPI`)**
  - `machine_geometry.json`: CAD-derived constants, travel evidence, tool geometry, link roles and provenance. Generated, never hand-edited.
  - `machine_config.json`: feeds, stock, presets and limits. It may narrow CAD travel but never widen it; unknown CAD travel fails closed unless an explicitly labelled fallback is configured.
  - `kinematics.py`: single-source-of-truth 4-DOF forward/inverse kinematics (orbit `theta`, signed `r` to the pivot, `h` to the pivot, `phi`) and singularity/limit diagnostics.
  - `tool_model.py`: the only runtime definition of the blade tool frame, heated-region SDF, support-function CC->CL placement, collision bodies and feed classification.
  - `face_sculpt.py`: smooth `scipy.spatial.cKDTree` RBF/Gaussian facial modifications on a base head mesh inside cylindrical wax stock bounds.
  - `toolpath_sim.py`: synthetic 4-DOF roughing + undercut-capable finishing trajectory generator sampled by heated-blade swept distance.
- **Frontend (`Three.js`)**
  - `CadCarverRig` loads `static/models/{static,orbit,z,radial,tilt,unassigned}.glb` and applies joint deltas without kinematic trigonometry.
  - `VolumetricWaxGrid` (chunked 3D SDF + Marching Cubes) supporting `phi`-axis undercuts, blade-box subtraction and current-stock rapid/shank collision checks.

## Setup

Runtime and tests (about 250 MB):

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -r requirements-dev.txt
npm install
```

CAD extraction (dev-only, needs network for about 100 MB of OCP wheels). The
server and the runtime tests never import OCP or read the STEP:

```bash
python3 -m venv .venv-cad
.venv-cad/bin/pip install -r requirements-cad.txt
```

Regenerate the committed CAD artifacts after a STEP revision:

```bash
.venv-cad/bin/python scripts/extract_machine.py
```

## Face scan pipeline

A Face ID iPhone (a follow-up iOS change) can post raw TrueDepth depth frames, or
you can import an AirDropped bundle with the CLI; either way the Mac does all the
geometry and writes a normal preset. The container is fixed by
[`specs/face-scan-capture-bundle/spec.md`](openspec/changes/add-face-scan-relief-pipeline/specs/face-scan-capture-bundle/spec.md):
`CSCN` magic, `u16` version 1, a JSON metadata block (`subject`, `consent` must
be `true`, `captured_at`, optional `expression`/`device`/`depth_mirrored`), the
face vertices, 1-60 frame records (depth map, intrinsics at a reference
resolution, `anchor_world_from_face` and `camera_world_from_camera`) and a
trailing CRC-32. Depth is CV-style (+Z forward), the poses are ARKit-style, and
only `depth_mirrored` is a reader-side switch. Import without a server:

```bash
.venv/bin/python scripts/scan_to_preset.py tests/fixtures/scan_bundle_golden.bin --out-dir presets/
```

The upload route is disabled unless both variables are set, and the token is a
shared secret that gates **only** this route (the rest of the API, including
simulation and `presets/`, has no authentication, so keep it on a trusted
network):

```bash
CARVER_ALLOW_SCAN_UPLOAD=1 CARVER_SCAN_TOKEN=<secret> .venv/bin/uvicorn server:app --host 0.0.0.0 --port 8000
curl -H "X-Scan-Token: <secret>" -H "Content-Type: application/octet-stream" \
  --data-binary @bundle.bin http://127.0.0.1:8000/api/scans
```

The result is a `presets/scan_*.{stl,json}` preset (git-ignored: personal
biometric data) that `GET /api/presets` lists and the editor places like any
other target. The relief is single-view: the face must face the camera, so open
mouths, undercuts and the back of the head are not captured.

## Model viewer

Open `http://<host>:8000/viewer.html` (or choose **File > 3D Model Viewer...**
in the studio) to look through the presets before a carve. `Left` / `Right`
cycle, drag orbits, the wheel zooms, `R` restores the default view and `L`
changes the raking light. The viewer shows the **raw preset solid**; the carve
scales and slices that model to the stock, so the placed target in the studio is
what is actually cut. A scan sent from the phone appears after a reload of the
viewer (it does not poll for new scans).

## iPhone app

The phone side lives in [`ios/`](ios/README.md): a small SwiftUI app plus the
`CarverScanKit` package that captures a TrueDepth burst, writes the `CSCN` v1
bundle and sends it to `POST /api/scans`. `ios/README.md` has the ordered
first-run steps and the two server variables (`CARVER_ALLOW_SCAN_UPLOAD` and
`CARVER_SCAN_TOKEN`). The app is built and run on the owner's Mac and iPhone; it
is not part of the Python test tier.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -v
node --test tests/test_wax_sdf.mjs tests/test_wax_worker.mjs tests/test_cad_rig.mjs
.venv-cad/bin/python -m unittest tests.test_machine_cad_extract -v
```

See [`HANDOFF.md`](HANDOFF.md) for the original architectural specification.

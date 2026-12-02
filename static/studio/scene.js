/** Three.js scene: renderer, camera, rig, wax grid, resize and render loop. */

import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { CadCarverRig } from '../cad_rig.js';
import { VolumetricWaxGrid } from '../wax_sdf.js';

import { DEFAULT_CONFIG, state, dom, view } from './context.js';
import {
  appendDiagnostic,
  handleCollision,
  handleWaxStatus,
  setStatusState,
} from './status.js';
import { tick } from './transport.js';

export function initScene() {
  view.renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
  view.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  view.renderer.outputColorSpace = THREE.SRGBColorSpace;
  view.renderer.toneMapping = THREE.ACESFilmicToneMapping;
  view.renderer.toneMappingExposure = 1.05;
  dom.viewport.appendChild(view.renderer.domElement);

  view.scene = new THREE.Scene();
  view.scene.background = new THREE.Color(0xf0ede0);

  view.camera = new THREE.PerspectiveCamera(38, 1, 0.5, 6000);
  view.camera.position.set(620, 430, 700);
  view.camera.up.set(0, 1, 0);

  view.controls = new OrbitControls(view.camera, view.renderer.domElement);
  view.controls.target.set(0, 60, 0);
  view.controls.enableDamping = true;
  view.controls.dampingFactor = 0.08;
  view.controls.screenSpacePanning = true;
  view.controls.minDistance = 120;
  view.controls.maxDistance = 2200;
  view.controls.update();

  // Three-point gallery lighting on a warm cream studio background.
  view.scene.add(new THREE.HemisphereLight(0xffffff, 0xdcd8cc, 1.15));
  const key = new THREE.DirectionalLight(0xfff4df, 2.1);
  key.position.set(240, 360, 220);
  view.scene.add(key);
  const fill = new THREE.DirectionalLight(0x9fc6ff, 0.9);
  fill.position.set(-240, 160, -220);
  view.scene.add(fill);
  const rim = new THREE.DirectionalLight(0xffd700, 0.8);
  rim.position.set(-160, 240, 180);
  view.scene.add(rim);

  const pmrem = new THREE.PMREMGenerator(view.renderer);
  view.scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
  pmrem.dispose();

  const grid = new THREE.GridHelper(1600, 80, 0xb8b4a6, 0xd0ccc0);
  grid.position.y = -141;
  grid.material.opacity = 0.4;
  grid.material.transparent = true;
  view.scene.add(grid);

  view.previewGroup = new THREE.Group();
  view.previewGroup.name = 'preview-group';
  view.scene.add(view.previewGroup);

  view.rig = new CadCarverRig(DEFAULT_CONFIG, {
    machineDetail: state.machineDetail,
    onEvent: handleRigEvent,
  });
  // CadCarverRig owns its own -90 deg X-rotated root; add it directly.
  view.scene.add(view.rig.root);

  view.wax = new VolumetricWaxGrid({
    rigRoot: view.rig.links.static,
    config: DEFAULT_CONFIG,
    gridN: 128,
    chunkSize: 16,
    onCollision: handleCollision,
    onStatus: handleWaxStatus,
  });
  view.wax.setVisible(Boolean(dom.showStock ? dom.showStock.checked : true));

  if (dom.machineDetailBtn) dom.machineDetailBtn.disabled = true;
  view.rig.ready.then(() => {
    if (dom.machineDetailBtn) dom.machineDetailBtn.disabled = false;
    applyMachineDetail();
    updateUnassignedNote();
    updateProvenance();
  });
  applyMachineDetail();

  if (typeof ResizeObserver !== 'undefined') {
    new ResizeObserver(() => resize()).observe(dom.viewport);
  }
  window.addEventListener('resize', resize);
  resize();
  view.renderer.setAnimationLoop(tick);
}

export function handleRigEvent(event) {
  if (!event) return;
  if (event.type === 'error') {
    // GLB_LOAD_FAILED must never crash the studio: fall back to the tool only.
    appendDiagnostic({
      code: event.code || 'GLB_LOAD_FAILED',
      severity: event.severity || 'warning',
      message: event.message || 'Machine model failed to load - showing tool only',
      count: 1,
    });
    setStatusState('WARNING', 'warning');
    if (dom.machineDetailBtn) dom.machineDetailBtn.disabled = false;
  }
  if (event.type === 'loaded') {
    if (dom.machineDetailBtn) dom.machineDetailBtn.disabled = false;
    updateUnassignedNote();
    updateProvenance();
  }
}

export function applyMachineDetail() {
  if (!view.rig) return;
  const mode = state.machineDetail === 'tool' ? 'tool' : 'full';
  view.rig.setMachineDetail(mode);
  if (dom.machineDetailBtn) {
    dom.machineDetailBtn.textContent =
      mode === 'full' ? 'Machine Detail: Full' : 'Machine Detail: Tool Only';
    dom.machineDetailBtn.setAttribute('aria-pressed', String(mode === 'tool'));
  }
}

export function updateUnassignedNote() {
  const note = dom['unassigned-note'];
  if (!view.rig || !note) return;
  const parts = view.rig.getProvenance().unassignedParts || [];
  if (!parts.length) {
    note.hidden = true;
    note.textContent = '';
    return;
  }
  note.hidden = false;
  const names = [...new Set(parts.map((part) => String(part).replace(/:\d+$/, '')))];
  note.textContent = `${parts.length} Unassigned parts not simulated: ${names.join(', ')}`;
  note.setAttribute('aria-pressed', String(!view.rig.ghostsVisible));
}

export function updateProvenance() {
  if (!view.rig) return;
  const provenance = view.rig.getProvenance();
  const sha = provenance.stepSha256 ? String(provenance.stepSha256).slice(0, 8) : '-';
  if (dom['provenance-step']) dom['provenance-step'].textContent = `STEP ${sha}`;
  if (dom['provenance-home']) {
    dom['provenance-home'].textContent = ` · home: ${
      provenance.homePose == null ? 'unset' : 'set'
    }`;
  }
}

export function resize() {
  if (!view.renderer || !view.camera || !dom.viewport) return;
  const width = Math.max(dom.viewport.clientWidth, 1);
  const height = Math.max(dom.viewport.clientHeight, 1);
  view.renderer.setSize(width, height, false);
  view.camera.aspect = width / height;
  view.camera.updateProjectionMatrix();
}

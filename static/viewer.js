/**
 * Model Manager page (`/viewer.html`).
 *
 * A separate page by design: the studio scene is +Y up and owns the simulation
 * rig, while presets are authored in the machine frame (+Z up).  This module
 * keeps the preview mesh untouched, sets `camera.up = (0, 0, 1)`, never polls,
 * and delegates model CRUD (import, rename, delete) to `viewer_manager.js`.
 * All arithmetic lives in `viewer_core.js`, which has no imports.
 */

import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { STLLoader } from 'three/addons/loaders/STLLoader.js';

import {
  LruCache,
  initialIndex,
  initialPose,
  keyAction,
  lightDirection,
  presetPath,
  refit,
  step,
  statusText,
} from './viewer_core.js';
import { categoryOf, createModelManager, labelOf } from './viewer_manager.js';

const CACHE_CAPACITY = 5;
const WAX_COLOR = 0xe8d595;
const STAGE_BACKGROUND = 0x3a6ea5;
const FORM_TAGS = new Set(['INPUT', 'SELECT', 'TEXTAREA']);

const stage = document.getElementById('viewer-stage');
const statusEl = document.getElementById('viewer-status');
const selectEl = document.getElementById('viewer-select');
const prevBtn = document.getElementById('viewer-prev');
const nextBtn = document.getElementById('viewer-next');
const resetBtn = document.getElementById('viewer-reset');
const lightBtn = document.getElementById('viewer-light');
const retryBtn = document.getElementById('viewer-retry');

// ---------------------------------------------------------------------------
// Scene: machine frame, Z up, one unchanged mesh
// ---------------------------------------------------------------------------

const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
renderer.outputColorSpace = THREE.SRGBColorSpace;
stage.appendChild(renderer.domElement);

const scene = new THREE.Scene();
scene.background = new THREE.Color(STAGE_BACKGROUND);

const camera = new THREE.PerspectiveCamera(38, 1, 0.1, 10000);
camera.up.set(0, 0, 1);
camera.position.set(0, -200, 120);

const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = !reducedMotion.matches;
controls.dampingFactor = 0.08;
controls.screenSpacePanning = true;
// The arrow keys cycle models, so OrbitControls must never listen to key events.
controls.update();

scene.add(new THREE.HemisphereLight(0xffffff, 0x8a8a7a, 0.55));
const keyLight = new THREE.DirectionalLight(0xffffff, 1.8);
scene.add(keyLight);
scene.add(keyLight.target);

const material = new THREE.MeshStandardMaterial({
  color: WAX_COLOR,
  roughness: 0.6,
  metalness: 0.05,
});
const mesh = new THREE.Mesh(new THREE.BufferGeometry(), material);
mesh.visible = false;
scene.add(mesh);

// ---------------------------------------------------------------------------
// Render on demand
// ---------------------------------------------------------------------------

let frameId = 0;
let ticking = false;

function tick() {
  frameId = 0;
  ticking = true;
  // With damping on, update() reports whether the camera is still moving.
  const moving = controls.update();
  renderer.render(scene, camera);
  ticking = false;
  if (moving) frameId = window.requestAnimationFrame(tick);
}

function requestRender() {
  if (!frameId && !ticking) frameId = window.requestAnimationFrame(tick);
}

controls.addEventListener('change', requestRender);

function resize() {
  const width = Math.max(stage.clientWidth, 1);
  const height = Math.max(stage.clientHeight, 1);
  renderer.setSize(width, height, false);
  camera.aspect = width / height;
  camera.updateProjectionMatrix();
  requestRender();
}

if (typeof ResizeObserver !== 'undefined') new ResizeObserver(resize).observe(stage);
window.addEventListener('resize', resize);
resize();

reducedMotion.addEventListener?.('change', (event) => {
  controls.enableDamping = !event.matches;
  requestRender();
});

// ---------------------------------------------------------------------------
// Viewer state
// ---------------------------------------------------------------------------

const cache = new LruCache(CACHE_CAPACITY);
const prefetching = new Set();
let presets = [];
let index = -1;
let lightStep = 0;
let requestId = 0;
let loadController = null;
let currentEntry = null;
let hasShownModel = false;
let listFailed = false;
let modelsWritable = true;
let manager = null;

function syncStageState() {
  stage.dataset.index = String(index);
  stage.dataset.count = String(presets.length);
  stage.dataset.light = String(lightStep);
}

function setStatus(text) {
  statusEl.textContent = text;
}

function syncSelection() {
  const preset = presets[index];
  if (preset) selectEl.value = preset.id;
  syncStageState();
  manager?.sync();
}

function applyListControls() {
  const multiple = presets.length > 1;
  prevBtn.disabled = !multiple;
  nextBtn.disabled = !multiple;
  selectEl.disabled = presets.length === 0;
  retryBtn.hidden = !listFailed;
}

function applyPose(pose) {
  // Flush any damped motion first so a reset or a refit lands exactly.
  const damping = controls.enableDamping;
  controls.enableDamping = false;
  controls.update();
  camera.position.set(pose.position[0], pose.position[1], pose.position[2]);
  controls.target.set(pose.target[0], pose.target[1], pose.target[2]);
  camera.near = pose.near;
  camera.far = pose.far;
  camera.updateProjectionMatrix();
  controls.update();
  controls.enableDamping = damping;
  requestRender();
}

function currentDirection() {
  const offset = camera.position.clone().sub(controls.target);
  if (offset.lengthSq() === 0) return [0, 0, 1];
  return offset.normalize().toArray();
}

function applyKeyLight() {
  const box = currentEntry?.box;
  if (!box) return;
  const center = [
    (box.min[0] + box.max[0]) / 2,
    (box.min[1] + box.max[1]) / 2,
    (box.min[2] + box.max[2]) / 2,
  ];
  const size = Math.max(
    box.max[0] - box.min[0],
    box.max[1] - box.min[1],
    box.max[2] - box.min[2],
    1
  );
  const direction = lightDirection(lightStep);
  const reach = size * 2;
  keyLight.position.set(
    center[0] + direction[0] * reach,
    center[1] + direction[1] * reach,
    center[2] + direction[2] * reach
  );
  keyLight.target.position.set(center[0], center[1], center[2]);
  keyLight.target.updateMatrixWorld();
}

function renderStatus(entry, notice) {
  const preset = presets[index];
  const line = statusText({
    index,
    count: presets.length,
    label: preset ? labelOf(preset) : '',
    faces: entry.faces,
    size: entry.size,
  });
  setStatus(notice ? `${line}  (${notice})` : line);
}

// ---------------------------------------------------------------------------
// Loading
// ---------------------------------------------------------------------------

function buildEntry(geometry) {
  const position = geometry.getAttribute('position');
  if (!position || position.count < 3) {
    geometry.dispose();
    throw new Error('no triangles');
  }
  if (!geometry.getAttribute('normal')) geometry.computeVertexNormals();
  geometry.computeBoundingBox();
  const box = geometry.boundingBox;
  const min = box.min.toArray();
  const max = box.max.toArray();
  return {
    geometry,
    faces: Math.floor(position.count / 3),
    box: { min, max },
    size: [max[0] - min[0], max[1] - min[1], max[2] - min[2]],
    // `LruCache` calls this on eviction.  The geometry on screen is kept until
    // `showGeometry` swaps it out, which then frees it if it is no longer cached.
    dispose() {
      if (mesh.geometry !== geometry) geometry.dispose();
    },
  };
}

/** Swap the displayed geometry, freeing the outgoing one once nothing holds it. */
function showGeometry(entry) {
  const outgoing = mesh.geometry;
  mesh.geometry = entry.geometry;
  if (outgoing === entry.geometry) return;
  const stillCached = [...cache.entries.values()].some((cached) => cached.geometry === outgoing);
  if (!stillCached) outgoing.dispose();
}

async function fetchEntry(preset, signal) {
  const path = presetPath(preset);
  if (!path) throw new Error('invalid preset path');
  const response = await fetch(path, signal ? { signal } : {});
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const buffer = await response.arrayBuffer();
  return buildEntry(new STLLoader().parse(buffer));
}

function displayWithPose(entry, notice, first) {
  const preset = presets[index];
  currentEntry = entry;
  hasShownModel = true;
  showGeometry(entry);
  mesh.visible = true;
  const pose = first ? initialPose(entry.box) : refit(currentDirection(), entry.box);
  applyPose(pose);
  applyKeyLight();
  stage.setAttribute('aria-label', `3D model ${preset ? labelOf(preset) : ''}`.trim());
  renderStatus(entry, notice);
  syncSelection();
  prefetchNeighbours(index);
  requestRender();
}

function showModelError(preset, error) {
  currentEntry = null;
  mesh.visible = false;
  const label = preset ? labelOf(preset) : 'model';
  setStatus(`Could not load ${label}: ${error.message}`);
  stage.setAttribute('aria-label', `3D model ${label} unavailable`);
  requestRender();
}

async function selectIndex(nextIndex, notice = '') {
  if (nextIndex < 0 || nextIndex >= presets.length) return;
  const preset = presets[nextIndex];
  index = nextIndex;
  syncSelection();
  setStatus(`Loading ${labelOf(preset)}...`);

  requestId += 1;
  const myId = requestId;
  if (loadController) loadController.abort();
  const controller = new AbortController();
  loadController = controller;

  const cached = cache.get(preset.id);
  if (cached) {
    displayWithPose(cached, notice, !hasShownModel);
    return;
  }

  const first = !hasShownModel;
  try {
    const entry = await fetchEntry(preset, controller.signal);
    if (myId !== requestId) {
      if (cache.has(preset.id)) entry.geometry.dispose();
      else cache.set(preset.id, entry);
      return;
    }
    cache.set(preset.id, entry);
    displayWithPose(entry, notice, first);
  } catch (error) {
    if (myId !== requestId || controller.signal.aborted) return;
    showModelError(preset, error);
  }
}

function prefetch(preset) {
  if (!preset || cache.has(preset.id) || prefetching.has(preset.id)) return;
  const path = presetPath(preset);
  if (!path) return;
  prefetching.add(preset.id);
  fetch(path, { priority: 'low' })
    .then((response) => (response.ok ? response.arrayBuffer() : null))
    .then((buffer) => {
      if (!buffer) return;
      const entry = buildEntry(new STLLoader().parse(buffer));
      if (cache.has(preset.id)) entry.geometry.dispose();
      else cache.set(preset.id, entry);
    })
    .catch(() => {
      // A prefetch is best effort; selecting the model retries it on demand.
    })
    .finally(() => prefetching.delete(preset.id));
}

function prefetchNeighbours(fromIndex) {
  if (presets.length < 2) return;
  for (const delta of [1, -1]) {
    const target = presets[step(fromIndex, delta, presets.length)];
    if (!target || target.id === presets[fromIndex].id) continue;
    prefetch(target);
  }
}

// ---------------------------------------------------------------------------
// Navigation and keys
// ---------------------------------------------------------------------------

function navigate(delta) {
  if (presets.length < 2) return;
  selectIndex(step(index, delta, presets.length));
}

function resetView() {
  if (!currentEntry) return;
  applyPose(initialPose(currentEntry.box));
}

function stepLight() {
  lightStep = (lightStep + 1) % 4;
  syncStageState();
  applyKeyLight();
  requestRender();
}

function runAction(action) {
  if (action === 'next') navigate(1);
  else if (action === 'prev') navigate(-1);
  else if (action === 'first') {
    if (presets.length) selectIndex(0);
  } else if (action === 'last') {
    if (presets.length) selectIndex(presets.length - 1);
  } else if (action === 'reset') resetView();
  else if (action === 'light') stepLight();
}

function isFormControl(target) {
  if (!target || !(target instanceof Element)) return false;
  if (target.isContentEditable) return true;
  return FORM_TAGS.has(target.tagName);
}

window.addEventListener('keydown', (event) => {
  const action = keyAction(event);
  if (!action) return;
  // A focused form control keeps its native arrow behaviour; ignoring the
  // event here is what stops the viewer from stepping twice.
  if (isFormControl(event.target)) return;
  event.preventDefault();
  runAction(action);
});

// ---------------------------------------------------------------------------
// Preset list and controls
// ---------------------------------------------------------------------------

function fillSelect() {
  selectEl.innerHTML = '';
  const groups = [
    ['Bundled Presets', presets.filter((p) => categoryOf(p) === 'preset')],
    ['Face Scans', presets.filter((p) => categoryOf(p) === 'scan')],
    ['Imported Models', presets.filter((p) => categoryOf(p) === 'imported')],
  ].filter(([, items]) => items.length > 0);

  if (groups.length <= 1) {
    for (const preset of presets) {
      const option = document.createElement('option');
      option.value = preset.id;
      option.textContent = labelOf(preset);
      selectEl.append(option);
    }
    return;
  }
  for (const [title, items] of groups) {
    const optgroup = document.createElement('optgroup');
    optgroup.label = title;
    for (const preset of items) {
      const option = document.createElement('option');
      option.value = preset.id;
      option.textContent = labelOf(preset);
      optgroup.append(option);
    }
    selectEl.append(optgroup);
  }
}

async function loadList({ selectId = null, keepCurrent = false } = {}) {
  const previousId = keepCurrent && presets[index] ? presets[index].id : null;
  requestId += 1;
  if (loadController) loadController.abort();
  loadController = null;
  listFailed = false;
  retryBtn.hidden = true;
  setStatus('Loading models...');
  let requested = selectId || previousId;
  const fromQuery = !selectId && !keepCurrent;
  try {
    if (fromQuery) {
      requested = new URLSearchParams(window.location.search).get('preset');
    }
    const response = await fetch('/api/presets');
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const body = await response.json();
    presets = Array.isArray(body && body.presets) ? body.presets : [];
    modelsWritable = body?.models_writable !== false;
  } catch (error) {
    presets = [];
    index = -1;
    currentEntry = null;
    mesh.visible = false;
    listFailed = true;
    fillSelect();
    applyListControls();
    syncStageState();
    manager?.sync();
    setStatus(`Could not load models: ${error.message}`);
    requestRender();
    return;
  }

  fillSelect();
  if (presets.length === 0) {
    index = -1;
    currentEntry = null;
    mesh.visible = false;
    applyListControls();
    syncStageState();
    manager?.sync();
    setStatus('No models found');
    requestRender();
    return;
  }

  const target = initialIndex(presets, requested);
  const known = requested && presets.some((preset) => preset.id === requested);
  const notice = fromQuery && requested && !known ? `requested "${requested}" not found` : '';
  applyListControls();
  manager?.sync();
  await selectIndex(target, notice);
}

manager = createModelManager({
  getPresets: () => presets,
  getCurrentId: () => (presets[index] ? presets[index].id : ''),
  isWritable: () => modelsWritable,
  onSelect: (modelId) => {
    const target = presets.findIndex((preset) => preset.id === modelId);
    if (target >= 0 && target !== index) selectIndex(target);
  },
  onReload: (opts) => loadList(opts),
  onEvictCache: (modelId) => {
    cache.delete(modelId);
  },
});

prevBtn.addEventListener('click', () => navigate(-1));
nextBtn.addEventListener('click', () => navigate(1));
resetBtn.addEventListener('click', resetView);
lightBtn.addEventListener('click', stepLight);
retryBtn.addEventListener('click', () => loadList());
selectEl.addEventListener('change', () => {
  const target = presets.findIndex((preset) => preset.id === selectEl.value);
  if (target >= 0 && target !== index) selectIndex(target);
});

// ---------------------------------------------------------------------------
// Read-only test surface
// ---------------------------------------------------------------------------

const viewerState = {};
Object.defineProperties(viewerState, {
  camera: {
    enumerable: true,
    get: () => ({
      position: camera.position.toArray(),
      target: controls.target.toArray(),
    }),
  },
  mesh: {
    enumerable: true,
    get: () => ({
      position: mesh.position.toArray(),
      rotation: [mesh.rotation.x, mesh.rotation.y, mesh.rotation.z],
      scale: mesh.scale.toArray(),
      visible: mesh.visible,
    }),
  },
  // Geometries uploaded to the GPU and not yet disposed (three's own count).
  geometries: { enumerable: true, get: () => renderer.info.memory.geometries },
});
Object.freeze(viewerState);
Object.defineProperty(window, '__viewer', {
  value: viewerState,
  writable: false,
  configurable: false,
  enumerable: false,
});

// ---------------------------------------------------------------------------
// Start
// ---------------------------------------------------------------------------

syncStageState();
applyListControls();
loadList();

/** Preset, upload and preview handling for the model panel. */

import * as THREE from 'three';
import { STLLoader } from 'three/addons/loaders/STLLoader.js';
import { OBJLoader } from 'three/addons/loaders/OBJLoader.js';
import * as fflate from 'three/addons/libs/fflate.module.js';
import { read3mf } from '../threemf.js';
import { checkUploadAllowed } from '../upload.js';

import { state, dom, view, hooks } from './context.js';
import { setStatusText } from './status.js';

export const previewMaterial = new THREE.MeshStandardMaterial({
  color: 0xe8d595,
  roughness: 0.6,
  metalness: 0.05,
});

// ---------------------------------------------------------------------------
// Upload / preview
// ---------------------------------------------------------------------------

export function clearPreview() {
  if (!view.previewGroup) return;
  for (const child of [...view.previewGroup.children]) {
    child.geometry?.dispose();
  }
  view.previewGroup.clear();
}

export function addPreviewGeometry(geometry, name) {
  if (!view.previewGroup) return;
  geometry.computeVertexNormals();
  geometry.computeBoundingSphere();
  const mesh = new THREE.Mesh(geometry, previewMaterial);
  mesh.name = name;
  view.previewGroup.add(mesh);
  framePreview();
}

export function framePreview() {
  if (!view.previewGroup || !view.previewGroup.children.length) return;
  const box = new THREE.Box3().setFromObject(view.previewGroup);
  if (box.isEmpty()) return;
  const center = box.getCenter(new THREE.Vector3());
  const size = box.getSize(new THREE.Vector3());
  const maxDim = Math.max(size.x, size.y, size.z, 1);
  view.controls.target.copy(center);
  view.camera.position
    .copy(center)
    .add(new THREE.Vector3(1.15, 0.95, 1.35).normalize().multiplyScalar(maxDim * 1.9));
  view.controls.update();
}

export async function previewThreeMf(file) {
  const buffer = await file.arrayBuffer();
  const { positions } = read3mf(buffer, { inflateSync: fflate.inflateSync });
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
  clearPreview();
  addPreviewGeometry(geometry, file.name);
}

export async function handleCustomFile(file) {
  if (!file) return;

  // Refuse before sending anything: the server never sees a bad upload.
  const refusal = checkUploadAllowed(file, state.limits);
  if (refusal) {
    if (dom['model-note']) dom['model-note'].textContent = refusal;
    setStatusText(refusal);
    if (dom['file-input']) dom['file-input'].value = '';
    return;
  }

  state.customFile = file;
  if (dom['model-note']) dom['model-note'].textContent = `Custom: ${file.name}`;
  setStatusText(`Loading ${file.name}...`);

  try {
    const normalized = file.name.toLowerCase();
    if (normalized.endsWith('.stl')) {
      const buffer = await file.arrayBuffer();
      const geometry = new STLLoader().parse(buffer);
      clearPreview();
      addPreviewGeometry(geometry, file.name);
    } else if (normalized.endsWith('.3mf')) {
      await previewThreeMf(file);
    } else {
      const text = await file.text();
      const group = new OBJLoader().parse(text);
      clearPreview();
      group.traverse((child) => {
        if (!child.isMesh) return;
        const geometry = child.geometry;
        geometry.computeVertexNormals();
        const mesh = new THREE.Mesh(geometry, previewMaterial);
        mesh.name = file.name;
        view.previewGroup.add(mesh);
      });
      framePreview();
    }
    setStatusText(`Preview ready: ${file.name}`);
    if (state.modelsWritable !== false && typeof hooks.uploadModel === 'function') {
      setStatusText(`Importing ${file.name}...`);
      try {
        await hooks.uploadModel(file);
        if (dom['file-input']) dom['file-input'].value = '';
      } catch (uploadError) {
        console.error(`[carver] could not import model ${file.name}`, uploadError);
        if (dom['model-note']) dom['model-note'].textContent = uploadError.message;
        setStatusText(uploadError.message);
      }
    }
  } catch (error) {
    console.error(`[carver] could not read local model ${file.name}`, error);
    setStatusText(`Could not read ${file.name}: ${error.message}`);
  }
}

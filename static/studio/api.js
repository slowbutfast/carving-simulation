/** JSON request helper, health limits and the preset menu. */

import { limitsFromHealth } from '../upload.js';
import { listFormats } from '../upload.js';
import { uploadSubtitle } from '../upload.js';

import { state, dom, hooks } from './context.js';
import { setStatusText } from './status.js';

// ---------------------------------------------------------------------------
// API helpers
// ---------------------------------------------------------------------------

export async function requestJson(label, url, options = {}) {
  let response;
  try {
    response = await fetch(url, options);
  } catch (error) {
    throw new Error(`${label}: no response from server (${error.message})`);
  }
  const text = await response.text();
  let body = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      throw new Error(`${label}: non-JSON response (HTTP ${response.status})`);
    }
  }
  if (!response.ok) {
    const detail =
      body && body.detail !== undefined
        ? typeof body.detail === 'string'
          ? body.detail
          : JSON.stringify(body.detail)
        : `HTTP ${response.status}`;
    throw new Error(`${label}: ${detail}`);
  }
  return body;
}

export async function loadLimits() {
  try {
    const body = await requestJson('Load limits', '/api/health');
    state.limits = limitsFromHealth(body);
    state.scanUploadEnabled =
      typeof body?.scan_upload_enabled === 'boolean' ? body.scan_upload_enabled : null;
    state.modelsWritable = body?.models_writable !== false;
  } catch (error) {
    console.warn('[carver] could not read /api/health; using default upload limits', error);
  }
  applyUploadLimits();
  renderModelLibrary();
  hooks.refreshAutoCarveUi?.();
}

export function applyUploadLimits() {
  const formats = state.limits.acceptedFormats;
  if (dom['file-input']) dom['file-input'].accept = formats.join(',');
  if (dom['upload-subtitle']) dom['upload-subtitle'].textContent = uploadSubtitle(state.limits);
  if (dom['upload-zone']) {
    const names = formats.map((suffix) => suffix.slice(1).toUpperCase());
    dom['upload-zone'].setAttribute('aria-label', `Upload a custom ${listFormats(names)}`);
  }
}

export function categoryOf(item) {
  if (!item) return 'preset';
  if (item.category === 'scan' || item.category === 'imported' || item.category === 'preset') {
    return item.category;
  }
  const id = String(item.id || '');
  if (id.startsWith('scan_')) return 'scan';
  if (id.startsWith('import_')) return 'imported';
  return 'preset';
}

export function activeModelId() {
  return state.selectedLibraryModelId || (dom['preset-select'] ? dom['preset-select'].value : '');
}

function modelLabel(item) {
  return item.label || item.name || item.id;
}

function appendMenuGroup(menu, title, items, activeId) {
  if (!items.length) return;
  const heading = document.createElement('div');
  heading.className = 'menu-section-label';
  heading.textContent = title;
  menu.appendChild(heading);
  for (const preset of items) {
    const option = document.createElement('button');
    option.type = 'button';
    option.className = 'menu-option';
    option.dataset.preset = preset.id;
    option.setAttribute('role', 'menuitemradio');
    option.setAttribute('aria-checked', preset.id === activeId ? 'true' : 'false');

    const check = document.createElement('span');
    check.className = 'menu-check';
    check.setAttribute('aria-hidden', 'true');

    const label = document.createElement('span');
    label.textContent = modelLabel(preset);

    option.append(check, label);
    menu.appendChild(option);
  }
}

export function populatePresetMenu() {
  const menu = dom['menu-presets'];
  if (!menu) return;
  menu.innerHTML = '';
  const activeId = activeModelId();
  const bundled = state.presets.filter((item) => categoryOf(item) === 'preset');
  const scans = state.presets.filter((item) => categoryOf(item) === 'scan');
  const imported = state.presets.filter((item) => categoryOf(item) === 'imported');
  appendMenuGroup(menu, 'Bundled Presets', bundled, activeId);
  appendMenuGroup(menu, 'Face Scans', scans, activeId);
  appendMenuGroup(menu, 'Imported Models', imported, activeId);
}

function appendLibraryGroup(container, title, items, activeId) {
  if (!items.length) return;
  const heading = document.createElement('div');
  heading.className = 'model-group-label';
  heading.textContent = title;
  container.appendChild(heading);

  for (const item of items) {
    const row = document.createElement('div');
    row.className = 'model-row';
    if (item.id === activeId) row.classList.add('active');
    row.dataset.modelId = item.id;

    const selectBtn = document.createElement('button');
    selectBtn.type = 'button';
    selectBtn.className = 'model-row-select';
    selectBtn.dataset.modelSelect = item.id;
    selectBtn.textContent = modelLabel(item);
    selectBtn.title = modelLabel(item);

    const actions = document.createElement('span');
    actions.className = 'model-row-actions';

    const renameBtn = document.createElement('button');
    renameBtn.type = 'button';
    renameBtn.className = 'model-mini-btn';
    renameBtn.dataset.modelRename = item.id;
    renameBtn.textContent = 'Rename';
    renameBtn.disabled = !state.modelsWritable || item.mutable === false;

    const deleteBtn = document.createElement('button');
    deleteBtn.type = 'button';
    deleteBtn.className = 'model-mini-btn danger';
    deleteBtn.dataset.modelDelete = item.id;
    deleteBtn.textContent = 'Delete';
    deleteBtn.disabled = !state.modelsWritable || item.mutable === false;

    actions.append(renameBtn, deleteBtn);
    row.append(selectBtn, actions);
    container.appendChild(row);
  }
}

export function renderModelLibrary() {
  const container = dom['model-library'];
  if (!container) return;
  container.innerHTML = '';
  const scans = state.presets.filter((item) => categoryOf(item) === 'scan');
  const imported = state.presets.filter((item) => categoryOf(item) === 'imported');
  if (!scans.length && !imported.length) {
    const empty = document.createElement('div');
    empty.className = 'field-note';
    empty.textContent = 'No face scans or imported models yet.';
    container.appendChild(empty);
    return;
  }
  const activeId = activeModelId();
  appendLibraryGroup(container, 'Face Scans', scans, activeId);
  appendLibraryGroup(container, 'Imported Models', imported, activeId);
}

function setModelNote(item) {
  if (!dom['model-note'] || !item) return;
  const cat = categoryOf(item);
  const prefix = cat === 'scan' ? 'Face Scan' : cat === 'imported' ? 'Imported' : 'Preset';
  dom['model-note'].textContent = `${prefix}: ${modelLabel(item)}`;
}

export function applyPresetsList(presets, { selectId = null } = {}) {
  state.presets = presets || [];
  const bundled = state.presets.filter((preset) => categoryOf(preset) === 'preset');
  const selectPool = bundled.length ? bundled : state.presets;
  if (dom['preset-select']) {
    dom['preset-select'].innerHTML = '';
    for (const preset of selectPool) {
      const option = document.createElement('option');
      option.value = preset.id;
      option.textContent = modelLabel(preset);
      dom['preset-select'].appendChild(option);
    }
    const defaultBundled =
      (selectId && selectPool.find((preset) => preset.id === selectId)) ||
      selectPool.find((preset) => preset.default) ||
      selectPool[0];
    if (defaultBundled) dom['preset-select'].value = defaultBundled.id;
  }

  const targetId =
    selectId ||
    (state.selectedLibraryModelId &&
    state.presets.some((item) => item.id === state.selectedLibraryModelId)
      ? state.selectedLibraryModelId
      : null);
  const chosen = targetId ? state.presets.find((item) => item.id === targetId) : null;
  if (chosen && categoryOf(chosen) !== 'preset') {
    state.selectedLibraryModelId = chosen.id;
    setModelNote(chosen);
  } else {
    state.selectedLibraryModelId = '';
    if (chosen && dom['preset-select']) {
      dom['preset-select'].value = chosen.id;
      setModelNote(chosen);
    }
  }
  populatePresetMenu();
  renderModelLibrary();
}

export async function loadPresets({ selectId = null } = {}) {
  // Every trigger (button, menu, direct call) reads `state.presetsReady`; the
  // action button is also held disabled for the round trip for visible feedback.
  // Clear it before the fetch and raise it in `finally` on both paths.
  const simulateButton = dom['simulate-button'];
  if (simulateButton) simulateButton.disabled = true;
  state.presetsReady = false;
  try {
    const body = await requestJson('Load presets', '/api/presets');
    state.latestScan = body && body.latest_scan ? body.latest_scan : null;
    applyPresetsList((body && body.presets) || [], { selectId });
  } catch (error) {
    if (dom['preset-select']) {
      dom['preset-select'].innerHTML =
        '<option value="" selected>Configured default</option>';
    }
    if (dom['menu-presets']) {
      dom['menu-presets'].innerHTML = '<div class="menu-section-label">Presets Unavailable</div>';
    }
    setStatusText(`Preset API error: ${error.message}`);
  } finally {
    if (simulateButton) simulateButton.disabled = false;
    state.presetsReady = true;
  }
}

export function selectPreset(presetId) {
  const preset = state.presets.find((item) => item.id === presetId);
  if (!preset) return;
  state.customFile = null;
  if (categoryOf(preset) === 'preset') {
    state.selectedLibraryModelId = '';
    if (dom['preset-select']) dom['preset-select'].value = presetId;
  } else {
    state.selectedLibraryModelId = presetId;
  }
  setModelNote(preset);
  populatePresetMenu();
  renderModelLibrary();
}

export async function uploadModel(file) {
  const buffer = await file.arrayBuffer();
  const created = await requestJson('Import model', '/api/models', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/octet-stream',
      'X-Filename': file.name,
    },
    body: buffer,
  });
  await loadPresets({ selectId: created.id });
  selectPreset(created.id);
  setStatusText(`Imported ${modelLabel(created)} · ready to carve`);
  return created;
}

export async function renameModel(modelId, label) {
  const updated = await requestJson(
    'Rename model',
    `/api/models/${encodeURIComponent(modelId)}`,
    {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ label }),
    }
  );
  const keepSelected = activeModelId() === modelId ? modelId : null;
  await loadPresets({ selectId: keepSelected });
  setStatusText(`Renamed model to ${modelLabel(updated)}`);
  return updated;
}

export async function deleteModel(modelId) {
  await requestJson('Delete model', `/api/models/${encodeURIComponent(modelId)}`, {
    method: 'DELETE',
  });
  if (state.selectedLibraryModelId === modelId) {
    state.selectedLibraryModelId = '';
  }
  await loadPresets();
  setStatusText(`Deleted model ${modelId}`);
}

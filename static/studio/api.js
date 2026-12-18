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

function queryParam(name) {
  try {
    return new URLSearchParams(window.location?.search || '').get(name);
  } catch {
    return null;
  }
}

function normalizeDemoToolpaths(entries, fallbackUrl) {
  if (Array.isArray(entries) && entries.length > 0) {
    return entries
      .filter((item) => item && typeof item.url === 'string' && item.url)
      .map((item, index) => ({
        id: String(item.id || `demo_${index}`),
        slug: String(item.slug || item.id || `demo_${index}`),
        label: String(item.label || item.id || `Demo ${index + 1}`),
        url: item.url,
        default: Boolean(item.default),
        category: 'preset',
        mutable: false,
      }));
  }
  if (typeof fallbackUrl === 'string' && fallbackUrl) {
    return [
      {
        id: 'demo_head',
        slug: 'demo_head',
        label: 'Demo Head (face-up)',
        url: fallbackUrl,
        default: true,
        category: 'preset',
        mutable: false,
      },
    ];
  }
  return [];
}

export async function loadLimits() {
  try {
    const body = await requestJson('Load limits', '/api/health');
    state.limits = limitsFromHealth(body);
    state.scanUploadEnabled =
      typeof body?.scan_upload_enabled === 'boolean' ? body.scan_upload_enabled : null;
    state.modelsWritable = body?.models_writable !== false;
    state.staticDemo = body?.static_demo === true;
    state.demoToolpathUrl =
      typeof body?.demo_toolpath_url === 'string' && body.demo_toolpath_url
        ? body.demo_toolpath_url
        : null;
    state.demoToolpaths = normalizeDemoToolpaths(body?.demo_toolpaths, state.demoToolpathUrl);
  } catch (error) {
    console.warn('[carver] could not read /api/health; using default upload limits', error);
  }
  applyUploadLimits();
  hooks.refreshAutoCarveUi?.();
  if (state.staticDemo && (state.demoToolpaths.length > 0 || state.demoToolpathUrl)) {
    const requestedPreset = queryParam('preset');
    if (state.demoToolpaths.length > 0) {
      applyPresetsList(state.demoToolpaths, { selectId: requestedPreset });
    }
    if (!queryParam('toolpath')) {
      void hooks.loadStaticDemo?.({ presetId: requestedPreset, autoPlay: false });
    }
  }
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
  return dom['preset-select'] ? dom['preset-select'].value : '';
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

function setModelNote(item) {
  if (!dom['model-note'] || !item) return;
  const cat = categoryOf(item);
  const prefix = cat === 'scan' ? 'Face Scan' : cat === 'imported' ? 'Imported' : 'Preset';
  dom['model-note'].textContent = `${prefix}: ${modelLabel(item)}`;
}

export function applyPresetsList(presets, { selectId = null } = {}) {
  state.presets = presets || [];
  const bundled = state.presets.filter((item) => categoryOf(item) === 'preset');
  const scans = state.presets.filter((item) => categoryOf(item) === 'scan');
  const imported = state.presets.filter((item) => categoryOf(item) === 'imported');
  const groups = [
    ['Bundled Presets', bundled],
    ['Face Scans', scans],
    ['Imported Models', imported],
  ].filter(([, items]) => items.length > 0);

  if (dom['preset-select']) {
    dom['preset-select'].innerHTML = '';
    if (groups.length <= 1) {
      for (const preset of state.presets) {
        const option = document.createElement('option');
        option.value = preset.id;
        option.textContent = modelLabel(preset);
        dom['preset-select'].appendChild(option);
      }
    } else {
      for (const [title, items] of groups) {
        const optgroup = document.createElement('optgroup');
        optgroup.label = title;
        for (const preset of items) {
          const option = document.createElement('option');
          option.value = preset.id;
          option.textContent = modelLabel(preset);
          optgroup.appendChild(option);
        }
        dom['preset-select'].appendChild(optgroup);
      }
    }
    const chosen =
      (selectId && state.presets.find((preset) => preset.id === selectId)) ||
      state.presets.find((preset) => preset.default) ||
      state.presets[0];
    if (chosen) {
      dom['preset-select'].value = chosen.id;
      if (selectId && chosen.id === selectId) setModelNote(chosen);
    }
  }
  populatePresetMenu();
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
    if (typeof body?.models_writable === 'boolean') {
      state.modelsWritable = body.models_writable;
    }
    const list =
      state.staticDemo && state.demoToolpaths.length > 0
        ? state.demoToolpaths
        : (body && body.presets) || [];
    applyPresetsList(list, { selectId });
  } catch (error) {
    if (state.staticDemo && state.demoToolpaths.length > 0) {
      applyPresetsList(state.demoToolpaths, { selectId });
    } else {
      if (dom['preset-select']) {
        dom['preset-select'].innerHTML =
          '<option value="" selected>Configured default</option>';
      }
      if (dom['menu-presets']) {
        dom['menu-presets'].innerHTML = '<div class="menu-section-label">Presets Unavailable</div>';
      }
      setStatusText(`Preset API error: ${error.message}`);
    }
  } finally {
    if (simulateButton) simulateButton.disabled = Boolean(state.generating);
    state.presetsReady = true;
  }
}

export function selectPreset(presetId) {
  const preset = state.presets.find((item) => item.id === presetId);
  if (!preset) return;
  state.customFile = null;
  if (dom['preset-select']) dom['preset-select'].value = presetId;
  setModelNote(preset);
  populatePresetMenu();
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

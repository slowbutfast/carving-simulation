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
  } catch (error) {
    console.warn('[carver] could not read /api/health; using default upload limits', error);
  }
  applyUploadLimits();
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

export function populatePresetMenu() {
  const menu = dom['menu-presets'];
  if (!menu) return;
  menu.innerHTML = '<div class="menu-section-label">Bundled Presets</div>';
  for (const preset of state.presets) {
    const option = document.createElement('button');
    option.type = 'button';
    option.className = 'menu-option';
    option.dataset.preset = preset.id;
    option.setAttribute('role', 'menuitemradio');
    option.setAttribute('aria-checked', 'false');

    const check = document.createElement('span');
    check.className = 'menu-check';
    check.setAttribute('aria-hidden', 'true');

    const label = document.createElement('span');
    label.textContent = preset.label || preset.name || preset.id;

    option.append(check, label);
    menu.appendChild(option);
  }
}

export function applyPresetsList(presets, { selectId = null } = {}) {
  state.presets = presets || [];
  if (dom['preset-select']) {
    dom['preset-select'].innerHTML = '';
    for (const preset of state.presets) {
      const option = document.createElement('option');
      option.value = preset.id;
      option.textContent = preset.label || preset.name || preset.id;
      dom['preset-select'].appendChild(option);
    }
    const selected =
      (selectId && state.presets.find((preset) => preset.id === selectId)) ||
      state.presets.find((preset) => preset.default) ||
      state.presets[0];
    if (selected) dom['preset-select'].value = selected.id;
  }
  populatePresetMenu();
}

export async function loadPresets() {
  // Every trigger (button, menu, direct call) reads `state.presetsReady`; the
  // action button is also held disabled for the round trip for visible feedback.
  // Clear it before the fetch and raise it in `finally` on both paths.
  const simulateButton = dom['simulate-button'];
  if (simulateButton) simulateButton.disabled = true;
  state.presetsReady = false;
  try {
    const body = await requestJson('Load presets', '/api/presets');
    state.latestScan = body && body.latest_scan ? body.latest_scan : null;
    applyPresetsList((body && body.presets) || []);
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
  if (dom['preset-select']) dom['preset-select'].value = presetId;
  if (dom['model-note']) {
    dom['model-note'].textContent = `Preset: ${preset.label || preset.name || preset.id}`;
  }
}

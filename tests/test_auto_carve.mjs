/**
 * Unit tests for `static/studio/auto_carve.js` (Autonomous Scan-to-Carve).
 */

import test from 'node:test';
import assert from 'node:assert/strict';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

function makeElement(id) {
  const attrs = new Map();
  const classes = new Set();
  let html = '';
  const el = {
    id,
    value: '',
    checked: false,
    hidden: false,
    disabled: false,
    textContent: '',
    get innerHTML() {
      return html;
    },
    set innerHTML(val) {
      html = String(val);
      if (html === '') this.children = [];
    },
    dataset: {},
    children: [],
    classList: {
      add: (c) => classes.add(c),
      remove: (c) => classes.delete(c),
      toggle: (c, force) => (force ? classes.add(c) : classes.delete(c)),
      contains: (c) => classes.has(c),
    },
    setAttribute: (k, v) => attrs.set(k, String(v)),
    getAttribute: (k) => attrs.get(k) ?? null,
    appendChild(child) {
      this.children.push(child);
      return child;
    },
    append(...nodes) {
      this.children.push(...nodes);
    },
    addEventListener: () => {},
  };
  return el;
}

function setupBrowserStubs() {
  const elements = new Map();
  const storage = new Map();
  const getEl = (id) => {
    if (!elements.has(id)) elements.set(id, makeElement(id));
    return elements.get(id);
  };
  globalThis.window = {
    matchMedia: () => ({ matches: false }),
    addEventListener: () => {},
    clearTimeout: globalThis.clearTimeout,
    setTimeout: globalThis.setTimeout,
  };
  globalThis.document = {
    hidden: false,
    visibilityState: 'visible',
    getElementById: (id) => getEl(id),
    createElement: (tag) => makeElement(tag),
    querySelectorAll: () => [],
  };
  globalThis.localStorage = {
    getItem: (key) => (storage.has(key) ? storage.get(key) : null),
    setItem: (key, value) => storage.set(key, String(value)),
  };
  return { elements, storage };
}

const { elements } = setupBrowserStubs();

const context = await import(
  pathToFileURL(path.join(ROOT, 'static', 'studio', 'context.js')).href
);
const autoCarve = await import(
  pathToFileURL(path.join(ROOT, 'static', 'studio', 'auto_carve.js')).href
);
const api = await import(
  pathToFileURL(path.join(ROOT, 'static', 'studio', 'api.js')).href
);

function jsonResponse(body, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => JSON.stringify(body),
  };
}

test('arming snapshots existing scan watermark and never re-carves old scans', async () => {
  autoCarve._resetAutoCarveForTests('test-tab-1');
  const postedStates = [];
  let generateCalls = 0;

  globalThis.fetch = async (url, options = {}) => {
    if (url === '/api/auto-carve') {
      const payload = JSON.parse(options.body);
      postedStates.push(payload);
      return jsonResponse({
        status: 'ok',
        busy: false,
        latest_scan: { seq: 5, id: 'scan_old', label: 'Scan Old' },
      });
    }
    throw new Error(`unexpected fetch ${url}`);
  };

  context.hooks.sculptAndSimulate = async () => {
    generateCalls += 1;
    return 'playing';
  };

  await autoCarve.setAutoCarveEnabled(true);
  assert.equal(generateCalls, 0);
  assert.equal(context.state.autoCarvePhase, 'listening');
  assert.equal(postedStates[0].state, 'listening');
  assert.equal(elements.get('auto-carve-badge').hidden, false);
  assert.equal(elements.get('auto-carve-badge-text').textContent, 'AUTO-CARVE: LISTENING');

  await autoCarve.setAutoCarveEnabled(false);
  assert.equal(postedStates[postedStates.length - 1].state, 'off');
  assert.equal(elements.get('auto-carve-badge').hidden, true);
});

test('new scan arrival imports preset, generates, auto-plays, and releases on COMPLETE', async () => {
  autoCarve._resetAutoCarveForTests('test-tab-2');
  const posted = [];
  let latestScan = { seq: 1, id: 'scan_old', label: 'Scan Old' };
  let simOptions = null;
  let clearedPreview = false;
  let switchedTab = null;

  globalThis.fetch = async (url, options = {}) => {
    if (url === '/api/auto-carve') {
      const body = JSON.parse(options.body);
      posted.push(body);
      return jsonResponse({ status: 'ok', busy: false, latest_scan: latestScan });
    }
    if (url === '/api/presets') {
      return jsonResponse({
        presets: [
          { id: 'demo_head', label: 'Demo Head', default: true },
          { id: 'scan_new', label: 'Scan New', default: false },
        ],
        latest_scan: latestScan,
      });
    }
    throw new Error(`unexpected fetch ${url}`);
  };

  context.hooks.clearPreview = () => {
    clearedPreview = true;
  };
  context.hooks.switchMobileTab = (tab) => {
    switchedTab = tab;
  };
  context.hooks.sculptAndSimulate = async (opts) => {
    simOptions = opts;
    assert.equal(opts.autoPlay, true);
    assert.equal(opts.precheck, true);
    assert.equal(opts.presetId, 'scan_new');
    assert.equal(opts.shouldAutoPlay(), true);
    return 'playing';
  };

  // Arm on baseline seq 1.
  await autoCarve.setAutoCarveEnabled(true);
  assert.equal(simOptions, null);

  // New scan seq 2 arrives.
  latestScan = { seq: 2, id: 'scan_new', label: 'Scan New' };
  await autoCarve.pollAndHeartbeat();

  assert.ok(simOptions, 'sculptAndSimulate must run on new scan');
  assert.equal(clearedPreview, true);
  assert.equal(switchedTab, 'sim');
  assert.equal(context.state.selectedLibraryModelId, 'scan_new');
  assert.equal(context.state.autoCarvePhase, 'carving');
  assert.equal(elements.get('auto-carve-badge-text').textContent, 'AUTO-CARVE: CARVING Scan New');

  // Verify the state transitions posted to the server: listening -> generating -> carving.
  const states = posted.map((entry) => entry.state);
  assert.deepEqual(states, ['listening', 'listening', 'generating', 'carving']);

  // Playback reaches COMPLETE -> immediately releases back to listening.
  autoCarve.onPlaybackStateChange('complete');
  await new Promise((resolve) => setTimeout(resolve, 10));
  assert.equal(context.state.autoCarvePhase, 'listening');
  assert.equal(posted[posted.length - 1].state, 'listening');

  await autoCarve.setAutoCarveEnabled(false);
});

test('fatal fault or generation error releases server lock back to listening without playing', async () => {
  autoCarve._resetAutoCarveForTests('test-tab-3');
  const posted = [];
  let latestScan = null;

  globalThis.fetch = async (url, options = {}) => {
    if (url === '/api/auto-carve') {
      const body = JSON.parse(options.body);
      posted.push(body);
      return jsonResponse({ status: 'ok', busy: false, latest_scan: latestScan });
    }
    if (url === '/api/presets') {
      return jsonResponse({
        presets: [{ id: 'scan_fault', label: 'Scan Fault', default: false }],
        latest_scan: latestScan,
      });
    }
    throw new Error(`unexpected fetch ${url}`);
  };

  context.hooks.sculptAndSimulate = async () => 'fault';

  await autoCarve.setAutoCarveEnabled(true);
  latestScan = { seq: 1, id: 'scan_fault', label: 'Scan Fault' };
  await autoCarve.pollAndHeartbeat();

  assert.equal(context.state.autoCarvePhase, 'listening');
  assert.equal(posted[posted.length - 1].state, 'listening');

  await autoCarve.setAutoCarveEnabled(false);
});

test('manual intervention during generation suppresses auto-play', async () => {
  autoCarve._resetAutoCarveForTests('test-tab-4');
  let latestScan = null;
  let shouldAutoPlayResult = null;

  globalThis.fetch = async (url, options = {}) => {
    if (url === '/api/auto-carve') {
      return jsonResponse({ status: 'ok', busy: false, latest_scan: latestScan });
    }
    if (url === '/api/presets') {
      return jsonResponse({
        presets: [{ id: 'scan_override', label: 'Scan Override', default: false }],
        latest_scan: latestScan,
      });
    }
    throw new Error(`unexpected fetch ${url}`);
  };

  context.hooks.sculptAndSimulate = async (opts) => {
    // User selects another preset while generation is running.
    autoCarve.markManualIntervention();
    shouldAutoPlayResult = opts.shouldAutoPlay();
    return shouldAutoPlayResult ? 'playing' : 'ok';
  };

  await autoCarve.setAutoCarveEnabled(true);
  latestScan = { seq: 1, id: 'scan_override', label: 'Scan Override' };
  await autoCarve.pollAndHeartbeat();

  assert.equal(shouldAutoPlayResult, false);
  assert.equal(context.state.autoCarvePhase, 'listening');

  await autoCarve.setAutoCarveEnabled(false);
});

test('applyPresetsList separates bundled presets from face scans and imported models', () => {
  api.applyPresetsList([
    { id: 'demo_head', label: 'Demo Head', category: 'preset', mutable: false, default: true },
    { id: 'head_2', label: 'Head 2', category: 'preset', mutable: false, default: false },
    { id: 'scan_1', label: 'Greg Scan', category: 'scan', mutable: true, default: false },
    { id: 'import_1', label: 'Custom Bust', category: 'imported', mutable: true, default: false },
  ]);

  assert.deepEqual(
    elements.get('preset-select').children.map((opt) => opt.value),
    ['demo_head', 'head_2'],
    'preset-select holds bundled presets only'
  );
  assert.equal(elements.get('preset-select').value, 'demo_head');
  assert.equal(context.state.selectedLibraryModelId, '');

  const lib = elements.get('model-library');
  const groupLabels = lib.children
    .filter((node) => node.className === 'model-group-label')
    .map((node) => node.textContent);
  assert.deepEqual(groupLabels, ['Face Scans', 'Imported Models']);

  api.selectPreset('import_1');
  assert.equal(context.state.selectedLibraryModelId, 'import_1');
  assert.equal(api.activeModelId(), 'import_1');
  assert.equal(elements.get('model-note').textContent, 'Imported: Custom Bust');

  api.selectPreset('head_2');
  assert.equal(context.state.selectedLibraryModelId, '');
  assert.equal(elements.get('preset-select').value, 'head_2');
  assert.equal(api.activeModelId(), 'head_2');
});

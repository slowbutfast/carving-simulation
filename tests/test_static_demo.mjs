/**
 * Unit tests for hosted static demo mode (multi-pattern catalog, gzip decoding,
 * auto-load paused at frame 0, in-memory payload caching, and Sculpt & Simulate
 * activation).
 */

import test from 'node:test';
import assert from 'node:assert/strict';
import path from 'node:path';
import zlib from 'node:zlib';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const STUDIO_DIR = path.join(ROOT, 'static', 'studio');

function makeElement(tagName) {
  const node = {
    tagName,
    nodeType: 1,
    className: '',
    style: {},
    dataset: {},
    attributes: {},
    children: [],
    textContent: '',
    value: '',
    disabled: false,
    hidden: false,
    classList: { add: () => {}, remove: () => {}, toggle: () => {} },
    setAttribute: (name, value) => {
      node.attributes[name] = String(value);
    },
    appendChild: (child) => {
      node.children.push(child);
      return child;
    },
    append: (...children) => {
      for (const child of children) node.appendChild(child);
    },
    addEventListener: () => {},
    removeEventListener: () => {},
    remove: () => {},
    querySelector: () => null,
  };
  return node;
}

function installDomStubs(search = '') {
  globalThis.window = {
    location: { search },
    matchMedia: () => ({ matches: false }),
    setTimeout,
    clearTimeout,
    addEventListener: () => {},
    removeEventListener: () => {},
  };
  globalThis.document = {
    getElementById: () => null,
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: () => {},
    createElement: (tagName) => makeElement(String(tagName)),
    createTextNode: (text) => ({
      nodeType: 3,
      tagName: '#text',
      textContent: String(text),
      children: [],
    }),
    body: { appendChild: () => {} },
  };
}

const b64 = (typedArray) =>
  Buffer.from(typedArray.buffer, typedArray.byteOffset, typedArray.byteLength).toString('base64');

function samplePayload(preset = 'demo') {
  const col = (values, Type = Float32Array) => ({
    b64: b64(new Type(values)),
    dtype: Type === Uint8Array ? 'uint8' : 'float32',
    length: values.length,
  });
  return {
    status: 'ok',
    service: 'carver-sim',
    version: '0.1.0',
    preset,
    sliders_enabled: false,
    config: {
      stock: { shape: 'box', X_stock_mm: 100, Y_stock_mm: 120, H_stock_mm: 56 },
    },
    target_mesh: {
      vertices_b64: b64(new Float32Array([0, 0, 0, 10, 0, 0, 0, 10, 0])),
      faces_b64: b64(new Uint32Array([0, 1, 2])),
      vertex_count: 3,
      face_count: 1,
    },
    trajectory: {
      frame_count: 3,
      stage_names: ['roughing'],
      columns: {
        t: col([0, 0.5, 1]),
        r: col([30, 31, 32]),
        theta: col([0, 0.1, 0.2]),
        h: col([110, 110, 110]),
        phi: col([0, 0, 0]),
        r_s: col([30, 31, 32]),
        theta_s: col([0, 0.1, 0.2]),
        z_s: col([50, 50, 50]),
        v_tip: col([20, 20, 20]),
        is_rapid: col([0, 0, 0], Uint8Array),
        stage: col([0, 0, 0], Uint8Array),
        tip_xyz_wax: col([30, 0, 50, 31, 0, 50, 32, 0, 50]),
        tool_axis_wax: col([0, 0, 1, 0, 0, 1, 0, 0, 1]),
      },
    },
    diagnostics: [],
    collision_log: { events: [] },
    summary: { generation_ms: 0, cached: true },
  };
}

async function harness(search = '') {
  installDomStubs(search);
  const context = await import(pathToFileURL(path.join(STUDIO_DIR, 'context.js')).href);
  const decode = await import(pathToFileURL(path.join(STUDIO_DIR, 'decode.js')).href);
  const api = await import(pathToFileURL(path.join(STUDIO_DIR, 'api.js')).href);
  const simulation = await import(pathToFileURL(path.join(STUDIO_DIR, 'simulation.js')).href);

  const ids = [
    'preset-select',
    'menu-presets',
    'simulate-button',
    'sculpt-hint',
    'status-text',
    'status-state',
    'diagnostics',
    'diag-count',
    'collisionCount',
    'sim-scrubber',
    'playBtn',
    'nextBtn',
    'prevBtn',
    'endBtn',
    'processing-overlay',
    'progress-label',
    'progress-fill',
    'progress-bar',
    'progress-pct',
    'progress-elapsed',
  ];
  const nodes = {};
  for (const id of ids) {
    nodes[id] = makeElement('div');
    context.dom[id] = nodes[id];
  }

  context.state.staticDemo = false;
  context.state.demoToolpathUrl = null;
  context.state.demoToolpaths = [];
  context.state.generating = false;
  context.state.presetsReady = true;
  context.state.playing = false;
  context.state.index = 0;
  context.state.frames = null;
  context.state.frameCount = 0;
  context.state.faultCode = null;
  context.view.cachedDemoPayloads = new Map();
  context.view.rig = {
    configure: () => {},
    setTargetMesh: () => {},
    setTargetVisible: () => {},
    setFault: () => {},
    update: () => {},
    getProvenance: () => ({ stepSha256: null, homePose: null, unassignedParts: [] }),
  };
  context.view.wax = {
    setStock: () => false,
    setPath: () => {},
    setAuditAll: () => {},
    seek: () => {},
  };

  return { context, decode, api, simulation, nodes };
}

test('decodeCachedPayload decodes both gzip-compressed and plain JSON buffers', async () => {
  const { decode } = await harness();
  const data = { status: 'ok', frame_count: 42 };
  const raw = Buffer.from(JSON.stringify(data), 'utf8');
  const gz = zlib.gzipSync(raw);

  assert.deepEqual(
    await decode.decodeCachedPayload(gz.buffer.slice(gz.byteOffset, gz.byteOffset + gz.byteLength)),
    data
  );
  assert.deepEqual(
    await decode.decodeCachedPayload(
      raw.buffer.slice(raw.byteOffset, raw.byteOffset + raw.byteLength)
    ),
    data
  );
});

test('loadLimits auto-loads static demo paused at frame 0 only when static_demo is true', async () => {
  const { context, api, nodes } = await harness();
  const originalFetch = globalThis.fetch;
  const originalLoadDemo = context.hooks.loadStaticDemo;
  const demoCalls = [];
  context.hooks.loadStaticDemo = (opts) => {
    demoCalls.push(opts);
    return Promise.resolve('ok');
  };

  try {
    // Local mode: static_demo false -> must NOT trigger auto-load.
    globalThis.fetch = async () => ({
      ok: true,
      status: 200,
      text: async () =>
        JSON.stringify({
          status: 'ok',
          static_demo: false,
          demo_toolpath_url: '/demo/demo_head_toolpath.bin',
          demo_toolpaths: [
            {
              id: 'demo_head',
              label: 'Demo Head (face-up)',
              url: '/demo/demo_head_toolpath.bin',
              default: true,
            },
          ],
        }),
    });
    await api.loadLimits();
    assert.equal(context.state.staticDemo, false);
    assert.deepEqual(demoCalls, []);

    // Hosted Vercel mode: static_demo true -> populates catalog & triggers auto-load paused.
    globalThis.fetch = async () => ({
      ok: true,
      status: 200,
      text: async () =>
        JSON.stringify({
          status: 'ok',
          static_demo: true,
          demo_toolpath_url: '/demo/demo_head_toolpath.bin',
          demo_toolpaths: [
            {
              id: 'demo_head',
              label: 'Demo Head (face-up)',
              url: '/demo/demo_head_toolpath.bin',
              default: true,
            },
            {
              id: 'bowl_sunburst',
              label: 'Bowl Sunburst',
              url: '/demo/bowl_sunburst_toolpath.bin',
              default: false,
            },
          ],
        }),
    });
    await api.loadLimits();
    assert.equal(context.state.staticDemo, true);
    assert.equal(context.state.demoToolpaths.length, 2);
    assert.equal(nodes['preset-select'].value, 'demo_head');
    assert.deepEqual(demoCalls, [{ presetId: null, autoPlay: false }]);
  } finally {
    globalThis.fetch = originalFetch;
    context.hooks.loadStaticDemo = originalLoadDemo;
  }
});

test('loadStaticDemo loads paused at frame 0 and SCULPT & SIMULATE reuses cache and plays', async () => {
  const { context, simulation, nodes } = await harness();
  const originalFetch = globalThis.fetch;
  const originalPlay = context.hooks.play;
  const originalClearPreview = context.hooks.clearPreview;

  let playCalls = 0;
  context.hooks.play = () => {
    playCalls += 1;
    context.state.playing = true;
  };
  context.hooks.clearPreview = () => {};

  const gzHead = zlib.gzipSync(Buffer.from(JSON.stringify(samplePayload('demo')), 'utf8'));
  const gzSunburst = zlib.gzipSync(Buffer.from(JSON.stringify(samplePayload('sunburst')), 'utf8'));
  const fetches = [];
  globalThis.fetch = async (url) => {
    fetches.push(String(url));
    const buf = String(url).includes('bowl_sunburst') ? gzSunburst : gzHead;
    return {
      ok: true,
      status: 200,
      arrayBuffer: async () => buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength),
    };
  };

  try {
    context.state.staticDemo = true;
    context.state.demoToolpathUrl = '/demo/demo_head_toolpath.bin';
    context.state.demoToolpaths = [
      {
        id: 'demo_head',
        label: 'Demo Head (face-up)',
        url: '/demo/demo_head_toolpath.bin',
        default: true,
      },
      {
        id: 'bowl_sunburst',
        label: 'Bowl Sunburst',
        url: '/demo/bowl_sunburst_toolpath.bin',
        default: false,
      },
    ];
    nodes['preset-select'].value = 'demo_head';

    // 1. Initial auto-load: paused at frame 0, transport enabled, play not called.
    const initialOutcome = await simulation.loadStaticDemo({ autoPlay: false });
    assert.equal(initialOutcome, 'ok');
    assert.deepEqual(fetches, ['/demo/demo_head_toolpath.bin']);
    assert.equal(context.state.index, 0);
    assert.equal(context.state.playing, false);
    assert.equal(playCalls, 0);
    assert.equal(nodes.playBtn.disabled, false);
    assert.match(nodes['sculpt-hint'].textContent, /cached demo/);

    // 2. Pressing SCULPT & SIMULATE reuses in-memory cache (no new fetch, no /jobs POST) and plays.
    context.state.index = 2;
    const clickOutcome = await simulation.sculptAndSimulate();
    assert.equal(clickOutcome, 'playing');
    assert.deepEqual(fetches, ['/demo/demo_head_toolpath.bin']);
    assert.equal(context.state.index, 0);
    assert.equal(context.state.playing, true);
    assert.equal(playCalls, 1);

    // 3. Switching to a second preloaded pattern fetches that pattern and plays it.
    nodes['preset-select'].value = 'bowl_sunburst';
    const secondOutcome = await simulation.sculptAndSimulate();
    assert.equal(secondOutcome, 'playing');
    assert.deepEqual(fetches, [
      '/demo/demo_head_toolpath.bin',
      '/demo/bowl_sunburst_toolpath.bin',
    ]);
    assert.equal(context.state.data.preset, 'sunburst');
    assert.equal(playCalls, 2);
  } finally {
    globalThis.fetch = originalFetch;
    context.hooks.play = originalPlay;
    context.hooks.clearPreview = originalClearPreview;
  }
});

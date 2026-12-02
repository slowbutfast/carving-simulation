/**
 * Structure guards for the studio client (decompose-monoliths).
 *
 * The studio is `static/app.js` (the single `<script type="module">` entry) plus
 * `static/studio/*.js`. This test:
 *
 * - builds the relative-import graph of those files and asserts it is acyclic
 *   (an injected cycle in a fixture graph is reported, so the detector itself is
 *   covered);
 * - asserts every relative import resolves to a file the browser will serve;
 * - unit-tests `decode.js` (base64 -> typed array, column decoding, frame count)
 *   and `jobs.js` (failure text), which are pure enough to run under Node.
 */

import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const STUDIO_DIR = path.join(ROOT, 'static', 'studio');
const ENTRY = path.join(ROOT, 'static', 'app.js');

const STUDIO_MODULES = [
  'context.js',
  'scene.js',
  'decode.js',
  'api.js',
  'model_panel.js',
  'jobs.js',
  'simulation.js',
  'transport.js',
  'status.js',
  'shell.js',
];

const read = (absolute) => fs.readFileSync(absolute, 'utf8');

const IMPORT = /(?:^|\n)\s*import\s+(?:[^'"]*?\sfrom\s+)?['"]([^'"]+)['"]/g;

/** Relative import specifiers of one file, in source order. */
export function relativeImports(source) {
  const specifiers = [];
  for (const match of source.matchAll(IMPORT)) {
    if (match[1].startsWith('.')) specifiers.push(match[1]);
  }
  return specifiers;
}

/** `{ file: [imported file, ...] }` for the given absolute paths. */
export function buildGraph(files) {
  const graph = new Map();
  for (const file of files) {
    const targets = relativeImports(read(file)).map((specifier) =>
      path.resolve(path.dirname(file), specifier)
    );
    graph.set(file, targets);
  }
  return graph;
}

/** Every cycle in `graph`, each as the node path that closes it. */
export function findCycles(graph) {
  const cycles = [];
  const state = new Map(); // undefined = unvisited, 'open', 'done'
  const stack = [];

  const visit = (node) => {
    const mark = state.get(node);
    if (mark === 'done') return;
    if (mark === 'open') {
      const start = stack.indexOf(node);
      cycles.push([...stack.slice(start), node]);
      return;
    }
    state.set(node, 'open');
    stack.push(node);
    for (const next of graph.get(node) || []) visit(next);
    stack.pop();
    state.set(node, 'done');
  };

  for (const node of graph.keys()) visit(node);
  return cycles;
}

function studioFiles() {
  const files = [ENTRY];
  if (fs.existsSync(STUDIO_DIR)) {
    for (const name of fs.readdirSync(STUDIO_DIR).sort()) {
      if (name.endsWith('.js')) files.push(path.join(STUDIO_DIR, name));
    }
  }
  return files;
}

const relative = (absolute) => path.relative(ROOT, absolute).split(path.sep).join('/');

/** Minimal browser globals so the studio modules import under Node. */
function installDomStubs() {
  globalThis.window = {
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
    createElement: () => ({
      style: {},
      classList: { add: () => {}, remove: () => {}, toggle: () => {} },
      setAttribute: () => {},
      append: () => {},
      appendChild: () => {},
      addEventListener: () => {},
    }),
    body: { appendChild: () => {} },
  };
}

const base64 = (typedArray) =>
  Buffer.from(typedArray.buffer, typedArray.byteOffset, typedArray.byteLength).toString('base64');

test('the studio is app.js plus one module per concern', () => {
  assert.ok(fs.existsSync(ENTRY), 'static/app.js must exist');
  assert.ok(fs.existsSync(STUDIO_DIR), 'static/studio/ must exist');
  const present = new Set(fs.readdirSync(STUDIO_DIR));
  for (const name of STUDIO_MODULES) {
    assert.ok(present.has(name), `static/studio/${name} is missing`);
  }
});

test('every relative import in the studio resolves to a shipped file', () => {
  for (const file of studioFiles()) {
    for (const specifier of relativeImports(read(file))) {
      const target = path.resolve(path.dirname(file), specifier);
      assert.ok(fs.existsSync(target), `${relative(file)} imports missing ${specifier}`);
      assert.ok(
        target.startsWith(path.join(ROOT, 'static')),
        `${relative(file)} imports ${specifier} outside static/`
      );
    }
  }
});

test('the studio import graph is acyclic', () => {
  const cycles = findCycles(buildGraph(studioFiles()));
  assert.deepEqual(
    cycles.map((cycle) => cycle.map(relative)),
    [],
    'static/studio/*.js must not import in a cycle'
  );
});

test('an injected cycle is reported', () => {
  const graph = new Map([
    ['/studio/a.js', ['/studio/b.js']],
    ['/studio/b.js', ['/studio/c.js']],
    ['/studio/c.js', ['/studio/a.js']],
    ['/studio/d.js', []],
  ]);
  const cycles = findCycles(graph);
  assert.equal(cycles.length, 1);
  assert.deepEqual(cycles[0], ['/studio/a.js', '/studio/b.js', '/studio/c.js', '/studio/a.js']);
});

test('decode.js decodes base64 payloads and columns', async () => {
  installDomStubs();
  const decode = await import(pathToFileURL(path.join(STUDIO_DIR, 'decode.js')).href);

  const floats = new Float32Array([1.5, -2.25, 0]);
  const decoded = decode.decodeBase64(base64(floats), Float32Array);
  assert.ok(decoded instanceof Float32Array);
  assert.deepEqual([...decoded], [1.5, -2.25, 0]);

  const flags = new Uint8Array([1, 0, 1]);
  assert.deepEqual([...decode.decodeBase64(base64(flags), Uint8Array)], [1, 0, 1]);

  const column = (values, Type = Float32Array) => ({
    b64: base64(new Type(values)),
    dtype: 'f4',
  });
  const trajectory = {
    frame_count: 3,
    columns: {
      t: column([0, 0.5, 1]),
      r: column([1, 2, 3]),
      theta: column([0, 0.1, 0.2]),
      h: column([10, 11, 12]),
      phi: column([0, 0.01, 0.02]),
      r_s: column([0, 0, 0]),
      theta_s: column([0, 0.1, 0.2]),
      z_s: column([1, 2, 3]),
      v_tip: column([0, 5, 6]),
      is_rapid: column([0, 1, 0], Uint8Array),
      tip_xyz_wax: column([0, 0, 0, 1, 1, 1, 2, 2, 2]),
      tool_axis_wax: column([0, 0, 1, 0, 0, 1, 0, 0, 1]),
    },
  };
  const columns = decode.decodeColumns(trajectory);
  assert.equal(columns.t.length, 3);
  assert.deepEqual([...columns.is_rapid], [0, 1, 0]);
  assert.equal(columns.tip_xyz_wax.length, 9);

  const context = await import(pathToFileURL(path.join(STUDIO_DIR, 'context.js')).href);
  context.state.frames = columns;
  context.state.frameCount = trajectory.frame_count;

  const frame = decode.frameAt(1);
  assert.equal(frame.t, 0.5);
  assert.equal(frame.r, 2);
  assert.equal(frame.is_rapid, true);
  assert.deepEqual(frame.tip_xyz_wax, [1, 1, 1]);
  assert.deepEqual(frame.tool_axis_wax, [0, 0, 1]);
});

test('jobs.js reports the first human-readable failure', async () => {
  installDomStubs();
  const jobs = await import(pathToFileURL(path.join(STUDIO_DIR, 'jobs.js')).href);

  assert.equal(
    jobs.jobErrorText({ detail: { diagnostics: [{ message: 'stock too tall' }] } }),
    'stock too tall'
  );
  assert.equal(jobs.jobErrorText({ detail: [{ msg: 'field required' }] }), 'field required');
  assert.equal(jobs.jobErrorText({ detail: 'plain detail' }), 'plain detail');
  assert.equal(jobs.jobErrorText(null), null);

  assert.match(jobs.jobFailureMessage({ status: 0 }), /Lost contact/);
  assert.match(jobs.jobFailureMessage({ status: 503 }), /could not generate/);
  assert.equal(
    jobs.jobFailureMessage({ status: 422, body: { detail: 'bad sliders' } }),
    'bad sliders'
  );
  assert.match(jobs.jobFailureMessage({ status: 418, body: null }), /HTTP 418/);
});

/**
 * Static lint tests for the XP Luna studio shell.
 *
 * These read the shipped sources directly with `node:fs` and pin the structure
 * promised by the `xp-studio-ui` spec: the 6-layer window chrome, the transport
 * dock, exactly five status cells, the /vendor three.js import map, the
 * `+Y`-up zero-trig rig wiring, Google DESIGN.md structure, and a strict
 * no-emoji guard over HTML, CSS and JS.
 */

import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const read = (relative) => fs.readFileSync(path.join(ROOT, relative), 'utf8');

// The studio client is `static/app.js` (the entry) plus `static/studio/*.js`.
// Every file-scoped guard below iterates all of them, so a module that moves
// out of app.js stays covered.
const studioFiles = () => {
  const files = ['static/app.js'];
  for (const name of fs.readdirSync(path.join(ROOT, 'static', 'studio')).sort()) {
    if (name.endsWith('.js')) files.push(`static/studio/${name}`);
  }
  return files;
};
const studioSources = () => studioFiles().map((relative) => [relative, read(relative)]);
const studioText = () => studioSources().map(([, source]) => source).join('\n');

const hasClass = (source, name) =>
  new RegExp(`class="[^"]*\\b${name}\\b[^"]*"`).test(source);

/** The opening tag that carries `id="<id>"`, or null when it is absent. */
const elementTag = (html, id) => {
  const at = html.indexOf(`id="${id}"`);
  if (at < 0) return null;
  const open = html.lastIndexOf('<', at);
  const close = html.indexOf('>', at);
  return open >= 0 && close > at ? html.slice(open, close + 1) : null;
};

// Emoji and dingbat ranges only.  Typographic punctuation (em dash, middle dot,
// multiplication sign, ellipsis, degree, greater-or-equal) is allowed.
const EMOJI = /[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\u{2B00}-\u{2BFF}\u{FE0F}]/u;

test('index.html renders the 6-layer XP window shell', () => {
  const html = read('static/index.html');

  assert.match(html, /class="desktop"/);
  assert.match(html, /id="studio-window"/);
  assert.ok(hasClass(html, 'titlebar'), 'titlebar class');
  assert.ok(hasClass(html, 'menu-bar'), 'menu-bar class');
  assert.ok(hasClass(html, 'mobile-tabs'), 'mobile-tabs class');
  assert.match(html, /inset-well viewport-well/);
  assert.ok(hasClass(html, 'transport-dock'), 'transport-dock class');
  assert.match(html, /<footer[^>]*class="status-bar"/);

  for (const id of [
    'simulate-button',
    'help-dialog',
    'sim-scrubber',
    'sim-time',
    'sim-speed',
    'preset-select',
    'file-input',
    'model-note',
    'machineDetailBtn',
    'unassigned-note',
  ]) {
    assert.ok(html.includes(`id="${id}"`), `index.html must contain id="${id}"`);
  }

  assert.ok(html.includes('4-DOF Wax Carver Studio 2001'));
  assert.ok(html.includes('/vendor/build/three.module.js'));
});

test('status bar exposes exactly five status cells', () => {
  const html = read('static/index.html');
  for (const id of [
    'status-text',
    'status-joints',
    'status-tip',
    'status-feed',
    'status-state',
  ]) {
    assert.ok(html.includes(`id="${id}"`), `index.html must contain id="${id}"`);
  }
  const cells = html.match(/class="status-cell/g) || [];
  assert.equal(cells.length, 5, `expected 5 status cells, found ${cells.length}`);
});

test('xp.css defines XP chrome, transport dock and 3D material tokens', () => {
  const css = read('static/xp.css');
  for (const selector of [
    '.desktop',
    '.window',
    '.titlebar',
    '.menu-bar',
    '.mobile-tabs',
    '.inset-well',
    '.viewport-well',
    '.transport-dock',
    '.transport-btn',
    '.transport-scrubber',
    '.transport-time',
    '.transport-speed',
    '.status-bar',
    '.status-cell',
    '.status-badge-collision',
  ]) {
    assert.ok(css.includes(selector), `xp.css must define ${selector}`);
  }

  assert.match(css, /--wax-stock\s*:\s*#e8d595/);
  assert.match(css, /--target-face-ghost\s*:\s*#3b82f6/);
  assert.match(css, /--rig-metal\s*:\s*#64748b/);
  assert.match(css, /--cutter-hot\s*:\s*#f97316/);
});

test('the studio wires ResizeObserver, the CAD rig, gallery scene and simulation API', () => {
  const studio = studioText();
  for (const needle of [
    'ResizeObserver',
    'CadCarverRig',
    'RoomEnvironment',
    '0xf0ede0',
    'camera.up.set(0, 1, 0)',
    'sim-scrubber',
    'Machine Detail',
    'Provenance',
    'Unassigned',
  ]) {
    assert.ok(studio.includes(needle), `the studio must contain ${needle}`);
  }
  assert.ok(
    studio.includes('/api/sculpt-and-sim'),
    'the studio must POST to /api/sculpt-and-sim'
  );
  assert.ok(/\bPOST\b/.test(studio), 'the studio must use POST');
});

test('every studio file keeps +Y up and zero JavaScript trig', () => {
  for (const [relative, source] of studioSources()) {
    assert.ok(!source.includes('Math.sin'), `${relative} must contain zero Math.sin`);
    assert.ok(!source.includes('Math.cos'), `${relative} must contain zero Math.cos`);
    assert.ok(
      !source.includes('camera.up.set(0, 0, 1)'),
      `${relative} must not flip the up axis`
    );
  }
});

test('cad_rig.js keeps +Y up and zero JavaScript trig', () => {
  const rig = read('static/cad_rig.js');
  assert.ok(!rig.includes('Math.sin'));
  assert.ok(!rig.includes('Math.cos'));
  assert.ok(!rig.includes('camera.up.set(0, 0, 1)'));
});

test('UI sources are free of Unicode emoji', () => {
  const sources = [
    ['static/index.html', read('static/index.html')],
    ['static/xp.css', read('static/xp.css')],
    ...studioSources(),
    ['static/viewer.html', read('static/viewer.html')],
    ['static/viewer.js', read('static/viewer.js')],
    ['static/viewer_core.js', read('static/viewer_core.js')],
  ];
  for (const [relative, source] of sources) {
    const match = source.match(EMOJI);
    assert.equal(
      match,
      null,
      `${relative} contains emoji ${match ? JSON.stringify(match[0]) : ''}`
    );
  }
});

test('index.html renders the XP progress overlay inside the viewport well', () => {
  const html = read('static/index.html');

  const wellAt = html.indexOf('inset-well viewport-well');
  const viewportAt = html.indexOf('<div id="viewport"');
  const overlayAt = html.indexOf('id="processing-overlay"');
  const dockAt = html.indexOf('class="transport-dock"');
  assert.ok(wellAt >= 0 && viewportAt > wellAt, 'the viewport well must contain #viewport');
  assert.ok(overlayAt > viewportAt, '#processing-overlay must follow #viewport');
  assert.ok(
    dockAt > overlayAt,
    '#processing-overlay must sit inside .inset-well.viewport-well before .transport-dock'
  );

  const overlay = elementTag(html, 'processing-overlay');
  assert.ok(overlay, 'index.html must contain id="processing-overlay"');
  assert.ok(hasClass(overlay, 'processing-overlay'), 'overlay keeps the processing-overlay class');
  assert.match(overlay, /\shidden\b/, 'overlay starts hidden');
  assert.ok(hasClass(html, 'processing-progress-box'), 'processing-progress-box class');

  const label = elementTag(html, 'progress-label');
  assert.ok(label, 'index.html must contain id="progress-label"');
  assert.match(label, /aria-live="polite"/);
  assert.match(html, /id="progress-label"[^>]*>Sculpting</);

  const bar = elementTag(html, 'progress-bar');
  assert.ok(bar, 'index.html must contain id="progress-bar"');
  assert.match(bar, /role="progressbar"/);
  assert.match(bar, /aria-labelledby="progress-label"/);
  assert.match(bar, /aria-valuemin="0"/);
  assert.match(bar, /aria-valuemax="100"/);
  assert.match(bar, /aria-valuenow="0"/);

  const fill = elementTag(html, 'progress-fill');
  assert.ok(fill, 'index.html must contain id="progress-fill"');
  assert.ok(hasClass(fill, 'xp-progress-fill'), '#progress-fill keeps the xp-progress-fill class');
  assert.ok(hasClass(html, 'xp-progress-track'), 'xp-progress-track class wraps the fill');

  assert.match(html, /id="progress-pct"[^>]*>0%</);
  assert.match(html, /id="progress-elapsed"[^>]*>0 s</);
});

test('xp.css styles the segmented XP Luna progress bar', () => {
  const css = read('static/xp.css');

  for (const selector of [
    '.processing-overlay',
    '.processing-overlay[hidden]',
    '.processing-progress-box',
    '.xp-progress-track',
    '.xp-progress-fill',
  ]) {
    assert.ok(css.includes(selector), `xp.css must define ${selector}`);
  }

  assert.match(css, /\.processing-overlay\[hidden\]\s*\{[^}]*display:\s*none/);
  assert.match(css, /\.processing-progress-box\s*\{[^}]*var\(--surface\)/);
  assert.match(css, /\.xp-progress-track\s*\{[^}]*var\(--surface-light\)/);
  assert.match(css, /\.xp-progress-fill\s*\{[^}]*repeating-linear-gradient\(\s*90deg,\s*#70c040/);
  assert.match(css, /\.xp-progress-fill\s*\{[^}]*transition:\s*width/);
  assert.match(
    css,
    /@media\s*\(prefers-reduced-motion:\s*reduce\)\s*\{[\s\S]*?\.xp-progress-fill\s*\{[^}]*transition:\s*none/
  );
  assert.match(css, /#progress-pct[^{]*\{[^}]*var\(--font-code\)/);
  assert.match(css, /#progress-elapsed[^{]*\{[^}]*var\(--font-code\)/);
});

test('the studio polls the async toolpath job API and cleans up on unload', () => {
  const studio = studioText();

  for (const needle of [
    '/api/sculpt-and-sim/jobs',
    'pagehide',
    'keepalive: true',
    'visibilitychange',
    'aria-valuenow',
    'Gouge check',
    'Feed check',
    'Previous generation is stopping',
  ]) {
    assert.ok(studio.includes(needle), `the studio must contain ${needle}`);
  }

  assert.match(studio, /POLL_INTERVAL_MS\s*=\s*500/);
  assert.match(studio, /MAX_TRANSIENT_FAILURES\s*=\s*3/);
  assert.match(studio, /method:\s*'DELETE'/);
  assert.match(studio, /\/api\/sculpt-and-sim\/jobs[\s\S]{0,300}?method:\s*'POST'/);
  assert.match(studio, /detail\?\.diagnostics|detail\.diagnostics/);
  assert.ok(
    !studio.includes('setInterval('),
    'polling must chain setTimeout, not setInterval'
  );
  assert.ok(
    !studio.includes("requestJson('Sculpt & Simulate', '/api/sculpt-and-sim'"),
    'sculptAndSimulate must no longer POST the synchronous endpoint'
  );
});

test('package.json runs this lint suite through safe-test --node', () => {
  const pkg = JSON.parse(read('package.json'));
  const script = String(pkg.scripts?.['test:node'] || '');
  assert.ok(
    script.includes('tests/test_xp_ui_lint.mjs'),
    'npm run test:node must include tests/test_xp_ui_lint.mjs'
  );
  for (const file of ['tests/test_viewer_core.mjs', 'tests/test_viewer_page.mjs']) {
    assert.ok(script.includes(file), `npm run test:node must include ${file}; unlisted files never run`);
  }
});

// ---------------------------------------------------------------------------
// Model viewer (add-model-viewer)
// ---------------------------------------------------------------------------

/** The imports map of an HTML file's inline import map. */
const importMapOf = (html, relative) => {
  const match = html.match(/<script type="importmap">([\s\S]*?)<\/script>/);
  assert.ok(match, `${relative} must contain an inline import map`);
  return JSON.parse(match[1]).imports;
};

test('index.html offers Model Manager in the static File menu', () => {
  const html = read('static/index.html');
  const fileAt = html.indexOf('id="menu-file"');
  const presetsAt = html.indexOf('id="menu-presets"');
  const viewerAt = html.indexOf('id="menu-viewer"');
  assert.ok(fileAt >= 0 && presetsAt > fileAt, 'the File and Presets menus must exist in order');
  assert.ok(
    viewerAt > fileAt && viewerAt < presetsAt,
    '#menu-viewer must sit inside #menu-file and never inside #menu-presets'
  );

  const anchor = elementTag(html, 'menu-viewer');
  assert.ok(anchor, 'index.html must contain id="menu-viewer"');
  assert.ok(anchor.startsWith('<a'), `#menu-viewer must be an anchor, got ${anchor}`);
  assert.ok(hasClass(anchor, 'menu-option'), '#menu-viewer must carry the menu-option class');
  assert.match(anchor, /href="\/viewer\.html"/);
  assert.match(anchor, /target="_blank"/);
  assert.match(anchor, /rel="noopener"/);
  assert.match(anchor, /role="menuitem"/);
  assert.ok(html.includes('Model Manager...'), 'the File menu label must read Model Manager...');

  const separatorAt = html.lastIndexOf('menu-separator', viewerAt);
  const sculptAt = html.indexOf('id="menu-sculpt"');
  assert.ok(
    separatorAt > sculptAt,
    'a menu separator must follow Sculpt & Simulate before the viewer item'
  );
});

test('viewer.html is a standalone Model Manager XP window with the shared import map', () => {
  const html = read('static/viewer.html');
  const indexHtml = read('static/index.html');
  assert.deepEqual(
    importMapOf(html, 'static/viewer.html'),
    importMapOf(indexHtml, 'static/index.html'),
    'the viewer must declare the same import map as the studio'
  );
  assert.ok(html.includes('href="/xp.css"'), 'the viewer must load the shared XP stylesheet');
  assert.ok(html.includes('<title>Model Manager</title>'), 'viewer.html title must be Model Manager');

  const stage = elementTag(html, 'viewer-stage');
  assert.ok(stage, 'viewer.html must contain id="viewer-stage"');
  assert.match(stage, /tabindex="0"/, '#viewer-stage must be keyboard focusable');
  assert.match(stage, /role="img"/, '#viewer-stage must expose an accessible image role');

  const status = elementTag(html, 'viewer-status');
  assert.ok(status, 'viewer.html must contain id="viewer-status"');
  assert.match(status, /aria-live="polite"/);

  assert.ok(elementTag(html, 'viewer-note'), 'viewer.html must contain id="viewer-note"');

  const select = elementTag(html, 'viewer-select');
  assert.ok(select, 'viewer.html must contain id="viewer-select"');
  assert.match(select, /aria-label="Model"/, 'the dropdown must be named "Model"');

  assert.ok(elementTag(html, 'viewer-prev'), 'viewer.html must contain id="viewer-prev"');
  assert.ok(elementTag(html, 'viewer-next'), 'viewer.html must contain id="viewer-next"');

  assert.ok(elementTag(html, 'manager-pane'), 'viewer.html must contain id="manager-pane"');
  assert.ok(elementTag(html, 'manager-list'), 'viewer.html must contain id="manager-list"');
  assert.ok(elementTag(html, 'manager-import-btn'), 'viewer.html must contain id="manager-import-btn"');
  assert.match(elementTag(html, 'manager-rename-row'), /\bhidden\b/, '#manager-rename-row starts hidden');

  const studio = elementTag(html, 'viewer-studio');
  assert.ok(studio, 'viewer.html must contain the back link');
  assert.match(studio, /href="\/"/);
  assert.ok(html.includes('Open Studio'), 'the back link must read Open Studio');
  assert.match(html, /touch-action:\s*none/, 'the stage must own the touch gesture');
});

test('the viewer sources stay inside the 700-line budget and never bind arrow keys', () => {
  for (const relative of ['static/viewer.js', 'static/viewer_core.js', 'static/viewer_manager.js']) {
    const lines = read(relative).split(/\r?\n/).length;
    assert.ok(lines <= 700, `${relative} is ${lines} lines (budget 700)`);
  }
  const viewer = read('static/viewer.js');
  assert.ok(
    !viewer.includes('listenToKeyEvents'),
    'viewer.js must never call listenToKeyEvents; the arrows cycle models'
  );
});

test('xp.css matches the viewer anchor to the menu buttons', () => {
  const css = read('static/xp.css');
  assert.match(
    css,
    /a\.menu-option\s*\{[^}]*text-decoration:\s*none;[^}]*color:\s*inherit;[^}]*display:\s*flex;/,
    'xp.css needs the one scoped a.menu-option rule'
  );
});

test('DESIGN.md has YAML front matter and the ordered design sections', () => {
  const design = read('DESIGN.md');
  const lines = design.split(/\r?\n/);

  assert.equal(lines[0].trim(), '---', 'DESIGN.md must start with YAML front matter');
  const closing = lines.findIndex((line, index) => index > 0 && line.trim() === '---');
  assert.ok(closing > 0, 'DESIGN.md front matter must close with ---');

  const frontMatter = lines.slice(0, closing + 1).join('\n');
  assert.match(frontMatter, /\{colors\./, 'component tokens must reference {colors.*}');

  const headings = [...design.matchAll(/^## (.+)$/gm)].map((match) => match[1].trim());
  assert.deepEqual(headings, [
    'Overview',
    'Colors',
    'Typography',
    'Layout',
    'Elevation & Depth',
    'Shapes',
    'Components',
    "Do's and Don'ts",
  ]);
});

// A rename that misses one use ships a ReferenceError: `202c0fb` renamed
// `sliderIds` to `SLIDER_IDS` but left `applySlidersEnabled` on the old name, so
// every generation threw inside `loadSimulation` before the trajectory, target
// mesh or rig configuration loaded.  ESLint's `no-undef` now covers this
// statically (`eslint.config.js`), so the interim regex test is retired; the
// targeted `applySlidersEnabled` test below stays.
test('applySlidersEnabled iterates SLIDER_IDS and drives the note with [hidden]', () => {
  const [relative, source] = studioSources().find(([, text]) =>
    text.includes('function applySlidersEnabled()')
  ) || [];
  assert.ok(relative, 'applySlidersEnabled must exist in the studio');
  const start = source.indexOf('function applySlidersEnabled()');
  const body = source.slice(start, source.indexOf('\n}\n', start));
  assert.match(body, /for \(const id of SLIDER_IDS\)/);
  // #sliderNote starts with the `hidden` attribute and xp.css has no `.hidden`
  // class rule, so toggling a class would never show the note.
  assert.match(body, /dom\.sliderNote\.hidden = enabled/);
  assert.doesNotMatch(body, /classList\.toggle\('hidden'/);
  assert.match(elementTag(read('static/index.html'), 'sliderNote'), /\bhidden\b/);
});

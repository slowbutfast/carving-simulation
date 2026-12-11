/**
 * Shared harness for the real-browser viewer tests (`/viewer.html`).
 *
 * Modelled on `tests/test_browser_smoke.mjs`: the real FastAPI server is spawned
 * on an ephemeral `127.0.0.1` port and driven in headless Chromium (WebGL via
 * SwiftShader).  Failure cases are injected with `page.route`, so the repository
 * `presets/` directory is never written to.  Tests assert DOM state, the
 * `data-*` attributes on `#viewer-stage` and the read-only `window.__viewer`
 * object; they never read pixels.
 *
 * `SKIP_BROWSER_TESTS=1` reports a suite as skipped; a missing pinned Chromium
 * fails loudly with the install command instead.  Not a test file itself: the
 * suites are `tests/test_viewer_page.mjs` and `tests/test_viewer_states.mjs`.
 */

import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { chromium } from 'playwright-core';

// The `page.evaluate` / `page.waitForFunction` callbacks below are serialised
// and run inside Chromium, not Node, so `document`/`window` are global there.
/* global document, window */

export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
export const PYTHON = path.join(ROOT, '.venv', 'bin', 'python');
export const INSTALL_CHROMIUM = 'npx playwright-core install chromium-headless-shell';
export const SKIP = process.env.SKIP_BROWSER_TESTS === '1';
export const VIEWER_PAGE = '/viewer.html';
export const ALLOWED_STATIC = new Set([
  '/viewer.html',
  '/viewer.js',
  '/viewer_core.js',
  '/viewer_manager.js',
  '/xp.css',
  '/api/presets',
]);

/** Set while a server is alive so an aborted run never leaves it behind. */
let server = null;

export const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export const distance = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

export const unique = (values) => [...new Set(values)];

export const labelOf = (preset) => preset.label || preset.name || preset.id;

export function spawnServer() {
  return new Promise((resolve, reject) => {
    const child = spawn(
      PYTHON,
      ['-m', 'uvicorn', 'server:app', '--host', '127.0.0.1', '--port', '0', '--workers', '1'],
      {
        cwd: ROOT,
        env: { ...process.env, PYTHONUNBUFFERED: '1' },
        stdio: ['ignore', 'pipe', 'pipe'],
      }
    );
    server = child;

    let log = '';
    const timer = setTimeout(() => {
      child.kill('SIGKILL');
      reject(new Error(`uvicorn did not report a port within 30 s:\n${log}`));
    }, 30_000);

    const onData = (chunk) => {
      log += String(chunk);
      const match = log.match(/Uvicorn running on http:\/\/127\.0\.0\.1:(\d+)/);
      if (!match) return;
      clearTimeout(timer);
      child.stdout.off('data', onData);
      child.stderr.off('data', onData);
      resolve({ child, port: Number(match[1]) });
    };

    child.stdout.on('data', onData);
    child.stderr.on('data', onData);
    child.on('error', (error) => {
      clearTimeout(timer);
      reject(error);
    });
    child.on('exit', (code) => {
      clearTimeout(timer);
      reject(new Error(`uvicorn exited with code ${code} before binding:\n${log}`));
    });
  });
}

export async function stopServer(child) {
  if (!child || child.exitCode !== null || child.signalCode !== null) return;
  await new Promise((resolve) => {
    const timer = setTimeout(() => {
      child.kill('SIGKILL');
      resolve();
    }, 5_000);
    child.once('exit', () => {
      clearTimeout(timer);
      resolve();
    });
    child.kill('SIGTERM');
  });
}

export function launchBrowser() {
  const executable = chromium.executablePath();
  if (!fs.existsSync(executable)) {
    throw new Error(
      `Pinned Chromium is not installed at ${executable}. Install it with:\n  ${INSTALL_CHROMIUM}`
    );
  }
  return chromium.launch({
    headless: true,
    args: ['--no-sandbox', '--enable-unsafe-swiftshader'],
  });
}

export async function presetsFrom(base) {
  const response = await fetch(`${base}/api/presets`);
  assert.equal(response.ok, true, `GET /api/presets returned HTTP ${response.status}`);
  return response.json();
}

/** Open the viewer in a fresh context. `observe` runs before navigation. */
export async function openViewer(browser, base, options = {}) {
  const context = await browser.newContext(options.contextOptions || {});
  const page = await context.newPage();
  const errors = { console: [], page: [] };
  page.on('console', (message) => recordConsoleError(errors, message));
  page.on('pageerror', (error) => errors.page.push(error.message));
  if (options.observe) options.observe(page);
  if (options.route) await options.route(page);
  const response = await page.goto(`${base}${VIEWER_PAGE}${options.query || ''}`, {
    waitUntil: 'load',
  });
  return { context, page, errors, response };
}

export async function withViewer(browser, base, options, body) {
  const handle = await openViewer(browser, base, options);
  try {
    await body(handle);
  } finally {
    await handle.context.close();
  }
}

export const assertNoErrors = (errors) => {
  assert.deepEqual(errors.page, [], `page errors:\n  ${errors.page.join('\n  ')}`);
  assert.deepEqual(errors.console, [], `console errors:\n  ${errors.console.join('\n  ')}`);
};

/**
 * Record application console errors, not Chromium's own resource-load messages.
 * An HTTP 500/404 or an aborted fetch makes the browser log "Failed to load
 * resource..." at error level; those are the expected failure states under test,
 * not a `console.error` from the page.
 */
export const recordConsoleError = (errors, message) => {
  const text = message.text();
  if (message.type() !== 'error') return;
  if (text.startsWith('Failed to load resource:')) return;
  errors.console.push(text);
};

/** Wait until the viewer has a list (or a definite list failure) and is not loading. */
export async function waitForReady(page) {
  await page.waitForFunction(
    () => {
      const stage = document.querySelector('#viewer-stage');
      const status = document.querySelector('#viewer-status');
      if (!stage || !status) return false;
      const text = status.textContent.trim();
      if (text.startsWith('Loading')) return false;
      return stage.dataset.count !== undefined && stage.dataset.index !== undefined;
    },
    null,
    { timeout: 30_000 }
  );
}

export async function waitForModel(page, index, label) {
  await page.waitForFunction(
    ({ index, label }) => {
      const stage = document.querySelector('#viewer-stage');
      const status = document.querySelector('#viewer-status');
      if (!stage || !status) return false;
      return (
        stage.dataset.index === String(index) &&
        status.textContent.includes(label) &&
        !status.textContent.startsWith('Loading')
      );
    },
    { index, label },
    { timeout: 30_000 }
  );
}

export async function waitForStatus(page, pattern) {
  await page.waitForFunction(
    (source) => new RegExp(source).test(document.querySelector('#viewer-status').textContent),
    pattern,
    { timeout: 30_000 }
  );
}

export async function readState(page) {
  return page.evaluate(() => ({
    index: Number(document.querySelector('#viewer-stage').dataset.index),
    count: Number(document.querySelector('#viewer-stage').dataset.count),
    light: Number(document.querySelector('#viewer-stage').dataset.light),
    status: document.querySelector('#viewer-status').textContent,
    camera: window.__viewer.camera,
    mesh: window.__viewer.mesh,
  }));
}

/**
 * `n` synthetic models for tests that need more models than are bundled: the
 * real `head_2` STL served under fake ids.  `install(page, { stl })` routes
 * `/api/presets` to the list; `stl(route, id)` may fulfil each model itself
 * (to delay or fail one), otherwise every model is served normally.
 */
export async function syntheticModels(base, n, prefix = 'model') {
  const bytes = Buffer.from(await (await fetch(`${base}/presets/head_2.stl`)).arrayBuffer());
  const list = Array.from({ length: n }, (_, index) => ({
    id: `${prefix}_${index}`,
    slug: `${prefix}_${index}`,
    label: `Model ${index}`,
    path: `/presets/${prefix}_${index}.stl`,
    default: index === 0,
  }));
  const serve = (route) => route.fulfill({ status: 200, contentType: 'model/stl', body: bytes });
  const install = async (page, { stl } = {}) => {
    await page.route('**/api/presets', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ presets: list }) })
    );
    await page.route(`**/presets/${prefix}_*.stl`, (route) => {
      const id = new URL(route.request().url()).pathname.replace('/presets/', '').replace('.stl', '');
      return stl ? stl(route, id, serve) : serve(route);
    });
  };
  return { list, labels: list.map((entry) => entry.label), install };
}

/**
 * One server and one browser for a suite of subtests.  `body` receives the
 * suite context: `t`, `browser`, `base`, `presets`, `count`, `labels`,
 * `defaultIndex` and `wrap`.
 */
export function viewerSuite(title, body) {
  test(title, { timeout: 600_000 }, async (t) => {
    if (SKIP) {
      t.skip('SKIP_BROWSER_TESTS=1');
      return;
    }

    const { child, port } = await spawnServer();
    let browser = null;
    try {
      browser = await launchBrowser();
      const base = `http://127.0.0.1:${port}`;
      const presetList = await presetsFrom(base);
      const presets = presetList.presets;
      const count = presets.length;
      const labels = presets.map(labelOf);
      const defaultIndex = presets.findIndex((preset) => preset.default);
      assert.ok(defaultIndex >= 0, 'the bundled presets must mark exactly one default');
      // demo_head and head_2; base_head is hidden from the list.  Tests that
      // need more models use `syntheticModels`.
      assert.ok(count >= 2, `the bundled presets must list at least 2 entries, got ${count}`);
      const wrap = (index) => ((index % count) + count) % count;
      await body({ t, browser, base, presets, count, labels, defaultIndex, wrap });
    } finally {
      if (browser) await browser.close();
      await stopServer(child);
      server = null;
    }
  });
}

process.on('exit', () => {
  if (server && server.exitCode === null && server.signalCode === null) {
    server.kill('SIGKILL');
  }
});

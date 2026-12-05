/**
 * Real-browser smoke test for the studio client (`xp-studio-ui`).
 *
 * The node lane never executed `static/app.js`, so a one-identifier rename miss
 * (`sliderIds`) broke every generation and no test noticed.  This test spawns
 * the real FastAPI server on an ephemeral `127.0.0.1` port, drives the studio in
 * headless Chromium (WebGL through SwiftShader), and generates the preset the
 * studio selects in `#preset-select`.
 *
 * Generation is on demand: the page loads idle, the test proves no job request
 * was sent while it sat there, and the click on `#simulate-button` starts the
 * run.  Three runs share one real backend generation:
 *   1. the click generates the selected preset; the captured `/result` payload
 *      is asserted against the DOM;
 *   2. the same payload is replayed through `page.route` with `sliders_enabled`
 *      inverted, triggered by a second click, so the other slider branch runs
 *      without a second generation;
 *   3. a malformed payload makes `loadSimulation` throw, proving the
 *      `CLIENT_ERROR` path (status text, diagnostic, console stack, pageerror).
 *
 * `SKIP_BROWSER_TESTS=1` reports the test as skipped with that reason; a missing
 * pinned Chromium fails loudly with the install command instead.
 */

import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { chromium } from 'playwright-core';

import { WaxSDFCore, carveRange, toolFromConfig } from '../static/wax_sdf_core.js';

// The `page.evaluate` / `page.waitForFunction` callbacks below are serialised
// and run inside Chromium, not Node, so `document` is legitimately global there.
/* global document */

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const PYTHON = path.join(ROOT, '.venv', 'bin', 'python');
const INSTALL_CHROMIUM = 'npx playwright-core install chromium-headless-shell';
const SKIP = process.env.SKIP_BROWSER_TESTS === '1';
const SLIDER_IDS = ['nose', 'brow', 'cheeks', 'jaw', 'chin'];
const TRANSPORT_IDS = ['sim-scrubber', 'playBtn', 'nextBtn', 'prevBtn', 'endBtn'];
const JOB_URL = /\/api\/sculpt-and-sim\/jobs(?:\/.*)?$/;
/** Every generation endpoint: the sync POST and the async job API. */
const GENERATION_URL = /\/api\/sculpt-and-sim(\/jobs(?:\/.*)?)?$/;

/** Set while a server is alive so an aborted run never leaves it behind. */
let server = null;

function spawnServer() {
  return new Promise((resolve, reject) => {
    const child = spawn(
      PYTHON,
      [
        '-m',
        'uvicorn',
        'server:app',
        '--host',
        '127.0.0.1',
        '--port',
        '0',
        '--workers',
        '1',
      ],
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

async function stopServer(child) {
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

function launchBrowser() {
  // The pinned revision must already be cached on the machine.  A missing
  // browser is a hard failure, never a silent skip.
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

const describe = (errors) =>
  errors.length
    ? `\npage errors:\n${errors.map((error) => `  ${error.message}`).join('\n')}`
    : '\nno page errors were raised';

/**
 * Carve the real default `/result` with the studio's own decoder and the shared
 * wax-SDF carve loop at grid 128 (`auditAll`), returning every rapid/shank run.
 * Mirrors `scripts/audit_collisions.mjs`; the smoke test is the node-lane gate.
 */
async function auditPayload(payload, gridN = 128) {
  const config = payload.config;
  if (!config || !config.stock) {
    throw new Error('the /result payload has no config/stock to audit');
  }
  // The studio decoder imports the shared client context, which expects a
  // browser `window`/`document` at module load. Shim the two globals it reads
  // so the *real* decoder can run in Node, exactly as the worker does in-page.
  if (typeof globalThis.window === 'undefined') {
    globalThis.window = {
      matchMedia: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }),
    };
  }
  if (typeof globalThis.document === 'undefined') {
    globalThis.document = { getElementById: () => null };
  }
  const { decodeColumns } = await import('../static/studio/decode.js');
  const columns = decodeColumns(payload.trajectory);
  const count = Number(payload.trajectory.frame_count);
  const poses = new Array(count);
  for (let index = 0; index < count; index += 1) {
    poses[index] = {
      tip: [
        columns.tip_xyz_wax[index * 3],
        columns.tip_xyz_wax[index * 3 + 1],
        columns.tip_xyz_wax[index * 3 + 2],
      ],
      axis: [
        columns.tool_axis_wax[index * 3],
        columns.tool_axis_wax[index * 3 + 1],
        columns.tool_axis_wax[index * 3 + 2],
      ],
      theta: columns.theta_s[index],
    };
  }
  const stock = config.stock;
  const core = new WaxSDFCore({
    shape: stock.shape === 'box' ? 'box' : 'cylinder',
    R_stock: stock.R_stock_mm ?? 40,
    X_stock: stock.X_stock_mm ?? 100,
    Y_stock: stock.Y_stock_mm ?? 120,
    H_stock: stock.H_stock_mm ?? 120,
    gridN,
    chunkSize: 16,
  });
  const tool = toolFromConfig(config.tool);
  const carved = carveRange(core, poses, columns.is_rapid, tool, {
    from: 0,
    to: count - 1,
    auditAll: true,
  });
  return {
    count,
    voxelSize: core.voxelSize,
    runs: carved.runs.filter(
      (run) => run.code === 'RAPID_COLLISION' || run.code === 'SHANK_COLLISION'
    ),
  };
}

/**
 * Intercept the job endpoints for the replay runs: run 1 already produced the
 * real payload, so a second backend generation would only cost ~11 s more.
 */
async function routeReplay(page, { payload, slidersEnabled }) {
  let mode = 'ok';
  await page.route(JOB_URL, async (route) => {
    const request = route.request();
    const pathname = new URL(request.url()).pathname;
    if (request.method() === 'POST' && pathname.endsWith('/jobs')) {
      await route.fulfill({
        status: 202,
        contentType: 'application/json',
        body: JSON.stringify({ job_id: 'replay', status: 'running' }),
      });
      return;
    }
    if (request.method() === 'GET' && pathname.endsWith('/jobs/replay')) {
      const body =
        mode === 'failed'
          ? {
              job_id: 'replay',
              status: 'error',
              phase: 'error',
              progress: 1,
              message: 'failed',
              detail: {
                diagnostics: [
                  {
                    code: 'SOFT_LIMIT_EXCEEDED',
                    severity: 'error',
                    message: 'The server rejected the toolpath.',
                  },
                ],
              },
            }
          : {
              job_id: 'replay',
              status: 'done',
              phase: 'encode',
              progress: 1,
              message: 'done',
              elapsed_ms: 1,
            };
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(body),
      });
      return;
    }
    if (request.method() === 'GET' && pathname.endsWith('/jobs/replay/result')) {
      const reply = structuredClone(payload);
      reply.sliders_enabled = slidersEnabled;
      // Drop the baseline warnings so the replay exercises the Ready copy; the
      // real run already asserted the warning path.
      reply.diagnostics = [];
      if (mode === 'malformed') delete reply.trajectory;
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(reply),
      });
      return;
    }
    if (request.method() === 'DELETE' && pathname.endsWith('/jobs/replay')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ job_id: 'replay', status: 'deleted' }),
      });
      return;
    }
    await route.fallback();
  });
  return (nextMode) => {
    mode = nextMode;
  };
}

test('the default toolpath loads in a headless browser', { timeout: 300_000 }, async (t) => {
  if (SKIP) {
    t.skip('SKIP_BROWSER_TESTS=1');
    return;
  }

  const { child, port } = await spawnServer();
  let browser = null;
  try {
    browser = await launchBrowser();
    const page = await browser.newPage();
    const pageErrors = [];
    const consoleErrors = [];
    page.on('pageerror', (error) => pageErrors.push(error));
    page.on('console', (message) => {
      if (message.type() === 'error') consoleErrors.push(message.text());
    });

    const base = `http://127.0.0.1:${port}`;
    // Record every generation request from the first navigation. The idle
    // studio must not send one (generate-on-demand).
    const generationRequests = [];
    const jobBodies = [];
    page.on('request', (request) => {
      const pathname = new URL(request.url()).pathname;
      if (!GENERATION_URL.test(pathname)) return;
      generationRequests.push(`${request.method()} ${pathname}`);
      if (request.method() === 'POST' && pathname.endsWith('/jobs')) {
        jobBodies.push(JSON.parse(request.postData() || '{}'));
      }
    });
    await page.goto(`${base}/`, { waitUntil: 'load' });

    // Idle: the presets arrive from the API, the status prompts for the click,
    // the transport dock is inert — and no job has been requested.
    const presetList = await (await fetch(`${base}/api/presets`)).json();
    await page.waitForFunction(
      (count) => document.querySelectorAll('#preset-select option').length === count,
      presetList.presets.length,
      { timeout: 30_000 }
    );
    assert.equal(await page.textContent('#status-state'), 'READY', 'the idle status cell is READY');
    assert.equal(
      await page.textContent('#status-text'),
      'Select a model and click SCULPT & SIMULATE',
      'the idle status text prompts for the click'
    );
    assert.equal(await page.textContent('#sculpt-hint'), 'no toolpath yet', 'the idle hint');
    assert.equal(await page.textContent('#sim-time'), '0.00 / 0.00 s', 'the idle time readout');
    for (const id of TRANSPORT_IDS) {
      assert.equal(await page.isDisabled(`#${id}`), true, `#${id} is disabled while idle`);
    }
    assert.equal(
      await page.isDisabled('#simulate-button'),
      false,
      '#simulate-button is enabled once the presets settle'
    );

    // Wait out the window in which a load-time generation would have fired.
    await page.waitForTimeout(2_000);
    assert.deepEqual(
      generationRequests,
      [],
      `the idle studio must not generate; it sent ${JSON.stringify(generationRequests)}`
    );

    const selectedId = await page.inputValue('#preset-select');
    const defaultPresets = presetList.presets.filter((preset) => preset.default);
    assert.equal(
      defaultPresets.length,
      1,
      `exactly one preset is marked default: true, got ${JSON.stringify(defaultPresets)}`
    );
    assert.equal(
      selectedId,
      defaultPresets[0].id,
      'the default: true preset is selected'
    );

    // The click is the first real generation: register the waiters before it.
    const realStatus = page.waitForResponse(
      (reply) =>
        reply.request().method() === 'GET' &&
        /\/api\/sculpt-and-sim\/jobs\/[^/]+$/.test(new URL(reply.url()).pathname),
      { timeout: 110_000 }
    );
    const realResult = page.waitForResponse(
      (response) =>
        response.request().method() === 'GET' &&
        /\/api\/sculpt-and-sim\/jobs\/[^/]+\/result$/.test(new URL(response.url()).pathname),
      { timeout: 110_000 }
    );
    await page.click('#simulate-button');

    assert.equal(jobBodies.length, 1, 'the click starts exactly one job');
    assert.equal(
      jobBodies[0].mesh_path,
      `${selectedId}.stl`,
      'the selected preset reaches the server as mesh_path'
    );

    const statusBody = await (await realStatus).json();
    for (const key of ['job_id', 'status', 'phase', 'progress', 'message', 'elapsed_ms']) {
      assert.ok(
        Object.hasOwn(statusBody, key),
        `the real job status carries the replay key ${JSON.stringify(key)}`
      );
    }

    const response = await realResult;
    assert.equal(
      response.ok(),
      true,
      `the real /result returned HTTP ${response.status()}`
    );
    const payload = await response.json();
    assert.ok(
      payload.trajectory && payload.trajectory.frame_count > 0,
      'the real /result carries a positive trajectory.frame_count'
    );
    assert.equal(
      typeof payload.sliders_enabled,
      'boolean',
      'the real /result carries sliders_enabled'
    );
    assert.equal(
      payload.sliders_enabled,
      fs.existsSync(path.join(ROOT, 'presets', `${selectedId}_landmarks.json`)),
      `sliders_enabled follows the presets/${selectedId} landmark sidecar`
    );

    // ---- Collision audit gate: carve the real default /result headlessly ----
    const auditStart = performance.now();
    const audit = await auditPayload(payload, 128);
    const auditSeconds = (performance.now() - auditStart) / 1000;
    t.diagnostic(
      `audit gate: ${audit.count} frames, ${audit.runs.length} collision runs, ` +
        `${auditSeconds.toFixed(1)} s at grid 128`
    );
    const firstRun = audit.runs[0];
    assert.equal(
      audit.runs.length,
      0,
      `the default carve emits ${audit.runs.length} rapid/shank runs at grid 128; ` +
        (firstRun
          ? `first ${firstRun.code} body=${firstRun.body} ` +
            `frame=${firstRun.frame_range[0]} worst_sdf=${firstRun.worst_sdf_mm}`
          : 'none')
    );

    await page.waitForFunction(
      () => {
        const hint = document.querySelector('#sculpt-hint');
        return Boolean(hint) && (/^[\d,]+ frames ·/.test(hint.textContent) || hint.textContent === 'error');
      },
      { timeout: 60_000 }
    );

    const hint = await page.textContent('#sculpt-hint');
    assert.match(
      hint,
      /^[\d,]+ frames ·/,
      `the real run did not load: #sculpt-hint reads ${JSON.stringify(hint)}${describe(pageErrors)}`
    );
    const hintFrames = Number(hint.replace(/,/g, '').split(' ')[0]);
    assert.ok(hintFrames > 0, '#sculpt-hint reports a positive frame count');
    assert.equal(
      hintFrames,
      payload.trajectory.frame_count,
      '#sculpt-hint frame count equals the payload frame_count'
    );

    const statusText = await page.textContent('#status-text');
    const readyMatch = statusText.match(/^Ready · ([\d,]+) frames$/);
    const payloadCodes = new Set(payload.diagnostics.map((diagnostic) => diagnostic.code));
    if (readyMatch) {
      assert.equal(
        Number(readyMatch[1].replace(/,/g, '')),
        payload.trajectory.frame_count,
        '#status-text frame count equals the payload frame_count'
      );
      assert.equal(
        await page.textContent('#status-state'),
        'READY',
        'a clean payload leaves the status cell READY'
      );
    } else {
      // The committed head_2 baseline carries expected warning diagnostics
      // (test_demo_baseline_keeps_its_expected_warnings), so the viewer shows the
      // first warning code instead of the Ready copy.  The real run still proves
      // the load completed (frames + transport + no errors); the replay below
      // asserts the "Ready · <N> frames" copy on the same payload without the
      // baseline warnings.
      assert.ok(
        payloadCodes.has(statusText),
        `#status-text must read "Ready · <N> frames" or a payload diagnostic code, got ${JSON.stringify(statusText)}`
      );
      assert.equal(
        await page.textContent('#status-state'),
        'WARNING',
        'a warning payload must highlight the status cell'
      );
    }

    for (const id of TRANSPORT_IDS) {
      assert.equal(
        await page.isDisabled(`#${id}`),
        false,
        `#${id} must be enabled once the toolpath loaded`
      );
    }
    assert.equal(
      await page.isDisabled('#simulate-button'),
      false,
      '#simulate-button must be enabled again after the load'
    );

    const sliders = await page.evaluate(
      (ids) => ids.map((id) => ({ id, disabled: document.getElementById(id).disabled })),
      SLIDER_IDS
    );
    for (const slider of sliders) {
      assert.equal(
        slider.disabled,
        !payload.sliders_enabled,
        `#${slider.id} disabled state follows sliders_enabled=${payload.sliders_enabled}`
      );
    }
    assert.equal(
      await page.evaluate(() => document.getElementById('sliderNote').hidden),
      payload.sliders_enabled,
      '#sliderNote.hidden must be the inverse of sliders_enabled'
    );

    assert.deepEqual(
      pageErrors.map((error) => error.message),
      [],
      `no pageerror during the real run${describe(pageErrors)}`
    );
    assert.deepEqual(consoleErrors, [], 'no console.error during the real run');

    // ---- Replay: the same real payload with sliders_enabled inverted --------
    const inverted = !payload.sliders_enabled;
    const setReplayMode = await routeReplay(page, { payload, slidersEnabled: inverted });
    const replayConsole = consoleErrors.length;
    const replayResult = page.waitForResponse(
      (reply) => /\/jobs\/replay\/result$/.test(new URL(reply.url()).pathname),
      { timeout: 15_000 }
    );
    await page.click('#simulate-button');
    await replayResult;
    await page.waitForFunction(
      (enabled) => {
        const status = document.querySelector('#status-text');
        const sliders = ['nose', 'brow', 'cheeks', 'jaw', 'chin'];
        return (
          /^Ready · [\d,]+ frames$/.test(status.textContent) &&
          sliders.every((id) => document.getElementById(id).disabled === !enabled)
        );
      },
      inverted,
      { timeout: 30_000 }
    );
    for (const id of SLIDER_IDS) {
      assert.equal(
        await page.isDisabled(`#${id}`),
        !inverted,
        `replayed #${id} follows the inverted sliders_enabled=${inverted}`
      );
    }
    const replayStatus = await page.textContent('#status-text');
    const replayMatch = replayStatus.match(/^Ready · ([\d,]+) frames$/);
    assert.ok(
      replayMatch,
      `the clean replay must read "Ready · <N> frames", got ${JSON.stringify(replayStatus)}`
    );
    assert.equal(
      Number(replayMatch[1].replace(/,/g, '')),
      payload.trajectory.frame_count,
      'the clean replay status frame count equals the payload frame_count'
    );
    assert.equal(
      await page.evaluate(() => document.getElementById('sliderNote').hidden),
      inverted,
      'the replayed payload hides #sliderNote when the sliders are enabled'
    );
    assert.equal(
      pageErrors.length,
      0,
      `no pageerror during the replay${describe(pageErrors)}`
    );
    assert.equal(consoleErrors.length, replayConsole, 'no console.error during the replay');

    // ---- Job failure: a server failure stays API_ERROR ----------------------
    setReplayMode('failed');
    const failedBefore = pageErrors.length;
    const failedPoll = page.waitForResponse(
      (reply) => /\/jobs\/replay$/.test(new URL(reply.url()).pathname),
      { timeout: 15_000 }
    );
    await page.click('#simulate-button');
    await failedPoll;
    await page.waitForFunction(
      () => document.querySelector('#status-state').textContent === 'ERROR',
      { timeout: 30_000 }
    );
    assert.equal(
      await page.textContent('#status-text'),
      'The server rejected the toolpath.',
      'a failed job shows the server diagnostic'
    );
    const failedCodes = await page.$$eval('#diagnostics .diag code', (nodes) =>
      nodes.map((node) => node.textContent)
    );
    assert.ok(
      failedCodes.some((code) => code.startsWith('API_ERROR')),
      `a failed job must record API_ERROR, got ${JSON.stringify(failedCodes)}`
    );
    assert.ok(
      !failedCodes.some((code) => code.startsWith('CLIENT_ERROR')),
      `a failed job must not record CLIENT_ERROR, got ${JSON.stringify(failedCodes)}`
    );
    assert.equal(
      pageErrors.length,
      failedBefore,
      `a failed job must not raise a pageerror${describe(pageErrors)}`
    );
    assert.equal(
      await page.isDisabled('#simulate-button'),
      false,
      '#simulate-button must be enabled again after a failed job'
    );

    // ---- Client load error: a malformed payload throws in loadSimulation ----
    setReplayMode('malformed');
    const malformedBefore = pageErrors.length;
    const malformedResult = page.waitForResponse(
      (reply) => /\/jobs\/replay\/result$/.test(new URL(reply.url()).pathname),
      { timeout: 15_000 }
    );
    const loadFailureConsole = page
      .waitForEvent('console', {
        predicate: (message) =>
          message.type() === 'error' && message.text().includes('[carver] loadSimulation failed'),
        timeout: 15_000,
      })
      .catch(() => null);
    const pageErrorEvent = page
      .waitForEvent('pageerror', { timeout: 15_000 })
      .catch(() => null);

    await page.click('#simulate-button');
    await malformedResult;
    await page.waitForFunction(
      () => document.querySelector('#status-state').textContent === 'ERROR',
      { timeout: 60_000 }
    );
    const failureText = await page.textContent('#status-text');
    assert.match(
      failureText,
      /^The viewer could not load the toolpath: .+/,
      `a load exception must surface as a client error, got ${JSON.stringify(failureText)}`
    );
    const diagnosticCodes = await page.$$eval('#diagnostics .diag code', (nodes) =>
      nodes.map((node) => node.textContent)
    );
    assert.ok(
      diagnosticCodes.some((code) => code.startsWith('CLIENT_ERROR')),
      `diagnostics must gain CLIENT_ERROR, got ${JSON.stringify(diagnosticCodes)}`
    );
    assert.equal(
      await page.isDisabled('#simulate-button'),
      false,
      '#simulate-button must be enabled again after a client load error'
    );
    const consoleMessage = await loadFailureConsole;
    assert.ok(
      consoleMessage,
      'console.error("[carver] loadSimulation failed", error) must reach the console'
    );
    const pageError = await pageErrorEvent;
    assert.ok(pageError, 'the re-thrown client load error must surface as a pageerror');
    assert.equal(
      pageErrors.length,
      malformedBefore + 1,
      `exactly one pageerror for the client load error${describe(pageErrors)}`
    );
    assert.match(
      pageError.message,
      /columns|undefined/i,
      `the pageerror must name the thrown error, got ${JSON.stringify(pageError.message)}`
    );
  } finally {
    if (browser) await browser.close();
    await stopServer(child);
    server = null;
  }
});

process.on('exit', () => {
  if (server && server.exitCode === null && server.signalCode === null) {
    server.kill('SIGKILL');
  }
});

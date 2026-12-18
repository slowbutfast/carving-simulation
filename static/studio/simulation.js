/** Sculpt-and-simulate request and the loaded simulation. */

import * as THREE from 'three';

import {
  DEFAULT_CONFIG,
  FATAL_CODES,
  WARNING_CODES,
  JOB_STOPPING_MESSAGE,
  state,
  dom,
  view,
  hooks,
} from './context.js';
import { decodeBase64, decodeCachedPayload, decodeColumns } from './decode.js';
import {
  acknowledgeJob,
  attachPageHide,
  detachPageHide,
  hideProcessingOverlay,
  jobErrorText,
  jobFailureMessage,
  jobRequest,
  pollJob,
  reportJobFailure,
  setProgressLabel,
  showProcessingOverlay,
  updateProgress,
} from './jobs.js';
import { updateProvenance, updateUnassignedNote } from './scene.js';
import {
  appendDiagnostic,
  handleCollision,
  renderCollisionLog,
  renderDiagnostics,
  setStatusState,
  setStatusText,
  showFault,
} from './status.js';
import { updateRigAt } from './transport.js';

/**
 * A failure while loading a finished job's payload (not a job, network or
 * validation failure), so it gets its own diagnostic and a console stack.
 */
export class ClientLoadError extends Error {
  constructor(message, options) {
    super(message, options);
    this.name = 'ClientLoadError';
  }
}

/** A payload that failed to load is not a server failure: keep it separate. */
export function reportClientLoadFailure(error) {
  const message = String(error && error.message ? error.message : error);
  if (dom['sculpt-hint']) dom['sculpt-hint'].textContent = 'error';
  setStatusState('ERROR', 'collision');
  setStatusText(`The viewer could not load the toolpath: ${message}`);
  appendDiagnostic({
    code: 'CLIENT_ERROR',
    severity: 'error',
    message,
    count: 1,
  });
}

// ---------------------------------------------------------------------------
// Simulation
// ---------------------------------------------------------------------------

export function stockPresetValue() {
  const checked = document.querySelector('input[name="stock-preset"]:checked');
  return checked ? checked.value : 'demo';
}

/** The selected stock shape; anything but `box` is the cylinder default. */
export function stockShapeValue() {
  const value = dom['stock-shape'] ? dom['stock-shape'].value : DEFAULT_CONFIG.stock.shape;
  return value === 'box' ? 'box' : 'cylinder';
}

/**
 * Show only the selected shape's rows: R_stock for a cylinder, X_stock and
 * Y_stock for a box. H_stock is shared and always shown. Inactive rows are
 * removed with the `hidden` attribute (the shell convention), so no layout
 * animation runs.
 */
export function applyStockShape() {
  const shape = stockShapeValue();
  const rows = {
    R_stock_row: shape === 'cylinder',
    X_stock_row: shape === 'box',
    Y_stock_row: shape === 'box',
  };
  for (const [id, visible] of Object.entries(rows)) {
    if (dom[id]) dom[id].hidden = !visible;
  }
}

/** The `stock_cfg` for the selected shape: its fields plus `shape`, nothing else. */
export function stockConfigValue() {
  const shape = stockShapeValue();
  const read = (id, fallback) => Number(dom[id]?.value) || fallback;
  const stock_cfg = { shape };
  if (shape === 'box') {
    stock_cfg.X_stock_mm = read('X_stock', DEFAULT_CONFIG.stock.X_stock_mm);
    stock_cfg.Y_stock_mm = read('Y_stock', DEFAULT_CONFIG.stock.Y_stock_mm);
  } else {
    stock_cfg.R_stock_mm = read('R_stock', DEFAULT_CONFIG.stock.R_stock_mm);
  }
  stock_cfg.H_stock_mm = read('H_stock', DEFAULT_CONFIG.stock.H_stock_mm);
  return stock_cfg;
}

if (dom['stock-shape']) {
  dom['stock-shape'].addEventListener('change', applyStockShape);
}
applyStockShape();

function resolveDemoEntry(presetId) {
  const entries = Array.isArray(state.demoToolpaths) ? state.demoToolpaths : [];
  if (presetId) {
    const exact = entries.find((item) => item && item.id === presetId && item.url);
    if (exact) return exact;
  }
  const preferred =
    entries.find((item) => item && item.default && item.url) ||
    entries.find((item) => item && item.url);
  if (preferred) return preferred;
  if (state.demoToolpathUrl) {
    return {
      id: 'demo_head',
      label: 'Demo Head (face-up)',
      url: state.demoToolpathUrl,
    };
  }
  return null;
}

export async function loadStaticDemo(options = {}) {
  const opts =
    options && typeof options.preventDefault === 'function' ? {} : options || {};
  if (state.generating) return 'skipped';

  const requestedId =
    (typeof opts.presetId === 'string' && opts.presetId) ||
    (dom['preset-select'] ? dom['preset-select'].value : '');
  const entry = resolveDemoEntry(requestedId);
  if (!entry || !entry.url) {
    reportJobFailure('No pre-computed demo toolpath is available.');
    return 'error';
  }

  state.generating = true;
  if (dom['simulate-button']) dom['simulate-button'].disabled = true;
  hooks.clearPreview?.();

  let clientLoadFailure = null;
  let outcome = 'error';
  const cache = view.cachedDemoPayloads;
  const cached = cache instanceof Map ? cache.get(entry.url) : null;
  if (!cached) {
    setStatusState('CARVING', '');
    setStatusText('Loading cached demo toolpath...');
    if (dom['sculpt-hint']) dom['sculpt-hint'].textContent = 'loading demo...';
    showProcessingOverlay();
    setProgressLabel('Loading cached demo');
  }

  try {
    let payload = cached;
    if (!payload) {
      const response = await fetch(entry.url);
      if (!response.ok) {
        throw new Error(`Could not load cached demo toolpath (HTTP ${response.status}).`);
      }
      const buffer = await response.arrayBuffer();
      payload = await decodeCachedPayload(buffer);
      if (cache instanceof Map) cache.set(entry.url, payload);
    }
    try {
      loadSimulation(payload);
    } catch (error) {
      console.error('[carver] loadSimulation failed', error);
      throw new ClientLoadError('The viewer could not load the toolpath', { cause: error });
    }
    if (state.faultCode) {
      outcome = 'fault';
    } else if (opts.autoPlay) {
      hooks.play?.();
      outcome = state.playing ? 'playing' : 'ok';
    } else {
      outcome = 'ok';
    }
  } catch (error) {
    if (error instanceof ClientLoadError) {
      clientLoadFailure = error.cause;
      reportClientLoadFailure(clientLoadFailure);
    } else {
      reportJobFailure(String(error.message || error));
    }
  } finally {
    hideProcessingOverlay();
    state.generating = false;
    if (dom['simulate-button']) dom['simulate-button'].disabled = false;
  }
  if (clientLoadFailure) throw clientLoadFailure;
  return outcome;
}

export async function sculptAndSimulate(options = {}) {
  const opts =
    options && typeof options.preventDefault === 'function' ? {} : options || {};
  if (state.staticDemo && (state.demoToolpaths.length > 0 || state.demoToolpathUrl)) {
    const selectedPreset =
      (typeof opts.presetId === 'string' && opts.presetId) ||
      (dom['preset-select'] ? dom['preset-select'].value : '');
    return loadStaticDemo({
      presetId: selectedPreset || null,
      autoPlay: opts.autoPlay !== undefined ? Boolean(opts.autoPlay) : true,
    });
  }
  if (state.generating || !state.presetsReady) return 'skipped';
  state.generating = true;
  setStatusState('CARVING', '');
  setStatusText('Generating toolpath...');
  if (dom['simulate-button']) dom['simulate-button'].disabled = true;
  if (dom['sculpt-hint']) dom['sculpt-hint'].textContent = 'generating...';
  showProcessingOverlay();

  let job = null;
  let clientLoadFailure = null;
  let outcome = 'error';
  try {
    const stockConfig = stockConfigValue();
    // The select holds the empty-value "Configured default" option until the
    // presets load or when the API fails; that omits `mesh_path` so the server's
    // configured default target applies.
    const selectedPreset =
      (typeof opts.presetId === 'string' && opts.presetId) ||
      (dom['preset-select'] ? dom['preset-select'].value : '');
    const jobBody = {
      sliders: {},
      preset: stockPresetValue(),
      stock_cfg: stockConfig,
    };
    if (selectedPreset) jobBody.mesh_path = `${selectedPreset}.stl`;
    const started = await jobRequest('/api/sculpt-and-sim/jobs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(jobBody),
    });

    if (started.status === 429) {
      reportJobFailure(JOB_STOPPING_MESSAGE);
      outcome = 'busy';
      return outcome;
    }
    if (!started.ok) {
      reportJobFailure(
        started.status === 422
          ? jobErrorText(started.body) || 'The sculpt request is not valid.'
          : jobFailureMessage(started)
      );
      return outcome;
    }
    if (!started.body || !started.body.job_id) {
      reportJobFailure('The server did not return a toolpath job id.');
      return outcome;
    }

    job = {
      id: started.body.job_id,
      startedAt: Date.now(),
      timer: null,
      wake: null,
      transientFailures: 0,
      onPageHide: null,
    };
    view.activeJob = job;
    attachPageHide(job);

    const payload = await pollJob(job);
    if (!payload) return outcome;
    try {
      loadSimulation(payload);
    } catch (error) {
      console.error('[carver] loadSimulation failed', error);
      throw new ClientLoadError('The viewer could not load the toolpath', { cause: error });
    }
    acknowledgeJob(job.id);
    if (
      !state.faultCode &&
      opts.precheck &&
      view.wax &&
      typeof view.wax.precheck === 'function'
    ) {
      setProgressLabel('Checking collisions');
      setStatusText('Checking collisions before playback...');
      updateProgress({ phase: 'precheck', progress: 0 });
      const check = await view.wax.precheck({
        onProgress: ({ index, frames }) => {
          const frac = frames > 1 ? index / (frames - 1) : 1;
          updateProgress({ phase: 'precheck', progress: frac });
        },
      });
      if (!check.aborted && !check.clean && check.collision) {
        handleCollision(check.collision);
      }
    }
    if (state.faultCode) {
      outcome = 'fault';
    } else if (
      opts.autoPlay &&
      state.autoCarve &&
      (!opts.shouldAutoPlay || opts.shouldAutoPlay())
    ) {
      hooks.play?.();
      outcome = state.playing ? 'playing' : 'ok';
    } else {
      outcome = 'ok';
    }
  } catch (error) {
    if (error instanceof ClientLoadError) {
      clientLoadFailure = error.cause;
      reportClientLoadFailure(clientLoadFailure);
    } else {
      reportJobFailure(String(error.message || error));
    }
  } finally {
    if (job) {
      if (job.timer) window.clearTimeout(job.timer);
      job.timer = null;
      job.wake = null;
      detachPageHide(job);
    }
    view.activeJob = null;
    hideProcessingOverlay();
    state.generating = false;
    if (dom['simulate-button']) dom['simulate-button'].disabled = false;
  }
  // Reach the page's error handlers (the click handler does not await this).
  if (clientLoadFailure) throw clientLoadFailure;
  return outcome;
}

export function loadSimulation(body) {
  state.data = body;
  state.diagnostics = body.diagnostics || [];
  state.faultFrame = null;
  state.faultCode = null;
  state.collisionLog = { backend: body.collision_log ?? null, worker: [] };
  renderCollisionLog();

  if (body.config) {
    view.rig.configure(body.config);
    // The wax grid is built once at start-up; a payload on another stock
    // re-seeds the worker so the rendered block follows `config.stock`.
    if (view.wax && view.wax.setStock) view.wax.setStock(body.config.stock);
    updateUnassignedNote();
    updateProvenance();
  }

  const columns = decodeColumns(body.trajectory);
  state.frames = columns;
  state.frameCount = body.trajectory.frame_count;
  state.index = 0;
  state.playing = false;
  state.accumulator = 0;
  state.carvingToEnd = false;
  state.totalTime = columns.t[state.frameCount - 1] || 0;

  const mesh = body.target_mesh;
  const vertices = decodeBase64(mesh.vertices_b64, Float32Array);
  const faces = decodeBase64(mesh.faces_b64, Uint32Array);
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(vertices, 3));
  geometry.setIndex(new THREE.BufferAttribute(faces, 1));
  geometry.computeVertexNormals();
  geometry.computeBoundingSphere();
  view.rig.setTargetMesh(geometry);
  view.rig.setTargetVisible(Boolean(dom.showGhost ? dom.showGhost.checked : true));

  view.wax.setPath(columns, state.frameCount);
  view.wax.setAuditAll(state.auditAll);
  view.wax.seek(0);

  if (dom['sim-scrubber']) {
    dom['sim-scrubber'].max = '1000';
    dom['sim-scrubber'].value = '0';
  }
  if (dom['sculpt-hint']) {
    const timing = body.summary?.cached
      ? 'cached demo'
      : `${Number(body.summary?.generation_ms || 0).toFixed(0)} ms backend`;
    dom['sculpt-hint'].textContent =
      `${state.frameCount.toLocaleString()} frames · ${body.preset} · ${timing}`;
  }
  for (const button of ['playBtn', 'nextBtn', 'prevBtn', 'endBtn']) {
    if (dom[button]) dom[button].disabled = false;
  }
  if (dom['sim-scrubber']) dom['sim-scrubber'].disabled = false;
  setStatusText(`Ready · ${state.frameCount.toLocaleString()} frames`);
  renderDiagnostics();

  const fatal = state.diagnostics.find(
    (diagnostic) => FATAL_CODES.has(diagnostic.code) && diagnostic.severity === 'error'
  );
  if (fatal) {
    state.faultCode = fatal.code;
    state.faultFrame = typeof fatal.frame === 'number' ? fatal.frame : 0;
    showFault(fatal.code);
  } else {
    const warning = state.diagnostics.find((diagnostic) => WARNING_CODES.has(diagnostic.code));
    if (warning) {
      setStatusState('WARNING', 'warning');
      setStatusText(warning.code);
      view.rig.setFault(warning.code);
    } else {
      view.rig.setFault(null);
      setStatusState('READY', '');
    }
  }

  updateRigAt(0);
}

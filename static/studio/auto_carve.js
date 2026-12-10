/** Autonomous Scan-to-Carve controller: heartbeat lease, scan detection and auto-play. */

import {
  AUTO_CARVE_POLL_MS,
  AUTO_CARVE_STORAGE_KEY,
  state,
  dom,
  hooks,
} from './context.js';
import { applyPresetsList, requestJson, selectPreset } from './api.js';
import { appendDiagnostic, setStatusText } from './status.js';

let clientId = makeClientId();
let pollTimer = null;
let lastSeenSeq = 0;
let baselineSynced = false;
let runToken = 0;
let pageHideAttached = false;
let tickInFlight = false;

function makeClientId() {
  try {
    if (globalThis.crypto && typeof globalThis.crypto.randomUUID === 'function') {
      return globalThis.crypto.randomUUID();
    }
  } catch {
    // Fall through to timestamp-based id in restricted test environments.
  }
  return `studio-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

function readStoredAutoCarve() {
  try {
    return globalThis.localStorage?.getItem(AUTO_CARVE_STORAGE_KEY) === '1';
  } catch {
    return false;
  }
}

function writeStoredAutoCarve(enabled) {
  try {
    globalThis.localStorage?.setItem(AUTO_CARVE_STORAGE_KEY, enabled ? '1' : '0');
  } catch {
    // Storage unavailable (private browsing / Node stubs).
  }
}

function badgeLabelForPhase(phase, scanLabel) {
  switch (phase) {
    case 'generating':
      return scanLabel ? `AUTO-CARVE: GENERATING ${scanLabel}` : 'AUTO-CARVE: GENERATING';
    case 'carving':
      return scanLabel ? `AUTO-CARVE: CARVING ${scanLabel}` : 'AUTO-CARVE: CARVING';
    case 'listening':
      return 'AUTO-CARVE: LISTENING';
    default:
      return '';
  }
}

export function refreshAutoCarveUi(scanLabel = '') {
  const armed = Boolean(state.autoCarve);
  if (dom.autoCarve) dom.autoCarve.checked = armed;
  if (dom['menu-auto-carve']) {
    dom['menu-auto-carve'].setAttribute('aria-checked', armed ? 'true' : 'false');
    dom['menu-auto-carve'].classList.toggle('checked', armed);
  }
  if (dom['auto-carve-badge']) {
    dom['auto-carve-badge'].hidden = !armed;
    dom['auto-carve-badge'].dataset.phase = armed ? state.autoCarvePhase : 'off';
  }
  if (dom['auto-carve-badge-text'] && armed) {
    dom['auto-carve-badge-text'].textContent = badgeLabelForPhase(
      state.autoCarvePhase,
      scanLabel
    );
  }
  if (dom['auto-carve-note']) {
    if (!armed) {
      dom['auto-carve-note'].textContent =
        'Off: scans wait until you select them and click Sculpt & Simulate.';
    } else if (state.scanUploadEnabled === false) {
      dom['auto-carve-note'].textContent =
        'Armed, but server scan upload is disabled (CARVER_ALLOW_SCAN_UPLOAD).';
    } else if (state.autoCarvePhase === 'generating') {
      dom['auto-carve-note'].textContent =
        'Generating toolpath for incoming scan (new phone sends are blocked).';
    } else if (state.autoCarvePhase === 'carving') {
      dom['auto-carve-note'].textContent =
        'Carving incoming scan (new phone sends are blocked until COMPLETE).';
    } else {
      dom['auto-carve-note'].textContent =
        'Listening for scans from CarverScan. New scans will auto-generate and play.';
    }
  }
}

async function postState(nextState, scanId = null) {
  try {
    return await requestJson('Auto-carve state', '/api/auto-carve', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        client_id: clientId,
        state: nextState,
        scan_id: scanId,
      }),
    });
  } catch (error) {
    console.warn('[carver] auto-carve state update failed', error);
    return null;
  }
}

function clearTimer() {
  if (pollTimer !== null) {
    globalThis.clearTimeout(pollTimer);
    pollTimer = null;
  }
}

function scheduleNextPoll() {
  clearTimer();
  if (!state.autoCarve) return;
  pollTimer = globalThis.setTimeout(() => {
    pollTimer = null;
    pollAndHeartbeat();
  }, AUTO_CARVE_POLL_MS);
}

function sendBeaconOff() {
  if (!state.autoCarve) return;
  try {
    const payload = JSON.stringify({ client_id: clientId, state: 'off', scan_id: null });
    if (globalThis.navigator && typeof globalThis.navigator.sendBeacon === 'function') {
      const blob = new globalThis.Blob([payload], { type: 'application/json' });
      globalThis.navigator.sendBeacon('/api/auto-carve', blob);
    }
  } catch {
    // Best-effort unload signal; server lease TTL self-heals within 10 s.
  }
}

function ensurePageHideListener() {
  if (pageHideAttached) return;
  pageHideAttached = true;
  globalThis.addEventListener?.('pagehide', sendBeaconOff);
}

async function handleIncomingScan(scan) {
  if (!state.autoCarve || state.generating || state.autoCarvePhase !== 'listening') return;
  const myToken = ++runToken;
  lastSeenSeq = Number(scan.seq) || lastSeenSeq;
  state.autoCarveScanId = scan.id;
  state.autoCarvePhase = 'generating';
  const label = scan.label || scan.id;
  refreshAutoCarveUi(label);
  setStatusText(`Auto-carve: importing ${label}...`);

  // Immediately claim the server busy lock so overlapping phone sends get 429.
  await postState('generating', scan.id);
  if (!state.autoCarve || runToken !== myToken) {
    if (state.autoCarve) await releaseToListening();
    return;
  }

  if (state.playing) hooks.pause?.(true);

  try {
    const body = await requestJson('Refresh presets', '/api/presets');
    const presets = (body && body.presets) || [];
    if (presets.length) {
      applyPresetsList(presets, { selectId: scan.id });
    }
  } catch (error) {
    console.warn('[carver] could not refresh presets for incoming scan', error);
  }

  if (!state.autoCarve || runToken !== myToken) {
    if (state.autoCarve) await releaseToListening();
    return;
  }

  hooks.clearPreview?.();
  selectPreset(scan.id);
  hooks.switchMobileTab?.('sim');

  // Keep renewing the 10 s server busy lease while generation + precheck run
  // using chained setTimeout (never overlapping slow requests).
  let genHeartbeatTimer = null;
  let genHeartbeatActive = true;
  const scheduleGenHeartbeat = () => {
    if (!genHeartbeatActive) return;
    genHeartbeatTimer = globalThis.setTimeout(async () => {
      genHeartbeatTimer = null;
      if (!genHeartbeatActive) return;
      if (state.autoCarve && state.autoCarvePhase === 'generating') {
        await postState('generating', scan.id);
      }
      scheduleGenHeartbeat();
    }, AUTO_CARVE_POLL_MS);
  };
  scheduleGenHeartbeat();
  let outcome = 'error';
  try {
    outcome = await hooks.sculptAndSimulate?.({
      autoPlay: true,
      precheck: true,
      presetId: scan.id,
      shouldAutoPlay: () => state.autoCarve && runToken === myToken,
    });
  } finally {
    genHeartbeatActive = false;
    if (genHeartbeatTimer !== null) {
      globalThis.clearTimeout(genHeartbeatTimer);
      genHeartbeatTimer = null;
    }
  }

  if (!state.autoCarve) return;

  if (outcome === 'playing' && runToken === myToken) {
    state.autoCarvePhase = 'carving';
    refreshAutoCarveUi(label);
    await postState('carving', scan.id);
    return;
  }

  if (outcome === 'busy') {
    appendDiagnostic(
      'warning',
      'AUTO_CARVE_BUSY',
      'Another session is already generating a toolpath.'
    );
  }
  await releaseToListening();
}

export async function releaseToListening() {
  if (!state.autoCarve) return;
  state.autoCarvePhase = 'listening';
  state.autoCarveScanId = null;
  refreshAutoCarveUi();
  await postState('listening', null);
}

export async function pollAndHeartbeat() {
  if (!state.autoCarve) return;
  if (globalThis.document?.hidden) return;
  if (tickInFlight) {
    scheduleNextPoll();
    return;
  }
  tickInFlight = true;
  try {
    const phase = state.autoCarvePhase === 'off' ? 'listening' : state.autoCarvePhase;
    const response = await postState(phase, state.autoCarveScanId);
    if (!state.autoCarve) return;

    const latest = response && response.latest_scan ? response.latest_scan : null;
    if (latest) state.latestScan = latest;

    if (!baselineSynced) {
      lastSeenSeq = Math.max(lastSeenSeq, Number(latest?.seq || 0));
      baselineSynced = true;
      return;
    }

    if (
      state.autoCarvePhase === 'listening' &&
      !state.generating &&
      latest &&
      Number(latest.seq) > lastSeenSeq
    ) {
      await handleIncomingScan(latest);
    }
  } finally {
    tickInFlight = false;
    if (state.autoCarve) scheduleNextPoll();
  }
}

export async function setAutoCarveEnabled(enabled) {
  const next = Boolean(enabled);
  state.autoCarve = next;
  writeStoredAutoCarve(next);

  if (!next) {
    runToken += 1;
    clearTimer();
    baselineSynced = false;
    state.autoCarvePhase = 'off';
    state.autoCarveScanId = null;
    refreshAutoCarveUi();
    await postState('off', null);
    return;
  }

  ensurePageHideListener();
  // Snapshot current scan watermark so arming never re-carves an older scan.
  lastSeenSeq = Number(state.latestScan?.seq || 0);
  baselineSynced = false;
  state.autoCarvePhase = 'listening';
  state.autoCarveScanId = null;
  refreshAutoCarveUi();
  await pollAndHeartbeat();
}

export function onPlaybackStateChange(reason) {
  if (!state.autoCarve) return;
  if (state.autoCarvePhase !== 'carving') return;
  if (reason === 'complete' || reason === 'pause' || reason === 'fault') {
    void releaseToListening();
  }
}

export function onAutoCarveVisibility() {
  if (!state.autoCarve) return;
  if (globalThis.document?.visibilityState === 'visible') {
    clearTimer();
    void pollAndHeartbeat();
  }
}

export function markManualIntervention() {
  runToken += 1;
}

export function initAutoCarve() {
  ensurePageHideListener();
  const stored = readStoredAutoCarve();
  if (stored) {
    void setAutoCarveEnabled(true);
  } else {
    state.autoCarve = false;
    state.autoCarvePhase = 'off';
    state.autoCarveScanId = null;
    refreshAutoCarveUi();
  }
}

/** Test-only reset for isolated Node unit tests. */
export function _resetAutoCarveForTests(nextClientId = null) {
  clearTimer();
  clientId = nextClientId || makeClientId();
  lastSeenSeq = 0;
  baselineSynced = false;
  runToken = 0;
  tickInFlight = false;
  state.autoCarve = false;
  state.autoCarvePhase = 'off';
  state.autoCarveScanId = null;
  state.latestScan = null;
}

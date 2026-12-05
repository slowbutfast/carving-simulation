/** Status cells, diagnostics, faults and the collision log. */

import {
  RAD_TO_DEG,
  WARNING_CODES,
  SLIDER_IDS,
  state,
  dom,
  view,
  hooks,
} from './context.js';
import { frameAt } from './decode.js';

// ---------------------------------------------------------------------------
// Diagnostics and status
// ---------------------------------------------------------------------------

export function setStatusText(text) {
  if (!dom['status-text']) return;
  dom['status-text'].textContent = text;
  dom['status-text'].title = text;
}

export function setStatusState(label, tone) {
  const cell = dom['status-state'];
  if (!cell) return;
  cell.className = 'status-cell';
  if (tone === 'collision') cell.classList.add('status-badge-collision');
  else if (tone === 'warning') cell.classList.add('status-badge-warning');
  cell.textContent = label;
}

/**
 * The idle load state: the studio holds no toolpath yet, so the status bar
 * prompts for the click and the transport dock stays inert. Generation is
 * user-initiated only (#simulate-button or the Sculpt & Simulate menu item).
 */
export function showIdleState() {
  setStatusState('READY', '');
  setStatusText('Select a model and click SCULPT & SIMULATE');
  if (dom['sculpt-hint']) dom['sculpt-hint'].textContent = 'no toolpath yet';
  // The markup already starts these disabled; assert it rather than inherit it.
  for (const button of ['playBtn', 'nextBtn', 'prevBtn', 'endBtn']) {
    if (dom[button]) dom[button].disabled = true;
  }
  if (dom['sim-scrubber']) dom['sim-scrubber'].disabled = true;
  if (dom['sim-time']) dom['sim-time'].textContent = '0.00 / 0.00 s';
}

export function showFault(code, body = null) {
  state.faultCode = code;
  const warning = WARNING_CODES.has(code);
  setStatusState(warning ? 'WARNING' : 'FAULT', warning ? 'warning' : 'collision');
  setStatusText(body ? `${code}: ${body}` : code);
  view.rig.setFault(code, body);
}

export function applySlidersEnabled() {
  const enabled = state.slidersEnabled;
  for (const id of SLIDER_IDS) {
    const input = document.getElementById(id);
    const output = document.getElementById(`${id}-value`);
    const row = input ? input.closest('.slider-row') : null;
    if (input) {
      input.disabled = !enabled;
      input.title = enabled
        ? ''
        : 'This target mesh has no landmark sidecar, so facial sliders are ignored.';
    }
    if (output) output.classList.toggle('disabled', !enabled);
    if (row) row.classList.toggle('disabled', !enabled);
  }
  // The note is hidden with the `hidden` attribute (index.html), like every other
  // note in the shell; there is no `.hidden` class rule in xp.css.
  if (dom.sliderNote) dom.sliderNote.hidden = enabled;
}

// ---------------------------------------------------------------------------
// Collision log (backend `collision_log` + worker SDF runs)
// ---------------------------------------------------------------------------

/** Worker run -> the log shape the backend uses, plus the frame's joints. */
export function enrichCollisionRun(message) {
  const range = message.frame_range || [message.index ?? 0, message.index ?? 0];
  const frame = frameAt(message.worst_frame ?? range[0]);
  return {
    code: message.code,
    body: message.body ?? null,
    frame_range: [range[0], range[1]],
    worst_frame: message.worst_frame ?? range[0],
    worst_sdf_mm: typeof message.sdf === 'number' ? message.sdf : null,
    post_fault: Boolean(message.post_fault),
    pose: message.pose ?? null,
    r: frame ? frame.r : null,
    theta_deg: frame ? frame.theta_s * RAD_TO_DEG : null,
    h: frame ? frame.h : null,
    phi_deg: frame ? frame.phi * RAD_TO_DEG : null,
    stage: frame ? (frame.stage ?? (frame.is_rapid ? 'rapid' : 'cut')) : null,
    sdf_mm: typeof message.sdf === 'number' ? message.sdf : null,
    is_rapid: frame ? frame.is_rapid : null,
  };
}

export function renderCollisionLog() {
  if (!dom.collisionCount) return;
  const runs = state.collisionLog.worker.length;
  const backend = state.collisionLog.backend?.events?.length ?? 0;
  dom.collisionCount.textContent =
    `${runs} worker run${runs === 1 ? '' : 's'} · ${backend} backend event${
      backend === 1 ? '' : 's'
    }`;
}

export function collisionReport() {
  return {
    service: state.data?.service ?? null,
    preset: state.data?.preset ?? null,
    frames: state.frameCount,
    sliders_enabled: state.slidersEnabled,
    audit_all: state.auditAll,
    backend: state.collisionLog.backend,
    worker: { audit_all: state.auditAll, runs: state.collisionLog.worker },
  };
}

export async function copyCollisionJson() {
  const text = JSON.stringify(collisionReport(), null, 2);
  try {
    await navigator.clipboard.writeText(text);
    dom.copyJson.textContent = 'Copied';
    window.setTimeout(() => {
      dom.copyJson.textContent = 'Copy JSON';
    }, 1200);
  } catch (error) {
    appendDiagnostic({
      code: 'CLIPBOARD_UNAVAILABLE',
      severity: 'warning',
      message: `Could not copy the collision log: ${error.message || error}`,
      count: 1,
    });
  }
}

export function downloadCollisionJson() {
  const blob = new Blob([JSON.stringify(collisionReport(), null, 2)], {
    type: 'application/json',
  });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = `collision_report_frame_${state.index}.json`;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

export function handleCollision(message) {
  if (state.auditAll) {
    // Audit mode never halts: the run list is the artefact, not a fault badge.
    return;
  }
  hooks.pause();
  state.faultFrame = message.index;
  showFault(message.code, message.body || null);
  const frame = frameAt(message.index);
  const details = [];
  if (frame && frame.stage) details.push(String(frame.stage));
  if (frame) {
    details.push(
      `r ${frame.r.toFixed(2)} θ ${(frame.theta_s * RAD_TO_DEG).toFixed(2)} ` +
        `h ${frame.h.toFixed(2)} φ ${(frame.phi * RAD_TO_DEG).toFixed(2)}`
    );
  }
  if (typeof message.sdf === 'number') details.push(`sdf ${message.sdf.toFixed(2)}`);
  appendDiagnostic({
    code: message.code,
    severity: 'error',
    message: `Worker SDF collision at frame ${message.index}${
      message.body ? ` (${message.body})` : ''
    }${details.length ? ` · ${details.join(' · ')}` : ''}`,
    count: 1,
    frame: message.index,
  });
}

export function handleWaxStatus(message) {
  if (message.type === 'ready') {
    // The grid note is informational. It must not clobber the idle
    // "no toolpath yet" prompt (`generate-on-demand`), and after a load the
    // hint belongs to the frame count.
    if (dom['sculpt-hint'] && state.frames) {
      dom['sculpt-hint'].textContent =
        `Wax grid ${message.gridN}^3 · ${message.voxelSize.toFixed(2)} mm voxel`;
    }
  }
  if (message.type === 'collisions') {
    state.collisionLog.worker = (message.runs || []).map(enrichCollisionRun);
    renderCollisionLog();
  }
  if (message.type === 'progress' && state.carvingToEnd) {
    state.index = Math.max(state.index, message.index);
    hooks.updateRigAt(state.index);
    hooks.updateStatusCells(frameAt(state.index));
  }
  if (message.type === 'meshes' && message.reason === 'progress' && state.carvingToEnd) {
    state.index = Math.max(state.index, message.index);
    hooks.updateRigAt(state.index);
    hooks.updateStatusCells(frameAt(state.index));
  }
  if (message.type === 'meshes' && message.reason === 'end') {
    state.carvingToEnd = false;
    state.index = state.frameCount - 1;
    hooks.updateRigAt(state.index);
    hooks.updateStatusCells(frameAt(state.index), true);
    setStatusState('COMPLETE', '');
  }
  if (message.type === 'meshes' && message.reason === 'scrub' && !state.playing) {
    setStatusState('PAUSED', '');
  }
  if (message.faulted) hooks.pause();
}

export function renderDiagnostics() {
  if (!dom.diagnostics) return;
  dom.diagnostics.innerHTML = '';
  const diagnostics = state.diagnostics;
  if (dom['diag-count']) dom['diag-count'].textContent = `${diagnostics.length}`;
  if (!diagnostics.length) {
    appendDiagnostic({
      code: 'CLEAN',
      severity: 'info',
      message: 'No diagnostics reported for this toolpath.',
      count: 1,
    });
    return;
  }
  for (const diagnostic of diagnostics) appendDiagnostic(diagnostic);
}

/** The optional second row of a diagnostic: stage, joint range and worst pose. */
function diagnosticContext(context) {
  if (!context || typeof context !== 'object') return '';
  const parts = [];
  if (context.stage) parts.push(String(context.stage));
  const range = Array.isArray(context.joint_range) ? context.joint_range : null;
  if (range && range.length >= 2) parts.push(`joints ${range[0]}–${range[1]}`);
  const joints = (context.worst && context.worst.joints) || {};
  const pose = [];
  if (typeof joints.r_mm === 'number') pose.push(`r ${joints.r_mm.toFixed(2)}`);
  if (typeof joints.theta_deg === 'number') pose.push(`θ ${joints.theta_deg.toFixed(2)}`);
  if (typeof joints.h_mm === 'number') pose.push(`h ${joints.h_mm.toFixed(2)}`);
  if (typeof joints.phi_deg === 'number') pose.push(`φ ${joints.phi_deg.toFixed(2)}`);
  if (pose.length) parts.push(pose.join(' '));
  return parts.join(' · ');
}

export function appendDiagnostic(diagnostic) {
  if (!dom.diagnostics) return;
  const div = document.createElement('div');
  div.className = `diag ${diagnostic.severity || 'info'}`;
  const code = document.createElement('code');
  const count = diagnostic.count && diagnostic.count > 1 ? ` x${diagnostic.count}` : '';
  code.textContent = `${diagnostic.code}${count}`;
  div.appendChild(code);
  div.appendChild(document.createElement('br'));
  const value = typeof diagnostic.value === 'number' ? ` · ${diagnostic.value.toFixed(2)}` : '';
  div.appendChild(document.createTextNode(`${diagnostic.message || ''}${value}`));
  const context = diagnosticContext(diagnostic.context);
  if (context) {
    const line = document.createElement('div');
    line.className = 'diag-context';
    line.textContent = context;
    div.appendChild(line);
  }
  if (Array.isArray(diagnostic.traceback) && diagnostic.traceback.length) {
    const trace = document.createElement('pre');
    trace.className = 'diag-trace';
    trace.textContent = diagnostic.traceback.join('\n');
    div.appendChild(trace);
  }
  dom.diagnostics.appendChild(div);
  if (dom['diag-count']) dom['diag-count'].textContent = String(dom.diagnostics.children.length);
}

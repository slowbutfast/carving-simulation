/**
 * 4-DOF Wax Carver Studio 2001 front-end entry point.
 *
 * Windows XP Luna shell (ported from wax-robot) wrapped around the studio
 * client in `./studio/`.  All kinematics arrive pre-sampled from Python; the
 * studio only interpolates backend frame indices and forwards poses.  It
 * contains no kinematic trigonometry and never flips the camera to a Z-up
 * convention.
 *
 * This file is the single `<script type="module">` entry (`/app.js`).  It
 * imports the studio modules, registers the upward callbacks they need through
 * `context.hooks` (which keeps the module graph acyclic), and starts the app.
 */

import { dom, hooks } from './studio/context.js';
import {
  applyMachineDetail,
  initScene,
  resize,
  updateProvenance,
  updateUnassignedNote,
} from './studio/scene.js';
import { frameAt } from './studio/decode.js';
import {
  loadLimits,
  loadPresets,
  selectPreset,
  uploadModel,
} from './studio/api.js';
import { clearPreview, handleCustomFile } from './studio/model_panel.js';
import { wakeActiveJob } from './studio/jobs.js';
import { loadSimulation, sculptAndSimulate } from './studio/simulation.js';
import {
  carveToEnd,
  pause,
  play,
  scrubTo,
  stepBy,
  togglePlay,
  updateRigAt,
  updateStatusCells,
} from './studio/transport.js';
import {
  initAutoCarve,
  markManualIntervention,
  onAutoCarveVisibility,
  onPlaybackStateChange,
  refreshAutoCarveUi,
  setAutoCarveEnabled,
} from './studio/auto_carve.js';
import { setStatusState, setStatusText, showIdleState } from './studio/status.js';
import { switchMobileTab, syncSliderOutputs, wireEvents } from './studio/shell.js';

Object.assign(hooks, {
  applyMachineDetail,
  carveToEnd,
  clearPreview,
  frameAt,
  handleCustomFile,
  loadPresets,
  markManualIntervention,
  onAutoCarveVisibility,
  onPlaybackStateChange,
  pause,
  play,
  refreshAutoCarveUi,
  resize,
  scrubTo,
  sculptAndSimulate,
  selectPreset,
  setAutoCarveEnabled,
  setStatusState,
  stepBy,
  switchMobileTab,
  togglePlay,
  updateRigAt,
  updateStatusCells,
  updateUnassignedNote,
  uploadModel,
  wakeActiveJob,
});

// ---------------------------------------------------------------------------
// Startup
// ---------------------------------------------------------------------------

/**
 * `?toolpath=name.json` replays a payload written by
 * `scripts/polar_patterns.py --sim static/toolpaths/name.json` instead of a
 * generated face carve.  Only bare file names under /static/toolpaths/ load.
 */
async function loadToolpathFromQuery(name) {
  if (!/^[\w.-]+\.json$/.test(name)) {
    setStatusText(`Ignored toolpath "${name}": expected a file name like sunburst.json`);
    return;
  }
  setStatusText(`Loading toolpath ${name}…`);
  try {
    const response = await fetch(`/static/toolpaths/${encodeURIComponent(name)}`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    loadSimulation(await response.json());
  } catch (error) {
    setStatusState('ERROR', 'collision');
    setStatusText(`Toolpath ${name} failed to load: ${error.message}`);
  }
}

function start() {
  initScene();
  wireEvents();
  syncSliderOutputs();
  applyMachineDetail();
  switchMobileTab('model');
  updateUnassignedNote();
  updateProvenance();
  const requestedPreset = new URLSearchParams(window.location.search).get('preset');
  loadLimits();
  loadPresets({ selectId: requestedPreset }).then(() => initAutoCarve());
  // No generation on load (`generate-on-demand`): the studio opens idle and
  // starts a job only from #simulate-button or the Sculpt & Simulate menu item.
  showIdleState();
  const toolpath = new URLSearchParams(window.location.search).get('toolpath');
  if (toolpath) loadToolpathFromQuery(toolpath);
}

try {
  start();
} catch (error) {
  setStatusState('WEBGL ERROR', 'collision');
  setStatusText(`WebGL unavailable: ${error.message}`);
  if (dom.viewport) {
    dom.viewport.innerHTML =
      `<div style="padding:24px;color:#e81123;font-family:monospace">WebGL unavailable: ${error.message}</div>`;
  }
}

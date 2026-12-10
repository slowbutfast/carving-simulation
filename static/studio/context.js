/** Shared client state, DOM handles, constants and the injection seams. */

import * as THREE from 'three';
import { DEFAULT_LIMITS } from '../upload.js';

export const DEFAULT_CONFIG = {
  arm_radial_offset_mm: 0,
  arm_to_pivot_z_mm: 0,
  pivot_to_tip_mm: 60,
  stock: {
    shape: 'box',
    R_stock_mm: 40,
    X_stock_mm: 100,
    Y_stock_mm: 120,
    H_stock_mm: 56,
    z_plinth_mm: 10,
    finish_allowance_mm: 1.5,
    retract_clearance_mm: 6,
  },
  tool: {
    blade_thickness_mm: 1.2,
    blade_width_mm: 6.0,
    blade_length_mm: 14.0,
    heated_length_mm: 14.0,
    melt_kerf_mm: 0.4,
    shaft_radius_mm: 2.5,
    shaft_span_mm: [14.0, 75.0],
    body_radius_mm: 3.5,
    body_span_mm: [75.0, 140.0],
    head_clearance_mm: 46.5934,
  },
  geometry: {
    cad_reference_pose: { h: 151.0, r: 0.0, theta_deg: 0.0, phi_deg: 0.0 },
    pivot_point_mm: [0.0, 0.0, 151.0],
    pivot_axis_mm: [0.0, -1.0, 0.0],
    tool_reference_point_mm: [0.0, 0.0, 91.0],
    unassigned_parts: [],
    home_pose: null,
  },
  geometry_provenance: { step_sha256: null, home_pose: null, unassigned_parts: [] },
};

export const RAD_TO_DEG = 180 / Math.PI;

export const BASE_FRAMES_PER_SECOND = 90;

export const FATAL_CODES = new Set([
  'RAPID_COLLISION',
  'SHANK_COLLISION',
  'SOFT_LIMIT_EXCEEDED',
  'STOCK_BOUNDS_EXCEEDED',
]);

export const WARNING_CODES = new Set([
  'SINGULARITY_HIGH_THETA_DOT',
  'UNREACHABLE_UNDERCUT_AREA',
  'BLADE_BROADSIDE_FEED',
  'GLB_LOAD_FAILED',
  'SLOW_FEED_NEAR_AXIS',
  'BACK_WEDGE_UNREACHED',
]);

export const SLIDER_IDS = ['nose', 'brow', 'cheeks', 'jaw', 'chin'];

export const MOBILE_TABS = ['model', 'sculpt', 'sim'];

/** Async toolpath job polling: 500 ms ticks, 3 transient failures tolerated. */
export const JOB_POLL_INTERVAL_MS = 500;

export const JOB_MAX_TRANSIENT_FAILURES = 3;

export const JOB_STOPPING_MESSAGE = 'Previous generation is stopping — try again in a moment';

/** Autonomous Scan-to-Carve polling / lease heartbeat interval (ms). */
export const AUTO_CARVE_POLL_MS = 2000;

export const AUTO_CARVE_STORAGE_KEY = 'carver.autoCarve';

/** Backend phase keys -> the label announced once per phase transition. */
export const JOB_PHASE_LABELS = new Map([
  ['sculpt', 'Sculpting'],
  ['roughing', 'Roughing'],
  ['finishing', 'Finishing'],
  ['resample', 'Resampling'],
  ['resampling', 'Resampling'],
  ['trajectory', 'Trajectory'],
  ['gouges', 'Gouge check'],
  ['feed_class', 'Feed check'],
  ['precheck', 'Checking collisions'],
  ['encode', 'Encoding'],
  ['encoding', 'Encoding'],
]);

export const state = {
  data: null,
  frames: null,
  frameCount: 0,
  index: 0,
  playing: false,
  speed: 20,
  accumulator: 0,
  lastSeekAt: 0,
  faultFrame: null,
  faultCode: null,
  totalTime: 0,
  diagnostics: [],
  carvingToEnd: false,
  generating: false,
  presetsReady: true,
  machineDetail: window.matchMedia('(min-width: 900px)').matches ? 'full' : 'tool',
  slidersEnabled: true,
  auditAll: false,
  collisionLog: { backend: null, worker: [] },
  limits: { ...DEFAULT_LIMITS, acceptedFormats: [...DEFAULT_LIMITS.acceptedFormats] },
  presets: [],
  customFile: null,
  selectedLibraryModelId: '',
  modelsWritable: true,
  autoCarve: false,
  autoCarvePhase: 'off',
  autoCarveScanId: null,
  latestScan: null,
  scanUploadEnabled: null,
};

export const dom = {};

for (const id of [
  'viewport',
  'simulate-button',
  'sculpt-hint',
  'preset-select',
  'upload-zone',
  'upload-subtitle',
  'file-input',
  'model-note',
  'model-library',
  'model-refresh-btn',
  'model-rename-row',
  'model-rename-input',
  'model-rename-save',
  'model-rename-cancel',
  'sliderNote',
  'auditAll',
  'collisionCount',
  'autoCarve',
  'auto-carve-note',
  'auto-carve-badge',
  'auto-carve-badge-text',
  'showGhost',
  'showStock',
  'stock-shape',
  'R_stock',
  'X_stock',
  'Y_stock',
  'H_stock',
  'R_stock_row',
  'X_stock_row',
  'Y_stock_row',
  'H_stock_row',
  'machineDetailBtn',
  'unassigned-note',
  'provenance-step',
  'provenance-home',
  'prevBtn',
  'playBtn',
  'nextBtn',
  'endBtn',
  'sim-scrubber',
  'sim-time',
  'sim-speed',
  'status-text',
  'status-joints',
  'status-tip',
  'status-feed',
  'status-state',
  'diagnostics',
  'diag-count',
  'processing-overlay',
  'progress-label',
  'progress-bar',
  'progress-fill',
  'progress-pct',
  'progress-elapsed',
  'help-dialog',
  'help-dialog-close',
  'help-dialog-ok',
  'menu-upload',
  'menu-sculpt',
  'menu-play',
  'menu-prev',
  'menu-next',
  'menu-end',
  'menu-auto-carve',
  'menu-about',
  'menu-presets',
  'mobile-tabs',
  'studio-window',
  'btn-minimize',
  'btn-maximize',
  'btn-close',
]) {
  dom[id] = document.getElementById(id);
}

/**
 * Live handles the scene, transport and panels share.
 *
 * ES module bindings cannot be reassigned across modules, so the
 * `let renderer/scene/camera/controls/rig/wax/previewGroup` declarations and
 * the `const clock` become properties of one exported object (D3).
 */
export const view = {
  renderer: null,
  scene: null,
  camera: null,
  controls: null,
  rig: null,
  wax: null,
  previewGroup: null,
  clock: new THREE.Clock(),
  activeJob: null,
};

/** Upward calls the entry module registers at start-up (keeps the graph acyclic). */
export const hooks = {};


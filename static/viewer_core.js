/**
 * Pure logic for the 3D model viewer.
 *
 * This module imports nothing: no three.js, no DOM.  `static/viewer.js` owns the
 * renderer and this module owns the arithmetic (cycling, framing, light
 * stepping, the LRU cache and the status line), so `node --test` can prove the
 * rules without WebGL.  Boxes are plain `{ min: [x, y, z], max: [x, y, z] }`
 * in millimetres; poses are plain `{ position, target, near, far }` arrays.
 */

/** Camera distance as a multiple of the model's largest bounding-box dimension. */
export const FIT = 1.9;

/** The initial viewing direction: on the -Y side, elevated toward +Z. */
const INITIAL_DIRECTION = (() => {
  const raw = [1.15, -0.95, 1.35];
  const size = Math.hypot(raw[0], raw[1], raw[2]);
  return raw.map((value) => value / size);
})();

const LIGHT_ELEVATION = (25 * Math.PI) / 180;

const PRESET_PATH = /^\/presets\/([A-Za-z0-9][A-Za-z0-9._-]*\.stl)$/;

const COORDINATES = [0, 1, 2];

const finiteOr = (value, fallback) =>
  typeof value === 'number' && Number.isFinite(value) ? value : fallback;

const normalizeVector = (vector) => {
  const values = Array.isArray(vector) ? vector : [];
  const x = finiteOr(values[0], 0);
  const y = finiteOr(values[1], 0);
  const z = finiteOr(values[2], 0);
  const size = Math.hypot(x, y, z);
  if (!Number.isFinite(size) || size <= 0) return [...INITIAL_DIRECTION];
  return [x / size, y / size, z / size];
};

/** Sanitise a bounding box: finite, ordered, never NaN. */
const boxInfo = (box) => {
  const source = box && typeof box === 'object' ? box : {};
  const lowInput = Array.isArray(source.min) ? source.min : [];
  const highInput = Array.isArray(source.max) ? source.max : [];
  const min = COORDINATES.map((axis) => finiteOr(lowInput[axis], 0));
  const max = COORDINATES.map((axis) => Math.max(min[axis], finiteOr(highInput[axis], min[axis])));
  const size = COORDINATES.map((axis) => max[axis] - min[axis]);
  const center = COORDINATES.map((axis) => (min[axis] + max[axis]) / 2);
  const largest = Math.max(size[0], size[1], size[2]);
  return {
    center,
    // A degenerate box is framed at a one-millimetre floor so the pose stays finite.
    maxDimension: Math.max(largest, 1),
    radius: 0.5 * Math.hypot(size[0], size[1], size[2]),
  };
};

/** A pose on `direction` at 1.9 times the box, with frustum planes that enclose it. */
const poseFor = (direction, info) => {
  const unit = normalizeVector(direction);
  const distance = FIT * info.maxDimension;
  return {
    position: COORDINATES.map((axis) => info.center[axis] + unit[axis] * distance),
    target: [...info.center],
    near: Math.max(0.1, distance - 2 * info.radius),
    far: distance + 2 * info.radius + 1,
    distance,
  };
};

/**
 * The next index after `delta`, wrapping both ways.
 * One model stays put; no models is `-1`.
 */
export function step(index, delta, count) {
  const total = Math.trunc(Number(count));
  if (!Number.isFinite(total) || total <= 0) return -1;
  if (total === 1) return 0;
  const current = finiteOr(Math.trunc(Number(index)), 0);
  const movement = finiteOr(Math.trunc(Number(delta)), 0);
  return (((current + movement) % total) + total) % total;
}

/**
 * The initial model index: a known `?preset=` id, else the `default: true`
 * entry, else the first.  An empty list is `-1`.
 */
export function initialIndex(presets, requestedId) {
  if (!Array.isArray(presets) || presets.length === 0) return -1;
  if (typeof requestedId === 'string' && requestedId !== '') {
    const requested = presets.findIndex((preset) => preset && preset.id === requestedId);
    if (requested >= 0) return requested;
  }
  const fallback = presets.findIndex((preset) => preset && preset.default === true);
  return fallback >= 0 ? fallback : 0;
}

/**
 * The action a keydown means for the viewer, or `null` when it is not ours.
 * Ctrl, meta and alt chords are left to the browser.
 */
export function keyAction(event) {
  if (!event || typeof event.key !== 'string') return null;
  if (event.ctrlKey || event.metaKey || event.altKey) return null;
  switch (event.key) {
    case 'ArrowRight':
    case 'ArrowDown':
      return 'next';
    case 'ArrowLeft':
    case 'ArrowUp':
      return 'prev';
    case 'Home':
      return 'first';
    case 'End':
      return 'last';
    case 'r':
    case 'R':
      return 'reset';
    case 'l':
    case 'L':
      return 'light';
    default:
      return null;
  }
}

/** The initial pose: face toward +Z, forehead (+Y) above the chin on screen. */
export function initialPose(box) {
  return poseFor(INITIAL_DIRECTION, boxInfo(box));
}

/**
 * A pose for a new model that keeps the current unit viewing direction
 * (target to camera) and refits the distance to 1.9 times the new box.
 */
export function refit(direction, box) {
  return poseFor(direction, boxInfo(box));
}

/**
 * The unit vector toward the key light for `step` (wraps every four).
 * Elevation is 25 degrees, so the light rakes across a shallow relief.
 */
export function lightDirection(stepValue) {
  const raw = finiteOr(Math.trunc(Number(stepValue)), 0);
  const index = ((raw % 4) + 4) % 4;
  const azimuth = (index * Math.PI) / 2;
  const horizontal = Math.cos(LIGHT_ELEVATION);
  return [
    horizontal * Math.cos(azimuth),
    horizontal * Math.sin(azimuth),
    Math.sin(LIGHT_ELEVATION),
  ];
}

/**
 * A bounded least-recently-used cache.
 *
 * Capacity is 5 by default.  A read refreshes recency, re-inserting a key
 * replaces and disposes the old value, and an eviction or `clear()` calls
 * `dispose()` exactly once per stored value.
 */
export class LruCache {
  constructor(capacity = 5) {
    const requested = Math.trunc(Number(capacity));
    this.capacity = Number.isFinite(requested) && requested > 0 ? requested : 1;
    this.entries = new Map();
  }

  get size() {
    return this.entries.size;
  }

  has(key) {
    return this.entries.has(key);
  }

  get(key) {
    if (!this.entries.has(key)) return undefined;
    const value = this.entries.get(key);
    this.entries.delete(key);
    this.entries.set(key, value);
    return value;
  }

  set(key, value) {
    if (this.entries.has(key)) {
      const previous = this.entries.get(key);
      this.entries.delete(key);
      if (previous && previous !== value) previous.dispose?.();
    }
    this.entries.set(key, value);
    while (this.entries.size > this.capacity) {
      const oldest = this.entries.keys().next().value;
      const evicted = this.entries.get(oldest);
      this.entries.delete(oldest);
      evicted?.dispose?.();
    }
    return value;
  }

  delete(key) {
    if (!this.entries.has(key)) return false;
    const value = this.entries.get(key);
    this.entries.delete(key);
    value?.dispose?.();
    return true;
  }

  clear() {
    for (const value of this.entries.values()) value?.dispose?.();
    this.entries.clear();
  }
}

/**
 * The status line: `3 / 4  Head 2  258 faces  63.9 x 55.3 x 77.6 mm`.
 * Sizes are millimetres with one decimal place; face counts are never shortened.
 */
export function statusText({ index, count, label, faces, size }) {
  const position = `${Number(index) + 1} / ${Number(count)}`;
  const dimensions = COORDINATES.map((axis) =>
    finiteOr(Number(size && size[axis]), 0).toFixed(1)
  ).join(' x ');
  const faceCount = Number.isFinite(Number(faces)) ? Number(faces) : 0;
  return [position, String(label == null ? '' : label), `${faceCount} faces`, `${dimensions} mm`].join(
    '  '
  );
}

/**
 * The servable STL path of a preset entry, or `null`.
 *
 * Only `/presets/<name>.stl` is accepted: absolute URLs, traversal, encoded
 * traversal, query strings, fragments, backslashes and anything outside
 * `/presets/` are rejected before a request is made.
 */
export function presetPath(entry) {
  const raw = typeof entry === 'string' ? entry : entry && entry.path;
  if (typeof raw !== 'string' || raw === '') return null;
  if (raw.includes('..') || raw.includes('\\') || raw.includes('%')) return null;
  if (raw.includes('?') || raw.includes('#')) return null;
  return PRESET_PATH.test(raw) ? raw : null;
}

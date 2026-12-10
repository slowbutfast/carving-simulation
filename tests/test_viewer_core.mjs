/**
 * Unit tests for the model viewer's pure core (`static/viewer_core.js`).
 *
 * The module deliberately imports nothing (no three.js, no DOM), so `node --test`
 * can load it directly and every framing, cycling and cache rule is proved
 * without WebGL.  `tests/test_viewer_page.mjs` covers the DOM and three.js side.
 */

import test from 'node:test';
import assert from 'node:assert/strict';

import {
  FIT,
  LruCache,
  initialIndex,
  initialPose,
  keyAction,
  lightDirection,
  presetPath,
  refit,
  statusText,
  step,
} from '../static/viewer_core.js';

// -- vector helpers used only by the pose assertions -------------------------

const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [
  a[1] * b[2] - a[2] * b[1],
  a[2] * b[0] - a[0] * b[2],
  a[0] * b[1] - a[1] * b[0],
];
const length = (v) => Math.hypot(v[0], v[1], v[2]);
const normalize = (v) => {
  const size = length(v);
  return size > 0 ? [v[0] / size, v[1] / size, v[2] / size] : [0, 0, 1];
};

/** The screen-up axis three.js derives from `camera.up = (0, 0, 1)`. */
const screenUp = (direction) => {
  const up = [0, 0, 1];
  const right = normalize(cross(up, direction));
  return normalize(cross(direction, right));
};

const box = (size, min = [0, 0, 0]) => ({
  min: [...min],
  max: [min[0] + size[0], min[1] + size[1], min[2] + size[2]],
});

const centreOf = (value) => [
  (value.min[0] + value.max[0]) / 2,
  (value.min[1] + value.max[1]) / 2,
  (value.min[2] + value.max[2]) / 2,
];

const sizeOf = (value) => [
  value.max[0] - value.min[0],
  value.max[1] - value.min[1],
  value.max[2] - value.min[2],
];

/** Every corner's depth along the view axis, as three would project it. */
const cornerDepths = (pose, value) => {
  const direction = normalize(sub(pose.position, pose.target));
  const depthOf = (corner) => dot(sub(corner, pose.position), direction.map((c) => -c));
  const depths = [];
  for (const x of [value.min[0], value.max[0]]) {
    for (const y of [value.min[1], value.max[1]]) {
      for (const z of [value.min[2], value.max[2]]) depths.push(depthOf([x, y, z]));
    }
  }
  return depths;
};

const close = (actual, expected, tolerance = 1e-9) =>
  assert.ok(
    Math.abs(actual - expected) <= tolerance,
    `expected ${actual} to be within ${tolerance} of ${expected}`
  );

const disposable = () => ({
  disposed: 0,
  dispose() {
    this.disposed += 1;
  },
});

// -- step --------------------------------------------------------------------

test('step wraps both ways, holds with one model and returns -1 with none', () => {
  assert.equal(step(2, 1, 3), 0, 'next from the last model wraps to the first');
  assert.equal(step(0, -1, 3), 2, 'previous from the first wraps to the last');
  assert.equal(step(0, 1, 1), 0, 'one model stays put');
  assert.equal(step(0, -1, 1), 0, 'one model stays put backwards');
  assert.equal(step(0, 1, 0), -1, 'no models is -1');
  assert.equal(step(3, 5, 4), 0, 'large positive deltas wrap');
  assert.equal(step(3, -7, 4), 0, 'large negative deltas wrap');
});

// -- initialIndex ------------------------------------------------------------

test('initialIndex prefers a known deep link, then the default, then zero', () => {
  const presets = [{ id: 'base_head' }, { id: 'demo_head', default: true }, { id: 'head_2' }];
  assert.equal(initialIndex(presets, 'head_2'), 2, 'a known requested id wins');
  assert.equal(initialIndex(presets, 'nope'), 1, 'an unknown id falls to the default');
  assert.equal(initialIndex(presets, null), 1, 'no id falls to the default');
  assert.equal(initialIndex(presets, ''), 1, 'an empty id falls to the default');
  assert.equal(initialIndex([{ id: 'a' }, { id: 'b' }], null), 0, 'no default falls to zero');
  assert.equal(initialIndex([], null), -1, 'an empty list has no index');
});

// -- keyAction ---------------------------------------------------------------

test('keyAction maps the arrow, Home, End, R and L keys and ignores the rest', () => {
  assert.equal(keyAction({ key: 'ArrowRight' }), 'next');
  assert.equal(keyAction({ key: 'ArrowDown' }), 'next');
  assert.equal(keyAction({ key: 'ArrowLeft' }), 'prev');
  assert.equal(keyAction({ key: 'ArrowUp' }), 'prev');
  assert.equal(keyAction({ key: 'Home' }), 'first');
  assert.equal(keyAction({ key: 'End' }), 'last');
  assert.equal(keyAction({ key: 'r' }), 'reset');
  assert.equal(keyAction({ key: 'R' }), 'reset');
  assert.equal(keyAction({ key: 'l' }), 'light');
  assert.equal(keyAction({ key: 'L' }), 'light');
  assert.equal(keyAction({ key: 'x' }), null, 'an unmapped key is ignored');
  assert.equal(keyAction({}), null, 'a keyless event is ignored');
  assert.equal(keyAction(null), null, 'a null event is ignored');
});

test('keyAction ignores ctrl, meta and alt chords', () => {
  for (const modifier of ['ctrlKey', 'metaKey', 'altKey']) {
    assert.equal(
      keyAction({ key: 'ArrowRight', [modifier]: true }),
      null,
      `${modifier} must disable the action`
    );
    assert.equal(keyAction({ key: 'r', [modifier]: true }), null, `${modifier}+r`);
  }
  assert.equal(
    keyAction({ key: 'ArrowRight', shiftKey: true }),
    'next',
    'shift is not a modifier the viewer reserves'
  );
});

// -- initialPose / refit -----------------------------------------------------

test('FIT is 1.9 and the initial distance is 1.9 times the largest dimension', () => {
  assert.equal(FIT, 1.9);
  for (const largest of [60, 180]) {
    const pose = initialPose(box([largest, 20, 30]));
    close(length(sub(pose.position, pose.target)), largest * 1.9);
  }
});

test('the initial pose puts +Y (forehead) above -Y (chin) on screen', () => {
  const value = box([60, 52, 80]);
  const pose = initialPose(value);
  const direction = normalize(sub(pose.position, pose.target));
  const up = screenUp(direction);
  const forehead = dot([0, 20, 0], up);
  const chin = dot([0, -20, 0], up);
  assert.ok(
    forehead > chin,
    `forehead screen-up ${forehead} must exceed chin ${chin} (direction ${direction})`
  );
  assert.ok(pose.position[1] < pose.target[1], 'the camera sits on the -Y side');
  assert.ok(pose.position[2] > pose.target[2], 'the camera is elevated toward +Z');
});

test('the initial pose centres the orbit target on the box', () => {
  const value = box([60, 52, 80], [10, -20, 5]);
  const pose = initialPose(value);
  assert.deepEqual(pose.target, centreOf(value));
  assert.ok(pose.near > 0 && pose.far > pose.near, 'near and far are ordered and positive');
});

test('near and far planes enclose the whole box at both sizes', () => {
  for (const largest of [60, 180]) {
    const value = box([largest, largest * 0.6, largest * 0.4]);
    const pose = initialPose(value);
    const depths = cornerDepths(pose, value);
    const near = Math.min(...depths);
    const far = Math.max(...depths);
    assert.ok(pose.near <= near, `near ${pose.near} must be <= the closest depth ${near}`);
    assert.ok(pose.far >= far, `far ${pose.far} must be >= the furthest depth ${far}`);
  }
});

test('a degenerate or malformed box yields a finite pose, never NaN', () => {
  for (const value of [
    { min: [0, 0, 0], max: [0, 0, 0] },
    { min: [1, 1, 1], max: [0, 0, 0] },
    { min: [0, 0, 0], max: [0, 0, 0.0001] },
    null,
  ]) {
    const pose = initialPose(value);
    for (const key of ['position', 'target']) {
      for (const coordinate of pose[key]) {
        assert.ok(Number.isFinite(coordinate), `${key} coordinate ${coordinate} must be finite`);
      }
    }
    assert.ok(Number.isFinite(pose.near) && Number.isFinite(pose.far));
    assert.ok(pose.near > 0 && pose.far > pose.near);
    assert.ok(
      length(sub(pose.position, pose.target)) >= 1.9 - 1e-9,
      'the distance is at least one millimetre times FIT'
    );
  }
});

test('refit keeps the viewing direction and rescales to the new model', () => {
  const direction = normalize([0.2, -0.4, 0.9]);
  const value = box([40, 20, 30], [10, 10, 10]);
  const pose = refit(direction, value);
  const offset = sub(pose.position, pose.target);
  close(length(offset), 1.9 * 40);
  const unit = normalize(offset);
  for (let axis = 0; axis < 3; axis += 1) close(unit[axis], direction[axis], 1e-9);
  assert.deepEqual(pose.target, centreOf(value), 'the target is the new box centre');
  const depths = cornerDepths(pose, value);
  assert.ok(pose.near <= Math.min(...depths));
  assert.ok(pose.far >= Math.max(...depths));
});

test('refit falls back to the initial direction for a zero vector', () => {
  const value = box([60, 52, 80]);
  const pose = refit([0, 0, 0], value);
  const expected = initialPose(value);
  const direction = normalize(sub(pose.position, pose.target));
  const expectedDirection = normalize(sub(expected.position, expected.target));
  for (let axis = 0; axis < 3; axis += 1) close(direction[axis], expectedDirection[axis]);
});

// -- lightDirection ----------------------------------------------------------

const ELEVATION = (25 * Math.PI) / 180;

test('lightDirection holds a 25 degree elevation and steps azimuth by 90 degrees', () => {
  const fullTurn = 2 * Math.PI;
  const wrapAngle = (angle) => ((angle % fullTurn) + fullTurn) % fullTurn;
  const vectors = [0, 1, 2, 3].map((index) => lightDirection(index));
  for (const [index, vector] of vectors.entries()) {
    close(length(vector), 1, 1e-9);
    close(Math.asin(vector[2]), ELEVATION, 1e-9);
    const azimuth = wrapAngle(Math.atan2(vector[1], vector[0]));
    close(azimuth, (index * Math.PI) / 2, 1e-9);
    if (index > 0) {
      const previous = wrapAngle(Math.atan2(vectors[index - 1][1], vectors[index - 1][0]));
      close(wrapAngle(azimuth - previous) * (180 / Math.PI), 90, 1e-9);
    }
  }
});

test('lightDirection wraps at four and for negative or large steps', () => {
  const base = lightDirection(0);
  for (const wrapped of [4, -4, 8]) {
    for (let axis = 0; axis < 3; axis += 1) close(lightDirection(wrapped)[axis], base[axis]);
  }
  const third = lightDirection(3);
  for (let axis = 0; axis < 3; axis += 1) close(lightDirection(-1)[axis], third[axis]);
  const first = lightDirection(1);
  for (let axis = 0; axis < 3; axis += 1) close(lightDirection(9)[axis], first[axis]);
});

// -- LruCache ----------------------------------------------------------------

test('LruCache(5) disposes the least recently used entry exactly once', () => {
  const cache = new LruCache(5);
  const values = Array.from({ length: 6 }, disposable);
  for (let index = 0; index < 5; index += 1) cache.set(`k${index}`, values[index]);
  assert.equal(cache.size, 5);
  cache.set('k5', values[5]);
  assert.equal(cache.size, 5);
  assert.equal(values[0].disposed, 1, 'the oldest entry is disposed exactly once');
  for (let index = 1; index < 6; index += 1) {
    assert.equal(values[index].disposed, 0, `k${index} must not be disposed`);
  }
});

test('LruCache reads refresh recency so the second entry is evicted instead', () => {
  const cache = new LruCache(5);
  const values = Array.from({ length: 6 }, disposable);
  for (let index = 0; index < 5; index += 1) cache.set(`k${index}`, values[index]);
  assert.equal(cache.get('k0'), values[0], 'the read returns the stored value');
  cache.set('k5', values[5]);
  assert.equal(values[0].disposed, 0, 'the read entry survives');
  assert.equal(values[1].disposed, 1, 'the second entry is now the oldest');
});

test('LruCache replaces and disposes an existing key once', () => {
  const cache = new LruCache(5);
  const first = disposable();
  const second = disposable();
  cache.set('k', first);
  cache.set('k', second);
  assert.equal(cache.size, 1);
  assert.equal(first.disposed, 1);
  assert.equal(second.disposed, 0);
  assert.equal(cache.get('k'), second);
});

test('LruCache clear disposes every entry exactly once', () => {
  const cache = new LruCache(3);
  const values = Array.from({ length: 3 }, disposable);
  values.forEach((value, index) => cache.set(`k${index}`, value));
  cache.clear();
  assert.equal(cache.size, 0);
  for (const value of values) assert.equal(value.disposed, 1);
  cache.clear();
  for (const value of values) assert.equal(value.disposed, 1, 'a second clear disposes nothing');
});

// -- statusText --------------------------------------------------------------

test('statusText matches the specified status line exactly', () => {
  assert.equal(
    statusText({ index: 2, count: 4, label: 'Head 2', faces: 258, size: [63.9, 55.3, 77.6] }),
    '3 / 4  Head 2  258 faces  63.9 x 55.3 x 77.6 mm'
  );
});

test('statusText rounds to one decimal place and never truncates a face count', () => {
  const line = statusText({
    index: 0,
    count: 1,
    label: 'Base Head',
    faces: 1234567,
    size: [63.94, 55.349, 77.61],
  });
  assert.equal(line, '1 / 1  Base Head  1234567 faces  63.9 x 55.3 x 77.6 mm');
});

// -- presetPath --------------------------------------------------------------

test('presetPath accepts a bundled preset path', () => {
  assert.equal(presetPath({ path: '/presets/base_head.stl' }), '/presets/base_head.stl');
  assert.equal(
    presetPath({ path: '/presets/scan_20261209T101500Z_ab12cd.stl' }),
    '/presets/scan_20261209T101500Z_ab12cd.stl'
  );
});

test('presetPath rejects absolute URLs, traversal and anything outside /presets/', () => {
  const rejected = [
    'https://evil.example/presets/base_head.stl',
    'http://evil.example/base_head.stl',
    '//evil.example/presets/base_head.stl',
    '/presets/../secret.stl',
    '/presets/a/../../secret.stl',
    '/presets/%2e%2e/secret.stl',
    '/presets/a/b.stl',
    '/presets/base_head',
    '/presets/.stl',
    '/other/base_head.stl',
    'presets/base_head.stl',
    '/presets/base_head.stl?download=1',
    '/presets/base_head.stl#fragment',
    '/presets\\base_head.stl',
    '',
  ];
  for (const path of rejected) {
    assert.equal(presetPath({ path }), null, `${JSON.stringify(path)} must be rejected`);
  }
  assert.equal(presetPath(null), null);
  assert.equal(presetPath({}), null);
  assert.equal(presetPath({ path: 42 }), null);
});

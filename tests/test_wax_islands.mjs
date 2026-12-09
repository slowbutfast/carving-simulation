/**
 * Floating wax island culling (`WaxSDFCore.refreshConnectivity`).
 *
 * Islands are solid voxels (SDF < 0) not 6-connected to the lowest stock layer.
 * The cull is a derived mask applied while meshing: `core.data`, snapshots and
 * collision queries must never see it.
 *
 * The tests carve with direct voxel writes (`carveVoxels`) so each scenario is
 * an exact, hand-built geometry; the white-box helper mirrors what
 * `subtractTool` does (write `data`, mark the chunk dirty, flag the core as
 * modified and in need of a connectivity refresh).
 */

import test from 'node:test';
import assert from 'node:assert/strict';

import { WaxSDFCore, ISLAND_EPSILON, DEFAULT_TOOL, carveRange } from '../static/wax_sdf_core.js';

const OUTSIDE = 0.5;

function makeCore(overrides = {}) {
  return new WaxSDFCore({ R_stock: 20, H_stock: 40, gridN: 48, chunkSize: 16, ...overrides });
}

/** Push every voxel in the inclusive box for which `keep(i, j, k)` is false outside. */
function carveVoxels(core, [i0, i1, j0, j1, k0, k1], skip = () => false) {
  for (let k = k0; k <= k1; k++) {
    for (let j = j0; j <= j1; j++) {
      for (let i = i0; i <= i1; i++) {
        if (skip(i, j, k)) continue;
        const index = core.idx(i, j, k);
        if (core.data[index] < OUTSIDE) {
          core.data[index] = OUTSIDE;
          core._markDirty(i, j, k);
        }
      }
    }
  }
  core.modified = true;
  core._needsRefresh = true;
}

const inBox = (i, j, k, [i0, i1, j0, j1, k0, k1]) =>
  i >= i0 && i <= i1 && j >= j0 && j <= j1 && k >= k0 && k <= k1;

/** Void box [10..30]^3 around a solid pocket + a bridge back to the stock. */
const VOID = [10, 30, 10, 30, 10, 30];
const POCKET = [20, 23, 20, 23, 20, 23];
const BRIDGE = [10, 19, 21, 22, 21, 22];

function buildBridged(overrides = {}) {
  const core = makeCore(overrides);
  carveVoxels(
    core,
    VOID,
    (i, j, k) => inBox(i, j, k, POCKET) || inBox(i, j, k, BRIDGE)
  );
  core._allDirty = true; // like a freshly initialised worker core: mesh everything
  return core;
}

/** Sever the bridge inside chunk (0, 1, 1): x index 12..13 is not a chunk border. */
const SEVER = [12, 13, 20, 23, 20, 23];

function worldRegion(core, [i0, i1, j0, j1, k0, k1]) {
  const v = core.voxelSize;
  const o = core.origin;
  return {
    min: [o.x + i0 * v, o.y + j0 * v, o.z + k0 * v],
    max: [o.x + i1 * v, o.y + j1 * v, o.z + k1 * v],
  };
}

function trianglesInside(mesh, region) {
  let count = 0;
  const { positions, indices } = mesh;
  for (let t = 0; t < indices.length; t += 3) {
    let inside = true;
    for (let c = 0; c < 3 && inside; c++) {
      for (let axis = 0; axis < 3; axis++) {
        const value = positions[indices[t + c] * 3 + axis];
        if (value < region.min[axis] - 1e-6 || value > region.max[axis] + 1e-6) {
          inside = false;
          break;
        }
      }
    }
    if (inside) count += 1;
  }
  return count;
}

function sameArrays(a, b) {
  assert.equal(a.length, b.length);
  for (let i = 0; i < a.length; i++) assert.equal(a[i], b[i], `index ${i}`);
}

function sameMesh(a, b) {
  sameArrays(a.positions, b.positions);
  sameArrays(a.normals, b.normals);
  sameArrays(a.indices, b.indices);
}

/** Order-independent triangle fingerprints (position + normal per vertex). */
function triangleSet(meshes) {
  const out = new Map();
  const q = (value) => Math.round(value * 1e4);
  for (const mesh of meshes) {
    const { positions, normals, indices } = mesh;
    for (let t = 0; t < indices.length; t += 3) {
      const corners = [];
      for (let c = 0; c < 3; c++) {
        const v = indices[t + c] * 3;
        corners.push(
          [
            q(positions[v]), q(positions[v + 1]), q(positions[v + 2]),
            q(normals[v]), q(normals[v + 1]), q(normals[v + 2]),
          ].join(',')
        );
      }
      corners.sort();
      const key = corners.join('|');
      out.set(key, (out.get(key) ?? 0) + 1);
    }
  }
  return out;
}

test('an enclosed pocket is culled from the mesh while data stays untouched', () => {
  const core = makeCore();
  const pocket = [22, 25, 22, 25, 20, 23];
  carveVoxels(core, [20, 27, 20, 27, 18, 25], (i, j, k) => inBox(i, j, k, pocket));
  const before = core.data.slice();
  const region = worldRegion(core, [21, 26, 21, 26, 19, 24]);

  const reference = makeCore({ cullIslands: false });
  carveVoxels(reference, [20, 27, 20, 27, 18, 25], (i, j, k) => inBox(i, j, k, pocket));
  assert.ok(trianglesInside(reference.meshAll(), region) > 0, 'uncut pocket is meshed');

  const mesh = core.meshAll();
  assert.equal(trianglesInside(mesh, region), 0, 'no triangle inside the pocket');
  assert.deepEqual(core.islandStats(), { islands: 1, voxels: 4 * 4 * 4 });
  sameArrays(core.data, before);
});

test('attached-only carving reports no islands and matches culling disabled', () => {
  const culled = makeCore();
  const plain = makeCore({ cullIslands: false });
  for (const core of [culled, plain]) {
    carveVoxels(core, [14, 34, 14, 34, 30, 44]);
    carveVoxels(core, [5, 8, 20, 40, 10, 44]);
  }
  const a = culled.meshAll();
  const b = plain.meshAll();
  assert.deepEqual(culled.islandStats(), { islands: 0, voxels: 0 });
  assert.ok(a.indices.length > 0);
  sameMesh(a, b);
});

test('severing in one chunk re-meshes a different chunk', () => {
  const core = buildBridged();
  assert.deepEqual(core.islandStats().islands, 0);
  const attachedMeshes = core.meshDirtyChunks();
  core.clearDirty();
  const region = worldRegion(core, [14, 24, 19, 24, 19, 24]);
  assert.ok(
    trianglesInside({ ...attachedMeshes.find((m) => m.chunkIndex === 13) }, region) > 0,
    'bridge and pocket are meshed while attached'
  );

  carveVoxels(core, SEVER);
  const carvedChunks = core.dirtyChunkIndices();
  const pocketChunk = 13; // chunk (1, 1, 1) of a 3x3x3 chunk grid
  assert.ok(
    !carvedChunks.includes(pocketChunk),
    'the carve itself must not already dirty the pocket chunk'
  );

  const meshes = core.meshDirtyChunks();
  assert.deepEqual(core.islandStats().islands, 1);
  const updated = meshes.find((m) => m.chunkIndex === pocketChunk);
  assert.ok(updated, 'the pocket chunk is re-meshed');
  assert.equal(trianglesInside(updated, region), 0, 'pocket gone from its chunk');
});

test('an island that empties a whole chunk still ships an empty payload', () => {
  const core = makeCore();
  const island = [38, 41, 39, 40, 39, 40];
  const bridge = [28, 41, 39, 40, 39, 40];
  // The void covers every cell of chunk (2, 2, 2): only the bridge and block
  // live there, so culling them leaves that chunk with no surface at all.
  carveVoxels(core, [28, 47, 28, 47, 28, 47], (i, j, k) => inBox(i, j, k, bridge) || inBox(i, j, k, island));
  const chunk = 26;
  const first = core.meshDirtyChunks();
  core.clearDirty();
  assert.ok(first.find((m) => m.chunkIndex === chunk)?.indices.length > 0);

  carveVoxels(core, [29, 30, 38, 41, 38, 41]);
  const second = core.meshDirtyChunks();
  assert.equal(core.islandStats().islands, 1);
  const emptied = second.find((m) => m.chunkIndex === chunk);
  assert.ok(emptied, 'the emptied chunk is reported so the renderer drops its mesh');
  assert.equal(emptied.indices.length, 0);
  assert.equal(emptied.positions.length, 0);
  core.clearDirty();
  assert.ok(!core.meshDirtyChunks().some((m) => m.chunkIndex === chunk));
});

test('scrubbing back to a snapshot restores the pocket', () => {
  const core = buildBridged();
  core.meshDirtyChunks();
  core.clearDirty();
  const snapshot = core.snapshot();
  const region = worldRegion(core, [14, 24, 19, 24, 19, 24]);

  carveVoxels(core, SEVER);
  core.meshDirtyChunks();
  core.clearDirty();
  assert.equal(core.islandStats().islands, 1);

  core.restore(snapshot);
  const restored = core.meshDirtyChunks();
  assert.equal(core.islandStats().islands, 0);
  const total = restored.reduce((sum, mesh) => sum + trianglesInside(mesh, region), 0);
  assert.ok(total > 0, 'pocket and bridge are meshed again');
  assert.ok(core._attached.every((value) => value === 1));
});

test('restoring a snapshot that already contains an island culls it again', () => {
  const core = buildBridged();
  carveVoxels(core, SEVER);
  core.meshDirtyChunks();
  core.clearDirty();
  const severed = core.snapshot();
  const region = worldRegion(core, [14, 24, 19, 24, 19, 24]);

  core.restore(core.snapshot());
  const meshes = core.meshDirtyChunks();
  assert.equal(core.islandStats().islands, 1);
  assert.equal(meshes.reduce((sum, m) => sum + trianglesInside(m, region), 0), 0);
  sameArrays(core.data, severed);
});

test('nothing is culled when no base voxel is solid', () => {
  const culled = makeCore();
  const plain = makeCore({ cullIslands: false });
  const v = culled.voxelSize;
  let seedLayer = 0;
  while (culled.origin.z + seedLayer * v <= 1e-3 + 1e-9) seedLayer += 1;
  for (const core of [culled, plain]) {
    carveVoxels(core, [0, 47, 0, 47, seedLayer, seedLayer]);
    carveVoxels(core, [20, 27, 20, 27, 18, 25], (i, j, k) => inBox(i, j, k, [22, 25, 22, 25, 20, 23]));
  }
  const a = culled.meshAll();
  const b = plain.meshAll();
  assert.deepEqual(culled.islandStats(), { islands: 0, voxels: 0 });
  sameMesh(a, b);
});

test('culled mesh, normals included, equals the mesh of an SDF with the island removed', () => {
  const build = (options) => {
    const core = makeCore(options);
    carveVoxels(core, [20, 27, 20, 27, 18, 25], (i, j, k) => inBox(i, j, k, [22, 25, 22, 25, 20, 23]));
    carveVoxels(core, [8, 16, 8, 16, 30, 44]);
    return core;
  };
  const culled = build();
  const explicit = build({ cullIslands: false });
  const culledMesh = culled.meshAll();
  assert.equal(culled.islandStats().islands, 1);
  for (let index = 0; index < culled._attached.length; index++) {
    if (culled._attached[index] === 0) {
      explicit.data[index] = Math.max(explicit.data[index], ISLAND_EPSILON);
    }
  }
  sameMesh(culledMesh, explicit.meshAll());
});

test('meshAll and incremental meshDirtyChunks produce the same culled surface', () => {
  const core = buildBridged();
  const chunks = new Map();
  const absorb = (meshes) => {
    for (const mesh of meshes) chunks.set(mesh.chunkIndex, mesh);
    core.clearDirty();
  };
  absorb(core.meshDirtyChunks());
  carveVoxels(core, SEVER);
  carveVoxels(core, [34, 40, 10, 14, 10, 14]);
  absorb(core.meshDirtyChunks());

  const incremental = triangleSet([...chunks.values()]);
  const full = triangleSet([core.meshAll()]);
  assert.equal(core.islandStats().islands, 1);
  assert.equal(incremental.size, full.size);
  for (const [key, count] of full) assert.equal(incremental.get(key), count, key);
});

test('voxel() and carving keep seeing the island after it is culled', () => {
  const core = buildBridged();
  carveVoxels(core, SEVER);
  core.meshAll();
  const index = core.idx(21, 21, 21);
  assert.ok(core._attached[index] === 0);
  assert.ok(core.voxel(21, 21, 21) < 0, 'voxel() still reports solid');
  assert.ok(core.meshVoxel(21, 21, 21) > 0, 'meshVoxel() reports outside');
  assert.ok(core.query(core.origin.x + 21 * core.voxelSize, core.origin.y + 21 * core.voxelSize, core.origin.z + 21 * core.voxelSize) < 0);
});

test('refreshConnectivity on a demo-scale 128^3 carve stays within the 60 ms budget', () => {
  const core = new WaxSDFCore({ R_stock: 40, H_stock: 120, gridN: 128, chunkSize: 16 });
  // A spiral facing pass over the top of the stock, carved with the real
  // carve loop so the state resembles a demo run.
  const poses = [];
  for (let n = 0; n < 1500; n++) {
    const angle = n * 0.35;
    const radius = 4 + (n / 1500) * 30;
    poses.push({
      tip: [radius * Math.cos(angle), radius * Math.sin(angle), 112 - (n / 1500) * 14],
      axis: [0, 0, 1],
      theta: angle,
    });
  }
  carveRange(core, poses, new Uint8Array(poses.length), DEFAULT_TOOL, {
    from: 0,
    to: poses.length - 1,
    auditAll: true,
  });
  core.refreshConnectivity(); // warm the scratch buffers
  // Best of three: a shared CI box adds scheduling noise to a ~30 ms pass.
  let ms = Infinity;
  for (let run = 0; run < 3; run++) {
    core._needsRefresh = true;
    const start = process.hrtime.bigint();
    core.refreshConnectivity();
    ms = Math.min(ms, Number(process.hrtime.bigint() - start) / 1e6);
  }
  console.log(`refreshConnectivity 128^3: ${ms.toFixed(1)} ms (budget 60 ms)`);
  assert.ok(ms <= 60, `refresh took ${ms.toFixed(1)} ms`);
});

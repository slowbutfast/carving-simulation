/**
 * Headless Three.js scene-graph tests for `CadCarverRig` (no WebGL renderer).
 *
 * The backend frame columns are the source of truth: the rig only applies
 * transforms.  Wax-frame -> Three world is the root group's -90 deg X rotation,
 * so machine (x, y, z) maps to world (x, z, -y).  The wrist is fixed at phi = 0.
 */

import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import * as THREE from 'three';
import { CadCarverRig, SCENE_COLORS } from '../static/cad_rig.js';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const MODELS = ['static', 'orbit', 'z', 'radial', 'tilt', 'unassigned'];

function mergedConfig() {
  const geometry = JSON.parse(
    fs.readFileSync(path.join(ROOT, 'machine_geometry.json'), 'utf8')
  );
  const machine = JSON.parse(
    fs.readFileSync(path.join(ROOT, 'machine_config.json'), 'utf8')
  );
  return {
    ...machine,
    tool: { ...machine.tool, ...geometry.tool },
    geometry,
    geometry_provenance: {
      step_sha256: geometry.step_sha256,
      home_pose: geometry.home_pose,
      unassigned_parts: geometry.unassigned_parts,
    },
    cad_reference_pose: geometry.cad_reference_pose,
    pivot_to_tip_mm: geometry.pivot_to_tip_mm,
  };
}

function modelBuffers() {
  const buffers = {};
  for (const name of MODELS) {
    const buffer = fs.readFileSync(path.join(ROOT, 'static/models', `${name}.glb`));
    buffers[name] = buffer.buffer.slice(buffer.byteOffset, buffer.byteOffset + buffer.byteLength);
  }
  return buffers;
}

function makeRig(options = {}) {
  return new CadCarverRig(mergedConfig(), {
    modelBuffers: modelBuffers(),
    ...options,
  });
}

function frameAt(fixture, index) {
  const frame = fixture.frames[index];
  return {
    r: frame.r,
    theta: frame.theta,
    theta_s: frame.theta_s,
    h: frame.h,
    phi: frame.phi,
    r_s: frame.r_s,
    z_s: frame.z_s,
    tip_xyz_wax: frame.tip_xyz_wax,
    tool_axis_wax: frame.tool_axis_wax,
  };
}

test('rig tip tracks 22 committed fixed-wrist demo frames within 0.1 mm', async () => {
  const fixture = JSON.parse(
    fs.readFileSync(path.join(ROOT, 'tests/fixtures/cad_rig_frames.json'), 'utf8')
  );
  assert.equal(fixture.frames.length, 22);
  assert.ok(
    fixture.frames.every((frame) => Math.abs(frame.phi) < 1e-12),
    'every committed frame has phi = 0'
  );
  assert.ok(
    fixture.frames.some((frame) => frame.r_s < 0),
    'fixture includes a negative-r frame'
  );

  const rig = makeRig();
  assert.equal(await rig.ready, true);
  assert.equal(rig.machineFailed, false);

  let worst = 0;
  for (let index = 0; index < fixture.frames.length; index++) {
    rig.update(frameAt(fixture, index));
    const world = rig.getTipWorld();
    const [x, y, z] = fixture.frames[index].tip_xyz_wax;
    const expected = new THREE.Vector3(x, z, -y);
    const error = world.distanceTo(expected);
    worst = Math.max(worst, error);
    assert.ok(
      error <= 0.1,
      `frame ${fixture.frames[index].index}: tip error ${error.toFixed(6)} mm`
    );
  }
  assert.ok(worst <= 0.1, `worst tip error ${worst.toFixed(6)} mm`);
});

test('the tilt pivot stays at zero on every fixed-wrist frame', async () => {
  const fixture = JSON.parse(
    fs.readFileSync(path.join(ROOT, 'tests/fixtures/cad_rig_frames.json'), 'utf8')
  );
  const rig = makeRig();
  assert.equal(await rig.ready, true);
  for (let index = 0; index < fixture.frames.length; index++) {
    rig.update(frameAt(fixture, index));
    const rotation = rig.tiltPivot.rotation;
    assert.equal(rotation.x, 0);
    assert.equal(rotation.y, 0);
    assert.equal(rotation.z, 0);
  }
});

test('the imported CAD tilt link matches the reference tip at phi = 0', async () => {
  const rig = makeRig();
  assert.equal(await rig.ready, true);
  const cartridge = rig.cartridgeMeshes.find((mesh) =>
    mesh.name.startsWith('T12_K_Cartridge')
  );
  assert.ok(cartridge, 'T12_K_Cartridge mesh is present');

  // The tilt GLB vertices are authored in the machine frame; the blade's
  // lowest point is the reference point at (0, 0, 91).
  const reference = new THREE.Vector3(0, 0, 91);
  rig.update({ r: 0, theta: 0, theta_s: 0, h: 151, phi: 0 });
  rig.root.updateMatrixWorld(true);
  const tipWorld = rig.getTipWorld();
  const cartridgeTip = cartridge.localToWorld(reference.clone());
  const error = cartridgeTip.distanceTo(tipWorld);
  assert.ok(error <= 0.1, `CAD cartridge tip is ${error.toFixed(6)} mm from the tip marker`);
});

test('wax is static while the orbit link advances 90 degrees', async () => {
  const rig = makeRig();
  assert.equal(await rig.ready, true);

  // The app parents the wax to the static link; add a stand-in mesh here.
  const wax = new THREE.Mesh(
    new THREE.BoxGeometry(4, 4, 4),
    new THREE.MeshBasicMaterial()
  );
  wax.name = 'test-wax';
  wax.position.set(5, 0, 10);
  rig.links.static.add(wax);

  rig.update({ r: 0, theta_s: 0, h: 151, phi: 0 });
  rig.root.updateMatrixWorld(true);
  const before = wax.matrixWorld.clone();
  const probe = new THREE.Vector3(10, 0, 0);
  const orbitBefore = rig.links.orbit.localToWorld(probe.clone());

  rig.update({ r: 0, theta_s: Math.PI / 2, h: 151, phi: 0 });
  rig.root.updateMatrixWorld(true);

  for (let index = 0; index < 16; index++) {
    assert.ok(
      Math.abs(wax.matrixWorld.elements[index] - before.elements[index]) < 1e-12,
      `wax world matrix element ${index} changed`
    );
  }

  const orbitAfter = rig.links.orbit.localToWorld(probe.clone());
  const cosine =
    orbitBefore.dot(orbitAfter) /
    (orbitBefore.length() * orbitAfter.length());
  assert.ok(
    Math.abs(cosine) < 1e-9,
    `orbit link did not advance 90 deg (cos=${cosine})`
  );
  assert.ok(
    Math.abs(orbitBefore.length() - 10) < 1e-9 &&
      Math.abs(orbitAfter.length() - 10) < 1e-9,
    'orbit probe radius is preserved'
  );
});

test('tool-only detail hides static/orbit/z but keeps radial and tilt', async () => {
  const rig = makeRig({ machineDetail: 'full' });
  assert.equal(await rig.ready, true);
  rig.setMachineDetail('tool');
  assert.equal(rig.modelGroups.static.visible, false);
  assert.equal(rig.modelGroups.orbit.visible, false);
  assert.equal(rig.modelGroups.z.visible, false);
  assert.equal(rig.modelGroups.radial.visible, true);
  assert.equal(rig.modelGroups.tilt.visible, true);
  rig.setMachineDetail('full');
  assert.equal(rig.modelGroups.static.visible, true);
});

test('unassigned ghosts are hidden by default and the toggle shows them', async () => {
  const rig = makeRig();
  assert.equal(await rig.ready, true);
  assert.ok(rig.unassignedParts.length > 0);
  assert.equal(rig.ghostsVisible, false);
  assert.equal(rig.unassignedGroup.visible, false);

  rig.setGhostVisible(true);
  assert.equal(rig.unassignedGroup.visible, true);
  const meshes = [];
  rig.unassignedGroup.traverse((child) => child.isMesh && meshes.push(child));
  assert.ok(meshes.length > 0);
  for (const mesh of meshes) assert.equal(mesh.material, rig.materials.ghost);

  rig.setGhostVisible(false);
  assert.equal(rig.unassignedGroup.visible, false);
});

test('each Switch_SS-5GL mesh moves with the link it is mounted on', async () => {
  const rig = makeRig();
  assert.equal(await rig.ready, true);
  const reference = rig.config.cad_reference_pose;

  const switches = {};
  rig.root.traverse((child) => {
    // three.js strips ':' from node names, so occurrence ':N' arrives as 'N'.
    const match = child.isMesh && /^Switch_SS-5GL(\d+)$/.exec(child.name);
    if (match) switches[`Switch_SS-5GL:${match[1]}`] = child;
  });
  assert.deepEqual(Object.keys(switches).sort(), [
    'Switch_SS-5GL:1',
    'Switch_SS-5GL:2',
    'Switch_SS-5GL:3',
  ]);

  // Machine-frame centre of a mesh (root group undoes the -90 deg X rotation).
  const centre = (mesh) => {
    const world = new THREE.Box3().setFromObject(mesh).getCenter(new THREE.Vector3());
    return rig.root.worldToLocal(world);
  };
  const posed = (pose) => {
    rig.update(pose);
    rig.root.updateMatrixWorld(true);
    return Object.fromEntries(Object.entries(switches).map(([n, m]) => [n, centre(m)]));
  };

  const home = posed({ r: reference.r, theta_s: 0, h: reference.h, phi: 0 });
  const dh = 20;
  const lifted = posed({ r: reference.r, theta_s: 0, h: reference.h + dh, phi: 0 });
  for (const name of ['Switch_SS-5GL:1', 'Switch_SS-5GL:2']) {
    const shift = lifted[name].clone().sub(home[name]);
    assert.ok(Math.abs(shift.x) < 1e-6 && Math.abs(shift.y) < 1e-6, `${name} slid sideways`);
    assert.ok(Math.abs(shift.z - dh) < 1e-6, `${name} did not follow the z link (${shift.z})`);
  }
  const fixed = lifted['Switch_SS-5GL:3'].distanceTo(home['Switch_SS-5GL:3']);
  assert.ok(fixed < 1e-6, 'the orbit switch must not follow h');

  const theta = Math.PI / 2;
  const turned = posed({ r: reference.r, theta_s: theta, h: reference.h + dh, phi: 0 });
  const rotateZ = (v) =>
    new THREE.Vector3(
      v.x * Math.cos(theta) - v.y * Math.sin(theta),
      v.x * Math.sin(theta) + v.y * Math.cos(theta),
      v.z
    );
  for (const name of ['Switch_SS-5GL:1', 'Switch_SS-5GL:2']) {
    const expected = rotateZ(home[name].clone().add(new THREE.Vector3(0, 0, dh)));
    assert.ok(turned[name].distanceTo(expected) < 1e-6, `${name} left its link`);
  }
  const expected3 = rotateZ(home['Switch_SS-5GL:3']);
  assert.ok(turned['Switch_SS-5GL:3'].distanceTo(expected3) < 1e-6, 'switch 3 left the orbit');
  assert.ok(
    turned['Switch_SS-5GL:3'].distanceTo(home['Switch_SS-5GL:3']) > 1,
    'switch 3 stayed at its CAD placement'
  );
});

test('GLB load failure falls back to a tool-plus-wax scene and emits an error', async () => {
  const events = [];
  const rig = new CadCarverRig(mergedConfig(), {
    // Deliberately missing paths: every load must fail.
    modelUrls: Object.fromEntries(
      MODELS.map((name) => [name, `file://${ROOT}/does-not-exist/${name}.glb`])
    ),
    onEvent: (event) => events.push(event),
  });

  const ok = await rig.ready;
  assert.equal(ok, false);
  assert.equal(rig.loaded, false);
  assert.equal(rig.machineFailed, true);

  for (const group of Object.values(rig.modelGroups)) {
    assert.equal(group.visible, false, 'machine link geometry hidden');
  }
  assert.ok(rig.fallbackTool, 'fallback tool built');
  assert.equal(rig.fallbackTool.visible, true);
  assert.ok(rig.fallbackTool.children.length >= 3, 'blade, shaft and body present');

  const error = events.find((event) => event.type === 'error');
  assert.ok(error, 'load failure emitted an event');
  assert.equal(error.code, 'GLB_LOAD_FAILED');
  assert.ok(/Machine model failed to load/.test(error.message));

  // The scene still contains the tool and the (app-parented) wax; no throw.
  const wax = new THREE.Mesh(new THREE.BoxGeometry(2, 2, 2));
  wax.name = 'test-wax';
  rig.links.static.add(wax);
  assert.ok(rig.root.getObjectByName('fallback-tool'));
  assert.ok(rig.root.getObjectByName('test-wax'));
});

test('wax is deep carving red and the collision highlight is cyan', () => {
  assert.equal(SCENE_COLORS.wax, '#b91c1c');
  assert.equal(SCENE_COLORS.collision, '#22d3ee');
  assert.equal('error' in SCENE_COLORS, false, 'SCENE_COLORS.error was renamed');
  // Distinct enough for a red-green colour-blind viewer at a glance.
  assert.notEqual(SCENE_COLORS.wax, SCENE_COLORS.collision);
});

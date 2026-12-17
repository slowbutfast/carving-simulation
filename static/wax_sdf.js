/**
 * Three.js adapter around the wax SDF Web Worker.
 *
 * Keeps one BufferGeometry per 16^3 chunk, applies transferable mesh buffers,
 * and forwards back-end trajectory frames as compact pose arrays.
 */

import * as THREE from 'three';

export class VolumetricWaxGrid {
  constructor({ rigRoot, config, gridN = 128, chunkSize = 16, onCollision, onStatus }) {
    this.config = config;
    this.onCollision = onCollision || (() => {});
    this.onStatus = onStatus || (() => {});
    this.chunkSize = chunkSize;
    this.gridN = gridN;
    this.group = new THREE.Group();
    this.group.name = 'volumetric-wax';
    rigRoot.add(this.group);

    this.material = new THREE.MeshStandardMaterial({
      color: 0xb91c1c,
      roughness: 0.58,
      metalness: 0.04,
      flatShading: false,
    });
    this.chunkMeshes = new Map();
    this.ready = false;
    this.auditAll = false;
    this.voxelSize = null;
    this.currentIndex = 0;
    this.frameCount = 0;
    this.restockPending = false;
    this._precheckSeq = 0;
    this._pendingPrecheck = null;

    this.worker = new Worker(new URL('./wax_worker.js', import.meta.url), {
      type: 'module',
    });
    this.worker.onmessage = (event) => this._handleMessage(event.data);
    this.worker.onerror = (error) => {
      console.error('[wax-worker]', error.message || error);
      this.onStatus({ type: 'worker-error', message: String(error.message || error) });
    };
    this.worker.postMessage({
      type: 'init',
      config: {
        stock: config.stock,
        tool: config.tool,
      },
      gridN,
      chunkSize,
    });
  }

  _handleMessage(message) {
    if (message.type === 'ready') {
      this.ready = true;
      this.voxelSize = message.voxelSize;
      this.gridN = message.gridN;
      // A re-init replaces the stock, so the previous stock's chunks go first.
      this._clearChunkMeshes();
      this._applyMeshes(message.meshes);
      // A re-stock is not the start-up announcement: the loaded run's hint stands.
      if (!this.restockPending) this.onStatus(message);
      this.restockPending = false;
      return;
    }
    if (message.type === 'meshes') {
      this.currentIndex = message.index;
      this.frameCount = message.frames ?? this.frameCount;
      this._applyMeshes(message.meshes);
      this.onStatus(message);
      return;
    }
    if (message.type === 'status') {
      this.currentIndex = message.index;
      this.frameCount = message.frames ?? this.frameCount;
      this.onStatus(message);
      return;
    }
    if (message.type === 'collision') {
      this.onCollision(message);
      return;
    }
    if (message.type === 'collisions') {
      this.onStatus(message);
      return;
    }
    if (message.type === 'precheck_progress') {
      if (this._pendingPrecheck && this._pendingPrecheck.id === message.requestId) {
        this._pendingPrecheck.onProgress?.(message);
      }
      return;
    }
    if (message.type === 'precheck_done') {
      if (this._pendingPrecheck && this._pendingPrecheck.id === message.requestId) {
        const pending = this._pendingPrecheck;
        this._pendingPrecheck = null;
        pending.resolve({
          clean: Boolean(message.clean),
          collision: message.collision || null,
          frames: message.frames ?? this.frameCount,
          aborted: false,
        });
      }
      return;
    }
    if (message.type === 'progress') {
      this.onStatus(message);
    }
  }

  _abortPendingPrecheck() {
    if (!this._pendingPrecheck) return;
    const pending = this._pendingPrecheck;
    this._pendingPrecheck = null;
    pending.resolve({ clean: false, collision: null, frames: this.frameCount, aborted: true });
  }

  _applyMeshes(meshes) {
    if (!meshes) return;
    for (const mesh of meshes) {
      let entry = this.chunkMeshes.get(mesh.chunkIndex);
      if (!entry) {
        const geometry = new THREE.BufferGeometry();
        const material = this.material;
        const object = new THREE.Mesh(geometry, material);
        object.frustumCulled = true;
        this.group.add(object);
        entry = { object, geometry };
        this.chunkMeshes.set(mesh.chunkIndex, entry);
      }
      const { geometry } = entry;
      geometry.setAttribute('position', new THREE.BufferAttribute(mesh.positions, 3));
      geometry.setAttribute('normal', new THREE.BufferAttribute(mesh.normals, 3));
      geometry.setIndex(new THREE.BufferAttribute(mesh.indices, 1));
      geometry.computeBoundingSphere();
      geometry.computeBoundingBox();
      geometry.attributes.position.needsUpdate = true;
      geometry.attributes.normal.needsUpdate = true;
      geometry.index.needsUpdate = true;
    }
  }

  /** Drop every chunk mesh (a new stock replaces them all). */
  _clearChunkMeshes() {
    for (const { object, geometry } of this.chunkMeshes.values()) {
      this.group.remove(object);
      geometry.dispose();
    }
    this.chunkMeshes.clear();
  }

  /**
   * Re-seed the wax when the payload's stock differs from the rendered one.
   *
   * The grid is built once from the page's initial config, so a generation on a
   * box (or a resized) stock would otherwise keep carving the initial cylinder.
   * A worker `init` rebuilds the SDF grid and re-meshes the stock.
   */
  setStock(stock) {
    const next = stock || {};
    const shape = next.shape === 'box' ? 'box' : 'cylinder';
    const keys =
      shape === 'box'
        ? ['X_stock_mm', 'Y_stock_mm', 'H_stock_mm']
        : ['R_stock_mm', 'H_stock_mm', 'dish_depth_mm'];
    const current = this.config?.stock || {};
    const sameStock =
      (current.shape === 'box' ? 'box' : 'cylinder') === shape &&
      keys.every((key) => Number(next[key] ?? 0) === Number(current[key] ?? 0));
    if (sameStock) return false;
    this.config = { ...(this.config || {}), stock: next };
    this._abortPendingPrecheck();
    this.restockPending = true;
    this.worker.postMessage({
      type: 'init',
      config: { stock: next, tool: this.config.tool },
      gridN: this.gridN ?? 128,
      chunkSize: this.chunkSize,
    });
    return true;
  }

  /** Compact backend columns -> transferable pose array for the worker. */
  setPath(columns, frameCount) {
    this._abortPendingPrecheck();
    const tip = columns.tip_xyz_wax;
    const axis = columns.tool_axis_wax;
    const theta = columns.theta_s;
    const rapid = columns.is_rapid;
    const poses = new Float32Array(frameCount * 7);
    for (let index = 0; index < frameCount; index++) {
      poses[index * 7] = tip[index * 3];
      poses[index * 7 + 1] = tip[index * 3 + 1];
      poses[index * 7 + 2] = tip[index * 3 + 2];
      poses[index * 7 + 3] = axis[index * 3];
      poses[index * 7 + 4] = axis[index * 3 + 1];
      poses[index * 7 + 5] = axis[index * 3 + 2];
      poses[index * 7 + 6] = theta ? theta[index] : 0;
    }
    const rapidCopy = Uint8Array.from(rapid);
    this.frameCount = frameCount;
    this.currentIndex = 0;
    this.worker.postMessage(
      {
        type: 'path',
        poses,
        rapid: rapidCopy,
        count: frameCount,
        stride: 7,
        auditAll: this.auditAll,
      },
      [poses.buffer]
    );
  }

  /**
   * Toggle the audit-all carve. The worker re-carves from frame 0, because a
   * collision is left uncarved and its wax state cannot be reused.
   */
  setAuditAll(enabled) {
    this.auditAll = Boolean(enabled);
    this.currentIndex = 0;
    this.worker.postMessage({ type: 'audit', enabled: this.auditAll });
  }

  /**
   * Headless pre-play collision sweep across all loaded frames (no meshing).
   * Always resets the worker back to frame 0 before resolving.
   */
  precheck({ onProgress } = {}) {
    this._abortPendingPrecheck();
    const requestId = ++this._precheckSeq;
    return new Promise((resolve) => {
      this._pendingPrecheck = { id: requestId, resolve, onProgress: onProgress || null };
      this.worker.postMessage({ type: 'precheck', requestId });
    });
  }

  seek(index, reason = 'seek') {
    this.worker.postMessage({ type: 'seek', index, reason });
  }

  reset() {
    this.worker.postMessage({ type: 'reset' });
  }

  setVisible(visible) {
    this.group.visible = Boolean(visible);
  }

  dispose() {
    this._abortPendingPrecheck();
    this.worker.terminate();
    this._clearChunkMeshes();
    this.material.dispose();
  }
}

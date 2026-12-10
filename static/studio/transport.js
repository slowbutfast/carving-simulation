/** Playback transport: rig updates, play/pause, scrub and the render tick. */

import {
  RAD_TO_DEG,
  BASE_FRAMES_PER_SECOND,
  state,
  dom,
  view,
  hooks,
} from './context.js';
import { frameAt } from './decode.js';
import { setStatusState, showFault } from './status.js';

let lastTelemetry = 0;

// ---------------------------------------------------------------------------
// Transport
// ---------------------------------------------------------------------------

export function updateRigAt(index) {
  const frame = frameAt(index);
  if (!frame) return;
  view.rig.update(frame);
  const ratio = state.frameCount > 1 ? index / (state.frameCount - 1) : 0;
  if (dom['sim-scrubber']) dom['sim-scrubber'].value = String(Math.round(ratio * 1000));
  updateStatusCells(frame);
}

export function updateStatusCells(frame, force = false) {
  if (!frame) return;
  const now = performance.now();
  if (!force && now - lastTelemetry < 90) return;
  lastTelemetry = now;
  if (dom['status-joints']) {
    dom['status-joints'].textContent =
      `r ${frame.r.toFixed(1)} / theta ${(frame.theta_s * RAD_TO_DEG).toFixed(0)} / ` +
      `h ${frame.h.toFixed(1)} / phi ${(frame.phi * RAD_TO_DEG).toFixed(0)}`;
  }
  if (dom['status-tip']) {
    dom['status-tip'].textContent =
      `tip ${frame.tip_xyz_wax.map((value) => value.toFixed(1)).join(', ')}`;
  }
  if (dom['status-feed']) dom['status-feed'].textContent = `v_tip ${frame.v_tip.toFixed(1)} mm/s`;
  if (dom['sim-time']) {
    dom['sim-time'].textContent = `${frame.t.toFixed(2)} / ${state.totalTime.toFixed(2)} s`;
  }
}

export function play() {
  // Generation is user-initiated only: Play (button, menu or keyboard) stays
  // inert until a toolpath has loaded, and never starts a job by itself.
  if (!state.frames) return;
  if (state.index >= state.frameCount - 1) {
    state.index = 0;
    view.wax.seek(0);
  }
  state.playing = true;
  state.accumulator = 0;
  state.carvingToEnd = false;
  if (dom.playBtn) dom.playBtn.textContent = 'Pause';
  setStatusState('PLAYING', '');
}

export function pause(silent = false) {
  const wasPlaying = state.playing;
  state.playing = false;
  if (dom.playBtn) dom.playBtn.textContent = 'Play';
  if (wasPlaying && !silent) hooks.onPlaybackStateChange?.('pause');
  if (state.faultCode) return;
  setStatusState('PAUSED', '');
}

export function togglePlay() {
  if (state.playing) pause();
  else play();
}

export function scrubTo(index) {
  if (!state.frames) return;
  const target = Math.max(0, Math.min(state.frameCount - 1, index));
  state.index = target;
  updateRigAt(target);
  updateStatusCells(frameAt(target), true);
  view.wax.seek(target, 'scrub');
  if (!state.playing && !state.faultCode) setStatusState('SCRUBBING', '');
}

export function stepBy(delta) {
  if (!state.frames) return;
  if (state.playing) pause();
  scrubTo(state.index + delta);
}

export function carveToEnd() {
  if (!state.frames) return;
  pause();
  setStatusState('CARVING', '');
  state.carvingToEnd = true;
  view.wax.seek(state.frameCount - 1, 'end');
}

export function tick() {
  const delta = Math.min(view.clock.getDelta(), 0.1);
  if (state.playing && state.frames) {
    state.accumulator += delta * state.speed * BASE_FRAMES_PER_SECOND;
    const advance = Math.floor(state.accumulator);
    if (advance > 0) {
      state.accumulator -= advance;
      const next = Math.min(state.index + advance, state.frameCount - 1);
      if (state.faultFrame !== null && next >= state.faultFrame) {
        state.index = state.faultFrame;
        updateRigAt(state.index);
        pause(true);
        showFault(state.faultCode);
        hooks.onPlaybackStateChange?.('fault');
      } else {
        state.index = next;
        updateRigAt(state.index);
        updateStatusCells(frameAt(state.index));
        const now = performance.now();
        if (now - state.lastSeekAt > 90) {
          state.lastSeekAt = now;
          view.wax.seek(state.index, 'play');
        }
        if (state.index >= state.frameCount - 1) {
          pause(true);
          setStatusState('COMPLETE', '');
          hooks.onPlaybackStateChange?.('complete');
        }
      }
    }
  }
  view.controls.update();
  view.renderer.render(view.scene, view.camera);
}

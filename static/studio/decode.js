/** Pure decoders for the columnar trajectory payload. */

import { state } from './context.js';

// ---------------------------------------------------------------------------
// Decoding helpers
// ---------------------------------------------------------------------------

export function decodeBase64(text, Type) {
  const binary = atob(text);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index++) {
    bytes[index] = binary.charCodeAt(index);
  }
  return new Type(bytes.buffer);
}

/** Decode a pre-baked toolpath artifact (gzip-compressed or plain UTF-8 JSON). */
export async function decodeCachedPayload(buffer) {
  const bytes = new Uint8Array(buffer);
  if (bytes.length >= 2 && bytes[0] === 0x1f && bytes[1] === 0x8b) {
    if (typeof DecompressionStream !== 'function') {
      throw new Error('This browser does not support gzip decompression for the cached demo.');
    }
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
    const text = await new Response(stream).text();
    return JSON.parse(text);
  }
  return JSON.parse(new TextDecoder().decode(bytes));
}

export function decodeColumns(trajectory) {
  const columns = trajectory.columns;
  // `stage`/`stage_names` are optional so an older payload still decodes.
  state.stageNames = Array.isArray(trajectory.stage_names)
    ? trajectory.stage_names.map(String)
    : [];
  const decoded = {
    t: decodeBase64(columns.t.b64, Float32Array),
    r: decodeBase64(columns.r.b64, Float32Array),
    theta: decodeBase64(columns.theta.b64, Float32Array),
    h: decodeBase64(columns.h.b64, Float32Array),
    phi: decodeBase64(columns.phi.b64, Float32Array),
    r_s: decodeBase64(columns.r_s.b64, Float32Array),
    theta_s: decodeBase64(columns.theta_s.b64, Float32Array),
    z_s: decodeBase64(columns.z_s.b64, Float32Array),
    v_tip: decodeBase64(columns.v_tip.b64, Float32Array),
    is_rapid: decodeBase64(columns.is_rapid.b64, Uint8Array),
    tip_xyz_wax: decodeBase64(columns.tip_xyz_wax.b64, Float32Array),
    tool_axis_wax: decodeBase64(columns.tool_axis_wax.b64, Float32Array),
  };
  if (columns.stage) decoded.stage = decodeBase64(columns.stage.b64, Uint8Array);
  return decoded;
}

/** The generator stage of a frame, or null when the payload predates it. */
function stageName(index) {
  const codes = state.frames && state.frames.stage;
  if (!codes || !state.stageNames) return null;
  const name = state.stageNames[codes[index]];
  return name === undefined ? null : name;
}

export function frameAt(index) {
  const c = state.frames;
  if (!c) return null;
  const i = Math.max(0, Math.min(index, state.frameCount - 1));
  return {
    t: c.t[i],
    r: c.r[i],
    theta: c.theta[i],
    h: c.h[i],
    phi: c.phi[i],
    r_s: c.r_s[i],
    theta_s: c.theta_s[i],
    z_s: c.z_s[i],
    v_tip: c.v_tip[i],
    is_rapid: Boolean(c.is_rapid[i]),
    stage: stageName(i),
    tip_xyz_wax: [c.tip_xyz_wax[i * 3], c.tip_xyz_wax[i * 3 + 1], c.tip_xyz_wax[i * 3 + 2]],
    tool_axis_wax: [
      c.tool_axis_wax[i * 3],
      c.tool_axis_wax[i * 3 + 1],
      c.tool_axis_wax[i * 3 + 2],
    ],
  };
}
